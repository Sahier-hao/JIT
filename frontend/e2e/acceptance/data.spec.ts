// 数据验收：上传、预处理、预测、保存与导出的全链路对账，以及跨账号隔离。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
// 覆盖用例：AC-D-01 上传行数/标签/排除原因/哈希对账、AC-D-02 界面/API/导出逐条一致、
//   AC-D-03 冻结测试分区与评估计数固化（1358 条、混淆矩阵 231/128/759/240）、
//   AC-D-04 两个账户的数据版本与预测批次相互隔离。
// 运行前提：由 run_acceptance.mjs 启动隔离后端（含恢复的内置模型与冻结 v2 数据集）与前端预览；
//   下载文件保存在 acceptance_test/execution_records/downloads。
// 工具依赖：Playwright 1.64.0（page.request 用于 API 对账）。
// 运行方式（仓库根目录）：
//   node acceptance_test/scripts/run_acceptance.mjs --skip-build --only "AC-D-"
import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  DOWNLOADS, USER_A, USER_B, ensureAccount, ensureImportedDataset, login,
  myDatasets, noOverflow, predictionModels, shot, writeJson,
} from './support.ts'
import { importCsv } from './fixtures.ts'

test.describe.configure({ mode: 'serial' })

const V2_DATASET = 'jit-current-v2-pooled-2022-01-01_2024-12-25'
const V2_MEMBER = '4147c2233df307f9a5e9fcb80ab68a14bf07b0ce41739edaab2fa627ade4d692'
// 冻结 v2 数据集版本号与测试分区成员哈希（1358 条测试样本），与验收方案和 AC-M-01 指标复算保持一致。

// 批次明细接口返回结构（验收用到的字段）：数据集、分区/分层预设/成员哈希、模型身份、计数与逐条预测。
type Detail = {
  batchId: string
  mode: string
  dataset: string
  datasetVersion: string
  partition: string | null
  splitPreset: string | null
  memberSha256: string | null
  model: { modelId: string; name: string; runId: string; method: string; featureSchemaVersion: string }
  counts: { records: number; labeledAvailable: number; unavailable: number }
  threshold: number
  records: { recordId: string; risk: number; label: number | null; labelStatus: string }[]
}

// 评估接口返回结构：分区信息、可用标签计数、混淆矩阵与 Precision/Recall/F1。
type Evaluation = {
  batchId: string
  model: { modelId: string; runId: string }
  datasetVersion: string
  partition: string | null
  splitPreset: string | null
  memberSha256: string | null
  threshold: number
  counts: { records: number; labeledAvailable: number; unavailable: number }
  confusion: { tp: number; fp: number; tn: number; fn: number }
  precision: number | null
  recall: number | null
  f1: number | null
  labelStatusCounts: Record<string, number>
}

// 最小 CSV 解析器：支持双引号包裹、字段内逗号与换行、双引号转义与 CRLF，用于解析导出文件。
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

// 查询最近 50 个批次，按数据集名与模式过滤，取 createdAt 最新的一条（ISO 时间字符串倒序）。
async function latestBatch(page: Page, namePart: string, mode = 'batch') {
  const response = await page.request.get('/api/v1/user/prediction-batches?limit=50')
  expect(response.ok()).toBeTruthy()
  const items = (await response.json()).batches as {
    batchId: string; dataset: string; mode: string; createdAt: string
  }[]
  return items.filter(item => item.dataset.includes(namePart) && item.mode === mode)
    .sort((left, right) => right.createdAt.localeCompare(left.createdAt))[0] ?? null
}

// 读取批次前 100 条明细并断言请求成功。
async function detail(page: Page, batchId: string) {
  const response = await page.request.get(`/api/v1/user/prediction-batches/${batchId}?limit=100&offset=0`)
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as Detail
}

// 打开批次详情页并等待结果表格可见。
async function openBatch(page: Page, batchId: string) {
  await page.goto(`/#/my-predictions/${batchId}`)
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
}

