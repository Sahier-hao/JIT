// ============================================================================
// 【中文导读】真实浏览器测量“完整内容可见 + 可交互”耗时（前端性能测试）
// ----------------------------------------------------------------------------
// 用途：
//   用 Playwright 启动本机 Google Chrome（channel: 'chrome'，不做 Lighthouse 模拟
//   网络限速与 CPU 降速），在页面加载前注入探测脚本，逐帧检查三个核心页面：
//     - contentVisibleMs      ：业务内容（标题、摘要、表行、侧栏等标记）首次全部可见的时间；
//     - interactiveReadyMs    ：主要控件（输入框/按钮/下拉/滑块/分页等）首次全部可用的时间；
//     - fullContentInteractiveMs：两者同时满足的时间（本脚本的核心口径，30 秒超时）；
//     - domContentLoadedMs / loadMs：DOMContentLoaded 与 load 事件时刻。
//   计时结束后还会实际执行一次交互验证（登录页填写用户名、数据页打开“数据明细”
//   弹窗、结果页点击分页下一页并出现 `51–100 / 1,853` 且仍为 50 行）。
//   同时记录 resource timing 请求数/传输字节、控制台错误与首轮截图；默认重复 3 轮。
//
// 所属环节：
//   前端性能测试的“真实浏览器内容完整度”补充测量口径（与 Lighthouse 模拟口径分开记录）。
//
// 依赖库：
//   Playwright 1.64.0（从 --frontend 目录解析）、Node.js、本机 Google Chrome、context.json。
//
// 运行示例（在仓库根目录执行）：
//   node system_test/performance/scripts/frontend_full_content.mjs \
//     --base-url http://127.0.0.1:4176 --context <PERF_ROOT>/context.json \
//     --frontend frontend --out system_test/performance/results/full-content-baseline \
//     --label baseline --runs 3
//
// 输出物（--out 指定目录）：
//   summary-<scenario>-<preset>-run<run>.json  每次运行的单条记录
//   summary.json                               全部记录汇总
//   medians.json                               按场景×预设的中位数与交互通过情况
//   screenshots/<label>-<scenario>-<preset>-run1.png  首轮截图
// ============================================================================
/**
 * 真实浏览器（Playwright 驱动本机 Google Chrome，不做 Lighthouse 模拟限速与 CPU 降速）
 * 测量三个核心页面完整内容可见与可交互所需时间。
 *
 * 与 Lighthouse 模拟口径分开记录：
 * - 数据页必须包含首屏摘要、训练准入、来源/质量/标签/文件明细、质量评价与 SZZ 内容；
 * - 结果页必须包含完整 50 行结果表、分页 `1–50 / 1,853`、结果边界与预测记录侧栏；
 * - 交互就绪要求主要控件可用，并在计时结束后实际执行一次交互（结果分页下一页、
 *   数据明细打开、登录输入框填写）验证可交互。
 *
 * Usage:
 *   node system_test/performance/scripts/frontend_full_content.mjs \
 *     --base-url http://127.0.0.1:4176 \
 *     --context <PERF_ROOT>/context.json \
 *     --frontend frontend \
 *     --out system_test/performance/results/full-content-baseline \
 *     --label baseline --runs 3
 */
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
// 默认配置：前端地址、上下文文件、frontend 目录、输出目录、本次标签（写入文件名/截图名）与轮数。
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4176'
const contextPath = args.context ?? 'D:/tmp/jit-perf-165-recheck/context.json'
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/full-content')
const label = args.label ?? 'current'
const runs = Number(args['runs'] ?? 3)
await mkdir(join(out, 'screenshots'), { recursive: true })

// 从 frontend 目录解析 Playwright 1.64.0，并读取 context.json 中的首个账号与它的固定批次。
const frontendRequire = createRequire(join(frontend, 'package.json'))
const { chromium } = frontendRequire('playwright')
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]
const batch = user.batch
// 三个核心页面：登录页公开；数据页与结果页（固定批次）需要会话 Cookie。
const scenarios = [
  { key: 'login', url: `${baseUrl}/#/login?role=user`, authenticated: false },
  { key: 'data', url: `${baseUrl}/#/my-data`, authenticated: true },
  { key: 'results', url: `${baseUrl}/#/my-predictions/${batch.batchId}`, authenticated: true },
]
// 两个真实浏览器视口预设（不启用网络/CPU 节流，只改变视口与触屏属性）。
const presets = {
  mobile: { viewport: { width: 412, height: 823 }, deviceScaleFactor: 1.75, isMobile: true, hasTouch: true },
  desktop: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, isMobile: false, hasTouch: false },
}
// 每个场景“完整内容可见”必须出现的业务文本标记。
const markersByScenario = {
  login: ['登录工作区', '账户名', '密码'],
  data: ['我的数据', '导入数据集', 'perf-history-1853-u1', '可用于训练', '来源与元数据', '数据质量',
    '标签与限制', '文件与谱系', '质量评价', '标签冲突', 'SZZ 标签流程', '这个版本来自 CSV 导入或旧数据'],
  results: ['预测记录', 'perf-history-1853-u1', '结果边界', '1–50 / 1,853'],
}

