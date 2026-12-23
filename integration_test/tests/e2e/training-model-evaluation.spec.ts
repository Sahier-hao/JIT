// [AI生成]: 1 条
// [AI生成-人工修改]: 0 条
// [手写]: 0 条
// 来源提示词: integration_test/provenance/prompts/integration-delivery.md
// ============================================================================
// 文件导读：训练 -> 登记模型 -> 正式/探索性评估 端到端（E2E）测试
// ----------------------------------------------------------------------------
// 本文件属于四类测试中的「E2E 浏览器测试」，由 Playwright 针对隔离服务运行，
// 覆盖一条完整的主链路：
//   1. 校验可用数据集与分区比例规则（422 / 不可用提示）；
//   2. 在「开始训练」弹窗自定义 65/20/15 比例，训练 2 轮 MLP 并等待完成；
//   3. 验证同参数请求去重、未登记前评估被 409 拒绝、登记到模型库幂等；
//   4. 训练内测试集正式复核 + 桌面/1280/390 三档宽度截图与无横向溢出断言；
//   5. 用训练出的模型创建预测批次（含 legacy 数据集与不存在模型分支）；
//   6. 保存批次在评估页做探索性评估、切换批次与浏览器后退；
//   7. 取消/重试训练任务的状态流转；
//   8. 汇总本机证据 JSON 与网络抓包。
// 依赖：@playwright/test、node:crypto、node:fs 与同目录底层辅助模块。
// 运行方式：通过 integration_test 目录下的 Playwright 配置按项目执行。
// ============================================================================
import { expect, test, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { captureNetworkEvidence } from './support/network-evidence.ts'

// 断言页面没有横向溢出（文档滚动宽度不超过视口宽度），用于响应式回归检查。
async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

// 轮询训练实验详情接口，直到第一个任务的 status 到达期望值。
// 用于等待异步后台任务（取消/重试后的任务）完成状态流转。
async function waitForExperimentStatus(page: Page, experimentId: string, expected: string) {
  await expect.poll(async () => {
    const response = await page.request.get(`/api/v1/user/training-experiments/${experimentId}`)
    if (!response.ok()) return 'missing'
    const tasks = (await response.json()).tasks as Array<{ status: string }>
    return tasks[0]?.status
  }, { timeout: 60_000 }).toBe(expected)
}

// 主链路用例：训练、登记、评估、预测批次与任务取消重试。
test('[AI生成] trains, registers and evaluates exact models through the isolated service', async ({ page }, info) => {
  test.setTimeout(360_000)
  // 本次运行的唯一标识与网络抓包开关。
  const runId = randomUUID()
  await loginOrCreateUser(page)
  const stopNetwork = captureNetworkEvidence(page, 'training-evaluation')

  // 步骤 1：准备数据。列出当前账号可用数据集，定位「有标签」和「旧版」两份夹具数据集。
  const datasetsResponse = await page.request.get('/api/v1/user/datasets?scope=usable')
  expect(datasetsResponse.ok()).toBeTruthy()
  const datasets = (await datasetsResponse.json()).datasets as Array<{
    dataset: string
    version: string
    schema: string
    labelMaturity: { statusCounts: Record<string, number> | null } | null
  }>
  const labeled = datasets.find(item => item.dataset === 'model-evaluation-labeled')
  const legacy = datasets.find(item => item.dataset === 'model-evaluation-legacy')
  expect(labeled).toBeTruthy()
  expect(legacy).toBeTruthy()
  // 有标签数据集必须同时含 positive / unobserved / immature 三类标签成熟度统计。
  expect(labeled!.labelMaturity?.statusCounts).toMatchObject({
    positive: expect.any(Number),
    unobserved: expect.any(Number),
    immature: expect.any(Number),
  })

  // 分区预检分支 1：70+20+20=110% 超过 100%，应返回 422 SPLIT_POLICY_INVALID。
  const invalidPreview = await page.request.get(
    `/api/v1/user/datasets/${encodeURIComponent(labeled!.version)}/split-preview`,
    { params: { train: 70, validation: 20, test: 20 } },
  )
  expect(invalidPreview.status()).toBe(422)
  expect((await invalidPreview.json()).error.code).toBe('SPLIT_POLICY_INVALID')
  // 分区预检分支 2：比例合法（98/1/1）但样本不足，接口 200 且 available=false、
  // reason.code=SPLIT_INVALID。
  const insufficient = await page.request.get(
    `/api/v1/user/datasets/${encodeURIComponent(labeled!.version)}/split-preview`,
    { params: { train: 98, validation: 1, test: 1 } },
  )
  expect(insufficient.ok()).toBeTruthy()
  const insufficientBody = await insufficient.json()
  expect(insufficientBody.available).toBe(false)
  expect(insufficientBody.reason.code).toBe('SPLIT_INVALID')

  // 步骤 2：带数据集参数打开训练页，弹出「开始训练」弹窗，测试自定义比例的交互校验。
  await page.goto(`/#/my-training?datasetVersion=${encodeURIComponent(labeled!.version)}`)
  const dialog = page.getByRole('dialog', { name: '开始训练' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '自定义比例' }).click()
  const testRatio = dialog.getByRole('spinbutton', { name: '测试比例' })
  await testRatio.fill('20')
  // 默认 70/15 再加 20 得 105%：弹窗应提示合计 105% 并禁用开始按钮。
  await expect(dialog.getByRole('alert')).toContainText('合计 105%')
  await expect(dialog.getByRole('button', { name: /开始训练/ })).toBeDisabled()
  // 调整为 65/20/15（合计 100%），预设名显示 temporal-custom-65-20-15。
  await testRatio.fill('15')
  const trainRatio = dialog.getByRole('spinbutton', { name: '训练比例' })
  await trainRatio.fill('65')
  const validationRatio = dialog.getByRole('spinbutton', { name: '验证比例' })
  await validationRatio.fill('20')
  await expect(dialog.getByText(/temporal-custom-65-20-15/)).toBeVisible()

  // 只勾选 MLP 一种方法并把 epochs 改为 2，缩短测试耗时后提交训练。
  const mlp = dialog.getByRole('checkbox', { name: /多层感知机|MLP/ }).first()
  await expect(mlp).toBeEnabled()
  await mlp.check()
  await dialog.locator('summary').filter({ hasText: '参数' }).click()
  const epochs = dialog.getByRole('spinbutton', { name: /多层感知机.*epochs/ })
  await epochs.fill('2')
  await dialog.getByRole('button', { name: '开始训练（1 个方法）' }).click()
  // 提交后跳转到实验详情页，从 hash 路径中提取 experimentId。
  await expect(page).toHaveURL(/#\/my-training\/[^?]+/)
  const experimentId = new URL(page.url()).hash.split('/')[2].split('?')[0]

  // 用完全相同的参数再次发起创建请求：应返回同一个 experimentId（幂等去重）。
  const duplicate = await page.request.post('/api/v1/user/training-experiments', {
    data: {
      datasetVersion: labeled!.version,
      methods: [{ method: 'mlp-v1', params: { epochs: 2 } }],
      splitRatios: { train: 65, validation: 20, test: 15 },
      metricSet: 'metric-set-v2',
    },
  })
  expect(duplicate.ok()).toBeTruthy()
  expect((await duplicate.json()).experimentId).toBe(experimentId)

  // 步骤 3：等待训练完成（损失曲线出现、登记按钮可点）。
  await expect(page.getByText('训练实验')).toBeVisible()
  await expect(page.getByText('损失曲线')).toBeVisible({ timeout: 180_000 })
  const register = page.getByRole('button', { name: '登记到模型库' })
  await expect(register).toBeEnabled({ timeout: 180_000 })
  // 尚未登记到模型库时尝试做阈值评估：应被 409 TASK_NOT_READY 拒绝。
  const unregisteredEvaluation = await page.request.post(
    `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}/comparison/thresholds`,
    { data: { taskIds: [(await (await page.request.get(
      `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}`,
    )).json()).tasks[0].taskId], strategy: 'max-f1' } },
  )
  expect(unregisteredEvaluation.status()).toBe(409)
  expect((await unregisteredEvaluation.json()).error.code).toBe('TASK_NOT_READY')

  // 点击登记：成功后出现「评估本次训练」按钮；核对任务 succeeded、拿到真实 modelId、
  // 且分区预设等于前面自定义的名称。
  await register.click()
  const evaluate = page.getByRole('button', { name: '评估本次训练' })
  await expect(evaluate).toBeVisible({ timeout: 60_000 })
  const experiment = await (await page.request.get(
    `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}`,
  )).json()
  const task = experiment.tasks[0]
  expect(task.status).toBe('succeeded')
  expect(task.modelId).toBeTruthy()
  expect(experiment.splitPreset).toBe('temporal-custom-65-20-15')

  // 重复调用登记接口：幂等成功并返回 already-registered 状态。
  const repeated = await page.request.post(
    `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}/tasks/${encodeURIComponent(task.taskId)}/register`,
  )
  expect(repeated.ok()).toBeTruthy()
  expect((await repeated.json()).status).toBe('already-registered')

  // 步骤 4：进入「评估本次训练」页并点击「在测试集复核」，等待正式复核结果区域出现。
  await evaluate.click()
  await expect(page.getByRole('heading', { name: '评估本次训练' })).toBeVisible()
  await page.getByRole('button', { name: '在测试集复核' }).click()
  const testResult = page.getByRole('region', { name: '测试集正式复核' })
  await expect(testResult).toBeVisible({ timeout: 60_000 })
  await expect(testResult.getByText('正式评估')).toBeVisible()
  await expect(testResult.getByRole('table', { name: '缺陷阈值指标表' })).toBeVisible()
  // 页面需提示 immature 等状态未计入指标，避免用户误读分母。
  await expect(testResult.getByText(/以下状态未进入指标/)).toBeVisible()
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/training-evaluation-1440-${info.project.name}.png`, fullPage: true })

  // 1280x720 常见笔记本分辨率下再次断言无溢出并截图。
  await page.setViewportSize({ width: 1280, height: 720 })
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/training-evaluation-1280-${info.project.name}.png`, fullPage: true })

  // 步骤 5：用刚登记的模型在「有标签」数据集上创建预测批次（201），
  // 批次可评估，且评估结果不含分区（partition=null）、有正样本、immature 被单独排除。
  const predictionResponse = await page.request.post('/api/v1/user/prediction-batches', {
    data: {
      datasetVersion: labeled!.version,
      modelId: task.modelId,
      threshold: .5,
    },
  })
  expect(predictionResponse.status()).toBe(201)
  const prediction = await predictionResponse.json()
  expect(prediction.evaluationEligible).toBe(true)
  const predictionEvaluationResponse = await page.request.get(
    `/api/v1/user/prediction-batches/${encodeURIComponent(prediction.batchId)}/evaluation`,
  )
  expect(predictionEvaluationResponse.ok()).toBeTruthy()
  const predictionEvaluation = await predictionEvaluationResponse.json()
  expect(predictionEvaluation.partition).toBeNull()
  expect(predictionEvaluation.counts.positives).toBeGreaterThan(0)
  const immatureExcluded = predictionEvaluation.labelStatusCounts.immature
  expect(immatureExcluded).toBeGreaterThan(0)

  // 同一模型在 legacy 数据集上也能创建批次，其标签状态统计里应包含 unknown。
  const legacyPrediction = await page.request.post('/api/v1/user/prediction-batches', {
    data: { datasetVersion: legacy!.version, modelId: task.modelId, threshold: .5 },
  })
  expect(legacyPrediction.status()).toBe(201)
  const legacyBatch = await legacyPrediction.json()
  const legacyEvaluationResponse = await page.request.get(
    `/api/v1/user/prediction-batches/${encodeURIComponent(legacyBatch.batchId)}/evaluation`,
  )
  expect(legacyEvaluationResponse.ok()).toBeTruthy()
  const legacyEvaluation = await legacyEvaluationResponse.json()
  expect(Object.keys(legacyEvaluation.labelStatusCounts)).toContain('unknown')

  // 步骤 6：打开已保存批次的探索性评估页，核对标题、模式标签与 immature 提示。
  await page.goto(`/#/model-evaluation?source=prediction&batchId=${encodeURIComponent(prediction.batchId)}`)
  await expect(page.getByRole('heading', { name: '评估预测结果' })).toBeVisible()
  await expect(page.getByText('探索性复核', { exact: true })).toBeVisible()
  await expect(page.getByText(new RegExp(`immature ${immatureExcluded}`))).toBeVisible()
  await expect(page.getByRole('table', { name: '缺陷阈值指标表' })).toBeVisible()

  // 切换批次并验证「快速切换/后退」时不会把旧批次的延迟响应错写到当前页面：
  // 对 legacy 批次请求人为延迟 900ms，切换后立即后退，最终展示的必须是原始批次版本。
  let delayed = false
  await page.route(new RegExp(`/api/v1/user/prediction-batches/${legacyBatch.batchId}`), async route => {
    if (!delayed) {
      delayed = true
      await new Promise(resolve => setTimeout(resolve, 900))
    }
    await route.continue()
  })
  await page.getByLabel('评估预测批次').click()
  await page.getByRole('option', { name: new RegExp(legacy!.dataset) }).click()
  await page.waitForURL(new RegExp(legacyBatch.batchId))
  await page.goBack()
  await expect(page.getByText(labeled!.version, { exact: true }).first()).toBeVisible()
  await expect(page.getByText(legacy!.version)).toHaveCount(0)

  // 使用不存在的 modelId 创建预测批次必须失败（不得静默替换为其它模型）。
  const unavailableModel = await page.request.post('/api/v1/user/prediction-batches', {
    data: {
      datasetVersion: labeled!.version,
      modelId: '11111111-1111-4111-8111-111111111111',
      threshold: .5,
    },
  })
  expect(unavailableModel.ok()).toBeFalsy()

  // 步骤 7：任务生命周期。创建一个 50 轮训练（较慢）后立即取消，验证：
  // 取消后状态变为 cancelled、已取消任务不可登记（409）、重试产生新任务（202）、
  // 再取消新任务，实验仍回到 cancelled。
  const cancellable = await page.request.post('/api/v1/user/training-experiments', {
    data: {
      datasetVersion: labeled!.version,
      methods: [{ method: 'mlp-v1', params: { epochs: 50 } }],
      splitPreset: 'temporal-70-15-15',
      metricSet: 'metric-set-v2',
    },
  })
  expect(cancellable.status()).toBe(202)
  const cancellableView = await cancellable.json()
  const cancellableTask = cancellableView.tasks[0]
  const cancelled = await page.request.post(
    `/api/v1/user/training-tasks/${cancellableTask.taskId}/cancel`,
  )
  expect(cancelled.ok()).toBeTruthy()
  await waitForExperimentStatus(page, cancellableView.experimentId, 'cancelled')
  const cannotRegister = await page.request.post(
    `/api/v1/user/training-experiments/${cancellableView.experimentId}/tasks/${cancellableTask.taskId}/register`,
  )
  expect(cannotRegister.status()).toBe(409)
  const retried = await page.request.post(
    `/api/v1/user/training-tasks/${cancellableTask.taskId}/retry`,
  )
  expect(retried.status()).toBe(202)
  const retriedTask = await retried.json()
  const cancelRetry = await page.request.post(
    `/api/v1/user/training-tasks/${retriedTask.taskId}/cancel`,
  )
  expect(cancelRetry.ok()).toBeTruthy()
  await waitForExperimentStatus(page, cancellableView.experimentId, 'cancelled')

  // 390px 手机宽度下同样无横向溢出并截图。
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/training-evaluation-390-${info.project.name}.png`, fullPage: true })

  // 步骤 8：写出本次运行的证据摘要 JSON（含实验/任务/模型/批次 ID、分区哈希、抓包条目数）。
  const summary = {
    runId,
    networkEntries: await stopNetwork(),
    datasetVersion: labeled!.version,
    legacyDatasetVersion: legacy!.version,
    experimentId,
    taskId: task.taskId,
    modelId: task.modelId,
    predictionBatchId: prediction.batchId,
    legacyPredictionBatchId: legacyBatch.batchId,
    splitPreset: experiment.splitPreset,
    splitMemberSha256: task.splitPolicy.memberSha256,
    evaluationMode: 'formal-training-test',
    predictionMode: 'exploratory-saved-batch',
  }
  writeFileSync(`${ensureDir(runEvidenceDir)}/training-model-evaluation.json`,
    `${JSON.stringify(summary, null, 2)}\n`, 'utf-8')
})
