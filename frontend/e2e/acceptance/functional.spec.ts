// 功能验收：用户登录 → 数据上传 → 选择真实兼容模型 → 单条/批量预测 → 查看结果 → 导出。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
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

async function batchDetail(page: Page, batchId: string) {
  const response = await page.request.get(`/api/v1/user/prediction-batches/${batchId}?limit=100&offset=0`)
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as BatchResponse
}

async function openBatch(page: Page, batchId: string) {
  await page.goto(`/#/my-predictions/${batchId}`)
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
  await expect(page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()).toBeVisible()
}

let importedVersion = ''
let batchId = ''
let batchModel = ''

async function ensureBatchContext(page: Page) {
  if (!importedVersion) {
    importedVersion = (await ensureImportedDataset(page, importCsv())).version
  }
  if (batchId) return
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
  await expect(page.getByRole('heading', { name: '登录工作区' })).toBeVisible()
  await shot(page, 'AC-F-01-01-login')

  await page.getByRole('button', { name: '还没有账户？注册一个' }).click()
  await page.getByLabel('用户账户名').fill(USER_NEW.username)
  await page.getByLabel('用户密码').fill(USER_NEW.password)
  await page.getByRole('button', { name: '注册并进入' }).click()
  await expect(page).toHaveURL(/#\/projects/)
  await expect(page.getByRole('heading', { name: '项目', exact: true })).toBeVisible()
  await shot(page, 'AC-F-01-02-registered')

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

  const csv = importCsv()
  const imported = await ensureImportedDataset(page, csv)
  importedVersion = imported.version
  await expect(page.locator('[data-scroll-region="dataset-detail"]')).toContainText('纳入行数')
  await shot(page, 'AC-F-02-02-dataset-detail')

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
  expect(model).toBeTruthy()
  batchModel = model!.name

  await page.goto(`/#/my-predictions?datasetVersion=${encodeURIComponent(importedVersion)}`)
  const submit = page.getByRole('button', { name: '开始批量预测' })
  await expect(submit).toBeEnabled({ timeout: 30_000 })
  await chooseModelByName(page, model!.name)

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
  const record = detail.records[0]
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
  await samples.locator('tbody tr').first().getByRole('button', { name: '选用' }).click()
  await page.getByRole('button', { name: '开始单条预测' }).click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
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
  const before = await firstResultRow(page).locator('td').nth(1).innerText()
  let posts = 0
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/api/v1/user/prediction-batches')) posts += 1
  })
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
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: /导出 CSV/ }).click(),
  ])
  const target = join(DOWNLOADS, `AC-F-06-${batchId}.csv`)
  await download.saveAs(target)
  const rows = parseCsv(readFileSync(target, 'utf8').replace(/^﻿/, ''))
  expect(rows.length).toBe(7)
  const header = rows[0]
  for (const name of ['recordId', '提交级预测分数', '当前阈值分类', '真实标签', '标签可用性',
    'ns', 'nd', 'nf', 'ent', 'la', 'ld']) {
    expect(header).toContain(name)
  }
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
  await page.getByLabel('批量来源').selectOption('csv')
  await chooseModelByName(page, model.name)
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'missing-column.csv', mimeType: 'text/csv', buffer: missingColumnUnlabeledCsv(),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('缺少入模字段')
  const message = (await alert.innerText()).trim()
  await shot(page, 'AC-F-07-01-missing-column', false)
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
  const model = models.find(item => item.method === 'decision-tree-v1')
  expect(model).toBeTruthy()
  await page.goto(`/#/my-predictions?datasetVersion=${encodeURIComponent(importedVersion)}`)
  const submit = page.getByRole('button', { name: '开始批量预测' })
  await expect(submit).toBeEnabled({ timeout: 30_000 })
  await chooseModelByName(page, model!.name)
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