// 页面探测函数：通过 page.addInitScript 在页面脚本执行前注入并在浏览器内运行。
// 它返回一个 result 对象（挂到 window.__fullContentProbe），并用 requestAnimationFrame
// 逐帧轮询“内容可见”与“控件可交互”两个状态，记录各自首次满足的 performance.now()。
function probeInit({ scenario, markers }) {
  const result = {
    contentVisibleMs: null,
    interactiveReadyMs: null,
    fullContentInteractiveMs: null,
    domContentLoadedMs: null,
    loadMs: null,
    timeout: false,
    details: null,
  }
  window.__fullContentProbe = result
  // 判断元素真实可见：未被 display:none / visibility:hidden 隐藏，且有非零宽高。
  const visible = element => {
    if (!element) return false
    const style = getComputedStyle(element)
    if (style.display === 'none' || style.visibility === 'hidden') return false
    const rect = element.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0
  }
  // 判断控件可用：可见 + 未 disabled + aria-disabled 不为 true。
  const enabled = element => visible(element) && !element.disabled && element.getAttribute('aria-disabled') !== 'true'
  // 按可见文本（去首尾空白）在 button/a 元素中查找控件。
  const controlByName = name => [...document.querySelectorAll('button,a')]
    .find(element => (element.textContent || '').trim() === name)
  // 内容可见判定：先检查全部文本标记，再按场景追加结构性检查。
  function contentState() {
    const text = document.body ? document.body.innerText : ''
    const missing = markers.filter(marker => !text.includes(marker))
    if (missing.length) return { ok: false, missing }
    if (scenario === 'login') {
      // 登录页至少要有 2 个可见输入框（用户名、密码）。
      const inputs = [...document.querySelectorAll('input')].filter(visible)
      if (inputs.length < 2) return { ok: false, missing: ['登录输入框'] }
    }
    if (scenario === 'data') {
      // 数据页要求“来源与元数据”区块可见。
      const metadata = document.querySelector('[aria-label="来源与元数据"]')
      if (!visible(metadata)) return { ok: false, missing: ['来源与元数据可见区'] }
    }
    if (scenario === 'results') {
      // 结果页要求结果表恰好 50 行，且“预测记录”侧栏标题可见。
      const rows = document.querySelectorAll('tbody tr').length
      if (rows !== 50) return { ok: false, missing: [`50行结果表(当前 ${rows})`] }
      const sidebar = [...document.querySelectorAll('h2')]
        .some(node => node.textContent?.trim() === '预测记录' && visible(node))
      if (!sidebar) return { ok: false, missing: ['预测记录侧栏'] }
    }
    return { ok: true, missing: [] }
  }
  // 交互就绪判定：按场景检查主要控件是否全部出现且可用。
  function interactiveState() {
    if (scenario === 'login') {
      // 登录页：两个输入框未禁用 + “登录”按钮可用。
      const inputs = [...document.querySelectorAll('input')].filter(visible)
      const submit = controlByName('登录')
      return inputs.length >= 2 && inputs.slice(0, 2).every(input => !input.disabled) && enabled(submit)
    }
    if (scenario === 'data') {
      // 数据页：“数据明细”“用于训练”“导入数据集”三个按钮均可用。
      return enabled(controlByName('数据明细')) && enabled(controlByName('用于训练')) && enabled(controlByName('导入数据集'))
    }
    if (scenario === 'results') {
      // 结果页：搜索框、排序下拉可用，阈值滑块可见，表格行内解释按钮可用，分页“下一页”可用。
      const search = document.querySelector('input[aria-label="搜索预测记录"]')
      const sort = document.querySelector('select[aria-label="预测结果排序"]')
      const slider = document.querySelector('[role="slider"][aria-label="分类阈值"]')
      const explain = [...document.querySelectorAll('tbody tr button')].find(enabled)
      const pager = [...document.querySelectorAll('span')]
        .find(node => node.children.length === 0 && (node.textContent || '').includes('1–50 / 1,853'))
      let nextEnabled = false
      if (pager) {
        // 从分页文本向上找到包含至少两个按钮的容器，第 2 个及之后的按钮视为“下一页”类按钮。
        let container = pager.parentElement
        while (container && container.querySelectorAll('button').length < 2) container = container.parentElement
        if (container) {
          const buttons = [...container.querySelectorAll('button')]
          nextEnabled = buttons.some((button, index) => index > 0 && enabled(button))
        }
      }
      return enabled(search) && enabled(sort) && visible(slider) && enabled(explain) && nextEnabled
    }
    return false
  }
  // 逐帧探测循环：记录各状态首次达成时刻；两者都满足后结束；超过 30 秒仍未达成则标记 timeout。
  function tick() {
    const content = contentState()
    const interactive = interactiveState()
    if (content.ok && result.contentVisibleMs === null) result.contentVisibleMs = performance.now()
    if (interactive && result.interactiveReadyMs === null) result.interactiveReadyMs = performance.now()
    if (content.ok && interactive && result.fullContentInteractiveMs === null) {
      result.fullContentInteractiveMs = performance.now()
      result.details = {
        rowCount: document.querySelectorAll('tbody tr').length,
        markersMatched: markers.length - content.missing.length,
      }
      return
    }
    if (performance.now() < 30000) requestAnimationFrame(tick)
    else {
      result.timeout = true
      result.details = { missing: content.missing, interactive }
    }
  }
  // 监听 DOMContentLoaded 与 load，记录对应时刻（与 performance.now 同一时间原点）。
  document.addEventListener('DOMContentLoaded', () => { result.domContentLoadedMs = performance.now() })
  window.addEventListener('load', () => { result.loadMs = performance.now() })
  requestAnimationFrame(tick)
  return result
}

