import { test, expect } from '@playwright/test'
import { ensureDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { analyzeAndOpen } from './support/issue-fixtures.ts'

test.beforeEach(async ({ page }) => {
  await loginOrCreateUser(page)
  await page.goto('/#/projects')
})

test('project dataset dialog shows the SZZ flow and paginated evidence', async ({ page }, info) => {
  await analyzeAndOpen(page)
  await page.getByRole('button', { name: '查看数据集', exact: true }).first().click()
  const dialog = page.getByRole('dialog', { name: '本次分析的数据集' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('heading', { name: 'SZZ 标签流程' })).toBeVisible({ timeout: 30000 })
  await expect(dialog.getByText('变更行回溯')).toBeVisible()
  await expect(dialog.getByText('方法口径对照')).toBeVisible()
  await expect(dialog.getByRole('heading', { name: '缺陷类型', exact: true })).toBeVisible()
  await expect(dialog.getByText(/defect-type-rules-v1/)).toBeVisible()
  await expect(dialog.getByRole('button', { name: /全部类型/ })).toBeVisible()
  await expect(dialog.getByRole('button', { name: /未分类/ })).toBeVisible()
  await dialog.getByRole('heading', { name: '缺陷类型', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-flow-types-${info.project.name}.png` })
  const evidenceRows = dialog.locator('table tbody tr')
  expect(await evidenceRows.count()).toBeGreaterThan(0)
  await page.setViewportSize({ width: 390, height: 844 })
  await dialog.getByRole('heading', { name: 'SZZ 标签流程' }).scrollIntoViewIfNeeded()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-flow-dialog-narrow-${info.project.name}.png` })
})


test('positive commit detail shows defect type evidence', async ({ page }, info) => {
  const { project, syncId } = await analyzeAndOpen(page)
  const response = await page.request.get(`/api/v1/repository-syncs/${syncId}/commits?limit=200`)
  const pageBody = await response.json()
  const positive = pageBody.commits.find((item: { label: number }) => item.label === 1)
  expect(positive).toBeTruthy()
  await page.goto(`/#/projects/${project.repositoryId}/analyses/${syncId}/commits/${positive.commitId}`)
  await expect(page.getByText('缺陷引入证据', { exact: true }).first()).toBeVisible({ timeout: 30000 })
  await expect(page.getByText(/类型 (未分类|安全|程序异常|性能|网络|数据库|配置|GUI|权限\/弃用|测试代码)/).first()).toBeVisible()
  await expect(page.getByRole('heading', { name: '后续修复证据' })).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/commit-detail-defect-type-${info.project.name}.png` })
})
