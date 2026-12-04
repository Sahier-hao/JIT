// [AI生成]: 1 条
// [AI生成-人工修改]: 0 条
// [手写]: 0 条
// 来源提示词: integration_test/provenance/prompts/integration-delivery.md
import { expect, test } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { captureNetworkEvidence } from './support/network-evidence.ts'

const DATASET_VERSION = 'e2e-prediction-2024-01-01_2024-01-12'

async function overflowMetrics(page: import('@playwright/test').Page) {
  return page.evaluate(() => ({
    viewportWidth: innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }))
}

async function firstResult(page: import('@playwright/test').Page) {
  // 来源选择表只显示短记录号，结果断言必须限定到结果表。
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  await expect(table).toBeVisible()
  const row = table.locator('tbody tr').first()
  await expect(row).toBeVisible()
  return {
    recordId: (await row.locator('td').nth(0).innerText()).trim(),
    score: (await row.locator('td').nth(1).innerText()).trim(),
  }
}

test.beforeEach(async ({ page }) => {
  await loginOrCreateUser(page)
})

test('[AI生成] 缺陷预测单条与批量同分、无标签 CSV、刷新重开和评估交接', async ({ page }, info) => {
  test.skip(info.project.name !== 'predictions', '缺陷预测专用隔离服务只跑一个项目')
  test.setTimeout(180_000)
  const runId = randomUUID()
  const stopNetwork = captureNetworkEvidence(page, 'predictions')

  await page.goto('/#/my-predictions')
  await expect(page.getByRole('heading', { name: '缺陷预测' })).toBeVisible()
  const batchSubmit = page.getByRole('button', { name: '开始批量预测' })
  await expect(batchSubmit).toBeEnabled({ timeout: 30_000 })
  await batchSubmit.click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByRole('heading', { name: 'e2e-prediction' })).toBeVisible()
  const batch = await firstResult(page)
  expect(batch.recordId).toHaveLength(40)
  expect(batch.score).toMatch(/^\d\.\d{4}$/)
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-result-1440.png`,
    fullPage: true,
  })

  await page.reload()
  await expect(page.getByRole('heading', { name: 'e2e-prediction' })).toBeVisible()
  const reopened = await firstResult(page)
  expect(reopened).toEqual(batch)
  await page.getByRole('button', { name: /查看解释（/ }).first().click()
  const explanationDialog = page.getByRole('dialog', { name: '特征归因' })
  await expect(explanationDialog).toBeVisible()
  await explanationDialog.getByLabel('解释方法').selectOption('linear-logodds-v1')
  await explanationDialog.getByRole('button', { name: '显式生成解释' }).click()
  await expect(explanationDialog.getByRole('columnheader', { name: /log-odds/ })).toBeVisible({ timeout: 90_000 })
  await expect(explanationDialog.getByText(/不是缺陷原因/)).toBeVisible()
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-explanation-1440.png`,
    fullPage: false,
  })
  await page.keyboard.press('Escape')

  await page.getByRole('button', { name: '新建预测' }).click()
  await page.getByRole('tab', { name: '单条预测' }).click()
  await page.getByLabel('搜索数据行').fill(batch.recordId)
  await page.getByRole('button', { name: '搜索' }).click()
  const sampleRow = page.getByRole('row').filter({
    has: page.getByRole('cell', { name: batch.recordId.slice(0, 14), exact: true }),
  })
  await expect(sampleRow).toBeVisible()
  await sampleRow.getByRole('button', { name: '选用' }).click()
  const singleSubmit = page.getByRole('button', { name: '开始单条预测' })
  await expect(singleSubmit).toBeEnabled()
  await singleSubmit.click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  const single = await firstResult(page)
  expect(single.recordId).toBe(batch.recordId)
  expect(single.score).toBe(batch.score)
  await expect(page.getByText('单条预测', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: '新建预测' }).click()
  await page.getByLabel('批量来源').selectOption('csv')
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'missing-column.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('ns,nd,nf,ent,la\n1,1,1,0.5,4\n', 'utf8'),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  await expect(page.getByRole('alert')).toContainText('缺少入模字段')
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'unlabeled.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      'recordId,ns,nd,nf,ent,la,ld\ncsv-1,1,1,1,0.5,4,1\ncsv-2,2,1,1,0.7,8,2\n',
      'utf8',
    ),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByText(/所有记录均无可用真实标签/)).toBeVisible()
  await expect(page.getByRole('button', { name: '去评估' })).toHaveCount(0)
  await expect(page.getByText(/无标签/).first()).toBeVisible()
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-unlabeled-1440.png`,
    fullPage: true,
  })
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: /导出 CSV/ }).click(),
  ])
  expect(download.suggestedFilename()).toMatch(/\.csv$/)
  await download.cancel()

  await page.getByRole('button', { name: '新建预测' }).click()
  await page.getByLabel('评分范围').selectOption('frozen')
  await expect(page.getByLabel('分区来源')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByLabel('预测分区')).toHaveValue('test')
  const frozenSubmit = page.getByRole('button', { name: '开始批量预测' })
  await expect(frozenSubmit).toBeEnabled()
  await frozenSubmit.click()
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByText('分区 测试集')).toBeVisible()
  await page.getByRole('button', { name: '去评估' }).click()
  const hash = new URL(page.url()).hash
  const query = new URLSearchParams(hash.split('?')[1] ?? '')
  expect(query.get('batchId')).toBeTruthy()
  expect(query.get('modelId')).toBeTruthy()
  expect(query.get('datasetVersion')).toBe(DATASET_VERSION)
  expect(query.get('partition')).toBe('test')
  expect(query.get('splitPreset')).toBeTruthy()
  await expect(page.getByRole('heading', { name: '预测评估' })).toBeVisible()
  await expect(page.getByText('测试集').first()).toBeVisible()
  await expect(page.getByRole('table', { name: '混淆矩阵' })).toBeVisible()

  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-evaluation-1440.png`,
    fullPage: true,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  const metrics = await overflowMetrics(page)
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.viewportWidth)
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-evaluation-390.png`,
    fullPage: true,
  })
  writeFileSync(`${ensureDir(runEvidenceDir)}/prediction-workflows.json`, `${JSON.stringify({
    runId,
    networkEntries: await stopNetwork(),
    datasetVersion: DATASET_VERSION,
    evaluationBatchId: query.get('batchId'),
    evaluationModelId: query.get('modelId'),
    partition: query.get('partition'),
    splitPreset: query.get('splitPreset'),
  }, null, 2)}\n`, 'utf-8')
  await page.context().close()
})
