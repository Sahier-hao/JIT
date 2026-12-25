import { expect, test } from '@playwright/test'

// 固定仓库项目分析到 PR 续审的浏览器旅程：真实隔离服务、独立数据库、两个账户。
// 服务由 playwright.regression-pr.config.ts 启动，不能用默认套件冒充该旅程。
const API = process.env.JIT_REGRESSION_API ?? 'http://127.0.0.1:18860'

async function context(request: import('@playwright/test').APIRequestContext) {
  const response = await request.get(`${API}/__test/context`)
  expect(response.ok()).toBeTruthy()
  return response.json() as Promise<{ repositoryId: string }>
}

async function register(page: import('@playwright/test').Page, user: string, password: string) {
  await page.goto('/#/login?role=user')
  await page.getByRole('button', { name: '还没有账户？注册一个' }).click()
  await page.getByLabel('用户账户名').fill(user)
  await page.getByLabel('用户密码').fill(password)
  await page.getByRole('button', { name: '注册并进入' }).click()
  await expect(page).toHaveURL(/#\/projects/)
}

async function login(page: import('@playwright/test').Page, user: string, password: string) {
  const response = await page.request.post('/api/user/login', { data: { username: user, password } })
  expect(response.ok()).toBeTruthy()
  await page.goto('/#/projects')
  await page.reload()
  await expect(page).toHaveURL(/#\/projects/)
}

async function openPreview(page: import('@playwright/test').Page, repositoryId: string) {
  await page.goto(`/#/projects/${repositoryId}/prs`)
  const row = page.getByRole('article').filter({ has: page.getByRole('heading', { name: /^#1 修正审查示例/ }) })
  await row.getByRole('button', { name: /^(查看 PR|继续审查)$/ }).click({ timeout: 20_000 })
}

async function enterWork(page: import('@playwright/test').Page) {
  const readOnly = page.getByRole('button', { name: '查看只读版本' })
  const enter = page.getByRole('button', { name: '进入工作单' })
  const create = page.getByRole('button', { name: '创建审查工作单' })
  await expect.poll(async () => (await readOnly.count()) + (await enter.count()) + (await create.count()),
    { timeout: 30_000 }).toBeGreaterThan(0)
  if (await readOnly.count()) return
  if (await enter.count()) await enter.first().click()
  else await create.click()
}

async function openDrafts(page: import('@playwright/test').Page) {
  const commits = page.getByRole('region', { name: 'PR 提交风险排序' })
  const code = page.getByRole('region', { name: '源码阅读区' })
  await expect(commits.or(code)).toBeVisible()
  if (await commits.isVisible()) await commits.getByRole('row', { name: /调整审查示例 1\s/ }).click()
  const sidebar = page.getByRole('complementary', { name: '审查侧栏' })
  if (!(await sidebar.isVisible())) await code.getByRole('button', { name: '规则与问题' }).click()
  await sidebar.getByRole('tab', { name: '问题草稿' }).click()
}

async function openNote(page: import('@playwright/test').Page) {
  await openDrafts(page)
  return page.getByRole('textbox', { name: '个人笔记' })
}

async function seedNote(page: import('@playwright/test').Page, note: string) {
  const noteField = await openNote(page)
  await noteField.fill(note)
  await expect(page.getByText('草稿已保存', { exact: false })).toBeVisible()
}

async function expectNote(page: import('@playwright/test').Page, note: string) {
  const noteField = await openNote(page)
  await expect(noteField).toHaveValue(note)
}

test('同一浏览器两个账户的个人工作单隔离并可分别续审', async ({ page, request }) => {
  const stamp = Date.now()
  const userA = `alice${stamp}`, userB = `bob${stamp}`
  const password = 'regression-pass-1'
  const { repositoryId } = await context(request)

  await register(page, userA, password)
  await openPreview(page, repositoryId)
  await enterWork(page)
  await seedNote(page, 'A 的回归旅程笔记')

  await page.reload()
  await expectNote(page, 'A 的回归旅程笔记')

  const advanced = await request.post(`${API}/__test/remote`, { data: { index: 26 } })
  expect(advanced.ok()).toBeTruthy()
  await page.getByRole('button', { name: '检查 PR 更新' }).click()
  await page.getByRole('button', { name: '开始复核新版本' }).click()
  await expect(page.getByText('版本 26', { exact: false }).first()).toBeVisible()
  await expectNote(page, 'A 的回归旅程笔记')

  await page.getByRole('button', { name: userA }).click()
  await page.getByRole('menuitem', { name: '退出登录' }).click()
  await expect(page).toHaveURL(/#\/$/)

  await register(page, userB, password)
  await openPreview(page, repositoryId)
  await expect(page.getByText('A 的回归旅程笔记')).toHaveCount(0)
  await enterWork(page)
  await seedNote(page, 'B 的独立回归笔记')

  await page.getByRole('button', { name: userB }).click()
  await page.getByRole('menuitem', { name: '退出登录' }).click()
  await login(page, userA, password)
  await openPreview(page, repositoryId)
  await enterWork(page)
  await expectNote(page, 'A 的回归旅程笔记')
  await expect(page.getByText('B 的独立回归笔记')).toHaveCount(0)
})

test('从项目 PR 标记跳到源码并保留跨版本草稿证据', async ({ page, request }, testInfo) => {
  const { repositoryId } = await context(request)
  expect((await request.post(`${API}/__test/remote`, { data: { index: 25 } })).ok()).toBeTruthy()
  await register(page, `candidate${Date.now()}`, 'regression-pass-1')
  await openPreview(page, repositoryId)
  await page.getByRole('region', { name: 'PR 提交风险排序' }).getByRole('row', { name: /调整审查示例 1\s/ }).click()
  const code = page.getByRole('region', { name: '源码阅读区' })
  await code.getByRole('button', { name: '检查文件' }).click()
  const inDiff = code.getByRole('button', { name: '查看目标第 2 行的可疑项' })
  await expect(inDiff).toBeVisible()
  await inDiff.click()
  const sidebar = page.getByRole('complementary', { name: '审查侧栏' })
  await expect(sidebar.getByRole('heading', { name: '把可变默认参数改为 None 并在函数体内创建' })).toBeVisible()

  await page.getByRole('button', { name: '定位目标第 34 行' }).click()
  const original = page.getByRole('region', { name: '目标源码' }).locator('[data-code-line="head:34"]')
  await expect(original).toContainText('def remember(previous={}):')
  await page.getByRole('button', { name: '加入问题草稿' }).click()
  const evidence = page.getByRole('button', { name: 'review.py:34 · 目标 · 原版本' })
  await openDrafts(page)
  await expect(evidence).toBeVisible()
  await expect(original).toHaveAttribute('data-focused', 'true')
  await sidebar.getByRole('tab', { name: '规则命中' }).click()
  await page.getByRole('button', { name: '加入问题草稿' }).click()
  await expect(evidence).toHaveCount(1)
  await page.reload()
  await openDrafts(page)
  await expect(evidence).toBeVisible()
  await evidence.click()
  await sidebar.getByRole('tab', { name: '规则命中' }).click()
  await expect(page.getByRole('button', { name: '定位目标第 34 行' })).toBeVisible()
  const codeBox = await page.getByRole('region', { name: '源码阅读区' }).boundingBox()
  const inspectorBox = await sidebar.boundingBox()
  expect(inspectorBox!.x).toBeGreaterThan(codeBox!.x)
  expect(await page.getByRole('region', { name: '目标源码' }).locator('..').evaluate(element => element.clientHeight)).toBeGreaterThan(260)
  await expect(original).toBeInViewport()
  await page.getByRole('region', { name: '文件审查工作区' }).screenshot({ path: testInfo.outputPath('pr-candidate-source.png') })

  expect((await request.post(`${API}/__test/remote`, { data: { index: 26 } })).ok()).toBeTruthy()
  await page.getByRole('button', { name: '检查 PR 更新' }).click()
  await page.getByRole('button', { name: '开始复核新版本' }).click()
  await openDrafts(page)
  await expect(page.getByRole('button', { name: '定位目标第 34 行' })).toHaveCount(0)
  await evidence.click()
  await expect(original).toHaveAttribute('data-focused', 'true')
  await expect(original).toContainText('def remember(previous={}):')
  await page.setViewportSize({ width: 390, height: 844 })
  if (!(await sidebar.isVisible())) await page.getByRole('button', { name: '规则与问题' }).click()
  await sidebar.getByRole('tab', { name: '规则命中' }).click()
  await expect(sidebar.getByRole('button', { name: '定位目标第 34 行' })).toBeVisible()
  await expect(page.getByRole('button', { name: '外观偏好' })).toBeInViewport({ ratio: 1 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('同账号跨浏览器同步、断网恢复与账户隔离', async ({ page, request, browser }) => {
  const WEB = `http://127.0.0.1:${process.env.JIT_REGRESSION_WEB_PORT ?? '18861'}`
  const stamp = Date.now()
  const userA = `sync-a-${stamp}`, userB = `sync-b-${stamp}`
  const password = 'pw-sync-test'
  const { repositoryId } = await context(request)
  await register(page, userA, password)
  await openPreview(page, repositoryId)
  await enterWork(page)
  await seedNote(page, '跨设备笔记')
  await expect.poll(async () => {
    const body = await page.evaluate(async (base: string) => (await fetch(`${base}/api/v1/user/review-works`, { credentials: 'include' })).json(), WEB) as { works: unknown[] }
    return body.works.length
  }, { timeout: 20_000 }).toBeGreaterThan(0)
  const serverWorks = await page.evaluate(async (base: string) => (await fetch(`${base}/api/v1/user/review-works`, { credentials: 'include' })).json(), WEB) as { works: { key: string }[] }
  const workKey = serverWorks.works[0].key
  await expect.poll(async () => {
    const body = await page.evaluate(async (base: string) => (await fetch(`${base}/api/v1/user/review-works`, { credentials: 'include' })).json(), WEB) as { works: { key: string; work: { rounds: Record<string, { scratch: string }> } }[] }
    const item = body.works.find(value => value.key === workKey)
    return item ? item.work.rounds[Object.keys(item.work.rounds)[0]].scratch : null
  }).toBe('跨设备笔记')

  const second = await browser.newContext({ baseURL: WEB })
  const secondPage = await second.newPage()
  expect((await second.request.post('/api/user/login', { data: { username: userA, password } })).ok()).toBeTruthy()
  await secondPage.goto('/#/reviews')
  await expect.poll(async () => secondPage.evaluate(() =>
    Object.entries(localStorage).some(([key, value]) =>
      key.startsWith('jit:pr-review:works:v2:') && value.includes('跨设备笔记'))), { timeout: 20_000 }).toBe(true)
  await openPreview(secondPage, repositoryId)
  await enterWork(secondPage)
  await expectNote(secondPage, '跨设备笔记')
  await secondPage.screenshot({ path: '../docs/evidence/persist-review-work-server-side/cross-browser-sync.png', fullPage: true })

  await page.reload()
  await enterWork(page)
  await page.context().setOffline(true)
  await openNote(page).then(field => field.fill('离线笔记'))
  await expect(page.getByRole('region', { name: '工作单同步' })).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/persist-review-work-server-side/offline-sync.png', fullPage: true })
  await page.context().setOffline(false)
  await expect.poll(async () => {
    const body = await page.evaluate(async (base: string) => (await fetch(`${base}/api/v1/user/review-works`, { credentials: 'include' })).json(), WEB) as { works: { key: string; work: { rounds: Record<string, { scratch: string }> } }[] }
    const item = body.works.find(value => value.key === workKey)
    return item ? item.work.rounds[Object.keys(item.work.rounds)[0]].scratch : null
  }, { timeout: 20_000 }).toBe('离线笔记')

  await secondPage.reload()
  await enterWork(secondPage)
  await openNote(secondPage).then(field => field.fill('第二浏览器更新'))
  await expect.poll(async () => {
    const body = await secondPage.evaluate(async (base: string) => (await fetch(`${base}/api/v1/user/review-works`, { credentials: 'include' })).json(), WEB) as { works: { key: string; work: { rounds: Record<string, { scratch: string }> } }[] }
    const item = body.works.find(value => value.key === workKey)
    return item ? item.work.rounds[Object.keys(item.work.rounds)[0]].scratch : null
  }, { timeout: 20_000 }).toBe('第二浏览器更新')

  await openNote(page).then(field => field.fill('第一浏览器更新'))
  const syncNotice = page.getByRole('region', { name: '工作单同步' })
  await expect(syncNotice.getByRole('button', { name: '保留本机并覆盖服务端' })).toBeVisible()
  await expect(syncNotice.getByText('第一浏览器更新')).toBeVisible()
  await expect(syncNotice.getByText('第二浏览器更新')).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/persist-review-work-server-side/conflict-choice.png', fullPage: true })
  await syncNotice.getByRole('button', { name: '保留本机并覆盖服务端' }).click()
  await expect.poll(async () => {
    const body = await page.evaluate(async (base: string) => (await fetch(`${base}/api/v1/user/review-works`, { credentials: 'include' })).json(), WEB) as { works: { key: string; work: { rounds: Record<string, { scratch: string }> } }[] }
    const item = body.works.find(value => value.key === workKey)
    return item ? item.work.rounds[Object.keys(item.work.rounds)[0]].scratch : null
  }, { timeout: 20_000 }).toBe('第一浏览器更新')
  const other = await browser.newContext({ baseURL: WEB })
  const otherPage = await other.newPage()
  expect((await other.request.post('/api/user/register', { data: { username: userB, password } })).ok()).toBeTruthy()
  await otherPage.goto('/#/reviews')
  await expect(otherPage.getByText('跨设备笔记')).toHaveCount(0)
  await second.close(); await other.close()
})

test('旧本地工作单显式导入与拒绝', async ({ page, request }) => {
  const stamp = Date.now()
  const user = `legacy-${stamp}`
  const password = 'legacy-import-test'
  const { repositoryId } = await context(request)
  await register(page, user, password)
  await openPreview(page, repositoryId)
  await enterWork(page)
  await seedNote(page, '旧工作单笔记')
  await page.evaluate(() => {
    const accountKey = Object.keys(localStorage).find(key => key.startsWith('jit:pr-review:works:v2:'))
    if (!accountKey) throw new Error('没有当前账户工作单')
    localStorage.setItem('jit:pr-review:works:v1', localStorage.getItem(accountKey)!)
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith('jit:pr-review:works:v2:') || key.startsWith('jit:pr-review:outbox:v1:')
          || key.startsWith('jit:pr-review:server-revision:v1:')
          || key.startsWith('jit:pr-review:legacy-import:v1:')
          || key.startsWith('jit:pr-review:recovery:v1:')) localStorage.removeItem(key)
    }
  })
  await page.goto('/#/reviews')
  await page.getByRole('button', { name: '导入本机旧工作单' }).click()
  await expect(page.getByRole('region', { name: '旧工作单导入' })).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/persist-review-work-server-side/import-prompt.png', fullPage: true })
  await page.getByRole('button', { name: '确认导入' }).click()
  await expect(page.getByText(/已导入/)).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/persist-review-work-server-side/import-complete.png', fullPage: true })

  await page.evaluate(() => {
    localStorage.setItem('jit:pr-review:works:v1', '{"bad":true}')
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith('jit:pr-review:legacy-import:v1:')) localStorage.removeItem(key)
    }
  })
  await page.reload()
  await page.getByRole('button', { name: '导入本机旧工作单' }).click()
  await expect(page.getByRole('alert')).toContainText(/格式无效/)
  await page.screenshot({ path: '../docs/evidence/persist-review-work-server-side/import-rejected.png', fullPage: true })
})

test('项目 GitHub Check 发布开启、关闭与冲突', async ({ page, request }) => {
  const stamp = Date.now()
  const user = `check-${stamp}`
  const password = 'check-publication-test'
  const { repositoryId } = await context(request)
  let enabled = false
  let conflict = false
  const exchanges: Array<{ method: string; body: unknown; status: number; response: unknown }> = []
  await page.route('**/api/v1/repositories/*/check-publication', async route => {
    const method = route.request().method()
    const body = method === 'PUT' ? route.request().postDataJSON() : null
    if (method === 'PUT') {
      if (conflict) {
        const payload = { error: { code: 'CHECK_PUBLICATION_CONFLICT', message: '该仓库已有其他项目开启 GitHub Check 发布', requestId: 'test' } }
        exchanges.push({ method, body, status: 409, response: payload })
        return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify(payload) })
      }
      enabled = Boolean(body?.enabled)
    }
    const payload = {
      repositoryId, enabled, canManage: true, reason: null, githubLogin: 'octocat',
      installation: { installationId: '7', accountLogin: 'octocat', accountType: 'User' },
      lastPublication: null, checkName: 'JIT 风险估计（未校准）',
    }
    exchanges.push({ method, body, status: 200, response: payload })
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) })
  })
  await register(page, user, password)
  await page.goto(`/#/projects/${repositoryId}/prs`)
  await page.getByRole('button', { name: 'PR 自动打分设置' }).click()
  const panel = page.getByRole('region', { name: 'GitHub Check 发布' })
  await expect(panel.getByText('未开启')).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/publish-pr-analysis-check/check-disabled.png', fullPage: true })
  await panel.getByRole('button', { name: '开启 Check 发布' }).click()
  await expect(page.getByText('模型名称和分数将公开显示在 GitHub')).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/publish-pr-analysis-check/check-confirm.png', fullPage: true })
  await page.getByRole('button', { name: '确认开启' }).click()
  await expect(panel.getByText('已开启')).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/publish-pr-analysis-check/check-enabled.png', fullPage: true })
  await panel.getByRole('button', { name: '关闭 Check 发布' }).click()
  await expect(panel.getByText('未开启')).toBeVisible()
  conflict = true
  await panel.getByRole('button', { name: '开启 Check 发布' }).click()
  await page.getByRole('button', { name: '确认开启' }).click()
  await expect(panel.getByText('该仓库已有其他项目开启 GitHub Check 发布')).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/publish-pr-analysis-check/check-conflict.png', fullPage: true })
  await import('node:fs').then(fs => fs.writeFileSync(
    '../docs/evidence/publish-pr-analysis-check/check-api.json',
    JSON.stringify(exchanges.filter(item => item.method === 'PUT'), null, 2)))
})
test('上下文文档帮助先弹窗再选择跳转', async ({ page, request }) => {
  const stamp = Date.now()
  const { repositoryId } = await context(request)
  await register(page, `docs-${stamp}`, 'docs-help-test')
  await page.goto(`/#/projects/${repositoryId}`)
  await page.getByRole('link', { name: '分支分析' }).click()
  const help = page.getByRole('button', { name: /怎么看分数/ })
  await expect(help).toBeVisible({ timeout: 30_000 })
  await help.click()
  const dialog = page.getByRole('dialog', { name: '怎么看分数' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('link', { name: /提交级风险分是什么/ }))
    .toHaveAttribute('href', '#/docs/reading-results?section=commit-score')
  await expect(dialog.getByRole('link', { name: /全部文档/ })).toHaveAttribute('href', '#/docs')
  await page.screenshot({ path: '../docs/evidence/improve-doc-help-and-prediction-preview/docs-help-dialog.png', fullPage: true })
})

test('缺陷预测批量设置展示数据表预览', async ({ page }) => {
  const stamp = Date.now()
  await register(page, `preview-${stamp}`, 'prediction-preview-test')
  await page.route('**/api/v1/user/**', async route => {
    const url = new URL(route.request().url())
    if (url.pathname === '/api/v1/user/datasets') return route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({ datasets: [{
        version: 'demo-v1', dataset: 'demo', schema: 'kamei14-git-v2',
        timeRange: {}, quality: { includedRows: 2, positiveLabels: 1 }, file: {}, source: {},
        fieldNames: ['ns', 'la', 'label'], featureFields: ['ns', 'la'], limitations: [],
        mine: true, shared: false, usage: 'import', timestamps: { registeredAt: null, importedAt: null, ownedAt: null, builtAt: null },
      }], limit: 12 }),
    })
    if (url.pathname === '/api/v1/user/prediction-models') return route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({ models: [{
        modelId: '11111111-1111-4111-8111-111111111111', name: '逻辑回归', method: 'logistic-regression-l2-v1',
        runId: 'run-demo', featureSchemaVersion: 'kamei14-git-v2', artifactDatasetVersion: 'demo-v1',
        featureNames: ['ns', 'la'], isDefault: true, mine: true, shared: false,
      }], maxRecords: 20000 }),
    })
    if (url.pathname === '/api/v1/user/datasets/demo-v1/rows') return route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({
        version: 'demo-v1', columns: ['commitId', 'ns', 'la', 'label'],
        rows: [['a'.repeat(40), '7', '12', '1'], ['b'.repeat(40), '3', '2', '0']],
        total: 2, offset: 0, limit: 50,
      }),
    })
    if (url.pathname === '/api/v1/user/prediction-batches') return route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ batches: [], total: 0, limit: 20, offset: 0 }),
    })
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' })
  })
  await page.goto('/#/my-predictions')
  const preview = page.getByRole('region', { name: '数据版本预览' })
  await expect(preview).toBeVisible({ timeout: 20_000 })
  await expect(preview.getByText('2 行 · 4 列')).toBeVisible()
  await page.screenshot({ path: '../docs/evidence/improve-doc-help-and-prediction-preview/prediction-dataset-preview.png', fullPage: true })
})