test('AC-D-01 [AI生成] 上传数据行数、标签、排除原因与文件哈希对账', async ({ page }) => {
  await login(page)
  const dataset = await ensureImportedDataset(page, importCsv())
  // 步骤 1：从数据行接口读取原始表格：应为 9 行、含 bugcount 与 commit_id 列，原始正例 4 行。
  const rowsResponse = await page.request.get(
    `/api/v1/user/datasets/${encodeURIComponent(dataset.version)}/rows?limit=50`,
  )
  expect(rowsResponse.ok()).toBeTruthy()
  const table = await rowsResponse.json() as {
    columns: string[]
    rows: string[][]
    total: number
  }
  expect(table.total).toBe(9)
  expect(table.columns).toContain('bugcount')
  expect(table.columns).toContain('commit_id')
  const labelIndex = table.columns.indexOf('bugcount')
  const rawPositive = table.rows.filter(row => row[labelIndex] === '1').length
  expect(rawPositive).toBe(4)
  // 步骤 2：核对质量统计：原始 9 行、纳入 6 行、正例 3 行（清洗排除无新增行后），三条排除规则各 1 行。
  expect(dataset.quality.rawRows).toBe(9)
  expect(dataset.quality.includedRows).toBe(6)
  expect(dataset.quality.positiveLabels).toBe(3)
  expect(dataset.quality.excluded).toMatchObject({
    noAddedLines: 1,
    tooMuchChurn: 1,
    tooManyFiles: 1,
  })

  // 步骤 3：在“我的数据”详情页核对界面显示与接口一致（纳入行数 6、正例 3、原始行数 9），截图并写对账证据。
  await page.goto('/#/my-data')
  const region = page.locator('[data-scroll-region="dataset-detail"]')
  await expect(region).toContainText('纳入行数')
  const included = page.locator('dt', { hasText: '纳入行数' }).locator('..')
  const positives = page.locator('dt', { hasText: '正例' }).locator('..')
  const raw = page.locator('dt', { hasText: '原始行数' }).locator('..')
  await expect(included.locator('strong')).toHaveText('6')
  await expect(positives.locator('strong')).toHaveText('3')
  await expect(raw.locator('strong')).toHaveText('9')
  await shot(page, 'AC-D-01-01-dataset-reconciliation')
  writeJson('data/upload-reconciliation.json', {
    dataset: dataset.version,
    rawRows: table.total,
    rawPositive,
    includedRows: dataset.quality.includedRows,
    positiveLabels: dataset.quality.positiveLabels,
    excluded: dataset.quality.excluded,
    fileSha256: dataset.file.sha256,
  })
})

test('AC-D-02 [AI生成] 同批次界面、API 与导出文件逐条一致', async ({ page }) => {
  await login(page)
  const dataset = await ensureImportedDataset(page, importCsv())
  // 步骤 1：复用最近一个 acceptance-import 批量批次；没有就用逻辑回归模型通过 API 创建一个。
  let batch = await latestBatch(page, 'acceptance-import')
  if (!batch) {
    const models = await predictionModels(page, dataset.version)
    const model = models.find(item => item.method === 'logistic-regression-l2-v1')!
    const created = await page.request.post('/api/v1/user/prediction-batches', {
      data: { datasetVersion: dataset.version, modelId: model.modelId, threshold: 0.5 },
    })
    expect(created.status()).toBe(201)
    const body = await created.json()
    batch = { batchId: body.batchId, dataset: body.dataset, mode: body.mode, createdAt: body.createdAt }
  }
  // 步骤 2：读取 API 明细并打开界面，抽取表格每行单元格文本；行数应等于 API 记录数。
  const api = await detail(page, batch!.batchId)
  await openBatch(page, batch!.batchId)
  await expect(page.getByText(`预测记录`).first()).toBeVisible()
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  const uiRows = await table.locator('tbody tr').evaluateAll(rows => rows.map(row =>
    Array.from(row.querySelectorAll('td')).map(cell => cell.textContent?.trim() ?? '')))
  expect(uiRows.length).toBe(api.counts.records)

  // 步骤 3：导出 CSV，按 recordId 建立“提交级预测分数”映射，条数应与 API 记录数一致。
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: /导出 CSV/ }).click(),
  ])
  const target = join(DOWNLOADS, `AC-D-02-${batch!.batchId}.csv`)
  await download.saveAs(target)
  const csv = parseCsv(readFileSync(target, 'utf8').replace(/^﻿/, ''))
  const header = csv[0]
  const idAt = header.indexOf('recordId')
  const scoreAt = header.indexOf('提交级预测分数')
  expect(idAt).toBeGreaterThanOrEqual(0)
  expect(scoreAt).toBeGreaterThanOrEqual(0)
  const exported = new Map(csv.slice(1).map(row => [row[idAt], Number(row[scoreAt])]))
  expect(exported.size).toBe(api.counts.records)

  // 步骤 4：逐条比对：界面显示 4 位小数与 API 四舍五入后严格相等（差为 0）；
  // CSV 固定 8 位小数，允许半个末位单位（5e-9）舍入误差。
  let maxUiApiDiff = 0
  let maxCsvApiDiff = 0
  for (const row of uiRows) {
    const record = api.records.find(item => item.recordId === row[0])
    expect(record).toBeTruthy()
    const uiScore = Number(row[1])
    maxUiApiDiff = Math.max(maxUiApiDiff, Math.abs(uiScore - Number(record!.risk.toFixed(4))))
    const csvScore = exported.get(record!.recordId)
    expect(csvScore).not.toBeUndefined()
    maxCsvApiDiff = Math.max(maxCsvApiDiff, Math.abs(csvScore! - record!.risk))
    expect(csvScore!.toFixed(4)).toBe(record!.risk.toFixed(4))
    expect(uiScore).toBe(Number(record!.risk.toFixed(4)))
  }
  expect(maxUiApiDiff).toBe(0)
  // 导出固定 8 位小数，允许末位四舍五入误差（半个末位单位）。
  expect(maxCsvApiDiff).toBeLessThanOrEqual(5e-9)
  writeJson('data/consistency.json', {
    batchId: batch!.batchId,
    records: api.counts.records,
    maxUiApiDiff,
    maxCsvApiDiff,
    uiPrecision: '4 位小数',
    csvPrecision: '8 位小数',
    csvRoundingTolerance: 5e-9,
  })
})

