import { test, expect } from '@playwright/test'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { analyzeAndOpen } from './support/issue-fixtures.ts'
import { writeFileSync } from 'node:fs'

test.beforeEach(async ({ page }) => {
  await loginOrCreateUser(page)
  await page.goto('/#/projects')
})

test('navigation keeps unique icons, one active item and narrow access', async ({ page }, info) => {
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(nav).toBeVisible()
  for (const group of ['审查', '数据', '模型', '评估与预测']) {
    await expect(nav.getByText(group, { exact: true })).toBeVisible()
  }
  const icons = await nav.locator('a').evaluateAll(links => links.map(link => ({
    label: link.textContent?.trim(),
    icon: link.querySelector('svg')?.getAttribute('class') ?? '',
  })))
  const prediction = icons.find(item => item.label === '缺陷预测')
  const evaluation = icons.find(item => item.label === '模型评估')
  expect(prediction?.icon).toBeTruthy()
  expect(evaluation?.icon).toBeTruthy()
  expect(prediction?.icon).not.toBe(evaluation?.icon)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/navigation-desktop-${info.project.name}.png` })

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '打开工作区导航' }).click()
  const mobile = page.getByRole('dialog', { name: '工作区导航' })
  await expect(mobile).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/navigation-narrow-${info.project.name}.png` })
  await mobile.getByRole('link', { name: '我的模型' }).click()
  await expect(page).toHaveURL(/#\/my-models/)
  await page.getByRole('button', { name: '打开工作区导航' }).click()
  await expect(page.getByRole('dialog', { name: '工作区导航' }).getByRole('link', { name: '我的模型' })).toHaveAttribute('aria-current', 'page')
  await page.keyboard.press('Escape')

  await page.goto('/#/notifications')
  await expect(page.locator('[data-route="notifications"]')).toBeVisible()
  await page.goBack()
  await expect(page.locator('[data-route="my-models"]')).toBeVisible()
  await page.goForward()
  await expect(page.locator('[data-route="notifications"]')).toBeVisible()
  writeFileSync(`${ensureDir(runEvidenceDir)}/navigation-icons.json`, `${JSON.stringify(icons, null, 2)}\n`, 'utf-8')
})

test('model library browses groups and shows detail on desktop and narrow screens', async ({ page }, info) => {
  await page.goto('/#/my-models')
  await expect(page.getByRole('heading', { name: '模型库', level: 1 })).toBeVisible()
  await expect(page.getByRole('tab', { name: /我的/ })).toBeVisible()
  await expect(page.getByRole('tab', { name: /研究/ })).toBeVisible()
  await expect(page.getByRole('tab', { name: /开放/ })).toBeVisible()
  await expect(page.getByRole('region', { name: /模型/ }).first()).toBeVisible()
  if (await page.getByText('正在读取模型评价').count()) {
    await expect(page.getByText('正在读取模型评价')).toBeHidden({ timeout: 15000 })
  }
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/models-desktop-${info.project.name}.png` })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('heading', { name: '模型库', level: 1 })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/models-narrow-${info.project.name}.png` })
})

test('notifications keep popover and full page in sync and open fixed sources', async ({ page }, info) => {
  const { syncId } = await analyzeAndOpen(page)
  await page.goto('/#/notifications')
  await expect(page.getByRole('heading', { name: '站内提醒', level: 1 })).toBeVisible()
  await expect(page.getByText('分析完成', { exact: true }).first()).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/notifications-desktop-${info.project.name}.png` })

  const mark = page.getByRole('button', { name: '标为已读' }).first()
  if (await mark.count()) {
    const readCount = () => page.evaluate(() => JSON.parse(localStorage.getItem('jit:project-events:read:v1') ?? '[]').length)
    const before = await readCount()
    await mark.click()
    await expect.poll(readCount).toBeGreaterThan(before)
    const after = await readCount()
    await page.reload()
    await expect.poll(readCount).toBe(after)
    await expect(page.getByText('分析完成', { exact: true }).first()).toBeVisible()
  }

  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/notifications-narrow-${info.project.name}.png` })
  await page.getByRole('button', { name: '站内提醒' }).click()
  const panel = page.getByRole('dialog', { name: '最近提醒' })
  await expect(panel).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/notifications-popover-${info.project.name}.png` })
  const fixed = panel.getByRole('button', { name: /分析完成|分析失败/ }).first()
  if (await fixed.count()) {
    await fixed.click()
    await expect(page).toHaveURL(/#\/projects\//)
  } else {
    await page.keyboard.press('Escape')
  }
  expect(syncId).toBeTruthy()
})

test('algorithm library keeps sticky list below the header and stays usable at page end', async ({ page }, info) => {
  await page.setViewportSize({ width: 2253, height: 1358 })
  await page.goto('/#/algorithms')
  await expect(page.getByRole('heading', { name: '算法库', level: 1 })).toBeVisible()
  await page.getByRole('button', { name: /逻辑回归 · L2/ }).click()
  await expect(page.getByRole('heading', { name: '逻辑回归 · L2', level: 2 })).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  const header = page.locator('header').first()
  const detail = page.getByRole('article').first()
  const headerBox = await header.boundingBox()
  const detailBox = await detail.boundingBox()
  expect(headerBox).toBeTruthy()
  expect(detailBox).toBeTruthy()
  expect(detailBox!.y).toBeGreaterThanOrEqual(headerBox!.y + headerBox!.height - 1)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/algorithms-wide-${info.project.name}.png` })

  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await expect(page.getByRole('button', { name: '以此方法训练' })).toBeVisible()
  await expect(page.getByRole('region', { name: '已开放的文本语义模型' })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#/algorithms/random-forest-v1')
  await expect(page.getByRole('heading', { name: '随机森林 · 200 棵 CART', level: 2 })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/algorithms-narrow-${info.project.name}.png` })
  await page.goto('/#/algorithms/codebert-semantic-lr-user-train-v1')
  await expect(page.getByRole('heading', { name: 'CodeBERT 语义 + 专家特征（逻辑回归）', level: 2 })).toBeVisible()
  await expect(page.getByText('768 维 mean-pooling')).toBeVisible()
  await expect(page.getByText('14 项 Git v2 字段')).toBeVisible()
})
