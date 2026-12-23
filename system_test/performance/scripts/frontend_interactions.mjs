// ============================================================================
// 【中文导读】通过真实界面测量两条业务操作的端到端耗时（前端性能测试）
// ----------------------------------------------------------------------------
// 用途：
//   用 Playwright 驱动本机 Chrome（channel: 'chrome'，1440×900），在生产构建页面上
//   各重复 3 次真实操作并取中位数：
//     1) 上传确认 -> 数据集导入完成：点击“导入”发出 POST /api/v1/user/dataset-imports
//        的响应耗时（acceptedMs），以及到页面出现“已完成”可见的总耗时（completeMs）；
//     2) 开始批量预测 -> 结果页出现记录：点击“开始批量预测”发出 POST
//        /api/v1/user/prediction-batches 的响应耗时（createdMs），以及跳转到
//        /#/my-predictions/<uuid> 且“预测记录”可见的总耗时（visibleMs）。
//   与 Lighthouse 的页面 Load 指标相互独立：这里回答的是“业务操作要等多久”，
//   并由 build_reports.py 汇总到前端报告的“交互耗时”章节（F-PERF-INT-01/02）。
//
// 所属环节：
//   前端性能测试的交互耗时测量。
//
// 依赖库：
//   Playwright 1.64.0（从 --frontend 目录解析）、Node.js、本机 Chrome、context.json、
//   环境变量 PERF_USER_PASSWORD、测试夹具 data/openstack-test-1853.csv。
//
// 运行示例（在仓库根目录执行）：
//   node system_test/performance/scripts/frontend_interactions.mjs \
//     --base-url http://127.0.0.1:4174 --context <TMP>/jit-perf-env/context.json \
//     --out system_test/performance/results/frontend
//
// 输出物（results/frontend/）：
//   interactions.json                上传/预测的每次耗时、中位数与 /api 响应列表
//   interaction-upload-<n>.png / interaction-upload-waiting-<n>.png
//   interaction-prediction-<n>.png / interaction-prediction-waiting-<n>.png
//   perf-ui-<token>-<n>.csv          本次上传使用的临时夹具副本
// ============================================================================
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

// ---- 解析 `--key value` 参数为对象；无值开关记为 'true' ----
const args = Object.fromEntries(process.argv.slice(2).map((item, index, all) => {
  if (!item.startsWith('--')) return []
  const key = item.slice(2)
  const value = all[index + 1] && !all[index + 1].startsWith('--') ? all[index + 1] : 'true'
  return [key, value]
}).filter(Boolean))
// 默认配置：前端地址、上下文文件、frontend 目录（解析 Playwright）与输出目录。
const baseUrl = args['base-url'] ?? 'http://127.0.0.1:4174'
const contextPath = args.context ?? 'D:/tmp/jit-perf-env/context.json'
const frontend = resolve(args.frontend ?? 'frontend')
const out = resolve(args.out ?? 'system_test/performance/results/frontend')
await mkdir(out, { recursive: true })
// 从 frontend 目录解析 Playwright（1.64.0）；读取首个测试账号；固定 1,853 行 CSV 夹具。
const frontendRequire = createRequire(join(frontend, 'package.json'))
const { chromium } = frontendRequire('playwright')
const context = JSON.parse(await readFile(contextPath, 'utf8'))
const user = context.perUser[0]
const fixture = join(resolve('system_test/performance/data'), 'openstack-test-1853.csv')

// 使用本机 Chrome 无头模式，固定 1440×900 桌面视口。
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
// 记录页面期间所有 /api/ 响应的 URL、状态码与方法，便于事后核对调用了哪些接口。
const apiRows = []
page.on('response', async response => {
  const url = response.url()
  if (!url.includes('/api/')) return
  apiRows.push({ url, status: response.status(), method: response.request().method() })
})
await login(page, baseUrl, user.username)