test('AC-D-03 [AI生成] 冻结测试分区、模型身份与评估计数固化', async ({ page }) => {
  await login(page)
  // 步骤 1：对冻结 v2 数据集发起测试分区批量预测（partition=test、splitSource=model、阈值 0.50）。
  const models = await predictionModels(page, V2_DATASET)
  // 冻结指标绑定 kamei14-git-v2 的逻辑回归产物；显式选择方法，避免取到默认 MLP 等其他 v2 模型。
  const model = models.find(item =>
    item.featureSchemaVersion === 'kamei14-git-v2' && item.method === 'logistic-regression-l2-v1')
  expect(model).toBeTruthy()
  expect(model!.featureSchemaVersion).toBe('kamei14-git-v2')
  // 步骤 2：核对批次绑定的分区、预设 temporal-70-15-15、成员哈希、1358 条记录与所选模型身份。
  const created = await page.request.post('/api/v1/user/prediction-batches', {
    data: {
      datasetVersion: V2_DATASET,
      modelId: model!.modelId,
      threshold: 0.5,
      partition: 'test',
      splitSource: 'model',
    },
  })
  expect(created.status()).toBe(201)
  const body = (await created.json()) as Detail
  expect(body.mode).toBe('batch')
  expect(body.datasetVersion).toBe(V2_DATASET)
  expect(body.partition).toBe('test')
  expect(body.splitPreset).toBe('temporal-70-15-15')
  expect(body.memberSha256).toBe(V2_MEMBER)
  expect(body.counts.records).toBe(1358)
  expect(body.model.modelId).toBe(model!.modelId)
  expect(body.model.runId).toBe(model!.runId ?? model!.artifactRunId)

  // 步骤 3：读取评估接口：1358 条均有可用标签，正例 471 / 未观测 887，
  // 混淆矩阵 tp=231 fp=128 tn=759 fn=240，accuracy = (231+759)/1358 ≈ 0.7290132548。
  const evaluationResponse = await page.request.get(
    `/api/v1/user/prediction-batches/${body.batchId}/evaluation`,
  )
  expect(evaluationResponse.ok()).toBeTruthy()
  const evaluation = (await evaluationResponse.json()) as Evaluation
  expect(evaluation.partition).toBe('test')
  expect(evaluation.splitPreset).toBe('temporal-70-15-15')
  expect(evaluation.memberSha256).toBe(V2_MEMBER)
  expect(evaluation.counts).toMatchObject({ records: 1358, labeledAvailable: 1358, unavailable: 0 })
  expect(evaluation.labelStatusCounts.positive).toBe(471)
  expect(evaluation.labelStatusCounts.unobserved).toBe(887)
  expect(evaluation.confusion).toEqual({ tp: 231, fp: 128, tn: 759, fn: 240 })
  const accuracy = (evaluation.confusion.tp + evaluation.confusion.tn) / 1358
  expect(accuracy).toBeCloseTo(0.7290132548, 10)
  writeJson('metrics/api-evaluation.json', evaluation)

  // 步骤 4：界面核对分区、预设与成员哈希摘要及混淆矩阵四个计数；保存桌面与 390px 截图，
  // 并写 frozen-partition.json 供 AC-M-01 复算对照。
  await openBatch(page, body.batchId)
  await expect(page.getByText('分区 测试集')).toBeVisible()
  await expect(page.getByText('预设 temporal-70-15-15')).toBeVisible()
  await expect(page.getByText(new RegExp(`成员 ${V2_MEMBER.slice(0, 16)}`))).toBeVisible()
  await shot(page, 'AC-D-03-01-frozen-batch')
  await page.getByRole('button', { name: '去评估' }).click()
  await expect(page.getByRole('heading', { name: '预测评估' })).toBeVisible()
  const matrix = page.getByRole('table', { name: '混淆矩阵' })
  await expect(matrix).toBeVisible()
  await expect(matrix).toContainText('231')
  await expect(matrix).toContainText('128')
  await expect(matrix).toContainText('759')
  await expect(matrix).toContainText('240')
  await noOverflow(page)
  await shot(page, 'AC-D-03-02-evaluation')
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await shot(page, 'AC-D-03-03-evaluation-390')
  writeJson('data/frozen-partition.json', {
    batchId: body.batchId,
    model: body.model,
    partition: body.partition,
    splitPreset: body.splitPreset,
    memberSha256: body.memberSha256,
    counts: evaluation.counts,
    confusion: evaluation.confusion,
    accuracy,
    precision: evaluation.precision,
    recall: evaluation.recall,
    f1: evaluation.f1,
  })
})