// 计时结束后实际执行一次交互，验证页面不只是“看起来可点”：
//   login  ：向用户名输入框填值并回读确认；
//   data   ：点击“数据明细”，等待弹窗可见并包含数据集名；
//   results：点击分页下一页，等待出现 `51–100 / 1,853` 且结果表仍为 50 行。
async function verifyInteraction(page, scenario) {
  if (scenario === 'login') {
    const input = page.locator('input').first()
    await input.fill('interactive-probe')
    return { action: 'fill-username', pass: (await input.inputValue()) === 'interactive-probe' }
  }
  if (scenario === 'data') {
    await page.getByRole('button', { name: '数据明细' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.waitFor({ state: 'visible', timeout: 10000 })
    const text = await dialog.innerText()
    return { action: 'open-dataset-rows', pass: text.includes('数据明细') && text.includes('perf-history-1853-u1') }
  }
  const pager = page.locator('span', { hasText: '1–50 / 1,853' }).first()
  let container = pager.locator('..')
  while (await container.locator('button').count() < 2) container = container.locator('..')
  const next = container.locator('button').nth(1)
  await next.click()
  await page.waitForFunction(() => document.body.innerText.includes('51–100 / 1,853'), null, { timeout: 10000 })
  const rows = await page.locator('tbody tr').count()
  return { action: 'next-result-page', pass: rows === 50 }
}

// 启动本机安装的 Chrome（无头、channel: 'chrome'），按 轮次 × 场景 × 视口预设 逐次测量。
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const results = []
try {
  for (let run = 1; run <= runs; run += 1) {
    for (const scenario of scenarios) {
      for (const [presetName, preset] of Object.entries(presets)) {
        process.stdout.write(`full-content ${label} run ${run}/${runs} ${scenario.key}-${presetName}\n`)
        // 每次测量使用全新的浏览器上下文，保证缓存、Cookie 互不影响。
        const browserContext = await browser.newContext({ ...preset, locale: 'zh-CN' })
        // 已登录场景直接注入测试账号的会话 Cookie（域 127.0.0.1、路径 /api）。
        if (scenario.authenticated) {
          await browserContext.addCookies([{
            name: 'jit_user_session', value: user.cookie, domain: '127.0.0.1', path: '/api',
            httpOnly: true, sameSite: 'Strict', secure: false,
          }])
        }
        const page = await browserContext.newPage()
        // 收集页面控制台 error，随记录一起保存，便于发现加载错误。
        const consoleErrors = []
        page.on('console', message => { if (message.type() === 'error') consoleErrors.push(message.text()) })
        // 在页面任何脚本执行前注入探测函数及本场景的标记列表。
        await page.addInitScript(probeInit, { scenario: scenario.key, markers: markersByScenario[scenario.key] })
        // 导航等待 DOMContentLoaded 即可（不阻塞在 load），由探测脚本自己计时。
        await page.goto(scenario.url, { waitUntil: 'domcontentloaded', timeout: 30000 })
        // 等待探测脚本给出“完整可交互”或超时结果（最多再等 35 秒）。
        await page.waitForFunction(() => window.__fullContentProbe?.fullContentInteractiveMs !== null
          || window.__fullContentProbe?.timeout === true, null, { timeout: 35000 }).catch(() => {})
        const probe = await page.evaluate(() => window.__fullContentProbe)
        // 读取 Resource Timing：资源请求数与传输字节总数。
        const resources = await page.evaluate(() => {
          const entries = performance.getEntriesByType('resource')
          return { count: entries.length, transferBytes: entries.reduce((sum, entry) => sum + (entry.transferSize ?? 0), 0) }
        })
        // 真实执行一次交互；任何异常都记录为失败而不是中断整轮测量。
        let interactionCheck
        try {
          interactionCheck = await verifyInteraction(page, scenario.key)
        } catch (error) {
          interactionCheck = { pass: false, error: error instanceof Error ? error.message : String(error) }
        }
        // 仅首轮截图，文件名包含 label/场景/预设/轮次。
        const screenshot = `screenshots/${label}-${scenario.key}-${presetName}-run${run}.png`
        if (run === 1) await page.screenshot({ path: join(out, screenshot), fullPage: false })
        const record = {
          label,
          run,
          scenario: scenario.key,
          preset: presetName,
          viewport: preset.viewport,
          mode: 'real-browser-playwright-chrome',
          throttling: null,
          metrics: {
            contentVisibleMs: round(probe?.contentVisibleMs),
            interactiveReadyMs: round(probe?.interactiveReadyMs),
            fullContentInteractiveMs: round(probe?.fullContentInteractiveMs),
            domContentLoadedMs: round(probe?.domContentLoadedMs),
            loadMs: round(probe?.loadMs),
          },
          probeDetails: probe?.details ?? null,
          timeout: Boolean(probe?.timeout),
          interactionCheck,
          resources,
          consoleErrors,
          finalUrl: page.url(),
          ...(run === 1 ? { screenshot } : {}),
        }
        results.push(record)
        await writeFile(join(out, `summary-${scenario.key}-${presetName}-run${run}.json`), JSON.stringify(record, null, 2))
        await browserContext.close()
      }
    }
  }
  // 汇总全部单次记录为 summary.json。
  const summary = {
    kind: 'frontend-full-content-real-browser',
    label,
    measuredAt: new Date().toISOString(),
    baseUrl,
    note: 'Playwright 驱动本机真实 Google Chrome，无 Lighthouse 模拟网络/CPU 限速；测量完整内容可见与主要控件可交互时间，并实际执行结果分页下一页/数据明细/登录输入交互。',
    runs,
    results,
  }
  await writeFile(join(out, 'summary.json'), JSON.stringify(summary, null, 2))
  // 按 场景 × 预设 计算中位数，并汇总“是否全部超时/交互是否全部通过”。
  const medians = []
  for (const scenario of scenarios) {
    for (const presetName of Object.keys(presets)) {
      const bucket = results.filter(item => item.scenario === scenario.key && item.preset === presetName)
      medians.push({
        scenario: scenario.key,
        preset: presetName,
        runs: bucket.length,
        allTimedOut: bucket.every(item => item.timeout),
        allInteractionsPassed: bucket.every(item => item.interactionCheck?.pass === true),
        contentVisibleMedianMs: median(bucket.map(item => item.metrics.contentVisibleMs)),
        interactiveReadyMedianMs: median(bucket.map(item => item.metrics.interactiveReadyMs)),
        fullContentInteractiveMedianMs: median(bucket.map(item => item.metrics.fullContentInteractiveMs)),
        raw: bucket.map(item => ({
          run: item.run,
          contentVisibleMs: item.metrics.contentVisibleMs,
          interactiveReadyMs: item.metrics.interactiveReadyMs,
          fullContentInteractiveMs: item.metrics.fullContentInteractiveMs,
          interactionPassed: item.interactionCheck?.pass === true,
        })),
      })
    }
  }
  await writeFile(join(out, 'medians.json'), JSON.stringify({
    kind: 'frontend-full-content-real-browser-medians', label, measuredAt: new Date().toISOString(), medians,
  }, null, 2))
  process.stdout.write(JSON.stringify(medians, null, 2) + '\n')
} finally {
  await browser.close()
}

// 中位数：过滤非数字后升序，奇数取中间值、偶数取中间两数均值，保留两位小数。
function median(values) {
  const numbers = values.filter(value => typeof value === 'number').sort((a, b) => a - b)
  if (!numbers.length) return null
  const middle = Math.floor(numbers.length / 2)
  const value = numbers.length % 2 ? numbers[middle] : (numbers[middle - 1] + numbers[middle]) / 2
  return Math.round(value * 100) / 100
}
// 数值保留两位小数；非数字（含 undefined/null）返回 null。
function round(value) {
  return typeof value === 'number' ? Math.round(value * 100) / 100 : null
}
