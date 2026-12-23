// [AI生成]: 1 条
// [AI生成-人工修改]: 0 条
// [手写]: 0 条
// 来源提示词: integration_test/provenance/prompts/integration-delivery.md
// ============================================================================
// 文件导读：引导式训练、IDE 插件页与固定 PR/提交行级证据 端到端（E2E）测试
// ----------------------------------------------------------------------------
// 本文件属于四类测试中的「E2E 浏览器测试」，由 Playwright 针对隔离服务运行：
//   1. 导入小型 CSV 数据集，打开「开始训练」弹窗，检查逻辑回归参数说明、
//      修改 C 值显示「已修改」、恢复默认值，然后取消；
//   2. 访问 IDE 插件页，确认有说明且不提供假的 VSIX 下载链接，390px 无溢出；
//   3. 通过 /__test/context 取固定仓库与同步夹具，找到包含 review.ts 的固定
//      提交，核对 /line-evidence 返回 supported，并在提交详情弹窗查看行级排序；
//   4. 为固定 PR #2 抓取快照，人为延迟 review.ts 的行级证据请求后快速切换到
//      review2.ts，验证页面不会被过期响应覆盖；
//   5. 打开仅含 Python 的 PR #1，确认明确提示语言不在覆盖范围；
//   6. 写出证据 JSON 与网络抓包。
// 依赖：@playwright/test、node:crypto、node:fs 与同目录辅助模块。
// 环境变量 JIT_REGRESSION_API 可覆盖测试辅助接口地址（默认本地回归端口）。
// ============================================================================
import { expect, test, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { captureNetworkEvidence } from './support/network-evidence.ts'

// 受控预览仓库地址（夹具数据，不是真实外网请求目标）。
const preview = 'https://github.com/preview/project'
// 隔离回归服务的 API 地址，可用环境变量覆盖，默认指向本地 18860 端口。
const api = process.env.JIT_REGRESSION_API ?? 'http://127.0.0.1:18860'

// 断言页面无横向溢出。
async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

// 主用例：训练引导、IDE 页、提交与 PR 行级证据。
test('[AI生成] guides training, exposes the IDE page and verifies fixed PR/commit line evidence', async ({ page }, info) => {
  test.setTimeout(300_000)
  const runId = randomUUID()
  await loginOrCreateUser(page)
  const stopNetwork = captureNetworkEvidence(page, 'guided-evidence')

  // Real training method directory -> inline explanation -> restore default.
  // 步骤 1：先上传 1 行 CSV 数据集（openstack-six-v1 结构），再进训练页。
  const csv = 'commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld\n'
    + `${'a'.repeat(40)},1350000000,1,1,1,1,0,1,0\n`
  const imported = await page.request.post('/api/v1/user/datasets/import?dataset=guided-evidence&schema=openstack-six-v1&filename=guided.csv', {
    headers: { 'Content-Type': 'text/csv' }, data: csv,
  })
  expect(imported.ok()).toBeTruthy()
  await page.goto('/#/my-training')
  await page.getByRole('button', { name: '开始训练', exact: true }).click()
  const training = page.getByRole('dialog', { name: '开始训练' })
  const logistic = training.getByRole('checkbox', { name: /逻辑回归/ }).first()
  await expect(logistic).toBeVisible({ timeout: 30_000 })
  await logistic.check()
  // 展开参数区：每个参数应带有通俗说明、默认值与允许范围。
  await training.locator('summary').filter({ hasText: '参数' }).click()
  await expect(training.getByText('值越大限制越弱；先围绕 1 调整。')).toBeVisible()
  await expect(training.getByText('默认 1', { exact: true })).toBeVisible()
  await expect(training.getByText('范围 0.01–100', { exact: true })).toBeVisible()
  // 修改 C 为 2：出现「已修改」标记；点恢复默认后输入框回到 1。
  const cInput = training.getByLabel(/逻辑回归 · L2 C/)
  await cInput.fill('2')
  await expect(training.getByText('已修改')).toBeVisible()
  await training.getByRole('button', { name: /恢复 逻辑回归 · L2 正则强度倒数 C 默认值/ }).click()
  await expect(cInput).toHaveValue('1')
  await training.getByRole('button', { name: '取消', exact: true }).click()

  // IDE guide is a stable workspace route and has no fake download.
  // 步骤 2：IDE 插件页应为稳定路由，明示不提供 VSIX 下载，页面中也不存在下载链接。
  await page.goto('/#/plugins/vscode')
  await expect(page.getByRole('heading', { name: 'IDE 插件', exact: true })).toBeVisible()
  await expect(page.getByText('本页不提供稳定 VSIX 下载。请从本地构建产物或已核对的 CI artifact 安装，并确认包版本与当前交付一致。')).toBeVisible()
  await expect(page.getByRole('link', { name: /下载/ })).toHaveCount(0)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/ide-plugin-guide-${info.project.name}.png`, fullPage: false })
  await page.reload()
  await expect(page.getByRole('heading', { name: 'IDE 插件', exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)

  // Seed a real branch analysis and open the fixed commit that introduced TypeScript.
  // 步骤 3：从测试辅助接口取预置的仓库/同步夹具，在提交列表中找含 review.ts 的固定提交。
  const fixture = await (await page.request.get(`${api}/__test/context`)).json()
  const project = { repositoryId: fixture.repositoryId }
  const job = { syncId: fixture.branchSyncId }
  const pageCommits = await (await page.request.get(`/api/v1/repositories/${project.repositoryId}/commits`, {
    params: { viewSyncId: job.syncId, limit: 200, sort: 'time' },
  })).json()
  let commit: { commitId: string; filePaths: string[] } | null = null
  for (const item of pageCommits.commits) {
    const detail = await (await page.request.get(`/api/v1/repositories/${project.repositoryId}/commits/${item.commitId}`, {
      params: { viewSyncId: job.syncId },
    })).json()
    if (detail.filePaths?.includes('review.ts')) {
      commit = detail
      break
    }
  }
  expect(commit).toBeTruthy()
  // 该固定提交的 review.ts 行级证据应可用（status=supported）。
  const commitEvidence = await page.request.get(
    `/api/v1/repositories/${project.repositoryId}/commits/${commit!.commitId}/line-evidence`,
    { params: { viewSyncId: job.syncId, path: 'review.ts' } },
  )
  expect(commitEvidence.ok()).toBeTruthy()
  expect((await commitEvidence.json()).status).toBe('supported')

  // 以桌面宽度打开提交详情弹窗，展开「行级研究证据」并选择 review.ts，
  // 核对排序标题、名次提示与「不是缺陷概率」免责文案。
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/#/projects/${project.repositoryId}/analyses/${job.syncId}/commits/${commit!.commitId}`)
  const detail = page.getByRole('dialog', { name: '提交详情' })
  await expect(detail).toBeVisible()
  await detail.locator('summary').filter({ hasText: '行级研究证据' }).click()
  await detail.getByLabel('文件').selectOption('review.ts')
  await expect(detail.getByRole('heading', { name: '行级研究排序' })).toBeVisible()
  await expect(detail.getByText(/第 \d+ \/ \d+ 位/)).toBeVisible()
  await expect(detail.getByText(/不是缺陷概率，也不改变提交风险/)).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/commit-line-evidence-${info.project.name}.png`, fullPage: false })
  await page.keyboard.press('Escape')

  // A second real fixed PR contains TypeScript; delay one response before reaching the service.
  // 步骤 4：对含 TypeScript 的固定 PR #2 抓取预览快照并打开预览页。
  const pr2 = await page.request.post('/api/v1/review-sources', { data: { url: `${preview}/pull/2` } })
  expect(pr2.ok()).toBeTruthy()
  const source2 = (await pr2.json()).snapshot
  await page.goto(`/#/reviews/preview/project/2?snapshotId=${source2.snapshotId}&mode=preview`)
  await expect(page.getByRole('heading', { name: /TypeScript 行级证据/ })).toBeVisible()
  // 对 review.ts 的第一次行级证据请求延迟 900ms，再切换到 review2.ts 发起第二次请求，
  // 断言最终页面显示 review2.ts 的结果（过期响应不得回写覆盖当前文件）。
  let delayed = false
  await page.route(/\/line-evidence\?/, async route => {
    const url = new URL(route.request().url())
    if (!delayed && url.searchParams.get('path') === 'review.ts') {
      delayed = true
      await new Promise(resolve => setTimeout(resolve, 900))
    }
    await route.continue()
  })
  await page.getByLabel('预览文件').selectOption('review.ts')
  const requestForFirst = page.waitForRequest(request => request.url().includes('/line-evidence?')
    && new URL(request.url()).searchParams.get('path') === 'review.ts')
  await page.getByRole('button', { name: '行级排序', exact: true }).click()
  await requestForFirst
  await page.getByLabel('预览文件').selectOption('review2.ts')
  await page.getByRole('button', { name: '行级排序', exact: true }).click()
  await expect(page.getByText('当前文件：')).toContainText('review2.ts')
  await expect(page.getByRole('heading', { name: '行级研究排序' })).toBeVisible()
  await expect(page.getByText(/不是缺陷概率，也不改变提交风险/)).toBeVisible()
  await expect(page.getByText('当前文件：')).not.toContainText('review.ts')
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/pr-line-evidence-${info.project.name}.png`, fullPage: false })

  // The Python PR remains an explicit unsupported-language result.
  // 步骤 5：仅含 Python 的 PR #1 打开 review.py 时应明确提示语言不在覆盖范围。
  const pr1 = await page.request.post('/api/v1/review-sources', { data: { url: `${preview}/pull/1` } })
  expect(pr1.ok()).toBeTruthy()
  const source1 = (await pr1.json()).snapshot
  await page.goto(`/#/reviews/preview/project/1?snapshotId=${source1.snapshotId}&mode=preview`)
  await page.getByLabel('预览文件').selectOption('review.py')
  await page.getByRole('button', { name: '行级排序', exact: true }).click()
  await expect(page.getByText(/当前文件语言不在行级研究模型覆盖范围/)).toBeVisible()

  // 步骤 6：手机宽度下无溢出，写出本次运行的证据摘要 JSON。
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  const summary = {
    runId,
    networkEntries: await stopNetwork(),
    projectId: project.repositoryId,
    fixedCommitId: commit!.commitId,
    fixedPrSnapshotId: source2.snapshotId,
    unsupportedPrSnapshotId: source1.snapshotId,
    reportVersion: 'jit-commit-analysis-v1',
  }
  writeFileSync(`${ensureDir(runEvidenceDir)}/guided-model-review-evidence.json`,
    `${JSON.stringify(summary, null, 2)}\n`, 'utf-8')
})
