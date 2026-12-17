// 数据验收：上传、预处理、预测、保存与导出的全链路对账，以及跨账号隔离。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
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

async function latestBatch(page: Page, namePart: string, mode = 'batch') {
  const response = await page.request.get('/api/v1/user/prediction-batches?limit=50')
  expect(response.ok()).toBeTruthy()
  const items = (await response.json()).batches as {
    batchId: string; dataset: string; mode: string; createdAt: string
  }[]
  return items.filter(item => item.dataset.includes(namePart) && item.mode === mode)
    .sort((left, right) => right.createdAt.localeCompare(left.createdAt))[0] ?? null
}

async function detail(page: Page, batchId: string) {
  const response = await page.request.get(`/api/v1/user/prediction-batches/${batchId}?limit=100&offset=0`)
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as Detail
}

async function openBatch(page: Page, batchId: string) {
  await page.goto(`/#/my-predictions/${batchId}`)
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
}

test('AC-D-01 [AI生成] 上传数据行数、标签、排除原因与文件哈希对账', async ({ page }) => {
  await login(page)
  const dataset = await ensureImportedDataset(page, importCsv())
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
  expect(dataset.quality.rawRows).toBe(9)
  expect(dataset.quality.includedRows).toBe(6)
  expect(dataset.quality.positiveLabels).toBe(3)
  expect(dataset.quality.excluded).toMatchObject({
    noAddedLines: 1,
    tooMuchChurn: 1,
    tooManyFiles: 1,
  })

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
  const api = await detail(page, batch!.batchId)
  await openBatch(page, batch!.batchId)
  await expect(page.getByText(`预测记录`).first()).toBeVisible()
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  const uiRows = await table.locator('tbody tr').evaluateAll(rows => rows.map(row =>
    Array.from(row.querySelectorAll('td')).map(cell => cell.textContent?.trim() ?? '')))
  expect(uiRows.length).toBe(api.counts.records)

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
  const models = await predictionModels(page, V2_DATASET)
  // 冻结指标绑定 kamei14-git-v2 的逻辑回归产物；显式选择方法，避免取到默认 MLP 等其他 v2 模型。
  const model = models.find(item =>
    item.featureSchemaVersion === 'kamei14-git-v2' && item.method === 'logistic-regression-l2-v1')
  expect(model).toBeTruthy()
  expect(model!.featureSchemaVersion).toBe('kamei14-git-v2')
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
  const dataset = (await myDatasets(page)).find(item => item.dataset.includes('acceptance-import'))
  expect(dataset).toBeTruthy()
  const batch = await latestBatch(page, 'acceptance-import')
  expect(batch).toBeTruthy()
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

  const datasetResponse = await page.request.get(
    `/api/v1/user/datasets/${encodeURIComponent(dataset!.version)}`,
  )
  expect([403, 404]).toContain(datasetResponse.status())
  const batchResponse = await page.request.get(
    `/api/v1/user/prediction-batches/${batch!.batchId}`,
  )
  expect([403, 404]).toContain(batchResponse.status())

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
