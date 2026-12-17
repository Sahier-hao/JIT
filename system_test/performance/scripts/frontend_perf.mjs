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

const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))

const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const contextPath = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const toolNode = resolve(args['tool-node'] ?? 'D:/tmp/jit-perf-env/node')
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/frontend')
await mkdir(out, { recursive: true })

const toolRequire = createRequire(join(toolNode, 'package.json'))
const frontendRequire = createRequire(join(frontend, 'package.json'))
const chromeLauncher = toolRequire('chrome-launcher')
const lighthouseModule = toolRequire('lighthouse')
const lighthouse = lighthouseModule.default ?? lighthouseModule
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
  mobile: {
    formFactor: 'mobile',
    screenEmulation: { mobile: true, width: 412, height: 823, deviceScaleFactor: 1.75, disabled: false },
    throttling: { rttMs: 150, throughputKbps: 1638.4, cpuSlowdownMultiplier: 4, requestLatencyMs: 562.5, downloadThroughputKbps: 1474.56, uploadThroughputKbps: 675 },
  },
  desktop: {
    formFactor: 'desktop',
    screenEmulation: { mobile: false, width: 1440, height: 900, deviceScaleFactor: 1, disabled: false },
    throttling: { rttMs: 40, throughputKbps: 10240, cpuSlowdownMultiplier: 1, requestLatencyMs: 0, downloadThroughputKbps: 0, uploadThroughputKbps: 0 },
  },
}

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
    if (scenario.authenticated) {
      await ensureLoggedIn(page, baseUrl)
    }
    for (const [presetName, preset] of Object.entries(presets)) {
      const label = `${scenario.key}-${presetName}`
      process.stdout.write(`running ${label}\n`)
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
      const network = audit['network-requests']?.details?.items ?? []
      const api = network.filter(item => /\/api\//.test(item.url)).map(item => ({
        url: item.url,
        status: item.statusCode,
        startMs: item.networkRequestTime,
        endMs: item.networkEndTime,
        durationMs: item.networkEndTime - item.networkRequestTime,
        transferBytes: item.transferSize,
      }))
      const byType = {}
      for (const item of network) {
        const type = item.resourceType ?? 'other'
        byType[type] = byType[type] ?? { requests: 0, bytes: 0 }
        byType[type].requests += 1
        byType[type].bytes += item.transferSize ?? 0
      }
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
        lcpElement: audit['largest-contentful-paint-element']?.details?.items?.[0]?.items?.[0]?.node?.snippet ?? null,
        requests: {
          count: network.length,
          byType,
          apiCount: api.length,
          apiOverOneSecond: api.filter(item => item.durationMs > 1000),
          api: api.slice(0, 80),
        },
        failed: lhr.runtimeError ? { code: lhr.runtimeError.code, message: lhr.runtimeError.message } : null,
      }
      await writeFile(join(out, `summary-${label}.json`), JSON.stringify(summary, null, 2))
      results.push(summary)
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
      await page.waitForFunction(
        expected => expected.every(marker => document.body.innerText.includes(marker)),
        markers,
        { timeout: 15000 },
      ).catch(() => {})
      await page.waitForTimeout(200)
      const bodyText = await page.locator('body').innerText()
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
      summary.contentCheck = contentCheck
      await writeFile(join(out, `summary-${label}.json`), JSON.stringify(summary, null, 2))
      await page.screenshot({ path: join(out, `screenshot-${label}.png`), fullPage: false })
    }
  }
  await writeFile(join(out, 'summary.json'), JSON.stringify(results, null, 2))
  process.stdout.write(JSON.stringify(results.map(item => ({
    scenario: item.scenario, preset: item.preset, metrics: item.metrics,
    requests: item.requests.count, api: item.requests.apiCount,
  })), null, 2) + '\n')
} finally {
  await browser.close()
  await chrome.kill()
}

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

function passwordFor() {
  const value = process.env.PERF_USER_PASSWORD
  if (!value) throw new Error('set PERF_USER_PASSWORD for the disposable test account')
  return value
}

function number(value) {
  return typeof value === 'number' ? Math.round(value * 100) / 100 : null
}
