// ============================================================================
// 【中文导读】前端页面性能测量：Lighthouse 模拟限速 + Playwright 真实页面校验
// ----------------------------------------------------------------------------
// 用途：
//   对三个真实产品页面分别跑 Lighthouse（仅 performance 分类），记录模拟设备下的
//   加载性能指标、网络请求与资源瀑布，并在导航后检查页面真实渲染内容是否完整：
//     - login   ：公开登录页 /#/login?role=user
//     - data    ：已登录“我的数据”页 /#/my-data
//     - results ：已登录预测结果页 /#/my-predictions/<batchId>（固定 1,853 条批次）
//
// 所属环节：
//   前端性能测试的 Lighthouse 主测量（对应 F-PERF-LH-01/02/03）。
//
// 两种设备预设（Lighthouse throttling 配置）：
//   mobile ：模拟中端手机 Moto G Power 级别——视口 412×823、DSF 1.75、4G 网络
//            （RTT 150 ms、下行 1638.4 kbps ≈ 205 KB/s、上行 675 kbps；Lighthouse
//            推导参数 requestLatencyMs=562.5、downloadThroughputKbps=1474.56）、CPU 4× 降速；
//   desktop：1440×900、DSF 1、10 Mbps、RTT 40 ms、CPU 1× 不限速。
//
// 6 项核心指标映射（summary.metrics 字段 ← Lighthouse audit / metrics）：
//   FCP  = first-contentful-paint              （首字节后首次绘制内容）
//   LCP  = largest-contentful-paint            （最大内容绘制）
//   TBT  = total-blocking-time                 （总阻塞时间）
//   CLS  = cumulative-layout-shift             （累计布局偏移）
//   TTFB = server-response-time                （服务器首字节响应时间）
//   Load = metrics.details.items[0].observedLoad（页面 load 事件实际时刻）
//   另外记录 Speed Index、Interactive、总字节数、performanceScore、LCP 元素片段等。
//
// 依赖库：
//   Node.js；--tool-node 指向装有 chrome-launcher 与 lighthouse 13.7.0 的 Node 目录；
//   --frontend 指向含 Playwright 1.64.0 的 frontend 目录（用于连接 CDP 复渲染校验）；
//   本机 Google Chrome（默认路径，可用环境变量 CHROME_PATH 覆盖）；
//   环境变量 PERF_USER_PASSWORD（已登录场景需要的测试账号口令）；context.json。
//
// 运行示例（在仓库根目录执行）：
//   node system_test/performance/scripts/frontend_perf.mjs \
//     --base-url http://127.0.0.1:4174 \
//     --context <TMP>/jit-perf-env/context.json \
//     --tool-node <TMP>/node --frontend frontend \
//     --out system_test/performance/results/frontend
//
// 输出物（results/frontend/）：
//   lighthouse-<scenario>-<preset>.html|json  Lighthouse 原始报告
//   summary-<label>.json                      单场景单预设指标摘要（含 contentCheck）
//   screenshot-<label>.png                    页面截图
//   summary.json                              全部场景×预设的汇总数组
// ============================================================================
/**
 * Lighthouse + Playwright measurement for three real product pages.
 *
 * Scenarios: public login page, signed-in data/import page, signed-in result
 * page backed by the fixed 1,853-record batch. Each runs once with Lighthouse's
 * mobile preset (Moto G Power, simulated 4G, 4x CPU) and once with a desktop
 * preset (1440x900, 10 Mbps, 1x CPU). HTML/JSON reports, resource waterfalls,
 * metric summaries and page screenshots are written under results/frontend.
 *
 * Usage (from the repository root):
 *   node system_test/performance/scripts/frontend_perf.mjs \
 *     --base-url http://127.0.0.1:4174 \
 *     --context D:/tmp/jit-perf-env/context.json \
 *     --tool-node D:/tmp/jit-perf-env/node \
 *     --frontend frontend \
 *     --out system_test/performance/results/frontend
 */
