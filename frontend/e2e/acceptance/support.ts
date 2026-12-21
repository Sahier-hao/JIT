import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

export const RECORDS = fileURLToPath(new URL('../../../acceptance_test/execution_records/', import.meta.url))
export const SHOTS = join(RECORDS, 'screenshots')
export const DOWNLOADS = join(RECORDS, 'downloads')
export const NETWORK = join(RECORDS, 'network')
export const METRICS = join(RECORDS, 'metrics')

for (const directory of [SHOTS, DOWNLOADS, NETWORK, METRICS]) mkdirSync(directory, { recursive: true })

export const USER_A = { username: 'acceptance-user-a', password: 'acceptance-user-a-pass' }
export const USER_B = { username: 'acceptance-user-b', password: 'acceptance-user-b-pass' }
export const USER_C = { username: 'acceptance-user-c', password: 'acceptance-user-c-pass' }
export const USER_NEW = { username: 'acceptance-user-new', password: 'acceptance-user-new-pass' }

export async function ensureAccount(request: APIRequestContext, user: { username: string; password: string }) {
  const registered = await request.post('/api/user/register', { data: user })
  if (registered.ok()) {
    expect(registered.status()).toBe(201)
    return
  }
  expect(registered.status()).toBe(409)
  const loggedIn = await request.post('/api/user/login', { data: user })
  expect(loggedIn.ok()).toBeTruthy()
}

export async function login(page: Page, user = USER_A) {
  await ensureAccount(page.request, user)
  await page.goto('/#/projects')
  // 同文档 hash 跳转不会重新读取会话；显式刷新一次，确保新 cookie 生效。
  await page.reload()
  await expect(page.getByRole('heading', { name: '项目', exact: true })).toBeVisible()
}

export async function logout(page: Page, username: string) {
  await page.getByRole('button', { name: username, exact: true }).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await expect(page).toHaveURL(/#\/$/)
}

export async function shot(page: Page, name: string, fullPage = true) {
  await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage })
}

export async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

export function writeJson(name: string, value: unknown) {
  const target = join(RECORDS, name)
  mkdirSync(join(target, '..'), { recursive: true })
  writeFileSync(target, `${JSON.stringify(value, null, 2)}\n`, 'utf-8')
}

type Entry = {
  method: string
  url: string
  requestBody: unknown
  status: number
  responseBody: unknown
}

/** 记录本次页面发出的 API 请求与响应，用于界面与接口对账。 */
export function captureApi(page: Page) {
  const entries: Entry[] = []
  const pending = new Set<Promise<void>>()
  page.on('response', response => {
    const url = response.url()
    if (!url.includes('/api/')) return
    const task = (async () => {
      const request = response.request()
      let requestBody: unknown = null
      const post = request.postData()
      if (post) {
        try {
          requestBody = JSON.parse(post)
        } catch {
          requestBody = post
        }
      }
      let responseBody: unknown = null
      try {
        const text = await response.text()
        responseBody = text ? JSON.parse(text) : null
      } catch {
        responseBody = null
      }
      entries.push({
        method: request.method(),
        url,
        requestBody,
        status: response.status(),
        responseBody,
      })
    })()
    pending.add(task)
    task.finally(() => pending.delete(task))
  })
  return async (name: string) => {
    await Promise.all(pending)
    writeJson(`network/${name}.json`, entries)
    return entries
  }
}

export async function predictionModels(page: Page, datasetVersion: string) {
  const response = await page.request.get(
    `/api/v1/user/prediction-models?datasetVersion=${encodeURIComponent(datasetVersion)}`,
  )
  expect(response.ok()).toBeTruthy()
  return (await response.json()).models as Array<{
    modelId: string
    name: string
    method: string
    runId: string | null
    artifactRunId: string | null
    featureSchemaVersion: string
    isDefault: boolean
    shared: boolean
  }>
}

export async function chooseModelByName(page: Page, name: string) {
  const trigger = page.getByRole('combobox', { name: '模型' })
  await expect(trigger).toBeVisible()
  // 切换批量来源后模型列表会先清空再重新加载；等待下拉可用后再点击，避免在禁用态点击造成选项永远不出现。
  await expect(trigger).toBeEnabled()
  await trigger.click()
  await page.getByRole('option', { name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`) }).first().click()
  return trigger
}

export function firstResultRow(page: Page) {
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  return table.locator('tbody tr').first()
}

export async function resultRow(page: Page, recordId: string) {
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  return table.locator('tbody tr').filter({ hasText: recordId }).first()
}

export type UserDataset = {
  version: string
  dataset: string
  schema: string
  quality: {
    rawRows: number
    includedRows: number
    positiveLabels: number
    excluded: Record<string, number>
  }
  file: { name: string; sha256: string; bytes: number }
  mine: boolean
}

export async function myDatasets(page: Page) {
  const response = await page.request.get('/api/v1/user/datasets?scope=mine')
  expect(response.ok()).toBeTruthy()
  return (await response.json()).datasets as UserDataset[]
}

/** 找到本次验收导入的六字段数据集；不存在时通过真实界面导入一次。 */
export async function ensureImportedDataset(page: Page, csv: Buffer) {
  let datasets = await myDatasets(page)
  const existing = datasets.find(item => item.dataset.includes('acceptance-import'))
  if (existing) return existing

  await page.goto('/#/my-data')
  await page.getByRole('button', { name: '导入数据集' }).click()
  const dialog = page.getByRole('dialog', { name: '导入数据集' })
  await expect(dialog).toBeVisible()
  await dialog.getByLabel('数据文件').setInputFiles({
    name: 'acceptance-import.csv', mimeType: 'text/csv', buffer: csv,
  })
  await expect(dialog.getByText(/已识别为/)).toBeVisible()
  await dialog.getByRole('button', { name: '导入', exact: true }).click()
  const task = page.getByRole('dialog', { name: '导入任务' })
  await expect(task).toBeVisible()
  await expect(task.getByText(/新登记 1 个版本|复用 1 个版本/)).toBeVisible({ timeout: 90_000 })
  await task.getByRole('button', { name: /acceptance-import/ }).first().click()
  await expect(task).toBeHidden()
  await expect(page.locator('[data-scroll-region="dataset-detail"]')).toBeVisible()

  datasets = await myDatasets(page)
  const imported = datasets.find(item => item.dataset.includes('acceptance-import'))
  expect(imported).toBeTruthy()
  return imported!
}

