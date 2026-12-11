import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'
import { ensureDir, runScreenshotDir } from '../evidence.ts'
import { REPOSITORY } from './repository-setup.ts'
import { loginOrCreateUser } from './support/user-session.ts'

const KAMEI_CSV = readFileSync(resolve(
  process.cwd(),
  '../backend/data/datasets/kamei-2013-948fe603f61d-columba/'
  + 'kamei-2013-948fe603f61d-columba-2002-11-25_2006-07-27-729afb5c.csv',
))

const MIXED_CSV = [
  'commit_id,author_date,bugcount,ns,nd,nf,entropy,la,ld,lt,fix,ndev,age,nuc,exp,rexp,sexp',
  ...Array.from({ length: 8 }, (_, index) => {
    const epoch = 1704067200 + index * 86400
    const nd = index === 3 ? '' : '2'
    const identity = (index + 1).toString(16).padStart(2, '0').repeat(20)
    return `${identity},${epoch},${index % 2},1,${nd},3,0.5,${10 + index},1,100,0,2,3,2,4,1,2`
  }),
].join('\n')

test.beforeEach(async ({ page }) => {
  await loginOrCreateUser(page)
  await page.goto('/#/projects')
})

test('Kamei 2013 import shows the read-only quality report', async ({ page }, info) => {
  const imported = await page.request.post(
    '/api/v1/user/datasets/import?schema=kamei14-2013-v1&filename=columba.csv',
    { data: KAMEI_CSV, headers: { 'content-type': 'text/csv' } })
  expect(imported.ok()).toBeTruthy()
  const dataset = await imported.json()
  expect(dataset.schema).toBe('kamei14-2013-v1')

  await page.goto(`/#/my-data?datasetVersion=${encodeURIComponent(dataset.version)}`)
  await expect(page.getByRole('heading', { name: '质量评价', exact: true })).toBeVisible({ timeout: 30000 })
  await expect(page.getByRole('heading', { name: '完整性' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '一致性' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '准确性' })).toBeVisible()
  await expect(page.getByText(/dataset-quality-v1/)).toBeVisible()
  await expect(page.getByText(/未记录/).first()).toBeVisible()
  await page.getByRole('heading', { name: '质量评价', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/quality-kamei-${info.project.name}.png` })
})

test('quality check prefills a cleaning recipe and still requires preview', async ({ page }, info) => {
  const imported = await page.request.post(
    '/api/v1/user/datasets/import?schema=kamei14-benchmark-v1&filename=mixed.csv',
    { data: MIXED_CSV, headers: { 'content-type': 'text/csv' } })
  expect(imported.ok()).toBeTruthy()
  const dataset = await imported.json()

  await page.goto(`/#/my-data?datasetVersion=${encodeURIComponent(dataset.version)}`)
  await expect(page.getByRole('heading', { name: '质量评价', exact: true })).toBeVisible({ timeout: 30000 })
  await page.getByText('字段 nd 缺失', { exact: true }).click()
  await expect(page.getByText('字段 nd 为空或不可解析').first()).toBeVisible()
  await page.getByText('字段 nd 缺失', { exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/quality-mixed-${info.project.name}.png` })

  await page.getByRole('button', { name: '用此规则预览清洗' }).click()
  await expect(page).toHaveURL(/\/my-data\/clean\?.*recipe=/)
  await expect(page.getByText(/已从质量评价预填 1 条清洗规则/)).toBeVisible({ timeout: 30000 })
  const panel = page.getByRole('region', { name: '清洗与预处理' })
  await expect(panel.getByRole('button', { name: '生成新版本' })).toBeDisabled()
  await panel.getByRole('button', { name: '预览结果' }).click()
  await expect(page.getByRole('heading', { name: '清洗预览' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('heading', { name: '清洗预览' }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/quality-cleaning-prefill-${info.project.name}.png` })
})

test('repository build shows the quality report and admin reuses it', async ({ page }, info) => {
  const created = await page.request.post('/api/v1/user/dataset-builds', {
    data: {
      repositoryUrl: REPOSITORY.replaceAll('\\', '/'),
      branch: 'main',
      since: '2024-01-01',
      until: '2024-01-10',
      commitLimit: 100,
      withText: true,
    },
  })
  expect(created.ok()).toBeTruthy()
  const task = await created.json()
  await expect.poll(async () => {
    const response = await page.request.get(`/api/v1/user/dataset-builds/${task.taskId}`)
    const value = await response.json()
    return value.status
  }, { timeout: 180000, intervals: [500, 1000, 2000] }).toMatch(/completed|failed|cancelled|interrupted/)
  const response = await page.request.get(`/api/v1/user/dataset-builds/${task.taskId}`)
  const built = await response.json()
  expect(built.status).toBe('completed')
  expect(built.datasetVersion).toBeTruthy()
  expect(built.datasetName).toBeTruthy()

  await page.goto(`/#/my-data?datasetVersion=${encodeURIComponent(built.datasetVersion)}`)
  await expect(page.getByRole('heading', { name: '质量评价', exact: true })).toBeVisible({ timeout: 30000 })
  await expect(page.getByRole('heading', { name: '完整性' })).toBeVisible()
  await page.getByRole('heading', { name: '质量评价', exact: true }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/quality-repository-${info.project.name}.png` })

  const admin = { username: 'quality-admin', password: 'quality-admin-1' }
  const setup = await page.request.post('/api/admin/setup', { data: admin })
  if (!setup.ok()) {
    const login = await page.request.post('/api/admin/login', { data: admin })
    expect(login.ok()).toBeTruthy()
  }
  const datasetName = built.datasetName
  await page.goto(`/#/admin/datasets/${encodeURIComponent(datasetName)}/${encodeURIComponent(built.datasetVersion)}`)
  await expect(page.getByRole('heading', { name: '质量评价', exact: true })).toBeVisible({ timeout: 30000 })
  await page.getByRole('heading', { name: '完整性' }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/quality-admin-${info.project.name}.png` })
})