import { createRequire } from 'node:module'
import { mkdir, writeFile, readFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'

// ---- 命令行参数解析：把 `--key value` 形式的参数收集成对象；没有值的开关记为 'true' ----
const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))

// 默认配置：前端预览地址、上下文文件、工具 Node 目录、前端项目目录与输出目录。
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const contextPath = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const toolNode = resolve(args['tool-node'] ?? 'D:/tmp/jit-perf-env/node')
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/frontend')
await mkdir(out, { recursive: true })

// 分别从工具目录与 frontend 目录的 package.json 解析依赖：
//   chrome-launcher + lighthouse（13.7.0）来自工具 Node 目录；
//   playwright（1.64.0）来自 frontend 的 node_modules。
const toolRequire = createRequire(join(toolNode, 'package.json'))
const frontendRequire = createRequire(join(frontend, 'package.json'))
const chromeLauncher = toolRequire('chrome-launcher')
const lighthouseModule = toolRequire('lighthouse')
const lighthouse = lighthouseModule.default ?? lighthouseModule
const { chromium } = frontendRequire('playwright')

// 读取 context.json：取第一个测试账号的会话信息与带 1,853 条记录的批次 ID 来生成结果页 URL。
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]
const batch = user.batch
// 三个待测场景：登录页无需登录，数据页与结果页需要先以测试账号登录。
const scenarios = [
  { key: 'login', url: `${baseUrl}/#/login?role=user`, authenticated: false },
  { key: 'data', url: `${baseUrl}/#/my-data`, authenticated: true },
  { key: 'results', url: `${baseUrl}/#/my-predictions/${batch.batchId}`, authenticated: true },
]
// 设备预设：mobile 模拟 4G + 4×CPU 降速 + 手机视口/缩放；desktop 为桌面大屏不限速。
const presets = {
  mobile: {
    formFactor: 'mobile',
    screenEmulation: { mobile: true, width: 412, height: 823, deviceScaleFactor: 1.75, disabled: false },
    // rttMs=150、throughputKbps=1638.4（≈205 KB/s）、CPU 降速 4 倍；Lighthouse 另需推导参数
    // requestLatencyMs=562.5、downloadThroughputKbps=1474.56 与上行 675 kbps。
    throttling: { rttMs: 150, throughputKbps: 1638.4, cpuSlowdownMultiplier: 4, requestLatencyMs: 562.5, downloadThroughputKbps: 1474.56, uploadThroughputKbps: 675 },
  },
  desktop: {
    formFactor: 'desktop',
    screenEmulation: { mobile: false, width: 1440, height: 900, deviceScaleFactor: 1, disabled: false },
    // 桌面：10 Mbps 下行（10240 kbps）、RTT 40 ms、CPU 1 倍（不限速），推导限速参数置 0。
    throttling: { rttMs: 40, throughputKbps: 10240, cpuSlowdownMultiplier: 1, requestLatencyMs: 0, downloadThroughputKbps: 0, uploadThroughputKbps: 0 },
  },
}

