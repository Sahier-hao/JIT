// [AI生成]: 1 条
// [AI生成-人工修改]: 0 条
// [手写]: 0 条
// 来源提示词: integration_test/provenance/prompts/integration-delivery.md
// ============================================================================
// 文件导读：缺陷预测端到端（E2E）测试
// ----------------------------------------------------------------------------
// 本文件属于四类测试中的「E2E 浏览器测试」，由 Playwright 驱动真实浏览器、
// 连接隔离的前端与后端服务，走完普通用户的完整操作路径：
//   批量预测 -> 刷新重开 -> 查看解释 -> 单条预测（与批量同分）
//   -> 无标签 CSV 上传与错误提示 -> 冻结训练集分区评分 -> 跳转评估页
//   -> 桌面与手机宽度截图 -> 写出证据 JSON 与网络抓包摘要。
// 依赖：@playwright/test、node:crypto、node:fs，以及同目录的登录/抓包辅助模块。
// 运行方式见 integration_test 目录下的 Playwright 配置（仅 predictions 项目）。
// ============================================================================
import { expect, test } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'
import { captureNetworkEvidence } from './support/network-evidence.ts'

// 本测试使用的固定数据集版本名（对应预置的 e2e-prediction 数据集）。
const DATASET_VERSION = 'e2e-prediction-2024-01-01_2024-01-12'

// 读取页面视口宽度与文档实际滚动宽度，用于断言 390px 手机宽度下无横向溢出。
async function overflowMetrics(page: import('@playwright/test').Page) {
  return page.evaluate(() => ({
    viewportWidth: innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }))
}

// 读取预测结果表第一行的「记录号」和「分数」，供跨场景比对是否一致。
async function firstResult(page: import('@playwright/test').Page) {
  // 来源选择表只显示短记录号，结果断言必须限定到结果表。
  // 通过表头「样本 / 提交」定位结果表，避免误选页面上的其它表格。
  const table = page.getByRole('table').filter({
    has: page.getByRole('columnheader', { name: '样本 / 提交' }),
  }).first()
  await expect(table).toBeVisible()
  // 取 tbody 第一行：第 0 列记录号（40 位提交哈希或样本 ID），第 1 列四舍五入后的分数。
  const row = table.locator('tbody tr').first()
  await expect(row).toBeVisible()
  return {
    recordId: (await row.locator('td').nth(0).innerText()).trim(),
    score: (await row.locator('td').nth(1).innerText()).trim(),
  }
}

// 每个用例开始前都先登录或注册测试账号，保证页面处于已认证状态。
test.beforeEach(async ({ page }) => {
  await loginOrCreateUser(page)
})