// ---- 测量 1：上传 CSV -> 数据集导入完成（重复 3 次） ----
const uploads = []
// 本次运行的时间戳 token 用于生成唯一文件名/数据集名，避免与本轮之前或其他运行冲突。
const runToken = Date.now().toString(36)
for (let index = 1; index <= 3; index += 1) {
  const name = `perf-ui-${runToken}-${index}.csv`
  const path = join(out, name)
  // 每次复制一份夹具副本（文件名即数据集名），上传后留在输出目录作为本次操作证据。
  await copyFile(fixture, path)
  await page.goto(`${baseUrl}/#/my-data`, { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: '导入数据集' }).click()
  await page.locator('input[type=file]').setInputFiles(path)
  await page.waitForTimeout(300)
  // 计时起点：点击“导入”按钮前；同时等待点击动作与 POST /api/v1/user/dataset-imports 响应。
  const started = Date.now()
  const [response] = await Promise.all([
    page.waitForResponse(item => item.url().includes('/api/v1/user/dataset-imports')
      && item.request().method() === 'POST', { timeout: 120000 }),
    page.getByRole('button', { name: '导入', exact: true }).click(),
  ])
  // acceptedMs：点击“导入”到服务端返回受理响应（通常是 202）的时间。
  const acceptedMs = Date.now() - started
  await page.screenshot({ path: join(out, `interaction-upload-waiting-${index}.png`) })
  // 等待任务真正完成：页面出现“已完成”文本（最多 2 分钟）。
  await page.getByText('已完成', { exact: true }).last().waitFor({ state: 'visible', timeout: 120000 })
  // elapsedMs：从点击“导入”到“已完成”可见的总耗时（业务完成时间）。
  const elapsed = Date.now() - started
  uploads.push({
    index, acceptedMs, elapsedMs: elapsed, status: response.status(),
    datasetName: name.replace(/\.csv$/, ''),
  })
  await page.screenshot({ path: join(out, `interaction-upload-${index}.png`) })
}

// ---- 测量 2：开始批量预测 -> 结果页出现“预测记录”（重复 3 次） ----
const predictions = []
for (let index = 1; index <= 3; index += 1) {
  await page.goto(`${baseUrl}/#/my-predictions`, { waitUntil: 'networkidle' })
  // 计时起点：点击“开始批量预测”前；同时等待 POST /api/v1/user/prediction-batches 响应。
  const started = Date.now()
  const [response] = await Promise.all([
    page.waitForResponse(item => item.url().endsWith('/api/v1/user/prediction-batches')
      && item.request().method() === 'POST', { timeout: 120000 }),
    page.getByRole('button', { name: '开始批量预测' }).click(),
  ])
  // createdMs：点击“开始批量预测”到创建批次接口返回响应的时间。
  const createdMs = Date.now() - started
  await page.screenshot({ path: join(out, `interaction-prediction-waiting-${index}.png`) })
  // 等待前端路由跳转到结果页（URL 含 36 位 UUID），并出现“预测记录”内容。
  await page.waitForURL(/#\/my-predictions\/[0-9a-f-]{36}/, { timeout: 120000 })
  await page.getByText('预测记录', { exact: false }).first().waitFor({ state: 'visible', timeout: 120000 })
  // elapsedMs：从点击到结果页预测记录可见的总耗时。
  const elapsed = Date.now() - started
  predictions.push({ index, createdMs, elapsedMs: elapsed, status: response.status(), url: page.url() })
  await page.screenshot({ path: join(out, `interaction-prediction-${index}.png`) })
}

// 汇总每次原始耗时、中位数与全部 /api 响应，写入 interactions.json 并打印子摘要。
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

// 真实 UI 登录：打开登录页，输入账号与 PERF_USER_PASSWORD 口令，点击“登录”并等待 1.5 秒。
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

// 取中位数：升序排序后取中间下标元素（奇数个为中位，偶数个取偏上的那个），空数组返回 null。
function median(values) {
  const ordered = [...values].sort((a, b) => a - b)
  return ordered.length ? ordered[Math.floor(ordered.length / 2)] : null
}
