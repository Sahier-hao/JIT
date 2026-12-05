import { test, expect, type APIRequestContext, type Locator, type Page } from '@playwright/test'
import { writeFileSync } from 'node:fs'
import { REPOSITORY } from './repository-setup.ts'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { chooseModel } from './support/model-select.ts'
import { captureNetworkEvidence } from './support/network-evidence.ts'

const explanationCalls: { method: string; url: string; status: number | null }[] = []

test.beforeEach(async ({ page }) => {
  explanationCalls.length = 0
  await loginOrCreateUser(page)
  page.on('response', (response) => {
    const url = response.url()
    if (/\/api\/v1\/repositories\/[^/]+\/commits\/[^/]+\/explanation/.test(url)) {
      explanationCalls.push({
        method: response.request().method(),
        url: new URL(url).pathname + new URL(url).search,
        status: response.status(),
      })
    }
  })
  page.on('requestfailed', (request) => {
    const url = new URL(request.url())
    if (url.pathname.endsWith('/explanation') && request.method() === 'POST') {
      explanationCalls.push({ method: request.method(), url: url.pathname + url.search, status: null })
    }
  })
})

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

async function ensureDetails(dialog: Locator) {
  const summary = dialog.getByText(/完整依据（\d+ 项）/)
  const details = dialog.locator('details').filter({ hasText: '完整依据' })
  if (!(await details.evaluate((element) => (element as HTMLDetailsElement).open))) {
    await summary.click()
  }
}

async function completedJob(request: APIRequestContext, id: string) {
  let job: Record<string, unknown> = {}
  await expect.poll(async () => {
    job = await (await request.get(`/api/v1/repository-syncs/${id}`)).json()
    return job.status
  }, { timeout: 120000, intervals: [300, 500, 1000] }).toBe('completed')
  return job
}

