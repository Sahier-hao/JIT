// 界面验收：桌面与窄屏页面完整性、空状态、校验提示、失败恢复与键盘可达性。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
import { expect, test, type Page } from '@playwright/test'
import {
  USER_A, USER_C, ensureAccount, ensureImportedDataset, login, noOverflow, shot, writeJson,
} from './support.ts'
import { importCsv } from './fixtures.ts'

test.describe.configure({ mode: 'serial' })

async function assertPageText(page: Page, heading: string) {
  await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
  const text = await page.locator('body').innerText()
  expect(text.includes('�')).toBe(false)
  await noOverflow(page)
  expect((await page.locator('body').innerText()).trim().length).toBeGreaterThan(20)
}

test('AC-U-01 [AI生成] 桌面端主要页面完整、无乱码、无页面级横向溢出', async ({ page, browser }) => {
  const anonymous = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const landing = await anonymous.newPage()
  await landing.goto('/')
  await expect(landing.getByRole('heading', {
    name: /把提交数据变成可训练、可复核、可定位的审查线索/,
  })).toBeVisible()
  await expect(landing.getByRole('heading', { name: '用户工作区' })).toBeVisible()
  await expect(landing.getByRole('heading', { name: '管理工作区' })).toBeVisible()
  await shot(landing, 'AC-U-01-00-landing')
  await anonymous.close()

  await login(page)
  await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible()
  for (const group of ['审查', '数据', '模型', '评估与预测']) {
    await expect(page.getByRole('navigation', { name: '主导航' }).getByText(group, { exact: true })).toBeVisible()
  }
  const routes: Array<[string, string]> = [
    ['/#/projects', '项目'],
    ['/#/my-data', '我的数据'],
    ['/#/my-predictions', '缺陷预测'],
    ['/#/my-models', '模型库'],
    ['/#/my-training', '我的训练'],
    ['/#/algorithms', '算法库'],
    ['/#/model-evaluation', '模型评估'],
    ['/#/docs', '产品文档'],
    ['/#/notifications', '站内提醒'],
  ]
  for (const [route, heading] of routes) {
    await page.goto(route)
    await assertPageText(page, heading)
  }
  await page.goto('/#/my-data')
  await shot(page, 'AC-U-01-01-my-data-1440')
  await page.goto('/#/my-predictions')
  await shot(page, 'AC-U-01-02-predictions-1440')
  await page.goto('/#/docs')
  await shot(page, 'AC-U-01-03-docs-1440')
  writeJson('ui/desktop-pages.json', { routes: routes.map(([route, heading]) => ({ route, heading })), replacementChars: false, overflow: false })
})

