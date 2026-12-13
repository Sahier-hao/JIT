import { expect, test, type Page } from '@playwright/test'
import { ensureDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'

const AI_KEY = ['sk', 'e2e', 'test', 'only'].join('-') + '-' + 'x'.repeat(24)
const API = process.env.JIT_REGRESSION_API ?? ''

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

test('个人中心接入 DeepSeek 并在公开 PR 生成、保存 AI 修复建议', async ({ page }, info) => {
  test.setTimeout(240_000)
  await loginOrCreateUser(page)
  const seeded = await page.request.post(`${API}/__test/seed-deepseek`)
  expect(seeded.ok()).toBeTruthy()

  await page.goto('/#/reviews/preview/project/3')
  await expect(page.getByRole('heading', { name: /Java 规则与模板建议/ })).toBeVisible()
  await page.getByTitle('e2e-user').click()
  await page.getByRole('menuitem', { name: '个人中心' }).click()
  const profile = page.getByRole('dialog')
  await expect(profile.getByRole('heading', { name: '个人中心' })).toBeVisible()
  await profile.getByRole('tab', { name: 'DeepSeek' }).click()
  await profile.getByLabel('DeepSeek API Key').fill(AI_KEY)
  await profile.getByRole('button', { name: '测试连接', exact: true }).click()
  await expect(profile.getByText('测试结果：可用')).toBeVisible()
  await profile.getByRole('button', { name: '保存密钥', exact: true }).click()
  await expect(profile.getByText(/已接入 · sk-…/)).toBeVisible()
  await expect(profile.getByText(/deepseek-chat/)).toBeVisible()
  await profile.getByRole('button', { name: '测试连接', exact: true }).click()
  await expect(profile.getByText('测试结果：可用')).toBeVisible()
  await expect(profile.getByText('最近验证 尚未验证')).not.toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/deepseek-profile-${info.project.name}.png`, fullPage: false })
  await profile.getByRole('button', { name: '关闭' }).click()

  await page.getByRole('row', { name: /调整审查示例 25/ }).click()
  await page.getByRole('button', { name: '检查文件', exact: true }).click()
  await expect(page.getByText(/9 处规则命中/)).toBeVisible()
  const rulesPanel = page.getByRole('region', { name: '可疑行与修复建议' })
  await rulesPanel.getByRole('button', { name: /定位目标第 \d+ 行/ }).first().click()
  await rulesPanel.getByRole('button', { name: 'AI 修复建议', exact: true }).click()
  const aiPanel = page.getByRole('region', { name: 'AI 修复建议' })
  await expect(aiPanel.getByText('将把以上公开代码片段发送到 DeepSeek')).toBeVisible()
  await aiPanel.getByRole('button', { name: '生成建议', exact: true }).click()
  await expect(aiPanel.getByText('AI 生成 · DeepSeek · deepseek-chat · 未验证')).toBeVisible({ timeout: 30_000 })
  await expect(aiPanel.getByText('空 catch 块忽略了异常，失败不会留下可核对记录。')).toBeVisible()
  await expect(aiPanel.getByText('中风险')).toBeVisible()
  await expect(aiPanel.getByText('目标行 14', { exact: true })).toBeVisible()
  await expect(aiPanel.getByText('输入行 1–44', { exact: true })).toBeVisible()
  await expect(aiPanel.getByText('输入截断，仅基于该片段')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/deepseek-ai-suggestion-${info.project.name}.png`, fullPage: false })

  await aiPanel.getByRole('button', { name: '加入问题草稿' }).click()
  await expect(page).toHaveURL(/#\/reviews\/preview\/project\/3$/)
  const sidebar = page.getByRole('complementary', { name: '审查侧栏' })
  if (!(await sidebar.isVisible())) await page.getByRole('button', { name: '规则与问题' }).click()
  await sidebar.getByRole('tab', { name: '问题草稿' }).click()
  await expect(sidebar.getByText('AI 生成 · DeepSeek · deepseek-chat · 未验证').first()).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/deepseek-ai-draft-${info.project.name}.png`, fullPage: false })

  await page.getByTitle('e2e-user').click()
  await page.getByRole('menuitem', { name: '个人中心' }).click()
  const laterProfile = page.getByRole('dialog')
  await laterProfile.getByRole('tab', { name: 'DeepSeek' }).click()
  await laterProfile.getByRole('button', { name: '删除', exact: true }).click()
  await laterProfile.getByRole('button', { name: '确认删除', exact: true }).click()
  await expect(laterProfile.getByText('未接入')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/deepseek-key-deleted-${info.project.name}.png`, fullPage: false })
  await laterProfile.getByRole('button', { name: '关闭' }).click()
  await sidebar.getByRole('tab', { name: 'AI 建议' }).click()
  await expect(sidebar.getByText('空 catch 块忽略了异常，失败不会留下可核对记录。')).toBeVisible()

  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/deepseek-ai-390-${info.project.name}.png`, fullPage: false })
})
