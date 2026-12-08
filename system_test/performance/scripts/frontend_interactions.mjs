/**
 * Interaction latency through the real UI on the production build.
 *
 * Measures:
 *  1. upload confirm -> imported dataset visible (business content ready)
 *  2. start batch prediction -> result page with records visible
 *
 * The browser Load time of each page is captured separately by Lighthouse in
 * frontend_perf.mjs; these numbers answer "how long did the business operation
 * take" rather than "when did the document finish loading".
 *
 * Usage:
 *   node system_test/performance/scripts/frontend_interactions.mjs \
 *     --base-url http://127.0.0.1:4174 \
 *     --context D:/tmp/jit-perf-env/context.json \
 *     --out system_test/performance/results/frontend
 */
import { createRequire } from 'node:module'
import { mkdir, copyFile, writeFile, readFile } from 'node:fs/promises'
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
const fixture = join(resolve('system_test/performance/data'), 'openstack-test-1853.csv')

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const apiRows = []
page.on('response', async response => {
  const url = response.url()
  if (!url.includes('/api/')) return
  apiRows.push({ url, status: response.status(), method: response.request().method() })
})
await login(page, baseUrl, user.username)

const uploads = []
const runToken = Date.now().toString(36)
for (let index = 1; index <= 3; index += 1) {
  const name = `perf-ui-${runToken}-${index}.csv`
  const path = join(out, name)
  await copyFile(fixture, path)
  await page.goto(`${baseUrl}/#/my-data`, { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: '导入数据集' }).click()
  await page.locator('input[type=file]').setInputFiles(path)
  await page.waitForTimeout(300)
  const started = Date.now()
  const [response] = await Promise.all([
    page.waitForResponse(item => item.url().includes('/api/v1/user/dataset-imports')
      && item.request().method() === 'POST', { timeout: 120000 }),
    page.getByRole('button', { name: '导入', exact: true }).click(),
  ])
  const acceptedMs = Date.now() - started
  await page.screenshot({ path: join(out, `interaction-upload-waiting-${index}.png`) })
  await page.getByText('已完成', { exact: true }).last().waitFor({ state: 'visible', timeout: 120000 })
  const elapsed = Date.now() - started
  uploads.push({
    index, acceptedMs, elapsedMs: elapsed, status: response.status(),
    datasetName: name.replace(/\.csv$/, ''),
  })
  await page.screenshot({ path: join(out, `interaction-upload-${index}.png`) })
}

const predictions = []
for (let index = 1; index <= 3; index += 1) {
  await page.goto(`${baseUrl}/#/my-predictions`, { waitUntil: 'networkidle' })
  const started = Date.now()
  const [response] = await Promise.all([
    page.waitForResponse(item => item.url().endsWith('/api/v1/user/prediction-batches')
      && item.request().method() === 'POST', { timeout: 120000 }),
    page.getByRole('button', { name: '开始批量预测' }).click(),
  ])
  const createdMs = Date.now() - started
  await page.screenshot({ path: join(out, `interaction-prediction-waiting-${index}.png`) })
  await page.waitForURL(/#\/my-predictions\/[0-9a-f-]{36}/, { timeout: 120000 })
  await page.getByText('预测记录', { exact: false }).first().waitFor({ state: 'visible', timeout: 120000 })
  const elapsed = Date.now() - started
  predictions.push({ index, createdMs, elapsedMs: elapsed, status: response.status(), url: page.url() })
  await page.screenshot({ path: join(out, `interaction-prediction-${index}.png`) })
}

const report = {
  kind: 'frontend-interactions',
  baseUrl,
  viewport: { width: 1440, height: 900 },
  upload: {
    runs: uploads,
    acceptedMedianMs: median(uploads.map(item => item.acceptedMs)),
    completeMedianMs: median(uploads.map(item => item.elapsedMs)),
  },
  prediction: {
    runs: predictions,
    createdMedianMs: median(predictions.map(item => item.createdMs)),
    visibleMedianMs: median(predictions.map(item => item.elapsedMs)),
  },
  apiResponses: apiRows,
}
await writeFile(join(out, 'interactions.json'), JSON.stringify(report, null, 2))
process.stdout.write(JSON.stringify({ upload: report.upload, prediction: report.prediction }, null, 2) + '\n')
await browser.close()

async function login(page, base, username) {
  await page.goto(`${base}/#/login?role=user`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  await inputs.nth(0).fill(username)
  const password = process.env.PERF_USER_PASSWORD
  if (!password) throw new Error('set PERF_USER_PASSWORD for the disposable test account')
  await inputs.nth(1).fill(password)
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForTimeout(1500)
}

function median(values) {
  const ordered = [...values].sort((a, b) => a - b)
  return ordered.length ? ordered[Math.floor(ordered.length / 2)] : null
}
