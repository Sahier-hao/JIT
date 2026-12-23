// 界面验收：桌面与窄屏页面完整性、空状态、校验提示、失败恢复与键盘可达性。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
// 覆盖用例：AC-U-01 桌面主要页面完整/无乱码/无横向溢出、AC-U-02 390px 窄屏可用性、
//   AC-U-03 空状态与网络失败重试恢复、AC-U-04 纯键盘登录与导入对话框开关、
//   AC-U-05 文档中心浏览/搜索/深链接与上下文帮助。
// 运行前提：由 run_acceptance.mjs 启动隔离后端与前端预览；固定测试账户由 support.ts 准备。
// 工具依赖：Playwright 1.64.0（browser fixture 创建独立匿名上下文，page.route 模拟一次网络失败）。
// 运行方式（仓库根目录）：
//   node acceptance_test/scripts/run_acceptance.mjs --skip-build --only "AC-U-"
import { expect, test, type Page } from '@playwright/test'
import {
  USER_A, USER_C, ensureAccount, ensureImportedDataset, login, noOverflow, shot, writeJson,
} from './support.ts'
import { importCsv } from './fixtures.ts'

test.describe.configure({ mode: 'serial' })

// 页面完整性断言：一级标题可见、正文不含乱码替换字符 U+FFFD、无横向溢出且文本长度大于 20。
async function assertPageText(page: Page, heading: string) {
  await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
  const text = await page.locator('body').innerText()
  expect(text.includes('�')).toBe(false)
  await noOverflow(page)
  expect((await page.locator('body').innerText()).trim().length).toBeGreaterThan(20)
}

test('AC-U-01 [AI生成] 桌面端主要页面完整、无乱码、无页面级横向溢出', async ({ page, browser }) => {
  const anonymous = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  // 步骤 1：用匿名上下文访问首页，断言引导标题与“用户工作区”“管理工作区”入口可见并截图。
  const landing = await anonymous.newPage()
  await landing.goto('/')
  await expect(landing.getByRole('heading', {
    name: /把提交数据变成可训练、可复核、可定位的审查线索/,
  })).toBeVisible()
  await expect(landing.getByRole('heading', { name: '用户工作区' })).toBeVisible()
  await expect(landing.getByRole('heading', { name: '管理工作区' })).toBeVisible()
  await shot(landing, 'AC-U-01-00-landing')
  await anonymous.close()
  // 步骤 2：登录后检查主导航四个分组，逐个访问 9 个主要路由并断言一级标题与页面文本完整。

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
  // 步骤 3：对 my-data / my-predictions / docs 保存 1440px 截图并写 desktop-pages.json。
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
  // 步骤 1：切到 390×844 窄屏，逐页断言一级标题可见且无横向溢出。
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
  // 步骤 2：核对“导入数据集”“开始批量预测”按钮在窄屏可见并保存截图。
  await page.goto('/#/my-data')
  await expect(page.getByRole('button', { name: '导入数据集' })).toBeVisible()
  await shot(page, 'AC-U-02-01-my-data-390')
  await page.goto('/#/my-predictions')
  await expect(page.getByRole('button', { name: '开始批量预测' })).toBeVisible()
  await shot(page, 'AC-U-02-02-predictions-390')
  // 步骤 3：在项目页打开移动端导航对话框，点击“缺陷预测”链接跳转成功后断言无溢出。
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
  // 步骤 1：用全新账户 C 在独立上下文登录，核对空状态：我的训练显示“还没有训练记录”，
  // 数据页有导入按钮，缺陷预测页标题可见。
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

  // 步骤 2：用主账户选择逻辑回归模型，并拦截批量预测 POST：第一次直接中止请求（模拟网络失败）。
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
  // 步骤 3：第一次点击应出现非空错误提示并截图；第二次放行请求后成功跳到批次结果页。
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
  // 步骤 4：解除路由拦截并写 failure-recovery.json。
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
  // 步骤 1：用独立上下文预先注册 USER_A，再匿名打开登录页。
  await page.goto('/#/login?role=user')
  // 步骤 2：只用 Tab 键循环移动焦点，直到 aria-label 为“用户账户名”（最多 30 次）；
  // 输入用户名后 Tab 应聚焦“用户密码”，输入密码回车登录成功。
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

  // 步骤 3：进入我的数据，聚焦“导入数据集”按钮按 Enter 打开对话框，按 Escape 关闭并记录关闭后的焦点元素。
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
  // 步骤 1：匿名访问文档中心，断言 4 个分组标题可见；点击“完成第一次 PR 审查”链接进入文章页。
  await expect(page.getByRole('heading', { name: '产品文档', level: 1 })).toBeVisible()
  for (const group of ['快速开始', '使用指南', '背景知识', '常见问题']) {
    await expect(page.getByRole('heading', { name: group })).toBeVisible()
  }
  await page.getByRole('link', { name: /完成第一次 PR 审查/ }).first().click()
  await expect(page.getByRole('heading', { name: /完成第一次 PR 审查/, level: 1 })).toBeVisible()
  // 步骤 2：搜索“召回”，断言搜索结果列表有选项，点击第一条后仍有文章标题。
  const search = page.getByLabel('搜索文档')
  await search.fill('召回')
  const results = page.getByRole('listbox', { name: '文档搜索结果' })
  await expect(results).toBeVisible()
  const count = await results.getByRole('option').count()
  expect(count).toBeGreaterThan(0)
  await results.getByRole('option').first().click()
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

  // 步骤 3：深链接应直接定位到“提交级风险分”章节；桌面与 390px 下均无横向溢出。
  await page.goto('/#/docs/reading-results?section=commit-score')
  const section = page.locator('#commit-score')
  await expect(section).toBeVisible()
  await expect(section).toContainText('提交级风险分')
  await noOverflow(page)
  await shot(page, 'AC-U-05-01-docs-section')
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await shot(page, 'AC-U-05-02-docs-section-390')

  // 步骤 4：登录后在缺陷预测页点击“打开产品文档”上下文帮助，新标签页应进入文档中心首页。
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
