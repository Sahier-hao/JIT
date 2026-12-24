/**
 * [AI生成] 基于 system_test/performance/scripts/frontend_trace.mjs 的一次性增强采集脚本。
 *
 * 与原脚本的差异：
 * 1. 每个页面使用独立页面做“硬导航”（直接打开目标 URL，受保护页先在同一浏览器上下文登录），
 *    使登录页/数据页/结果页都能在 trace 中产生 FCP 与 LCP 标记；原脚本对受保护页是 hash
 *    同文档跳转，只有软导航 LCP 候选，没有 FCP 标记。
 * 2. 移动视口按项目 Lighthouse 预设模拟中端设备：412×823、DSF 1.75、isMobile，CPU 4× 降速，
 *    4G 网络 150 ms RTT、下行 1,638.4 kbps、上行 675 kbps；桌面视口 1440×900、CPU 1×、不限速。
 * 3. 只把产物写到 --out 指定的目录，不写入仓库受跟踪目录。
 *
 * 用法（服务需已在隔离端口运行）：
 *   PERF_USER_PASSWORD=<一次性测试账号口令> node temp/gap-fill/perf/capture_trace_throttled.mjs \
 *     --base-url http://127.0.0.1:4274 \
 *     --context <TMP>/context.json \
 *     --frontend frontend --out temp/gap-fill/perf/raw
 */
// ============================================================================
// 【中文导读】带节流的 CDP Trace 采集（前端性能测试 · 交付包独有增强脚本）
// ----------------------------------------------------------------------------
// 用途：
//   与 system_test/performance/scripts/frontend_trace.mjs 相比做了两点增强：
//     1) 受保护页面改为“硬导航”：每个页面新开 page，直接打开目标 URL，
//        并在同一 browserContext 内先通过真实 UI 登录以共享会话 Cookie；
//     2) 移动预设启用 CPU 4× 降速与 4G 网络节流（与 frontend_perf.mjs 的移动预设一致）。
//   CDP Tracing 事件流按 10MB 分块通过 IO.read 读完直到 eof，结果可直接导入
//   Chrome DevTools Performance 面板分析。
//
// 所属环节：
//   前端性能测试的 Trace 证据采集（产物只写到 --out 指定的目录，不写入受跟踪目录）。
//
// 依赖库：
//   Playwright 1.64.0（从 --frontend 目录解析）、Node.js、本机 Chrome（channel: chrome）、
//   context.json、环境变量 PERF_USER_PASSWORD。
//
// 与 frontend_trace.mjs 对比：
//   - frontend_trace.mjs：无节流、同一页面 hash 软导航、移动视口 390×844；
//   - 本脚本：CDP 节流（CPU 4× / 网络 150ms RTT / 205 KB/s 下行 / 84 KB/s 上行）、
//     每个页面独立 page 硬导航、移动视口 412×823 + DSF 1.75 + isMobile/hasTouch。
//
// 运行示例（服务已在隔离端口运行）：
//   PERF_USER_PASSWORD=<一次性测试账号口令> node <path>/capture_trace_throttled.mjs \
//     --base-url http://127.0.0.1:4274 --context <TMP>/context.json \
//     --frontend frontend --out <TMP>/traces-raw
//
// 输出物（--out 目录）：
//   trace-<page>-<viewport>.json、trace-metrics-<page>-<viewport>.json、traces.json
// ============================================================================
import { createRequire } from 'node:module'
import { mkdir, writeFile, readFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'

// ---- 解析 `--key value` 参数为对象；无值开关记为 'true' ----
const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))
// 参数：--base-url 前端预览地址；--frontend-port 无协议地址时的端口；--context 上下文文件；
// --frontend 项目目录（解析 Playwright）；--out 产物输出目录（不写受跟踪目录）。
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const frontendPort = args['frontend-port'] ?? '4174'
const contextPath = args.context ?? 'temp/gap-fill/perf/context.json'
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'temp/gap-fill/perf/raw')
await mkdir(out, { recursive: true })
const frontendRequire = createRequire(join(frontend, 'package.json'))
const { chromium } = frontendRequire('playwright')
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]

// Trace 事件类别：在 frontend_trace.mjs 的基础上增加了 V8 CPU 性能分析类别
// （disabled-by-default-v8.cpu_profiler），用于查看移动 4× 降速下的脚本执行火焰图。
const TRACE_CATEGORIES = [
  'devtools.timeline',
  'disabled-by-default-devtools.timeline',
  'disabled-by-default-v8.cpu_profiler',
  'blink.user_timing',
  'loading',
  'v8',
  'netlog',
].join(',')

// 设备预设：desktop 不限速；mobile 视口 412×823、DSF 1.75、触屏、CPU 4× 降速 +
// CDP 网络模拟 150 ms 延迟、下行 204800 B/s（= 1638.4 kbps ≈ 205 KB/s）、
// 上行 84375 B/s（= 675 kbps ≈ 84 KB/s），与 frontend_perf.mjs 的移动预设口径一致。
const presets = {
  desktop: {
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    isMobile: false,
    hasTouch: false,
    cpuRate: 1,
    network: null,
  },
  mobile: {
    viewport: { width: 412, height: 823 },
    deviceScaleFactor: 1.75,
    isMobile: true,
    hasTouch: true,
    cpuRate: 4,
    // 与 system_test/performance/scripts/frontend_perf.mjs 的移动预设一致：
    // rttMs=150、throughputKbps=1638.4（≈205 KB/s）、上行 675 kbps（≈84 KB/s）。
    network: { latency: 150, downloadThroughput: 204800, uploadThroughput: 84375 },
  },
}