test('AC-U-02 [AI生成] 390px 窄屏主要页面可操作且无横向溢出', async ({ page }) => {
  await login(page)
  await ensureImportedDataset(page, importCsv())
  await page.setViewportSize({ width: 390, height: 844 })
  for (const [route, heading] of [
    ['/#/my-data', '我的数据'],
    ['/#/my-predictions', '缺陷预测'],
    ['/#/my-models', '模型库'],
    ['/#/my-training', '我的训练'],
    ['/#/algorithms', '算法库'],
    ['/#/docs', '产品文档'],
  ] as Array<[string, string]>) {
    await page.goto(route)
    await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
    await noOverflow(page)
  }
  await page.goto('/#/my-data')
  await expect(page.getByRole('button', { name: '导入数据集' })).toBeVisible()
  await shot(page, 'AC-U-02-01-my-data-390')
  await page.goto('/#/my-predictions')
  await expect(page.getByRole('button', { name: '开始批量预测' })).toBeVisible()
  await shot(page, 'AC-U-02-02-predictions-390')
  await page.goto('/#/projects')
  await page.getByRole('button', { name: '打开工作区导航' }).click()
  const nav = page.getByRole('dialog', { name: '工作区导航' })
  await expect(nav).toBeVisible()
  await shot(page, 'AC-U-02-03-mobile-nav-390', false)
  await nav.getByRole('link', { name: '缺陷预测' }).click()
  await expect(page).toHaveURL(/#\/my-predictions/)
  await noOverflow(page)
  writeJson('ui/narrow-pages.json', { viewport: '390x844', overflow: false, mobileNav: true })
})

test('AC-U-03 [AI生成] 空状态、校验提示与网络失败后重试成功', async ({ page, browser }) => {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const fresh = await context.newPage()
  await ensureAccount(fresh.request, USER_C)
  const logged = await fresh.request.post('/api/user/login', { data: USER_C })
  expect(logged.ok()).toBeTruthy()
  await fresh.goto('/#/my-training')
  await expect(fresh.getByText('还没有训练记录')).toBeVisible()
  await shot(fresh, 'AC-U-03-01-empty-training')
  await fresh.goto('/#/my-data')
  await expect(fresh.getByRole('button', { name: '导入数据集' })).toBeVisible()
  await fresh.goto('/#/my-predictions')
  await expect(fresh.getByRole('heading', { name: '缺陷预测', level: 1 })).toBeVisible()
  await context.close()

  await login(page)
  const dataset = await ensureImportedDataset(page, importCsv())
  const modelsResponse = await page.request.get(
    `/api/v1/user/prediction-models?datasetVersion=${encodeURIComponent(dataset.version)}`,
  )
  const models = (await modelsResponse.json()).models as Array<{ name: string; method: string }>
  const model = models.find(item => item.method === 'logistic-regression-l2-v1')!
  await page.goto(`/#/my-predictions?datasetVersion=${encodeURIComponent(dataset.version)}`)
  const submit = page.getByRole('button', { name: '开始批量预测' })
  await expect(submit).toBeEnabled({ timeout: 30_000 })
  await page.getByRole('combobox', { name: '模型' }).click()
  await page.getByRole('option', { name: new RegExp(`^${model.name}`) }).first().click()

  let aborted = false
  await page.route('**/api/v1/user/prediction-batches', async route => {
    if (!aborted) {
      aborted = true
      await route.abort('failed')
      return
    }
    await route.continue()
  })
  await submit.click()
  const alert = page.getByRole('alert')
  await expect(alert).toBeVisible()
  const failureMessage = (await alert.innerText()).trim()
  expect(failureMessage.length).toBeGreaterThan(0)
  await shot(page, 'AC-U-03-02-network-error', false)
  await submit.click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
  await page.unroute('**/api/v1/user/prediction-batches')
  writeJson('ui/failure-recovery.json', {
    emptyState: '还没有训练记录',
    failureMessage,
    recovered: true,
    abortedOnce: aborted,
  })
})

test('AC-U-04 [AI生成] 仅用键盘登录并开关导入对话框', async ({ page, browser }) => {
  const provision = await browser.newContext()
  await ensureAccount(provision.request, USER_A)
  await provision.close()
  await page.goto('/#/login?role=user')
  let reachedAccount = false
  for (let index = 0; index < 30; index += 1) {
    await page.keyboard.press('Tab')
    const label = await page.evaluate(() => document.activeElement?.getAttribute('aria-label') ?? '')
    if (label === '用户账户名') {
      reachedAccount = true
      break
    }
  }
  expect(reachedAccount).toBe(true)
  await page.keyboard.type(USER_A.username)
  await page.keyboard.press('Tab')
  expect(await page.evaluate(() => document.activeElement?.getAttribute('aria-label'))).toBe('用户密码')
  await page.keyboard.type(USER_A.password)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects/)
  await expect(page.getByRole('heading', { name: '项目', level: 1 })).toBeVisible()

  await page.goto('/#/my-data')
  const importButton = page.getByRole('button', { name: '导入数据集' })
  await importButton.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: '导入数据集' })
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  const focusAfter = await page.evaluate(() => {
    const active = document.activeElement as HTMLElement | null
    return { tag: active?.tagName ?? null, text: active?.textContent?.trim().slice(0, 40) ?? '' }
  })
  await shot(page, 'AC-U-04-01-keyboard', false)
  writeJson('ui/keyboard.json', {
    keyboardLogin: true,
    dialogOpenedByEnter: true,
    dialogClosedByEscape: true,
    focusAfterClose: focusAfter,
  })
})

test('AC-U-05 [AI生成] 文档中心浏览、搜索、深链接与上下文帮助入口', async ({ page }) => {
  await page.goto('/#/docs')
  await expect(page.getByRole('heading', { name: '产品文档', level: 1 })).toBeVisible()
  for (const group of ['快速开始', '使用指南', '背景知识', '常见问题']) {
    await expect(page.getByRole('heading', { name: group })).toBeVisible()
  }
  await page.getByRole('link', { name: /完成第一次 PR 审查/ }).first().click()
  await expect(page.getByRole('heading', { name: /完成第一次 PR 审查/, level: 1 })).toBeVisible()
  const search = page.getByLabel('搜索文档')
  await search.fill('召回')
  const results = page.getByRole('listbox', { name: '文档搜索结果' })
  await expect(results).toBeVisible()
  const count = await results.getByRole('option').count()
  expect(count).toBeGreaterThan(0)
  await results.getByRole('option').first().click()
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

  await page.goto('/#/docs/reading-results?section=commit-score')
  const section = page.locator('#commit-score')
  await expect(section).toBeVisible()
  await expect(section).toContainText('提交级风险分')
  await noOverflow(page)
  await shot(page, 'AC-U-05-01-docs-section')
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await shot(page, 'AC-U-05-02-docs-section-390')

  await login(page)
  await page.goto('/#/my-predictions')
  const help = page.getByRole('link', { name: '打开产品文档' })
  await expect(help).toBeVisible()
  const [docsPage] = await Promise.all([
    page.context().waitForEvent('page'),
    help.click(),
  ])
  await docsPage.waitForLoadState()
  await expect(docsPage).toHaveURL(/#\/docs/)
  await expect(docsPage.getByRole('heading', { name: '产品文档', level: 1 })).toBeVisible()
  await docsPage.close()
  writeJson('ui/docs.json', {
    groups: 4,
    searchQuery: '召回',
    searchResults: count,
    deepLink: '#/docs/reading-results?section=commit-score',
    contextHelp: '打开产品文档',
  })
})
