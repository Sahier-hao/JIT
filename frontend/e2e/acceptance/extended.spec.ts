// 非核心业务补充验收：项目分支分析与用户训练/模型登记。
// 来源标注见 acceptance_test/acceptance_cases.md；本文件用例均为 [AI生成]，待组员人工审核。
import { expect, test } from '@playwright/test'
import { REPOSITORY } from '../repository-setup.ts'
import { login, noOverflow, shot, writeJson } from './support.ts'

test.describe.configure({ mode: 'serial' })

const V2_DATASET = 'jit-current-v2-pooled-2022-01-01_2024-12-25'

test('AC-F-09 [AI生成] 登记项目并对分支提交执行真实模型分析', async ({ page }) => {
  test.setTimeout(240_000)
  await login(page)
  const created = await page.request.post('/api/v1/repositories', {
    data: { repositoryUrl: REPOSITORY.replaceAll('\\', '/') },
  })
  expect(created.ok()).toBeTruthy()
  const project = await created.json()
  await page.goto(`/#/projects/${project.repositoryId}/analyses`)
  await page.getByRole('button', { name: '分析分支提交', exact: true }).first().click()
  const choices = await (await page.request.get('/api/v1/repository-models')).json()
  const model = (choices.models as Array<{
    modelId: string; name: string; featureSchemaVersion: string; method: string
  }>).find(item => item.featureSchemaVersion === 'kamei14-git-v2')
  expect(model).toBeTruthy()
  const trigger = page.getByRole('combobox', { name: '模型来源' })
  await expect(trigger).toBeVisible()
  await trigger.click()
  await page.getByRole('option', { name: new RegExp(`^${model!.name}`) }).first().click()
  const posted = page.waitForResponse(response =>
    response.request().method() === 'POST' && response.url().endsWith('/api/v1/repository-syncs'))
  await page.getByRole('button', { name: '开始分析', exact: true }).click()
  const job = await (await posted).json()
  const record = page.getByRole('article', { name: `分析记录 ${job.syncId}`, exact: true })
  await expect(record.getByRole('button', { name: '更多操作', exact: true })).toBeVisible({ timeout: 180_000 })
  await expect.poll(async () => {
    const response = await page.request.get(`/api/v1/repository-syncs/${job.syncId}`)
    return (await response.json()).status
  }, { timeout: 180_000 }).toBe('completed')
  await record.getByRole('button', { name: '更多操作', exact: true }).click()
  await page.getByRole('menuitem', { name: '打开结果', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/analyses/${job.syncId}/commits`))
  await expect(page.getByRole('search', { name: '提交筛选' })).toBeVisible()
  const commitsResponse = await page.request.get(
    `/api/v1/repository-syncs/${job.syncId}/commits?limit=100&offset=0`,
  )
  expect(commitsResponse.ok()).toBeTruthy()
  const commits = await commitsResponse.json() as { total: number; commits: Array<{ commitId: string; risk: number | null }> }
  expect(commits.total).toBeGreaterThan(0)
  expect(commits.commits.some(item => typeof item.risk === 'number')).toBe(true)
  await noOverflow(page)
  await shot(page, 'AC-F-09-01-branch-analysis')
  writeJson('functional/project-analysis.json', {
    repositoryId: project.repositoryId,
    syncId: job.syncId,
    model: { modelId: model!.modelId, name: model!.name, method: model!.method, schema: model!.featureSchemaVersion },
    totalCommits: commits.total,
    scoredCommits: commits.commits.filter(item => typeof item.risk === 'number').length,
  })
})

test('AC-F-10 [AI生成] 用户训练、登记模型并进入模型库', async ({ page }) => {
  test.setTimeout(360_000)
  await login(page)
  await page.goto(`/#/my-training?datasetVersion=${encodeURIComponent(V2_DATASET)}`)
  const dialog = page.getByRole('dialog', { name: '开始训练' })
  await expect(dialog).toBeVisible()
  const method = dialog.getByRole('checkbox', { name: /逻辑回归/ }).first()
  await expect(method).toBeEnabled()
  await method.check()
  const start = dialog.getByRole('button', { name: /开始训练（1 个方法）/ })
  await expect(start).toBeEnabled()
  await start.click()
  await expect(page).toHaveURL(/#\/my-training\/[^?]+/)
  const experimentId = new URL(page.url()).hash.split('/')[2].split('?')[0]
  const register = page.getByRole('button', { name: '登记到模型库' })
  await expect(register).toBeEnabled({ timeout: 300_000 })
  await register.click()
  await expect(page.getByRole('button', { name: '评估本次训练' })).toBeVisible({ timeout: 60_000 })
  const experimentResponse = await page.request.get(
    `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}`,
  )
  expect(experimentResponse.ok()).toBeTruthy()
  const experiment = await experimentResponse.json()
  const task = experiment.tasks[0]
  expect(task.status).toBe('succeeded')
  expect(task.modelId).toBeTruthy()
  await shot(page, 'AC-F-10-01-training-result')

  await page.goto('/#/my-models')
  await expect(page.getByRole('heading', { name: '模型库', level: 1 })).toBeVisible()
  await expect(page.getByRole('tab', { name: /我的/ })).toBeVisible()
  const modelsResponse = await page.request.get('/api/v1/user/models')
  expect(modelsResponse.ok()).toBeTruthy()
  const mine = (await modelsResponse.json()).models as Array<{ modelId: string; mine: boolean; method: string }>
  const registered = mine.find(item => item.modelId === task.modelId)
  expect(registered).toBeTruthy()
  expect(registered!.mine).toBe(true)
  await noOverflow(page)
  await shot(page, 'AC-F-10-02-model-library')
  writeJson('functional/training-registration.json', {
    datasetVersion: V2_DATASET,
    experimentId,
    taskId: task.taskId,
    modelId: task.modelId,
    method: registered!.method,
    splitPreset: experiment.splitPreset,
    status: task.status,
  })
})
