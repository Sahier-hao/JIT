// 功能验收：用户登录 → 数据上传 → 选择真实兼容模型 → 单条/批量预测 → 查看结果 → 导出。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
// 覆盖用例：AC-F-01 登录/注册/错误密码恢复、AC-F-02 数据导入与无效表头恢复、
//   AC-F-03 选真实兼容模型批量预测、AC-F-04 单条与批量同分、AC-F-05 刷新与历史重开、
//   AC-F-06 导出 CSV 对账、AC-F-07 无标签 CSV 与缺字段恢复、AC-F-08 非默认模型身份不被替换。
// 运行前提：由 run_acceptance.mjs 启动隔离后端（默认 4284）与 vite preview 前端（默认 4283），
//   后端已恢复内置模型并导入冻结 v2 数据集；本文件 serial 用例共享模块级上下文。
// 工具依赖：Playwright 1.64.0（@playwright/test 的 page.request 用于 API 对账）。
// 运行方式（仓库根目录）：
//   node acceptance_test/scripts/run_acceptance.mjs --skip-build --only "AC-F-0"
import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  DOWNLOADS, USER_NEW, chooseModelByName, ensureImportedDataset,
  firstResultRow, login, logout, myDatasets, noOverflow, predictionModels,
  shot, writeJson,
} from './support.ts'
import { importCsv, invalidHeaderCsv, missingColumnUnlabeledCsv, sha256, unlabeledCsv } from './fixtures.ts'

test.describe.configure({ mode: 'serial' })

// 批量预测接口返回结构（验收用到的字段）：批次、模式、数据集、模型身份、计数、阈值与逐条结果。
type BatchResponse = {
  batchId: string
  mode: string
  datasetVersion: string | null
  dataset: string
  model: { modelId: string; name: string; method: string; runId: string; featureSchemaVersion: string }
  counts: { records: number; labeledAvailable: number; unavailable: number }
  threshold: number
  evaluationEligible: boolean
  records: { recordId: string; risk: number; label: number | null; labelStatus: string }[]
  partition: string | null
  splitPreset: string | null
  memberSha256: string | null
}

// 最小 CSV 解析器：支持双引号包裹、字段内逗号与换行、双引号转义与 CRLF，用于解析导出的 CSV。
function parseCsv(text: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index]
    if (quoted) {
      if (char === '"' && text[index + 1] === '"') {
        cell += '"'
        index += 1
      } else if (char === '"') {
        quoted = false
      } else {
        cell += char
      }
    } else if (char === '"') {
      quoted = true
    } else if (char === ',') {
      row.push(cell)
      cell = ''
    } else if (char === '\n') {
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
    } else if (char !== '\r') {
      cell += char
    }
  }
  if (cell.length || row.length) {
    row.push(cell)
    rows.push(row)
  }
  return rows
}

// 通过 API 读取某批次前 100 条预测明细并断言请求成功。
async function batchDetail(page: Page, batchId: string) {
  const response = await page.request.get(`/api/v1/user/prediction-batches/${batchId}?limit=100&offset=0`)
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as BatchResponse
}

// 在浏览器打开某批次的预测结果页，断言结果表格可见。
async function openBatch(page: Page, batchId: string) {
  await page.goto(`/#/my-predictions/${batchId}`)
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
}

// 本文件 serial 用例共享的上下文：导入的数据集版本、批量预测批次 ID 与所选模型名。
let importedVersion = ''
let batchId = ''
let batchModel = ''

// 保证后续用例有可用批次：必要时先导入固定 CSV，再找已有同数据集批次，
// 没有就用逻辑回归模型通过 API 创建一个（阈值 0.50）。
async function ensureBatchContext(page: Page) {
  if (!importedVersion) {
    importedVersion = (await ensureImportedDataset(page, importCsv())).version
  }
  if (batchId) return
  // 已有批次 ID 直接返回；否则先查已有同数据集版本的批量批次，存在则复用。
  const response = await page.request.get('/api/v1/user/prediction-batches?limit=50')
  expect(response.ok()).toBeTruthy()
  const items = (await response.json()).batches as Array<{
    batchId: string; dataset: string; mode: string; model: { name: string }; datasetVersion?: string
  }>
  const existing = items.find(item => item.mode === 'batch' && item.dataset.includes('acceptance-import')
    && item.datasetVersion === importedVersion)
  if (existing) {
    batchId = existing.batchId
    batchModel = existing.model.name
    return
  }
  const models = await predictionModels(page, importedVersion)
  const model = models.find(item => item.method === 'logistic-regression-l2-v1')!
  const created = await page.request.post('/api/v1/user/prediction-batches', {
    data: { datasetVersion: importedVersion, modelId: model.modelId, threshold: 0.5 },
  })
  expect(created.status()).toBe(201)
  const body = await created.json()
  batchId = body.batchId
  batchModel = body.model.name
}

