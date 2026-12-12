import { expect, test, type Page } from '@playwright/test'
import { ensureDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'

const javaFile = 'ReviewHandler.java'
const brokenFile = 'Broken.java'
const cleanFile = 'CleanHandler.java'

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

async function openPreview(page: Page) {
  await page.goto('/#/reviews/preview/project/3')
  await expect(page.getByRole('heading', { name: /Java 规则与模板建议/ })).toBeVisible()
  await page.getByRole('row', { name: /调整审查示例 25/ }).click()
  await expect(page.getByRole('button', { name: '查看模型解释', exact: true })).toBeVisible()
}

async function checkFile(page: Page, path: string) {
  await page.getByRole('option', { name: new RegExp(path.replace('.', '\\.')) }).click()
  await page.getByRole('button', { name: '检查文件', exact: true }).click()
}

test('Java 规则命中、解析失败与提交级模板建议在只读详情和工作单可见', async ({ page }, info) => {
  test.setTimeout(240_000)
  await loginOrCreateUser(page)
  await openPreview(page)

  await checkFile(page, javaFile)
  await expect(page.getByText(/9 处规则命中/)).toBeVisible()
  const rulesPanel = page.getByRole('region', { name: '可疑行与修复建议' })
  await rulesPanel.getByRole('button', { name: /定位目标第 \d+ 行/ }).first().click()
  await expect(page.getByText('核对空 catch 块的处理方式')).toBeVisible()
  await expect(page.getByText('catch 块没有可执行语句。请核对')).toBeVisible()
  await expect(rulesPanel.getByText('修改前示例')).toBeVisible()
  await expect(rulesPanel.getByText('修改后示例')).toBeVisible()
  await expect(rulesPanel.locator('pre').first()).not.toContainText('logger.warn')
  await expect(rulesPanel.locator('pre').last()).toContainText('logger.warn')
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/java-rules-${info.project.name}.png`, fullPage: false })

  await checkFile(page, brokenFile)
  await expect(page.getByText('Java 源码解析失败')).toBeVisible()

  await checkFile(page, cleanFile)
  await expect(page.getByText('未发现当前规则命中')).toBeVisible()

  await checkFile(page, javaFile)
  await page.getByRole('button', { name: '查看模型解释', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('heading', { name: '模型解释' })).toBeVisible()
  await dialog.getByRole('button', { name: '生成模型解释', exact: true }).click()
  await expect(dialog.getByText('基于模型解释的模板建议')).toBeVisible({ timeout: 30_000 })
  await expect(dialog.getByRole('article').getByText(/occlusion-mean-v1 · 分数变化/)).toBeVisible()
  await expect(dialog.getByText(/性能 × 1 · 高/)).toBeVisible()
  await expect(dialog.getByText(/网络 × 1 · 低/)).toBeVisible()
  await expect(dialog.getByText('类型由 SZZ 修复证据推断，未经人工确认。')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/java-template-suggestions-${info.project.name}.png`, fullPage: false })
  await dialog.evaluate(element => element.scrollTo(0, element.scrollHeight))
  await expect(dialog.getByText('该文件历史修复类型')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/java-template-suggestion-evidence-${info.project.name}.png`, fullPage: false })
  await page.keyboard.press('Escape')

  await page.getByRole('button', { name: '创建审查工作单', exact: true }).click()
  await expect(page).toHaveURL(/#\/reviews\/preview\/project\/3$/)
  await page.getByRole('row', { name: /调整审查示例 25/ }).click()
  await page.getByRole('button', { name: '查看模型解释', exact: true }).click()
  const workDialog = page.getByRole('dialog')
  await expect(workDialog.getByText('基于模型解释的模板建议')).toBeVisible()
  await expect(workDialog.getByText(/性能 × 1 · 高/)).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/java-template-suggestions-work-order-${info.project.name}.png`, fullPage: false })
  await page.keyboard.press('Escape')

  await page.getByRole('button', { name: '检查文件', exact: true }).click()
  await rulesPanel.getByRole('button', { name: /定位目标第 \d+ 行/ }).first().click()
  await rulesPanel.getByRole('button', { name: '加入问题草稿' }).click()
  const evidence = page.getByRole('button', { name: /ReviewHandler\.java:\d+ · 目标 · 原版本/ })
  await expect(evidence).toBeVisible()
  await page.getByRole('tab', { name: '规则命中' }).click()
  await rulesPanel.getByRole('button', { name: '加入问题草稿' }).click()
  await expect(evidence).toHaveCount(1)
  await page.reload()
  const commits = page.getByRole('region', { name: 'PR 提交风险排序' })
  await expect(commits.or(page.getByRole('region', { name: '源码阅读区' }))).toBeVisible()
  if (await commits.isVisible()) await commits.getByRole('row', { name: /调整审查示例 25/ }).click()
  const sidebar = page.getByRole('complementary', { name: '审查侧栏' })
  if (!(await sidebar.isVisible())) await page.getByRole('button', { name: '规则与问题' }).click()
  await sidebar.getByRole('tab', { name: '问题草稿' }).click()
  await expect(evidence).toBeVisible()
  await evidence.click()
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
})
