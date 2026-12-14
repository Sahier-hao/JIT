import { test, expect } from '@playwright/test'
import { writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ensureDir, runFixtureDir, runScreenshotDir } from '../evidence.ts'
import { DEFECT_REPOSITORY } from './repository-setup.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { analyzeAndOpen } from './support/issue-fixtures.ts'

test.beforeEach(async ({ page }) => {
  await loginOrCreateUser(page)
  await page.goto('/#/projects')
})

function projectSzzPath(repositoryId: string, syncId: string) {
  return `/api/v1/repositories/${repositoryId}/analyses/${syncId}/dataset/szz?offset=0&limit=10&typeOffset=0&typeLimit=20`
}

function typeHeaderPattern(types: {
  rule: string; total: number; classified: number; unclassified: number
}) {
  return new RegExp(`${types.rule} · 修复提交\\s+${types.total} · 已分类\\s+${types.classified} · 未分类\\s+${types.unclassified}`)
}

test('project dataset dialog shows the SZZ flow and paginated evidence', async ({ page }, info) => {
  const { project, syncId } = await analyzeAndOpen(page)
  const flow = await (await page.request.get(projectSzzPath(project.repositoryId, syncId))).json()
  const types = flow.defectTypes
  expect(types.available).toBe(true)
  expect(types.rule).toBe('defect-type-rules-v1')
  expect(types.source).toBe('szz')
  expect(types.items.items.every((item: { rule: string }) => item.rule === types.rule)).toBe(true)
  await page.getByRole('button', { name: '查看数据集', exact: true }).first().click()
  const dialog = page.getByRole('dialog', { name: '本次分析的数据集' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('heading', { name: 'SZZ 标签流程' })).toBeVisible({ timeout: 30000 })
  await expect(dialog.getByText('变更行回溯')).toBeVisible()
  await expect(dialog.getByText('方法口径对照')).toBeVisible()
  await expect(dialog.getByRole('heading', { name: '缺陷类型', exact: true })).toBeVisible()
  const distribution = dialog.getByRole('region', { name: '缺陷类型分布' })
  await expect(distribution.getByText(typeHeaderPattern(types))).toBeVisible()
  await expect(distribution.getByRole('button', { name: /全部类型/ })).toBeVisible()
  await expect(distribution.getByRole('button', { name: /未分类/ })).toBeVisible()
  await dialog.getByRole('heading', { name: '缺陷类型', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-flow-types-${info.project.name}.png` })
  const evidenceRows = dialog.locator('table tbody tr')
  expect(await evidenceRows.count()).toBeGreaterThan(0)
  await page.setViewportSize({ width: 390, height: 844 })
  await dialog.getByRole('heading', { name: 'SZZ 标签流程' }).scrollIntoViewIfNeeded()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-flow-dialog-narrow-${info.project.name}.png` })
})

test('repository defect types show recorded rule version across filter and reopen', async ({ page }, info) => {
  const { project, syncId } = await analyzeAndOpen(page, DEFECT_REPOSITORY)
  const flow = await (await page.request.get(projectSzzPath(project.repositoryId, syncId))).json()
  const types = flow.defectTypes
  expect(types.available).toBe(true)
  expect(types.rule).toBe('defect-type-rules-v1')
  expect(types.source).toBe('szz')
  expect(types.items.items.every((item: { rule: string }) => item.rule === types.rule)).toBe(true)
  expect(types.total).toBe(4)
  expect(types.classified).toBe(3)
  expect(types.unclassified).toBe(1)
  expect(types.counts['program-anomaly']).toBe(1)
  expect(types.counts.performance).toBe(1)
  expect(types.counts.network).toBe(1)
  expect(types.counts.security).toBe(0)
  await page.getByRole('button', { name: '查看数据集', exact: true }).first().click()
  const dialog = page.getByRole('dialog', { name: '本次分析的数据集' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('heading', { name: 'SZZ 标签流程' })).toBeVisible({ timeout: 30000 })
  const distribution = dialog.getByRole('region', { name: '缺陷类型分布' })
  await expect(distribution.getByText(typeHeaderPattern(types))).toBeVisible()
  await expect(distribution.getByRole('button', { name: /全部类型/ })).toContainText('4')
  await expect(distribution.getByRole('button', { name: /程序异常/ })).toContainText('1')
  await expect(distribution.getByRole('button', { name: /安全/ })).toContainText('0')
  const cards = distribution.locator('ul[aria-label="修复提交类型记录"] > li')
  await expect(cards).toHaveCount(types.items.items.length)
  await distribution.getByRole('heading', { name: '缺陷类型', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-defect-types-rule-${info.project.name}.png` })

  const filtered = page.waitForResponse(response =>
    response.url().includes('/dataset/szz?') && response.url().includes('type=program-anomaly'))
  await distribution.getByRole('button', { name: /程序异常/ }).click()
  const filteredFlow = await (await filtered).json()
  expect(filteredFlow.defectTypes.items.type).toBe('program-anomaly')
  expect(filteredFlow.defectTypes.items.total).toBe(1)
  await expect(distribution.getByText(/NullPointerException in parser/)).toBeVisible()
  await expect(cards).toHaveCount(1)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-defect-types-filtered-${info.project.name}.png` })

  const empty = page.waitForResponse(response =>
    response.url().includes('/dataset/szz?') && response.url().includes('type=security'))
  await distribution.getByRole('button', { name: /安全/ }).click()
  await empty
  await expect(distribution.getByText('这个类型没有已保存的修复提交记录。')).toBeVisible()

  await dialog.getByRole('button', { name: '返回结果', exact: true }).click()
  await expect(dialog).toBeHidden()
  await page.getByRole('button', { name: '查看数据集', exact: true }).first().click()
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('heading', { name: 'SZZ 标签流程' })).toBeVisible({ timeout: 30000 })
  await expect(distribution.getByText(typeHeaderPattern(types))).toBeVisible()
  await expect(cards).toHaveCount(types.items.items.length)
  await expect(distribution.getByText('这个类型没有已保存的修复提交记录。')).toHaveCount(0)
  await distribution.getByRole('heading', { name: '缺陷类型', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-defect-types-reopened-${info.project.name}.png` })
})

test('CSV import shows CSV column defect types and resets filter on reopen', async ({ page }, info) => {
  const rows = [
    ['1'.repeat(40), 1704067200, 1, 'program-anomaly'],
    ['2'.repeat(40), 1704153600, 0, 'program-anomaly'],
    ['3'.repeat(40), 1704240000, 0, 'security'],
    ['4'.repeat(40), 1704326400, 1, 'unclassified'],
  ]
  const csv = [
    'commit_id,author_date,bugcount,ns,nd,nf,entropy,la,ld,lt,fix,ndev,age,nuc,exp,rexp,sexp,defect_type',
    ...rows.map(([sha, epoch, bugcount, type]) =>
      `${sha},${epoch},${bugcount},2,1,2,0.5,10,2,100,0,1,5,1,2,3,4,${type}`),
  ].join('\n')
  const csvPath = resolve(ensureDir(runFixtureDir), 'defect-types-sample.csv')
  writeFileSync(csvPath, `${csv}\n`, 'utf-8')

  await page.goto('/#/my-data')
  await page.getByRole('button', { name: '导入数据集', exact: true }).click()
  const importDialog = page.getByRole('dialog', { name: '导入数据集' })
  await expect(importDialog).toBeVisible()
  await importDialog.getByLabel('数据文件').setInputFiles(csvPath)
  await expect(importDialog.getByText('表头匹配多个规范，请确认数据来源。')).toBeVisible()
  await importDialog.getByRole('combobox', { name: 'CSV 字段规范' }).click()
  await page.getByRole('option', { name: 'Git 14 维 v2', exact: true }).click()
  await importDialog.getByLabel('数据集名称').fill('defect-types-sample')
  await importDialog.getByRole('button', { name: '导入', exact: true }).click()

  const statusDialog = page.getByRole('dialog', { name: '导入任务' })
  await expect(statusDialog).toBeVisible()
  await expect(statusDialog.getByText('已完成', { exact: true })).toBeVisible({ timeout: 60000 })
  await expect(statusDialog.getByRole('button', { name: '查看数据', exact: true })).toBeVisible()
  await statusDialog.getByRole('button', { name: '查看数据', exact: true }).click()

  const panel = page.getByRole('region', { name: 'SZZ 标签流程' })
  await expect(panel.getByRole('heading', { name: 'SZZ 标签流程' })).toBeVisible({ timeout: 30000 })
  const distribution = panel.getByRole('region', { name: '缺陷类型分布' })
  await expect(distribution.getByText(/CSV 列记录 4 · 已分类 3 · 未分类 1/)).toBeVisible()
  await expect(distribution.getByRole('button', { name: /全部类型/ })).toContainText('4')
  await expect(distribution.getByRole('button', { name: /程序异常/ })).toContainText('2')
  await expect(distribution.getByRole('button', { name: /安全/ })).toContainText('1')
  await expect(distribution.getByRole('button', { name: /未分类/ })).toContainText('1')
  expect(await panel.getByText(/defect-type-rules-v/).count()).toBe(0)
  expect(await distribution.locator('ul[aria-label="修复提交类型记录"]').count()).toBe(0)
  await expect(panel.getByText('这个版本来自 CSV 导入或旧数据，没有 Git 采集与 SZZ 流程记录。').first()).toBeVisible()
  // 导入完成后顶部活动任务入口会随任务列表刷新消失，截图与后续核对只保留稳定状态。
  await expect(page.getByRole('button', { name: /返回导入任务/ })).toHaveCount(0, { timeout: 15000 })
  const listed = await (await page.request.get('/api/v1/user/datasets')).json()
  const imported = listed.datasets.find((item: { dataset: string; version: string }) =>
    item.dataset === 'defect-types-sample')
  expect(imported).toBeTruthy()
  const version = imported.version as string
  await panel.getByRole('heading', { name: 'SZZ 标签流程' }).scrollIntoViewIfNeeded()
  await distribution.getByRole('heading', { name: '缺陷类型', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-defect-types-csv-${info.project.name}.png` })

  const filtered = page.waitForResponse(response =>
    response.url().includes('/szz?') && response.url().includes('type=program-anomaly'))
  await distribution.getByRole('button', { name: /程序异常/ }).click()
  await filtered
  await expect(distribution.getByRole('button', { name: /程序异常/ })).toHaveClass(/bg-accent-soft/)
  await expect(distribution.getByRole('button', { name: /全部类型/ })).not.toHaveClass(/bg-accent-soft/)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-defect-types-csv-filtered-${info.project.name}.png` })

  await page.goto('/#/projects')
  await page.goto(`/#/my-data?datasetVersion=${encodeURIComponent(version)}`)
  await expect(panel.getByRole('heading', { name: 'SZZ 标签流程' })).toBeVisible({ timeout: 30000 })
  await expect(distribution.getByText(/CSV 列记录 4 · 已分类 3 · 未分类 1/)).toBeVisible()
  await expect(distribution.getByRole('button', { name: /全部类型/ })).toHaveClass(/bg-accent-soft/)
  await expect(distribution.getByRole('button', { name: /程序异常/ })).not.toHaveClass(/bg-accent-soft/)
  await panel.getByRole('heading', { name: 'SZZ 标签流程' }).scrollIntoViewIfNeeded()
  await distribution.getByRole('heading', { name: '缺陷类型', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/szz-defect-types-csv-reopened-${info.project.name}.png` })
})

test('positive commit detail shows defect type evidence', async ({ page }, info) => {
  const { project, syncId } = await analyzeAndOpen(page)
  const response = await page.request.get(`/api/v1/repository-syncs/${syncId}/commits?limit=200`)
  const pageBody = await response.json()
  const positive = pageBody.commits.find((item: { label: number }) => item.label === 1)
  expect(positive).toBeTruthy()
  await page.goto(`/#/projects/${project.repositoryId}/analyses/${syncId}/commits/${positive.commitId}`)
  await expect(page.getByText('缺陷引入证据', { exact: true }).first()).toBeVisible({ timeout: 30000 })
  await expect(page.getByText(/类型 (未分类|安全|程序异常|性能|网络|数据库|配置|GUI|权限\/弃用|测试代码)/).first()).toBeVisible()
  await expect(page.getByRole('heading', { name: '后续修复证据' })).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/commit-detail-defect-type-${info.project.name}.png` })
})