test('AC-F-01 [AI生成] 新用户注册、退出、密码错误提示与重新登录', async ({ page }) => {
  await page.goto('/#/login?role=user')
  // 步骤 1：匿名访问用户登录页并截图。
  await expect(page.getByRole('heading', { name: '登录工作区' })).toBeVisible()
  await shot(page, 'AC-F-01-01-login')

  // 步骤 2：切换到注册，用全新账户注册后自动进入项目页。
  await page.getByRole('button', { name: '还没有账户？注册一个' }).click()
  await page.getByLabel('用户账户名').fill(USER_NEW.username)
  await page.getByLabel('用户密码').fill(USER_NEW.password)
  await page.getByRole('button', { name: '注册并进入' }).click()
  await expect(page).toHaveURL(/#\/projects/)
  await expect(page.getByRole('heading', { name: '项目', exact: true })).toBeVisible()
  await shot(page, 'AC-F-01-02-registered')

  // 步骤 3：退出登录，再用错误密码登录，断言出现非空错误提示（alert）并截图。
  await logout(page, USER_NEW.username)
  await page.goto('/#/login?role=user')
  await page.getByLabel('用户账户名').fill(USER_NEW.username)
  await page.getByLabel('用户密码').fill('wrong-password-2026')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toBeVisible()
  const message = (await alert.innerText()).trim()
  expect(message.length).toBeGreaterThan(0)
  await shot(page, 'AC-F-01-03-wrong-password', false)

  // 步骤 4：改回正确密码重新登录成功，并写出 login.json 证据。
  await page.getByLabel('用户账户名').fill(USER_NEW.username)
  await page.getByLabel('用户密码').fill(USER_NEW.password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/#\/projects/)
  writeJson('functional/login.json', {
    username: USER_NEW.username,
    wrongPasswordMessage: message,
    recovered: true,
  })
})

test('AC-F-02 [AI生成] 数据导入：无效表头提示、更换文件后成功、排除原因可核对', async ({ page }) => {
  await login(page)
  await page.goto('/#/my-data')
  // 步骤 1：先上传表头错误的 CSV，断言提示包含“表头”并截图，然后取消对话框。
  await page.getByRole('button', { name: '导入数据集' }).click()
  const dialog = page.getByRole('dialog', { name: '导入数据集' })
  await dialog.getByLabel('数据文件').setInputFiles({
    name: 'broken.csv', mimeType: 'text/csv', buffer: invalidHeaderCsv(),
  })
  const invalid = dialog.getByRole('alert')
  await expect(invalid).toBeVisible()
  const invalidMessage = (await invalid.innerText()).trim()
  expect(invalidMessage).toContain('表头')
  await shot(page, 'AC-F-02-01-invalid-header', false)
  await dialog.getByRole('button', { name: '取消' }).click()

  // 步骤 2：上传固定的 9 行六字段 CSV，经真实界面完成导入并记住版本号。
  const csv = importCsv()
  const imported = await ensureImportedDataset(page, csv)
  importedVersion = imported.version
  await expect(page.locator('[data-scroll-region="dataset-detail"]')).toContainText('纳入行数')
  await shot(page, 'AC-F-02-02-dataset-detail')

  // 步骤 3：核对质量统计：9 行原始、6 行纳入、3 个正例，三条排除规则各排除 1 行；
  // 文件 SHA-256 与上传内容一致且归属本人。
  const datasets = await myDatasets(page)
  const found = datasets.find(item => item.version === importedVersion)
  expect(found).toBeTruthy()
  expect(found!.quality.rawRows).toBe(9)
  expect(found!.quality.includedRows).toBe(6)
  expect(found!.quality.positiveLabels).toBe(3)
  expect(found!.quality.excluded.noAddedLines).toBe(1)
  expect(found!.quality.excluded.tooMuchChurn).toBe(1)
  expect(found!.quality.excluded.tooManyFiles).toBe(1)
  expect(found!.file.sha256).toBe(sha256(csv))
  expect(found!.mine).toBe(true)
  writeJson('functional/import-dataset.json', {
    invalidMessage,
    dataset: found,
    uploadedSha256: sha256(csv),
  })
})

test('AC-F-03 [AI生成] 选择真实兼容模型执行批量预测，请求与结果模型一致', async ({ page }) => {
  await login(page)
  if (!importedVersion) {
    const imported = await ensureImportedDataset(page, importCsv())
    importedVersion = imported.version
  }
  const models = await predictionModels(page, importedVersion)
  const model = models.find(item => item.method === 'logistic-regression-l2-v1')
  // 选出内置逻辑回归模型（不是默认 MLP），记录名称用于界面选择。
  expect(model).toBeTruthy()
  batchModel = model!.name

  // 步骤 1：打开批量预测页，等待提交按钮可用并在下拉中选择该模型。
  await page.goto(`/#/my-predictions?datasetVersion=${encodeURIComponent(importedVersion)}`)
  const submit = page.getByRole('button', { name: '开始批量预测' })
  await expect(submit).toBeEnabled({ timeout: 30_000 })
  await chooseModelByName(page, model!.name)

  // 步骤 2：拦截 POST /api/v1/user/prediction-batches，核对请求体与响应中的
  // modelId/runId 都是所选模型、数据集版本一致、记录数为 6。
  const responsePromise = page.waitForResponse(response =>
    response.request().method() === 'POST' && response.url().endsWith('/api/v1/user/prediction-batches'))
  await submit.click()
  const response = await responsePromise
  expect(response.status()).toBe(201)
  const requestPayload = JSON.parse(response.request().postData() ?? '{}')
  const body = (await response.json()) as BatchResponse
  expect(requestPayload.modelId).toBe(model!.modelId)
  expect(body.model.modelId).toBe(model!.modelId)
  expect(body.model.runId).toBe(model!.runId ?? model!.artifactRunId)
  expect(body.datasetVersion).toBe(importedVersion)
  expect(body.counts.records).toBe(6)
  expect(body.mode).toBe('batch')

  // 步骤 3：断言界面跳到批次详情页，显示数据集标题与模型名；
  // 结果表首行为 40 位提交哈希、分数为 1 位整数 + 4 位小数。
  await expect(page).toHaveURL(new RegExp(`#/my-predictions/${body.batchId}`))
  await expect(page.getByRole('heading', { name: body.dataset, exact: true })).toBeVisible()
  await expect(page.getByText(model!.name, { exact: true }).first()).toBeVisible()
  const row = firstResultRow(page)
  const batchRecord = (await row.locator('td').nth(0).innerText()).trim()
  const batchScore = (await row.locator('td').nth(1).innerText()).trim()
  expect(batchRecord).toHaveLength(40)
  expect(batchScore).toMatch(/^\d\.\d{4}$/)
  await noOverflow(page)
  await shot(page, 'AC-F-03-01-batch-result')
  batchId = body.batchId
  writeJson('functional/prediction-batch.json', {
    requestPayload,
    response: {
      batchId: body.batchId,
      mode: body.mode,
      datasetVersion: body.datasetVersion,
      dataset: body.dataset,
      model: body.model,
      counts: body.counts,
      threshold: body.threshold,
    },
    selectedModel: model,
    firstRow: { recordId: batchRecord, score: batchScore },
  })
})

test('AC-F-04 [AI生成] 单条预测与批量预测同一记录分数一致', async ({ page }) => {
  await login(page)
  await ensureBatchContext(page)
  const detail = await batchDetail(page, batchId)
  // 步骤 1：取批次第一条记录的 recordId 与风险分作为基准。
  const record = detail.records[0]
  // 步骤 2：切到“单条预测”页签，选择同一模型，搜索并选用该记录。
  await page.goto(`/#/my-predictions?datasetVersion=${encodeURIComponent(importedVersion)}`)
  await page.getByRole('tab', { name: '单条预测' }).click()
  await chooseModelByName(page, batchModel)
  await page.getByLabel('搜索数据行').fill(record.recordId)
  const searched = page.waitForResponse(response =>
    response.url().includes('/api/v1/user/prediction-samples') && response.url().includes('search='))
  await page.getByRole('button', { name: '搜索' }).click()
  await searched
  const samples = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '提交', exact: true }),
  }).first()
  await expect(samples.locator('tbody tr')).toHaveCount(1)
  // 搜索结果应只命中 1 行，点击“选用”后点击“开始单条预测”。
  await samples.locator('tbody tr').first().getByRole('button', { name: '选用' }).click()
  await page.getByRole('button', { name: '开始单条预测' }).click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  // 步骤 3：断言单条结果页的 recordId 相同、分数保留 4 位小数后与批量结果一致，并显示“单条预测”标识。
  const row = firstResultRow(page)
  const single = {
    recordId: (await row.locator('td').nth(0).innerText()).trim(),
    score: (await row.locator('td').nth(1).innerText()).trim(),
  }
  expect(single.recordId).toBe(record.recordId)
  expect(single.score).toBe(record.risk.toFixed(4))
  await expect(page.getByText('单条预测', { exact: true })).toBeVisible()
  await shot(page, 'AC-F-04-01-single-result')
  writeJson('functional/single-prediction.json', {
    recordId: single.recordId,
    batchScore: record.risk,
    singleScore: single.score,
  })
})