test('AC-D-04 [AI生成] 两个账户的数据版本与预测结果相互隔离', async ({ page }) => {
  await login(page, USER_A)
  // 步骤 1：账户 A 记录自己的 acceptance-import 数据集版本与最近批次 ID。
  const dataset = (await myDatasets(page)).find(item => item.dataset.includes('acceptance-import'))
  expect(dataset).toBeTruthy()
  const batch = await latestBatch(page, 'acceptance-import')
  expect(batch).toBeTruthy()
  // 步骤 2：注销 A，注册并登录账户 B；B 的“我的数据集”看不到 A 的版本，但能看到共享的冻结 v2 数据集。
  await page.request.post('/api/user/logout')
  await ensureAccount(page.request, USER_B)
  const switched = await page.request.post('/api/user/login', { data: USER_B })
  expect(switched.ok()).toBeTruthy()
  const visible = await myDatasets(page)
  expect(visible.some(item => item.version === dataset!.version)).toBe(false)
  const usableResponse = await page.request.get('/api/v1/user/datasets')
  expect(usableResponse.ok()).toBeTruthy()
  const usable = (await usableResponse.json()).datasets as { version: string }[]
  expect(usable.some(item => item.version === V2_DATASET)).toBe(true)

  // 步骤 3：B 直接访问 A 的数据集详情与批次接口都应被拒绝（403 或 404）。
  const datasetResponse = await page.request.get(
    `/api/v1/user/datasets/${encodeURIComponent(dataset!.version)}`,
  )
  expect([403, 404]).toContain(datasetResponse.status())
  const batchResponse = await page.request.get(
    `/api/v1/user/prediction-batches/${batch!.batchId}`,
  )
  expect([403, 404]).toContain(batchResponse.status())

  // 步骤 4：B 在浏览器打开 A 的批次页应看到错误提示而不是结果表格；截图并写 cross-account.json。
  await page.goto(`/#/my-predictions/${batch!.batchId}`)
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  })).toHaveCount(0)
  await shot(page, 'AC-D-04-01-cross-account-denied')
  writeJson('data/cross-account.json', {
    datasetVersion: dataset!.version,
    datasetStatus: datasetResponse.status(),
    batchId: batch!.batchId,
    batchStatus: batchResponse.status(),
    sharedDatasetVisible: true,
    ownDatasetVisible: false,
  })
})
