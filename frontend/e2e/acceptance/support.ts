// 文件导读：support.ts —— 验收 E2E 公共辅助函数（登录、截图、证据落盘、模型选择等）
// 用途：为 functional.spec.ts / data.spec.ts / ui.spec.ts / extended.spec.ts 提供：
//   - 固定验收账户与注册/登录/退出操作；
//   - 截图、页面横向溢出检查、JSON 证据写入 acceptance_test/execution_records；
//   - API 请求响应抓取（captureApi）、预测模型/数据集查询、通过真实界面导入数据集、
//     选择模型下拉、定位预测结果表格行。
// 对应验收项：被 AC-F-01～AC-F-10、AC-D-01～AC-D-04、AC-U-01～AC-U-05 共用。
// 工具依赖：@playwright/test（Playwright 1.64.0）与 Node.js 内置 fs/url/path。
// 运行方式：由各 *.spec.ts 导入；全量运行见仓库根目录
//   node acceptance_test/scripts/run_acceptance.mjs
import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

export const RECORDS = fileURLToPath(new URL('../../../acceptance_test/execution_records/', import.meta.url))
export const SHOTS = join(RECORDS, 'screenshots')
export const DOWNLOADS = join(RECORDS, 'downloads')
export const NETWORK = join(RECORDS, 'network')
export const METRICS = join(RECORDS, 'metrics')
// 证据根目录：acceptance_test/execution_records；截图/下载/网络记录/指标各占一个子目录。

for (const directory of [SHOTS, DOWNLOADS, NETWORK, METRICS]) mkdirSync(directory, { recursive: true })
// 模块加载时就创建证据目录，后续写入无需再判断目录是否存在。

export const USER_A = { username: 'acceptance-user-a', password: 'acceptance-user-a-pass' }
export const USER_B = { username: 'acceptance-user-b', password: 'acceptance-user-b-pass' }
export const USER_C = { username: 'acceptance-user-c', password: 'acceptance-user-c-pass' }
export const USER_NEW = { username: 'acceptance-user-new', password: 'acceptance-user-new-pass' }
// 4 个固定验收账户：A 是主要数据所有者，B 用于跨账号隔离（AC-D-04），
// C 是空账户（AC-U-03），NEW 用于注册全新账户（AC-F-01）。

// 确保账户存在：优先注册（成功应返回 201）；若已存在（409）则改为登录并断言成功。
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

// 登录并进入项目页：先确保账户存在，再跳到 #/projects 并整页刷新让新会话 cookie 生效，最后断言“项目”标题可见。
export async function login(page: Page, user = USER_A) {
  await ensureAccount(page.request, user)
  await page.goto('/#/projects')
  // 同文档 hash 跳转不会重新读取会话；显式刷新一次，确保新 cookie 生效。
  await page.reload()
  await expect(page.getByRole('heading', { name: '项目', exact: true })).toBeVisible()
}

// 退出登录：点击右上角用户名按钮 → 菜单“退出登录”，断言跳回根路由 #/。
export async function logout(page: Page, username: string) {
  await page.getByRole('button', { name: username, exact: true }).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await expect(page).toHaveURL(/#\/$/)
}

// 保存整页（默认）或视口截图到 screenshots/<name>.png。
export async function shot(page: Page, name: string, fullPage = true) {
  await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage })
}

// 断言页面没有横向溢出：文档根元素的 scrollWidth 不超过视口宽度。
export async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

// 把证据 JSON 写到 execution_records 下的相对路径（自动创建父目录），2 空格缩进并以换行结尾。
export function writeJson(name: string, value: unknown) {
  const target = join(RECORDS, name)
  mkdirSync(join(target, '..'), { recursive: true })
  writeFileSync(target, `${JSON.stringify(value, null, 2)}\n`, 'utf-8')
}

// captureApi 记录的每条 API 请求/响应结构：方法、URL、请求体、状态码、响应体。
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
  // 只收集 URL 含 /api/ 的响应；响应体需要异步读取，用 pending 集合等待全部完成再落盘。
  page.on('response', response => {
    const url = response.url()
    if (!url.includes('/api/')) return
    const task = (async () => {
      const request = response.request()
      // 请求体通常是 JSON 文本，解析失败时保留原始字符串。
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
      // 响应体可能为空或不是 JSON（例如文件下载），解析失败记 null。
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
  // 返回收尾函数：等待所有响应解析完成，再写入 network/<name>.json 并返回条目数组。
    await Promise.all(pending)
    writeJson(`network/${name}.json`, entries)
    return entries
  }
}

// 查询指定数据集版本下当前用户可用的预测模型列表（真实登记且特征契约兼容），断言请求成功。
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

// 在“模型”下拉中选择指定名称的模型：等待下拉可见且可用后点击，按名称前缀匹配第一个选项并选中。
export async function chooseModelByName(page: Page, name: string) {
  const trigger = page.getByRole('combobox', { name: '模型' })
  await expect(trigger).toBeVisible()
  // 切换批量来源后模型列表会先清空再重新加载；等待下拉可用后再点击，避免在禁用态点击造成选项永远不出现。
  await expect(trigger).toBeEnabled()
  await trigger.click()
  await page.getByRole('option', { name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`) }).first().click()
  return trigger
}

// 定位预测结果表（表头含“样本 / 提交”的第一张表）的第一行数据。
export function firstResultRow(page: Page) {
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  return table.locator('tbody tr').first()
}

// 按 recordId 文本筛选结果表中的对应行。
export async function resultRow(page: Page, recordId: string) {
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  return table.locator('tbody tr').filter({ hasText: recordId }).first()
}

// 用户数据集接口返回结构（只列验收用到的字段）：版本、质量统计、文件指纹与是否本人上传。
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

// 查询当前账户“我的数据集”（scope=mine）并返回数组。
export async function myDatasets(page: Page) {
  const response = await page.request.get('/api/v1/user/datasets?scope=mine')
  expect(response.ok()).toBeTruthy()
  return (await response.json()).datasets as UserDataset[]
}

/** 找到本次验收导入的六字段数据集；不存在时通过真实界面导入一次。 */
export async function ensureImportedDataset(page: Page, csv: Buffer) {
  // 先查已有数据集；若之前导入过含 acceptance-import 的版本就直接复用。
  let datasets = await myDatasets(page)
  const existing = datasets.find(item => item.dataset.includes('acceptance-import'))
  if (existing) return existing

  // 否则走真实界面：我的数据 → 导入数据集对话框 → 上传 CSV → 等待导入任务完成 → 打开数据详情。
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

  // 导入完成后重新查询接口，确认 acceptance-import 数据集已登记并返回其质量统计与哈希。
  datasets = await myDatasets(page)
  const imported = datasets.find(item => item.dataset.includes('acceptance-import'))
  expect(imported).toBeTruthy()
  return imported!
}