test('AC-F-05 [AI生成] 刷新与历史记录重开批次，不重新推理', async ({ page }) => {
  await login(page)
  await ensureBatchContext(page)
  await openBatch(page, batchId)
  // 步骤 1：记录当前首行分数，并监听后续是否再发出批量预测 POST 请求。
  const before = await firstResultRow(page).locator('td').nth(1).innerText()
  let posts = 0
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/api/v1/user/prediction-batches')) posts += 1
  })
  // 步骤 2：刷新页面，断言表格重新可见、首行分数不变且没有重新推理（posts = 0）。
  await page.reload()
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
  const after = await firstResultRow(page).locator('td').nth(1).innerText()
  expect(after).toBe(before)
  expect(posts).toBe(0)
  await shot(page, 'AC-F-05-01-refreshed')

  // 步骤 3：回到缺陷预测首页，从“预测记录”侧栏历史中点击该批次（按数据集名 + “批量”筛选），
  // 断言能重开到同一批次。
  await page.goto('/#/my-predictions')
  const history = page.getByRole('complementary').filter({
    has: page.getByRole('heading', { name: '预测记录' }),
  })
  const item = history.getByRole('button')
    .filter({ hasText: (await batchDetail(page, batchId)).dataset })
    .filter({ hasText: '批量' })
    .first()
  await item.click()
  await expect(page).toHaveURL(new RegExp(`#/my-predictions/${batchId}`))
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
  writeJson('functional/reopen.json', { before, after, postsOnReload: posts, reopenedFromHistory: true })
})

