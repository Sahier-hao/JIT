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

const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4176'
const contextPath = args.context ?? 'D:/tmp/jit-perf-165-recheck/context.json'
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/full-content')
const label = args.label ?? 'current'
const runs = Number(args['runs'] ?? 3)
await mkdir(join(out, 'screenshots'), { recursive: true })

const frontendRequire = createRequire(join(frontend, 'package.json'))
const { chromium } = frontendRequire('playwright')
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]
const batch = user.batch
const scenarios = [
  { key: 'login', url: `${baseUrl}/#/login?role=user`, authenticated: false },
  { key: 'data', url: `${baseUrl}/#/my-data`, authenticated: true },
  { key: 'results', url: `${baseUrl}/#/my-predictions/${batch.batchId}`, authenticated: true },
]
const presets = {
  mobile: { viewport: { width: 412, height: 823 }, deviceScaleFactor: 1.75, isMobile: true, hasTouch: true },
  desktop: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, isMobile: false, hasTouch: false },
}
const markersByScenario = {
  login: ['登录工作区', '账户名', '密码'],
  data: ['我的数据', '导入数据集', 'perf-history-1853-u1', '可用于训练', '来源与元数据', '数据质量',
    '标签与限制', '文件与谱系', '质量评价', '标签冲突', 'SZZ 标签流程', '这个版本来自 CSV 导入或旧数据'],
  results: ['预测记录', 'perf-history-1853-u1', '结果边界', '1–50 / 1,853'],
}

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
  const visible = element => {
    if (!element) return false
    const style = getComputedStyle(element)
    if (style.display === 'none' || style.visibility === 'hidden') return false
    const rect = element.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0
  }
  const enabled = element => visible(element) && !element.disabled && element.getAttribute('aria-disabled') !== 'true'
  const controlByName = name => [...document.querySelectorAll('button,a')]
    .find(element => (element.textContent || '').trim() === name)
  function contentState() {
    const text = document.body ? document.body.innerText : ''
    const missing = markers.filter(marker => !text.includes(marker))
    if (missing.length) return { ok: false, missing }
    if (scenario === 'login') {
      const inputs = [...document.querySelectorAll('input')].filter(visible)
      if (inputs.length < 2) return { ok: false, missing: ['登录输入框'] }
    }
    if (scenario === 'data') {
      const metadata = document.querySelector('[aria-label="来源与元数据"]')
      if (!visible(metadata)) return { ok: false, missing: ['来源与元数据可见区'] }
    }
    if (scenario === 'results') {
      const rows = document.querySelectorAll('tbody tr').length
      if (rows !== 50) return { ok: false, missing: [`50行结果表(当前 ${rows})`] }
      const sidebar = [...document.querySelectorAll('h2')]
        .some(node => node.textContent?.trim() === '预测记录' && visible(node))
      if (!sidebar) return { ok: false, missing: ['预测记录侧栏'] }
    }
    return { ok: true, missing: [] }
  }
  function interactiveState() {
    if (scenario === 'login') {
      const inputs = [...document.querySelectorAll('input')].filter(visible)
      const submit = controlByName('登录')
      return inputs.length >= 2 && inputs.slice(0, 2).every(input => !input.disabled) && enabled(submit)
    }
    if (scenario === 'data') {
      return enabled(controlByName('数据明细')) && enabled(controlByName('用于训练')) && enabled(controlByName('导入数据集'))
    }
    if (scenario === 'results') {
      const search = document.querySelector('input[aria-label="搜索预测记录"]')
      const sort = document.querySelector('select[aria-label="预测结果排序"]')
      const slider = document.querySelector('[role="slider"][aria-label="分类阈值"]')
      const explain = [...document.querySelectorAll('tbody tr button')].find(enabled)
      const pager = [...document.querySelectorAll('span')]
        .find(node => node.children.length === 0 && (node.textContent || '').includes('1–50 / 1,853'))
      let nextEnabled = false
      if (pager) {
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
  document.addEventListener('DOMContentLoaded', () => { result.domContentLoadedMs = performance.now() })
  window.addEventListener('load', () => { result.loadMs = performance.now() })
  requestAnimationFrame(tick)
  return result
}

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

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const results = []
try {
  for (let run = 1; run <= runs; run += 1) {
    for (const scenario of scenarios) {
      for (const [presetName, preset] of Object.entries(presets)) {
        process.stdout.write(`full-content ${label} run ${run}/${runs} ${scenario.key}-${presetName}\n`)
        const browserContext = await browser.newContext({ ...preset, locale: 'zh-CN' })
        if (scenario.authenticated) {
          await browserContext.addCookies([{
            name: 'jit_user_session', value: user.cookie, domain: '127.0.0.1', path: '/api',
            httpOnly: true, sameSite: 'Strict', secure: false,
          }])
        }
        const page = await browserContext.newPage()
        const consoleErrors = []
        page.on('console', message => { if (message.type() === 'error') consoleErrors.push(message.text()) })
        await page.addInitScript(probeInit, { scenario: scenario.key, markers: markersByScenario[scenario.key] })
        await page.goto(scenario.url, { waitUntil: 'domcontentloaded', timeout: 30000 })
        await page.waitForFunction(() => window.__fullContentProbe?.fullContentInteractiveMs !== null
          || window.__fullContentProbe?.timeout === true, null, { timeout: 35000 }).catch(() => {})
        const probe = await page.evaluate(() => window.__fullContentProbe)
        const resources = await page.evaluate(() => {
          const entries = performance.getEntriesByType('resource')
          return { count: entries.length, transferBytes: entries.reduce((sum, entry) => sum + (entry.transferSize ?? 0), 0) }
        })
        let interactionCheck
        try {
          interactionCheck = await verifyInteraction(page, scenario.key)
        } catch (error) {
          interactionCheck = { pass: false, error: error instanceof Error ? error.message : String(error) }
        }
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

function median(values) {
  const numbers = values.filter(value => typeof value === 'number').sort((a, b) => a - b)
  if (!numbers.length) return null
  const middle = Math.floor(numbers.length / 2)
  const value = numbers.length % 2 ? numbers[middle] : (numbers[middle - 1] + numbers[middle]) / 2
  return Math.round(value * 100) / 100
}
function round(value) {
  return typeof value === 'number' ? Math.round(value * 100) / 100 : null
}
