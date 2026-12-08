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
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-flow-dialog-${info.project.name}.png` })
  const evidenceRows = dialog.locator('table tbody tr')
  expect(await evidenceRows.count()).toBeGreaterThan(0)
  await page.setViewportSize({ width: 390, height: 844 })
  await dialog.getByRole('heading', { name: 'SZZ 标签流程' }).scrollIntoViewIfNeeded()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-flow-dialog-narrow-${info.project.name}.png` })
})