test('AC-F-06 [AI生成] 导出 CSV 并核对行数、分数精度与分类', async ({ page }) => {
  await login(page)
  await ensureBatchContext(page)
  const detail = await batchDetail(page, batchId)
  await openBatch(page, batchId)
  // 步骤 1：在批次页点击“导出 CSV”并保存下载文件。
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: /导出 CSV/ }).click(),
  ])
  const target = join(DOWNLOADS, `AC-F-06-${batchId}.csv`)
  await download.saveAs(target)
  const rows = parseCsv(readFileSync(target, 'utf8').replace(/^﻿/, ''))
  // 步骤 2：去掉 UTF-8 BOM 后解析 CSV，应为表头 + 6 条记录（共 7 行），因此断言 7 行。
  expect(rows.length).toBe(7)
  const header = rows[0]
  // 步骤 3：核对表头包含 recordId、提交级预测分数、阈值分类、真实标签/标签可用性与 6 个入模特征列。
  for (const name of ['recordId', '提交级预测分数', '当前阈值分类', '真实标签', '标签可用性',
    'ns', 'nd', 'nf', 'ent', 'la', 'ld']) {
    expect(header).toContain(name)
  }
  // 步骤 4：逐行与 API 明细对照：recordId 存在、分数 4 位精度一致、分类文案与“分数 >= 阈值”一致，
  // 且行数等于 API 记录数。
  const byId = new Map(detail.records.map(record => [record.recordId, record]))
  let maxDiff = 0
  for (const row of rows.slice(1)) {
    const record = byId.get(row[0])
    expect(record).toBeTruthy()
    const exported = Number(row[1])
    maxDiff = Math.max(maxDiff, Math.abs(exported - record!.risk))
    expect(exported.toFixed(4)).toBe(record!.risk.toFixed(4))
    expect(row[2]).toBe(record!.risk >= detail.threshold ? '达到阈值（模型估计，不是已确认缺陷）' : '未达到阈值')
  }
  expect(rows.length - 1).toBe(detail.counts.records)
  writeJson('functional/export.json', {
    filename: download.suggestedFilename(),
    rows: rows.length - 1,
    maxAbsDiff: maxDiff,
    header,
  })
})

