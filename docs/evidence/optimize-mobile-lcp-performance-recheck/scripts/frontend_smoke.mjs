import { createRequire } from 'node:module'
import { mkdir, writeFile, readFile } from 'node:fs/promises'
import { join } from 'node:path'

const baseUrl = process.argv[2] ?? 'http://127.0.0.1:4176'
const out = process.argv[3] ?? '<PERF_ROOT>/results/smoke-fixed-v2'
const frontend = '<REPO>/frontend'
await mkdir(join(out, 'screenshots'), { recursive: true })
const require = createRequire(join(frontend, 'package.json'))
const { chromium } = require('playwright')
const context = JSON.parse(await readFile('<PERF_ROOT>/context.json', 'utf8'))
const user = context.perUser[0]
const errors = []
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.on('console', message => { if (message.type() === 'error') errors.push(`console: ${message.text()}`) })
page.on('pageerror', error => errors.push(`pageerror: ${error.message}`))

await page.goto(`${baseUrl}/#/login?role=user`, { waitUntil: 'networkidle' })
await page.locator('input').nth(0).fill(user.username)
await page.locator('input').nth(1).fill(process.env.PERF_USER_PASSWORD)
await page.getByRole('button', { name: '登录' }).click()
await page.waitForTimeout(1200)
await page.screenshot({ path: join(out, 'screenshots/login-desktop.png') })

// data page and lazy details/dialogs
await page.goto(`${baseUrl}/#/my-data?datasetVersion=${encodeURIComponent(user.datasetVersion)}`, { waitUntil: 'networkidle' })
await page.getByRole('heading', { name: 'perf-history-1853-u1', exact: true }).first().waitFor({ state: 'visible', timeout: 20000 })
await page.getByRole('region', { name: '来源与元数据' }).waitFor({ state: 'visible', timeout: 15000 })
await page.getByText('质量评价', { exact: true }).waitFor({ state: 'visible', timeout: 15000 })
await page.getByText('SZZ 标签流程', { exact: true }).waitFor({ state: 'visible', timeout: 15000 })
await page.getByText('标签冲突', { exact: true }).waitFor({ state: 'visible', timeout: 15000 })
const datasetHeading = await page.getByRole('heading', { name: 'perf-history-1853-u1', exact: true }).first().isVisible()
const qualityVisible = await page.getByText('质量评价', { exact: true }).isVisible()
const szzVisible = await page.getByText('SZZ 标签流程', { exact: true }).isVisible()
await page.screenshot({ path: join(out, 'screenshots/data-desktop.png') })
await page.getByRole('button', { name: '数据明细' }).click()
const rowsDialog = page.getByRole('dialog')
await rowsDialog.waitFor({ state: 'visible', timeout: 10000 })
const rowsDialogOk = (await rowsDialog.innerText()).includes('数据明细')
await page.screenshot({ path: join(out, 'screenshots/data-rows-dialog.png') })
await page.keyboard.press('Escape')
await page.waitForTimeout(200)
await page.getByRole('button', { name: '导入数据集' }).click()
await page.getByRole('dialog').waitFor({ state: 'visible', timeout: 10000 })
const importDialogOk = (await page.getByRole('dialog').innerText()).includes('导入数据集')
await page.keyboard.press('Escape')
await page.waitForTimeout(200)
await page.getByRole('button', { name: '从仓库构建' }).click()
await page.getByRole('dialog').waitFor({ state: 'visible', timeout: 10000 })
const buildDialogOk = (await page.getByRole('dialog').innerText()).includes('仓库')
await page.screenshot({ path: join(out, 'screenshots/build-dialog.png') })
await page.keyboard.press('Escape')
await page.waitForTimeout(200)