test('固定分析生成遮挡、log-odds 与 LIME 解释并刷新重开、切换提交和窄屏核对', async ({ page }, info) => {
  test.setTimeout(240000)
  const flushNetwork = captureNetworkEvidence(page, `multi-method-explanations-${info.project.name}`)
  const created = await page.request.post('/api/v1/repositories', { data: { repositoryUrl: REPOSITORY.replaceAll('\\', '/') } })
  expect(created.ok()).toBe(true)
  const project = await created.json()

  await page.goto(`/#/projects/${project.repositoryId}/analyses`)
  await page.getByRole('button', { name: '分析分支提交', exact: true }).first().click()
  const choices = await (await page.request.get('/api/v1/repository-models')).json()
  const logistic = choices.models.find((model: { method: string; featureSchemaVersion: string }) =>
    model.method === 'logistic-regression-l2-v1' && model.featureSchemaVersion === 'openstack-six-v1')
  expect(logistic).toBeTruthy()
  await chooseModel(page, logistic)
  const posted = page.waitForResponse((response) => response.request().method() === 'POST' && response.url().endsWith('/api/v1/repository-syncs'))
  await page.getByRole('button', { name: '开始分析', exact: true }).click()
  const job = await (await posted).json()
  const record = page.getByRole('article', { name: `分析记录 ${job.syncId}`, exact: true })
  await expect(record.getByRole('button', { name: '更多操作', exact: true })).toBeVisible({ timeout: 120000 })
  const actual = await completedJob(page.request, job.syncId)
  expect(actual.modelId).toBe(logistic.modelId)
  await record.getByRole('button', { name: '更多操作', exact: true }).click()
  await page.getByRole('menuitem', { name: '打开结果', exact: true }).click()

  const first = page.getByRole('button', { name: /^查看 [a-f0-9]{40}$/ }).first()
  await expect(first).toBeVisible()
  const sha = (await first.getAttribute('title'))!
  await first.click()
  const detail = page.getByRole('dialog', { name: '提交详情' })
  await expect(detail).toBeVisible()

  const selector = detail.getByLabel('解释方法')
  await expect(selector).toBeVisible()
  await expect(selector.locator('option')).toHaveCount(3)

  // 显式生成遮挡解释（probability）。
  await selector.selectOption('occlusion-mean-v1')
  await detail.getByRole('button', { name: '生成模型解释' }).click()
  await expect(detail.getByRole('button', { name: '生成模型解释' })).toBeHidden({ timeout: 90000 })
  await ensureDetails(detail)
  await expect(detail.getByRole('columnheader', { name: /带符号贡献（概率变化）/ })).toBeVisible()
  await expect(detail.getByText('解释方法与来源')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/explanation-occlusion-${info.project.name}.png`, fullPage: false })

  // 显式生成逻辑回归 log-odds 解释（logit），不覆盖遮挡解释。
  await selector.selectOption('linear-logodds-v1')
  await page.route((url) => url.pathname.endsWith(`/commits/${sha}/explanation`)
    && url.searchParams.get('method') === 'linear-logodds-v1', async (route) => {
    await route.abort('failed')
  }, { times: 1 })
  await detail.getByRole('button', { name: '生成模型解释' }).click()
  await expect(detail.getByRole('alert')).toBeVisible()
  await detail.getByRole('button', { name: '生成模型解释' }).click()
  await expect(detail.getByRole('button', { name: '生成模型解释' })).toBeHidden({ timeout: 90000 })
  await ensureDetails(detail)
  await expect(detail.getByText(/贡献合计：.*（log-odds）/)).toBeVisible()
  await expect(detail.getByRole('columnheader', { name: /带符号贡献（log-odds 变化）/ })).toBeVisible()

  // LIME 的背景来自训练分区；当前外部模型训练数据未导入时，必须明确不可用，不能伪造局部权重。
  await selector.selectOption('lime-tabular-v1')
  await detail.getByRole('button', { name: '生成模型解释' }).click()
  await expect(detail.getByRole('button', { name: '生成模型解释' })).toBeHidden({ timeout: 90000 })
  await expect(detail.getByText(/训练分区背景/)).toBeVisible()
  await expect(detail.getByRole('button', { name: '重新尝试生成' })).toBeVisible()

  // 两种可用方法并列核对，不求和、不共享排名；LIME 不可用原因单独展示。
  await detail.getByText(/与其他已保存方法核对（\d+）/).click()
  await expect(detail.getByText('多方法并列核对')).toBeVisible()
  await expect(detail.getByText('不同方法单位不同，不求和、不共享排名、不自动选择“最佳解释”。')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/explanation-methods-${info.project.name}.png`, fullPage: false })

  // 切换回遮挡解释，仍能读到已保存结果（不重新生成）。
  const postsBeforeSwitch = explanationCalls.filter((call) => call.method === 'POST' && call.url.includes('/explanation?')).length
  await selector.selectOption('occlusion-mean-v1')
  await ensureDetails(detail)
  await expect(detail.getByRole('columnheader', { name: /带符号贡献（概率变化）/ })).toBeVisible()
  expect(explanationCalls.filter((call) => call.method === 'POST' && call.url.includes('/explanation?')).length).toBe(postsBeforeSwitch)

  // 刷新重开：关闭后重新打开同一提交，保存的解释仍可读。
  await page.keyboard.press('Escape')
  await expect(detail).not.toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: `查看 ${sha}` }).click()
  const reopened = page.getByRole('dialog', { name: '提交详情' })
  await expect(reopened).toBeVisible()
  await expect(reopened.getByLabel('解释方法')).toBeVisible()
  await reopened.getByLabel('解释方法').selectOption('linear-logodds-v1')
  await ensureDetails(reopened)
  await expect(reopened.getByText(/贡献合计：.*（log-odds）/)).toBeVisible()
  await expect(reopened.getByRole('table', { name: /linear-logodds-v1/ }).getByRole('rowheader').first()).toBeVisible()
  expect(explanationCalls.filter((call) => call.method === 'POST')).toHaveLength(postsBeforeSwitch)

  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await expect(reopened.getByRole('columnheader', { name: /log-odds/ })).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/explanation-narrow-${info.project.name}.png`, fullPage: false })

  // 切换提交：另一提交尚未生成解释，不应读到前一提交的结果。
  await page.keyboard.press('Escape')
  const second = page.getByRole('button', { name: /^查看 [a-f0-9]{40}$/ }).nth(1)
  await expect(second).toBeVisible()
  await second.click()
  const other = page.getByRole('dialog', { name: '提交详情' })
  await expect(other).toBeVisible()
  await expect(other.getByText(/尚未生成该方法的模型解释/)).toBeVisible()

  // 原模型停用后，已保存解释仍可读取，且不触发新的生成请求。
  const admin = { username: 'e2e-explain-admin', password: 'explain-admin-pass-2026' }
  const setup = await page.request.post('/api/admin/setup', { data: admin })
  if (setup.status() === 409) expect((await page.request.post('/api/admin/login', { data: admin })).ok()).toBe(true)
  else expect(setup.status()).toBe(201)
  const models = (await (await page.request.get('/api/v1/repository-models')).json()).models
  const originalDefault = models.find((model: { isDefault: boolean }) => model.isDefault)
  const fallback = models.find((model: { method: string }) => model.method === 'decision-tree-v1')
  expect(fallback).toBeTruthy()
  try {
    if (originalDefault?.modelId === logistic.modelId) {
      expect((await page.request.patch(`/api/v1/models/${fallback.modelId}/policy`, { data: { isDefault: true } })).ok()).toBe(true)
    }
    const disabled = await page.request.patch(`/api/v1/models/${logistic.modelId}/policy`, { data: { enabled: false } })
    expect(disabled.ok(), await disabled.text()).toBe(true)
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: `查看 ${sha}` }).click()
    const persisted = page.getByRole('dialog', { name: '提交详情' })
    await expect(persisted).toBeVisible()
    await persisted.getByLabel('解释方法').selectOption('linear-logodds-v1')
    await ensureDetails(persisted)
    await expect(persisted.getByText(/贡献合计：.*（log-odds）/)).toBeVisible()
    expect(explanationCalls.filter((call) => call.method === 'POST')).toHaveLength(postsBeforeSwitch)
  } finally {
    await page.request.patch(`/api/v1/models/${logistic.modelId}/policy`, { data: { enabled: true } })
    if (originalDefault) {
      await page.request.patch(`/api/v1/models/${originalDefault.modelId}/policy`, { data: { isDefault: true } })
    }
  }

  writeFileSync(`${ensureDir(runEvidenceDir)}/explanation-requests.json`, `${JSON.stringify(explanationCalls, null, 2)}\n`, 'utf-8')
  expect(explanationCalls.some((call) => call.method === 'POST' && call.status === 200 && call.url.includes('method=occlusion-mean-v1'))).toBe(true)
  expect(explanationCalls.some((call) => call.method === 'POST' && call.status === 200 && call.url.includes('method=linear-logodds-v1'))).toBe(true)
  expect(explanationCalls.some((call) => call.method === 'POST' && call.status === 200 && call.url.includes('method=lime-tabular-v1'))).toBe(true)
  expect(explanationCalls.some((call) => call.method === 'POST' && call.status === null && call.url.includes('method=linear-logodds-v1'))).toBe(true)
  expect(explanationCalls.some((call) => call.url.includes('/explanation-methods?'))).toBe(true)
  expect(explanationCalls.some((call) => call.url.includes('/explanations?'))).toBe(true)
  expect(await flushNetwork()).toBeGreaterThan(0)
})