test('AC-F-07 [AI生成] 无标签 CSV：缺字段提示，更换文件后成功且不伪造标签', async ({ page }) => {
  await login(page)
  if (!importedVersion) importedVersion = (await ensureImportedDataset(page, importCsv())).version
  const models = await predictionModels(page, importedVersion)
  const model = models.find(item => item.method === 'logistic-regression-l2-v1')!
  await page.goto('/#/my-predictions')
  // 步骤 1：批量来源切到 CSV，并选择逻辑回归模型。
  await page.getByLabel('批量来源').selectOption('csv')
  await chooseModelByName(page, model.name)
  // 步骤 2：先上传缺少入模字段的 CSV，断言出现“缺少入模字段”提示并截图。
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'missing-column.csv', mimeType: 'text/csv', buffer: missingColumnUnlabeledCsv(),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('缺少入模字段')
  const message = (await alert.innerText()).trim()
  await shot(page, 'AC-F-07-01-missing-column', false)
  // 步骤 3：换成 2 行无标签 CSV 后预测成功：跳到批次页，提示所有记录均无可用真实标签，
  // 没有“去评估”按钮，结果表 2 行。
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'unlabeled.csv', mimeType: 'text/csv', buffer: unlabeledCsv(),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByText(/所有记录均无可用真实标签/)).toBeVisible()
  await expect(page.getByRole('button', { name: '去评估' })).toHaveCount(0)
  await expect(page.getByText(/无标签/).first()).toBeVisible()
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first().locator('tbody tr')).toHaveCount(2)
  await noOverflow(page)
  await shot(page, 'AC-F-07-02-unlabeled-result')
  writeJson('functional/unlabeled.json', { missingColumnMessage: message, rows: 2, evaluationOffered: false })
})

test('AC-F-08 [AI生成] 非默认模型选择贯穿请求、结果与重开，不静默替换', async ({ page }) => {
  await login(page)
  if (!importedVersion) importedVersion = (await ensureImportedDataset(page, importCsv())).version
  const models = await predictionModels(page, importedVersion)
  // 步骤 1：选择非默认的决策树模型（不同 method），提交批量预测。
  const model = models.find(item => item.method === 'decision-tree-v1')
  expect(model).toBeTruthy()
  await page.goto(`/#/my-predictions?datasetVersion=${encodeURIComponent(importedVersion)}`)
  const submit = page.getByRole('button', { name: '开始批量预测' })
  await expect(submit).toBeEnabled({ timeout: 30_000 })
  await chooseModelByName(page, model!.name)
  // 步骤 2：核对请求体与响应都保持该模型的 modelId/runId，界面显示模型名与运行短哈希（前 12 位）。
  const responsePromise = page.waitForResponse(response =>
    response.request().method() === 'POST' && response.url().endsWith('/api/v1/user/prediction-batches'))
  await submit.click()
  const response = await responsePromise
  const payload = JSON.parse(response.request().postData() ?? '{}')
  const body = (await response.json()) as BatchResponse
  expect(payload.modelId).toBe(model!.modelId)
  expect(body.model.modelId).toBe(model!.modelId)
  expect(body.model.runId).toBe(model!.runId ?? model!.artifactRunId)
  const runPrefix = (body.model.runId ?? '').slice(0, 12)
  await expect(page.getByText(model!.name, { exact: true }).first()).toBeVisible()
  await expect(page.getByText(new RegExp(`运行\\s*${runPrefix}`))).toBeVisible()
  // 步骤 3：刷新重开该批次后模型名仍为所选模型，证明没有静默回退到默认模型。
  await openBatch(page, body.batchId)
  await expect(page.getByText(model!.name, { exact: true }).first()).toBeVisible()
  writeJson('functional/model-identity.json', {
    selected: { modelId: model!.modelId, name: model!.name, runId: model!.runId },
    requestModelId: payload.modelId,
    responseModel: body.model,
    runPrefixVisible: runPrefix,
    reopened: true,
  })
})