// --base-url 为前端预览地址（默认 http://127.0.0.1:4174）。
// 若传入的是不带协议/端口的写法，则回退到 http://127.0.0.1:<frontend-port>。
const origin = baseUrl.includes('://') ? baseUrl.replace(/\/$/, '') : `http://127.0.0.1:${frontendPort}`
// 三个待采集页面：登录页公开；数据页与结果页需登录（结果页使用 context 中的固定批次 ID）。
const pages = [
  { key: 'login', url: `${origin}/#/login?role=user`, authenticated: false },
  { key: 'data', url: `${origin}/#/my-data`, authenticated: true },
  { key: 'results', url: `${origin}/#/my-predictions/${user.batch.batchId}`, authenticated: true },
]

// 对该页面 CDP 会话应用设备预设：开启 Performance 指标；设置 CPU 降速倍率；
// 移动预设下再启用 Network 域并模拟网络延迟与上下行带宽。
async function applyPreset(cdp, preset) {
  await cdp.send('Performance.enable')
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: preset.cpuRate })
  if (preset.network) {
    await cdp.send('Network.enable')
    await cdp.send('Network.emulateNetworkConditions', {
      offline: false,
      latency: preset.network.latency,
      downloadThroughput: preset.network.downloadThroughput,
      uploadThroughput: preset.network.uploadThroughput,
    })
  }
}

// 采集单个页面的 trace：开始 Tracing -> 硬导航到目标 URL（完整页面加载，产生 FCP/LCP 标记）
// -> 等 2 秒让网络与渲染稳定 -> 取 Performance 指标 -> 结束 Tracing -> 分块读取事件流落盘。
// 返回 label、请求 URL、最终 URL、页面正文前 160 字预览与指标，便于确认页面确实加载成功。
async function record(page, cdp, url, label) {
  await cdp.send('Tracing.start', {
    categories: TRACE_CATEGORIES,
    transferMode: 'ReturnAsStream',
  })
  await page.goto(url, { waitUntil: 'networkidle' })
  await page.waitForTimeout(2000)
  const metrics = await cdp.send('Performance.getMetrics')
  // 先监听 tracingComplete 再发 Tracing.end，确保事件流完整。
  const done = new Promise(resolveDone => {
    cdp.once('Tracing.tracingComplete', event => resolveDone(event))
  })
  await cdp.send('Tracing.end')
  const completion = await done
  // 循环按 10MB 分块读取 trace 流，直到 eof，再关闭流句柄。
  const chunks = []
  let handle = completion.stream
  for (;;) {
    const chunk = await cdp.send('IO.read', { handle, size: 10 * 1024 * 1024 })
    chunks.push(chunk.data)
    if (chunk.eof) break
  }
  await cdp.send('IO.close', { handle })
  await writeFile(join(out, `trace-${label}.json`), chunks.join(''))
  await writeFile(join(out, `trace-metrics-${label}.json`), JSON.stringify(metrics, null, 2))
  const finalUrl = page.url()
  const bodyText = await page.evaluate(() => document.body.innerText.slice(0, 160))
  return { label, requestedUrl: url, finalUrl, bodyPreview: bodyText, metrics: metrics.metrics }
}

// 真实 UI 登录：打开登录页，若页面上没有“登录”按钮则视为已登录直接返回；
// 否则填入用户名与 PERF_USER_PASSWORD 口令并点击登录，等待 1.5 秒。
async function login(page, username) {
  await page.goto(`${origin}/#/login?role=user`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  if (await page.getByRole('button', { name: '登录' }).count() === 0) return
  await inputs.nth(0).fill(username)
  const password = process.env.PERF_USER_PASSWORD
  if (!password) throw new Error('set PERF_USER_PASSWORD for the disposable test account')
  await inputs.nth(1).fill(password)
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForTimeout(1500)
}

// 启动本机 Chrome 无头实例，按 视口预设 分组采集；每个视口使用独立的 browserContext。
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const results = []
try {
  for (const [viewportName, preset] of Object.entries(presets)) {
    const browserContext = await browser.newContext({
      viewport: preset.viewport,
      deviceScaleFactor: preset.deviceScaleFactor,
      isMobile: preset.isMobile,
      hasTouch: preset.hasTouch,
    })

    // 1) 登录页：未登录状态下的硬导航。
    {
      const page = await browserContext.newPage()
      const cdp = await browserContext.newCDPSession(page)
      await applyPreset(cdp, preset)
      results.push(await record(page, cdp, pages[0].url, `${pages[0].key}-${viewportName}`))
      await page.close()
    }

    // 2) 在同一上下文内通过真实 UI 登录，供受保护页面复用会话 Cookie。
    {
      const page = await browserContext.newPage()
      await login(page, user.username)
      await page.close()
    }

    // 3) 数据页与结果页：各自新开页面直接硬导航到目标 URL。
    for (const item of pages.slice(1)) {
      const page = await browserContext.newPage()
      const cdp = await browserContext.newCDPSession(page)
      await applyPreset(cdp, preset)
      results.push(await record(page, cdp, item.url, `${item.key}-${viewportName}`))
      await page.close()
    }
    await browserContext.close()
  }
  // 写出全部采集记录的汇总 traces.json，并在终端打印标签、最终 URL 与正文预览。
  await writeFile(join(out, 'traces.json'), JSON.stringify(results, null, 2))
  process.stdout.write(JSON.stringify(results.map(item => ({
    label: item.label,
    finalUrl: item.finalUrl,
    bodyPreview: item.bodyPreview.replace(/\s+/g, ' ').slice(0, 60),
  })), null, 2) + '\n')
} finally {
  await browser.close()
}