// 启动无头 Chrome（默认取本机安装路径，可用 CHROME_PATH 环境变量覆盖），
// 再让 Playwright 通过 CDP 端口连接到同一个浏览器实例，共享其页面做渲染内容校验。
const chrome = await chromeLauncher.launch({
  chromePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  chromeFlags: ['--headless=new', '--no-first-run', '--no-default-browser-check', '--disable-gpu'],
})
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${chrome.port}`)
const browserContext = browser.contexts()[0]
const page = browserContext.pages()[0] ?? await browserContext.newPage()

const results = []
try {
  for (const scenario of scenarios) {
    // 已登录场景先通过真实登录表单建立会话 Cookie，后续 Lighthouse 导航会复用该会话。
    if (scenario.authenticated) {
      await ensureLoggedIn(page, baseUrl)
    }
    for (const [presetName, preset] of Object.entries(presets)) {
      const label = `${scenario.key}-${presetName}`
      process.stdout.write(`running ${label}\n`)
      // 调用 Lighthouse 审计当前场景 URL：输出 HTML+JSON 两种格式，只跑 performance 分类，
      // 并展开 preset（formFactor / screenEmulation / throttling）作为限速与设备配置。
      const runnerResult = await lighthouse(scenario.url, {
        port: chrome.port,
        output: ['html', 'json'],
        logLevel: 'error',
        onlyCategories: ['performance'],
        ...preset,
      })
      const [html, json] = Array.isArray(runnerResult.report) ? runnerResult.report : [runnerResult.report]
      await writeFile(join(out, `lighthouse-${label}.html`), html)
      await writeFile(join(out, `lighthouse-${label}.json`), json)
      const lhr = runnerResult.lhr
      const audit = lhr.audits
      // 从 network-requests 审计项取全部网络请求；筛选出 /api/ 请求作为接口耗时明细。
      const network = audit['network-requests']?.details?.items ?? []
      const api = network.filter(item => /\/api\//.test(item.url)).map(item => ({
        url: item.url,
        status: item.statusCode,
        startMs: item.networkRequestTime,
        endMs: item.networkEndTime,
        durationMs: item.networkEndTime - item.networkRequestTime,
        transferBytes: item.transferSize,
      }))
      // 按资源类型统计请求数与传输字节数（Document/Script/Stylesheet/...）。
      const byType = {}
      for (const item of network) {
        const type = item.resourceType ?? 'other'
        byType[type] = byType[type] ?? { requests: 0, bytes: 0 }
        byType[type].requests += 1
        byType[type].bytes += item.transferSize ?? 0
      }
      // metrics 审计项给出浏览器实际观测到的 observedLoad 等时间点。
      const metricsAudit = audit.metrics?.details?.items?.[0] ?? {}
      const summary = {
        scenario: scenario.key,
        preset: presetName,
        url: scenario.url,
        authenticated: scenario.authenticated,
        lighthouseVersion: lhr.lighthouseVersion,
        fetchTime: lhr.fetchTime,
        throttling: preset.throttling,
        screenEmulation: preset.screenEmulation,
        // 6 项核心指标 + 辅助指标：FCP/LCP/TBT/CLS/TTFB(server-response-time)/Load(observedLoad)
        metrics: {
          firstContentfulPaintMs: number(audit['first-contentful-paint']?.numericValue),
          largestContentfulPaintMs: number(audit['largest-contentful-paint']?.numericValue),
          totalBlockingTimeMs: number(audit['total-blocking-time']?.numericValue),
          cumulativeLayoutShift: number(audit['cumulative-layout-shift']?.numericValue),
          timeToFirstByteMs: number(audit['server-response-time']?.numericValue),
          speedIndexMs: number(audit['speed-index']?.numericValue),
          observedLoadMs: number(metricsAudit.observedLoad),
          observedDomContentLoadedMs: number(metricsAudit.observedDomContentLoaded),
          interactiveMs: number(audit['interactive']?.numericValue),
          totalByteWeight: number(audit['total-byte-weight']?.numericValue),
          performanceScore: lhr.categories.performance?.score,
        },
        // LCP 元素的 DOM 片段，便于在答辩中说明“最大内容是什么元素”。
        lcpElement: audit['largest-contentful-paint-element']?.details?.items?.[0]?.items?.[0]?.node?.snippet ?? null,
        requests: {
          count: network.length,
          byType,
          apiCount: api.length,
          // 超过 1 秒的接口调用单列出来，是前端性能问题排查的重点。
          apiOverOneSecond: api.filter(item => item.durationMs > 1000),
          api: api.slice(0, 80),
        },
        failed: lhr.runtimeError ? { code: lhr.runtimeError.code, message: lhr.runtimeError.message } : null,
      }
      await writeFile(join(out, `summary-${label}.json`), JSON.stringify(summary, null, 2))
      results.push(summary)
      // 用 Playwright 重新导航并刷新页面（真实浏览器、无 Lighthouse 模拟限速），
      // 检查页面渲染出的业务内容是否完整（避免指标好看但内容空白的假通过）。
      await page.goto(scenario.url, { waitUntil: 'networkidle' })
      await page.reload({ waitUntil: 'networkidle' })
      const markers = {
        login: ['登录工作区', '账户名', '密码'],
        // 数据页要求首屏摘要、训练准入、来源/质量/标签/文件明细，以及质量评价与 SZZ 内容全部可见。
        data: ['我的数据', '导入数据集', 'perf-history-1853-u1', '可用于训练', '来源与元数据', '数据质量',
          '标签与限制', '文件与谱系', '质量评价', '标签冲突', 'SZZ 标签流程', '这个版本来自 CSV 导入或旧数据'],
        // 结果页要求完整 50 行结果表、分页与结果边界，以及预测记录侧栏，而不是只有批次摘要。
        results: ['预测记录', 'perf-history-1853-u1', '结果边界', '1–50 / 1,853'],
      }[scenario.key]
      // 等待所有文本标记出现（最多 15 秒；超时不抛错，由下面 contentCheck 如实记录缺失项）。
      await page.waitForFunction(
        expected => expected.every(marker => document.body.innerText.includes(marker)),
        markers,
        { timeout: 15000 },
      ).catch(() => {})
      await page.waitForTimeout(200)
      const bodyText = await page.locator('body').innerText()
      // 结果页额外检查：结果表恰好 50 行、右侧“预测记录”侧栏标题存在。
      const rowCount = scenario.key === 'results' ? await page.locator('tbody tr').count() : null
      const rowsPass = scenario.key !== 'results' || rowCount === 50
      const sidebarReady = scenario.key !== 'results'
        || await page.evaluate(() => [...document.querySelectorAll('h2')].some(node => node.textContent?.trim() === '预测记录'))
      const contentCheck = {
        pass: markers.every(marker => bodyText.includes(marker)) && rowsPass && sidebarReady,
        matched: markers.filter(marker => bodyText.includes(marker)),
        missing: markers.filter(marker => !bodyText.includes(marker)),
        ...(rowCount !== null ? { rows: rowCount, rowsPass } : {}),
        sidebarReady,
        finalUrl: page.url(),
      }
      // 把内容校验结果补写回该场景的 summary 文件，并保存当前视口截图。
      summary.contentCheck = contentCheck
      await writeFile(join(out, `summary-${label}.json`), JSON.stringify(summary, null, 2))
      await page.screenshot({ path: join(out, `screenshot-${label}.png`), fullPage: false })
    }
  }
  // 写出全部场景×预设的汇总 summary.json，并在终端输出精简指标。
  await writeFile(join(out, 'summary.json'), JSON.stringify(results, null, 2))
  process.stdout.write(JSON.stringify(results.map(item => ({
    scenario: item.scenario, preset: item.preset, metrics: item.metrics,
    requests: item.requests.count, api: item.requests.apiCount,
  })), null, 2) + '\n')
} finally {
  // 无论成功失败都关闭 Playwright 连接与 Chrome 进程。
  await browser.close()
  await chrome.kill()
}

// 真实 UI 登录：打开登录页，若存在至少两个输入框则填入测试账号名与口令，点击“登录”并短暂等待。
async function ensureLoggedIn(page, base) {
  await page.goto(`${base}/#/login?role=user`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  if (await inputs.count() >= 2) {
    await inputs.nth(0).fill(user.username)
    await inputs.nth(1).fill(passwordFor(user.username))
    await page.getByRole('button', { name: '登录' }).click()
    await page.waitForTimeout(1500)
  }
}

// 从环境变量读取一次性测试账号口令；未设置时直接报错，避免把口令写进脚本。
function passwordFor() {
  const value = process.env.PERF_USER_PASSWORD
  if (!value) throw new Error('set PERF_USER_PASSWORD for the disposable test account')
  return value
}

// 仅对数字保留两位小数；null/undefined 等非数字返回 null，保证 JSON 字段类型稳定。
function number(value) {
  return typeof value === 'number' ? Math.round(value * 100) / 100 : null
}