// 主流程用例：覆盖缺陷预测的四条关键用户路径及评估跳转。
// info.project.name 限定只在 predictions 隔离服务对应的 Playwright 项目运行。
test('[AI生成] 缺陷预测单条与批量同分、无标签 CSV、刷新重开和评估交接', async ({ page }, info) => {
  test.skip(info.project.name !== 'predictions', '缺陷预测专用隔离服务只跑一个项目')
  test.setTimeout(180_000)
  // 每次运行生成唯一 runId，写入证据 JSON 以便区分不同批次的截图与抓包。
  const runId = randomUUID()
  // 开始记录网络抓包（HAR），测试结束前调用 stopNetwork() 写出。
  const stopNetwork = captureNetworkEvidence(page, 'predictions')

  // 步骤 1：进入缺陷预测页，等待页面就绪后发起批量预测。
  await page.goto('/#/my-predictions')
  await expect(page.getByRole('heading', { name: '缺陷预测' })).toBeVisible()
  const batchSubmit = page.getByRole('button', { name: '开始批量预测' })
  await expect(batchSubmit).toBeEnabled({ timeout: 30_000 })
  await batchSubmit.click()
  // 提交后跳转到批次详情页，URL 带批次 UUID，标题显示数据集名。
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByRole('heading', { name: 'e2e-prediction' })).toBeVisible()
  // 断言批量结果第一行：提交类记录号 40 位，分数为 X.XXXX 四位小数格式。
  const batch = await firstResult(page)
  expect(batch.recordId).toHaveLength(40)
  expect(batch.score).toMatch(/^\d\.\d{4}$/)
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-result-1440.png`,
    fullPage: true,
  })

  // 步骤 2：刷新页面后重新打开同一批次，结果必须与刷新前完全一致（持久化已验证）。
  await page.reload()
  await expect(page.getByRole('heading', { name: 'e2e-prediction' })).toBeVisible()
  const reopened = await firstResult(page)
  expect(reopened).toEqual(batch)
  // 打开特征归因弹窗，选择 linear-logodds-v1 方法显式生成解释并等待结果列出现。
  await page.getByRole('button', { name: /查看解释（/ }).first().click()
  const explanationDialog = page.getByRole('dialog', { name: '特征归因' })
  await expect(explanationDialog).toBeVisible()
  await explanationDialog.getByLabel('解释方法').selectOption('linear-logodds-v1')
  await explanationDialog.getByRole('button', { name: '显式生成解释' }).click()
  await expect(explanationDialog.getByRole('columnheader', { name: /log-odds/ })).toBeVisible({ timeout: 90_000 })
  // 页面必须明确提示归因分数不代表缺陷原因（避免误导用户）。
  await expect(explanationDialog.getByText(/不是缺陷原因/)).toBeVisible()
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-explanation-1440.png`,
    fullPage: false,
  })
  await page.keyboard.press('Escape')

  // 步骤 3：新建单条预测，搜索并选用刚才批量结果的第一条记录，分数必须与批量完全一致。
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
  // 单条与批量必须给出同一条记录、同一个分数（验证批处理与单条推理路径一致）。
  const single = await firstResult(page)
  expect(single.recordId).toBe(batch.recordId)
  expect(single.score).toBe(batch.score)
  await expect(page.getByText('单条预测', { exact: true })).toBeVisible()

  // 步骤 4：切换到 CSV 批量来源。先上传缺少入模字段的文件应报错，
  // 再上传合法无标签 CSV 应成功，且不显示「去评估」按钮（无真实标签无法评估）。
  await page.getByRole('button', { name: '新建预测' }).click()
  await page.getByLabel('批量来源').selectOption('csv')
  // 4a：缺列 CSV（缺 ld 等入模字段）应弹出包含「缺少入模字段」的提示。
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'missing-column.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('ns,nd,nf,ent,la\n1,1,1,0.5,4\n', 'utf8'),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  await expect(page.getByRole('alert')).toContainText('缺少入模字段')
  // 4b：合法的无标签 CSV（含 recordId 与 6 个入模特征）应提交成功。
  await page.getByLabel('无标签 CSV').setInputFiles({
    name: 'unlabeled.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      'recordId,ns,nd,nf,ent,la,ld\ncsv-1,1,1,1,0.5,4,1\ncsv-2,2,1,1,0.7,8,2\n',
      'utf8',
    ),
  })
  await page.getByRole('button', { name: '开始批量预测' }).click()
  // 无标签批次的结果页：提示无真实标签、没有「去评估」入口、标记为无标签。
  await expect(page).toHaveURL(/#\/my-predictions\/[0-9a-f-]+/)
  await expect(page.getByText(/所有记录均无可用真实标签/)).toBeVisible()
  await expect(page.getByRole('button', { name: '去评估' })).toHaveCount(0)
  await expect(page.getByText(/无标签/).first()).toBeVisible()
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-unlabeled-1440.png`,
    fullPage: true,
  })
  // 点击「导出 CSV」应触发浏览器下载，文件名为 .csv 结尾；测试只核对不落盘。
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: /导出 CSV/ }).click(),
  ])
  expect(download.suggestedFilename()).toMatch(/\.csv$/)
  await download.cancel()

  // 步骤 5：使用冻结分区（frozen）评分范围 + 测试集分区再跑一次批量预测，
  // 然后点击「去评估」验证跳转链接携带完整评估参数。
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
  // 解析跳转后的 hash 路由查询串，核对评估页收到的上下文参数。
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

  // 桌面宽度截图留作评审证据。
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-evaluation-1440.png`,
    fullPage: true,
  })
  // 步骤 6：切到 390x844 手机视口，断言无横向溢出并截图。
  await page.setViewportSize({ width: 390, height: 844 })
  const metrics = await overflowMetrics(page)
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.viewportWidth)
  await page.screenshot({
    path: `${ensureDir(runScreenshotDir)}/prediction-evaluation-390.png`,
    fullPage: true,
  })
  // 写出本次运行证据 JSON：批次/模型/数据集/分区/预设 + 网络抓包摘要。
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