// results page with fixed 1853 batch
await page.goto(`${baseUrl}/#/my-predictions/${user.batch.batchId}`, { waitUntil: 'networkidle' })
await page.getByRole('heading', { name: 'perf-history-1853-u1', exact: true }).waitFor({ state: 'visible', timeout: 15000 })
await page.getByRole('table').waitFor({ state: 'visible', timeout: 15000 })
await page.waitForFunction(() => document.body.innerText.includes('1–50 / 1,853'), null, { timeout: 15000 })
const rowCount = await page.locator('tbody tr').count()
const bodyText = await page.locator('body').innerText()
const pagination = bodyText.includes('1–50 / 1,853')
const boundary = bodyText.includes('结果边界')
const historyVisible = await page.getByRole('heading', { name: '预测记录' }).isVisible()
await page.screenshot({ path: join(out, 'screenshots/results-desktop.png') })
await page.getByRole('button', { name: /查看解释|生成解释/ }).first().click()
await page.getByRole('dialog').waitFor({ state: 'visible', timeout: 15000 })
const explanationDialogOk = (await page.getByRole('dialog').innerText()).length > 0
await page.screenshot({ path: join(out, 'screenshots/explanation-dialog.png') })
await page.keyboard.press('Escape')
await page.waitForTimeout(200)
// next page pagination
const pagerSpan = page.locator('span', { hasText: '1–50 / 1,853' }).first()
let pager = pagerSpan.locator('..')
while (await pager.locator('button').count() < 2) pager = pager.locator('..')
await pager.locator('button').nth(1).click()
await page.waitForFunction(() => document.body.innerText.includes('51–100 / 1,853'), null, { timeout: 15000 })
const nextPageOk = (await page.locator('tbody tr').count()) === 50

// account menu, appearance, notifications, mobile nav
await page.locator(`header button[title="${user.username}"]`).click()
await page.getByRole('menu').waitFor({ state: 'visible', timeout: 10000 })
const accountMenuOk = await page.getByRole('menuitem', { name: '退出登录' }).isVisible()
await page.keyboard.press('Escape')
await page.waitForTimeout(200)
await page.getByRole('button', { name: '外观偏好' }).click()
await page.getByRole('dialog').waitFor({ state: 'visible', timeout: 10000 })
const appearanceOk = true
await page.screenshot({ path: join(out, 'screenshots/appearance-popover.png') })
await page.keyboard.press('Escape')
await page.waitForTimeout(200)
await page.getByRole('button', { name: '站内提醒' }).click()
await page.waitForTimeout(500)
const notificationOk = await page.locator('[aria-label="最近提醒"]').isVisible().catch(() => false)
await page.screenshot({ path: join(out, 'screenshots/notification-popover.png') })
await page.keyboard.press('Escape')
await page.waitForTimeout(200)

// mobile checks
await page.setViewportSize({ width: 412, height: 823 })
await page.goto('about:blank')
await page.goto(`${baseUrl}/#/my-predictions/${user.batch.batchId}`, { waitUntil: 'networkidle' })
await page.getByRole('heading', { name: 'perf-history-1853-u1', exact: true }).waitFor({ state: 'visible', timeout: 15000 })
await page.getByRole('table').waitFor({ state: 'visible', timeout: 15000 })
await page.waitForFunction(() => document.body.innerText.includes('1–50 / 1,853'), null, { timeout: 15000 })
const mobileRowCount = await page.locator('tbody tr').count()
await page.getByRole('button', { name: '打开工作区导航' }).click()
await page.getByRole('dialog').waitFor({ state: 'visible', timeout: 10000 }).catch(() => {})
await page.waitForTimeout(300)
const mobileNavVisible = await page.locator('[aria-label="工作区导航"]').isVisible().catch(() => false)
await page.screenshot({ path: join(out, 'screenshots/mobile-nav.png') })
await page.keyboard.press('Escape')
await page.locator('tbody tr').first().scrollIntoViewIfNeeded()
await page.waitForTimeout(200)
await page.screenshot({ path: join(out, 'screenshots/results-mobile-table.png') })
await page.goto('about:blank')
await page.goto(`${baseUrl}/#/my-data?datasetVersion=${encodeURIComponent(user.datasetVersion)}`, { waitUntil: 'networkidle' })
await page.getByRole('region', { name: '来源与元数据' }).waitFor({ state: 'visible', timeout: 15000 })
await page.screenshot({ path: join(out, 'screenshots/data-mobile.png'), fullPage: false })

const filteredErrors = errors.filter(error => !(error.includes('404') && error.includes('Failed to load resource')))
const result = {
  datasetHeading, qualityVisible, szzVisible, rowCount, pagination, boundary, historyVisible,
  rowsDialogOk, importDialogOk, buildDialogOk, explanationDialogOk, nextPageOk,
  accountMenuOk, appearanceOk, notificationOk, mobileRowCount, mobileNavVisible,
  errors: filteredErrors,
  rawErrors: errors,
}
await writeFile(join(out, 'smoke-result.json'), JSON.stringify(result, null, 2))
console.log(JSON.stringify(result, null, 2))
await browser.close()
