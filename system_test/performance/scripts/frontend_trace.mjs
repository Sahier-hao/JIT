// ============================================================================
// 【中文导读】用 Chrome DevTools Protocol（CDP）采集三个页面的性能 Trace
// ----------------------------------------------------------------------------
// 用途：
//   用 Playwright 驱动本机 Chrome，开启 CDP Tracing 域录制页面加载过程的事件流，
//   输出 trace-<label>.json（可直接拖入 DevTools Performance 面板 "Load profile"
//   人工审阅/截图）、Performance.getMetrics 指标与页面截图。
//   注意：本脚本产物只用于人工分析参考，不能替代课程评分要求的人工面板截图。
//
// 所属环节：
//   前端性能测试的 Trace 采集（Desktop 1440×900 / Mobile 390×844 两个视口）。
//
// 与 frontend_perf.mjs 的区别：
//   - 本脚本不做 Lighthouse 模拟网络限速与 CPU 降速，采集的是真实本机浏览器运行；
//   - 受保护页面是在同一个已登录页面里通过 hash 路由跳转（软导航），
//     不会产生完整的 FCP/LCP 导航标记。若需要“每个页面新开标签硬导航 + 移动端
//     4G/4×CPU 节流”的 trace，见 交付包/system_test/performance/traces/
//     capture_trace_throttled.mjs。
//
// 依赖库：
//   Playwright 1.64.0（从 --frontend 目录解析）、Node.js、本机 Chrome（channel: chrome）、
//   context.json 与环境变量 PERF_USER_PASSWORD。
//
// 运行示例（在仓库根目录执行）：
//   node system_test/performance/scripts/frontend_trace.mjs \
//     --base-url http://127.0.0.1:4174 --context <TMP>/jit-perf-env/context.json \
//     --frontend frontend --out system_test/performance/results/frontend
//
// 输出物（results/frontend/）：
//   trace-<page>-<viewport>.json          CDP trace 事件流
//   trace-metrics-<page>-<viewport>.json  Performance.getMetrics 指标
//   trace-screenshot-<page>-<viewport>.png 截图
//   traces.json                           各次采集的标签、URL 与指标汇总
// ============================================================================
/**
 * Capture a Chrome DevTools Protocol performance trace for the three pages.
 *
 * The resulting trace JSON can be loaded in DevTools Performance panel
 * ("Load profile") for manual review and screenshots. It is not a substitute
 * for the human-captured panel screenshot required by the course rubric.
 *
 * Usage:
 *   node system_test/performance/scripts/frontend_trace.mjs --base-url http://127.0.0.1:4174 \
 *     --context D:/tmp/jit-perf-env/context.json --frontend frontend \
 *     --out system_test/performance/results/frontend
 */
import { createRequire } from 'node:module'
import { mkdir, writeFile, readFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'

// ---- 解析 `--key value` 形式的命令行参数为对象；无值开关记为 'true' ----
const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))
// 默认配置：前端预览地址、上下文文件、frontend 项目目录（用于解析 Playwright）与输出目录。
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const contextPath = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/frontend')
await mkdir(out, { recursive: true })
// 从 frontend 目录的 package.json 解析 Playwright（1.64.0）。
const frontendRequire = createRequire(join(frontend, 'package.json'))
const { chromium } = frontendRequire('playwright')
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]
// 三个待采集页面：登录页公开；数据页与结果页需已登录（结果页使用固定批次 ID）。
const pages = [
  { key: 'login', url: `${baseUrl}/#/login?role=user`, authenticated: false },
  { key: 'data', url: `${baseUrl}/#/my-data`, authenticated: true },
  { key: 'results', url: `${baseUrl}/#/my-predictions/${user.batch.batchId}`, authenticated: true },
]
// 两个视口：桌面 1440×900、移动 390×844（注意与 Lighthouse 预设的 412×823 不同）。
const viewports = {
  desktop: { width: 1440, height: 900 },
  mobile: { width: 390, height: 844 },
}

// 用本机安装的 Chrome（channel: 'chrome'）无头启动，每个视口共用一个已登录页面。
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const results = []
try {
  for (const viewportName of Object.keys(viewports)) {
    const page = await browser.newPage({ viewport: viewports[viewportName] })
    const cdp = await page.context().newCDPSession(page)
    for (const item of pages) {
      // 受保护页面先在同一个 page 内登录，之后通过 hash 路由在同一文档内跳转（软导航）。
      if (item.authenticated) await login(page, baseUrl, user.username)
      const label = `${item.key}-${viewportName}`
      await cdp.send('Performance.enable')
      // 开启 Tracing 域录制：类别覆盖 DevTools 时间线、User Timing、加载、V8、网络日志；
      // ReturnAsStream 表示 trace 以流的形式返回，避免一次性塞进消息体。
      await cdp.send('Tracing.start', {
        categories: 'devtools.timeline,disabled-by-default-devtools.timeline,blink.user_timing,loading,v8,netlog',
        transferMode: 'ReturnAsStream',
      })
      await page.goto(item.url, { waitUntil: 'networkidle' })
      await page.waitForTimeout(1500)
      // 停止前先读取 Performance 指标（页面加载结束后的计数/时间累计值）。
      const metrics = await cdp.send('Performance.getMetrics')
      // 先注册 tracingComplete 监听，再发送 Tracing.end，避免竞态丢事件。
      const done = new Promise(resolve => {
        cdp.once('Tracing.tracingComplete', event => resolve(event))
      })
      await cdp.send('Tracing.end')
      const completion = await done
      // 通过 IO.read 一次性读取最多 50MB 的 trace 流并关闭句柄，写入 JSON 文件。
      const stream = await cdp.send('IO.read', { handle: completion.stream, size: 50 * 1024 * 1024 })
      await cdp.send('IO.close', { handle: completion.stream })
      await writeFile(join(out, `trace-${label}.json`), stream.data)
      await writeFile(join(out, `trace-metrics-${label}.json`), JSON.stringify(metrics, null, 2))
      await page.screenshot({ path: join(out, `trace-screenshot-${label}.png`), fullPage: false })
      results.push({ label, url: item.url, metrics: metrics.metrics })
    }
    await page.close()
  }
  await writeFile(join(out, 'traces.json'), JSON.stringify(results, null, 2))
  process.stdout.write(JSON.stringify(results.map(item => item.label), null, 2) + '\n')
} finally {
  await browser.close()
}

// 通过真实登录表单登录：若当前页没有“登录”按钮（例如已登录）直接返回；
// 否则填写用户名与环境变量中的口令，点击登录并等待 1.2 秒。
async function login(page, base, username) {
  await page.goto(`${base}/#/login?role=user`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  if (await page.getByRole('button', { name: '登录' }).count() === 0) return
  await inputs.nth(0).fill(username)
  const password = process.env.PERF_USER_PASSWORD
  if (!password) throw new Error('set PERF_USER_PASSWORD for the disposable test account')
  await inputs.nth(1).fill(password)
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForTimeout(1200)
}
