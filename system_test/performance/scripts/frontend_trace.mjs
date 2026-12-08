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

const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const contextPath = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/frontend')
await mkdir(out, { recursive: true })
const frontendRequire = createRequire(join(frontend, 'package.json'))
const { chromium } = frontendRequire('playwright')
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]
const pages = [
  { key: 'login', url: `${baseUrl}/#/login?role=user`, authenticated: false },
  { key: 'data', url: `${baseUrl}/#/my-data`, authenticated: true },
  { key: 'results', url: `${baseUrl}/#/my-predictions/${user.batch.batchId}`, authenticated: true },
]
const viewports = {
  desktop: { width: 1440, height: 900 },
  mobile: { width: 390, height: 844 },
}

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const results = []
try {
  for (const viewportName of Object.keys(viewports)) {
    const page = await browser.newPage({ viewport: viewports[viewportName] })
    const cdp = await page.context().newCDPSession(page)
    for (const item of pages) {
      if (item.authenticated) await login(page, baseUrl, user.username)
      const label = `${item.key}-${viewportName}`
      await cdp.send('Performance.enable')
      await cdp.send('Tracing.start', {
        categories: 'devtools.timeline,disabled-by-default-devtools.timeline,blink.user_timing,loading,v8,netlog',
        transferMode: 'ReturnAsStream',
      })
      await page.goto(item.url, { waitUntil: 'networkidle' })
      await page.waitForTimeout(1500)
      const metrics = await cdp.send('Performance.getMetrics')
      const done = new Promise(resolve => {
        cdp.once('Tracing.tracingComplete', event => resolve(event))
      })
      await cdp.send('Tracing.end')
      const completion = await done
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
