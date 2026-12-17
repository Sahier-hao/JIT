import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { REPOSITORY } from '../repository-setup.ts'
import { chooseModel } from './model-select.ts'

export async function completedJob(request: APIRequestContext, id: string) {
  let job: Record<string, unknown> = {}
  await expect.poll(async () => {
    job = await (await request.get(`/api/v1/repository-syncs/${id}`)).json()
    return job.status
  }, { timeout: 120000, intervals: [300, 500, 1000] }).toBe('completed')
  return job
}

export async function createProject(page: Page, repository: string = REPOSITORY) {
  const created = await page.request.post('/api/v1/repositories', {
    data: { repositoryUrl: repository.replaceAll('\\', '/') },
  })
  expect(created.ok()).toBe(true)
  return created.json()
}

/** Create a real local-repository analysis, wait for completion and open its pinned result. */
export async function analyzeAndOpen(page: Page, repository: string = REPOSITORY) {
  const project = await createProject(page, repository)
  await page.goto(`/#/projects/${project.repositoryId}/analyses`)
  await page.getByRole('button', { name: '分析分支提交', exact: true }).first().click()
  const choices = await (await page.request.get('/api/v1/repository-models')).json()
  const logistic = choices.models.find((model: { method: string; featureSchemaVersion: string }) =>
    model.method === 'logistic-regression-l2-v1' && model.featureSchemaVersion === 'openstack-six-v1')
  expect(logistic).toBeTruthy()
  await chooseModel(page, logistic)
  const posted = page.waitForResponse(response => response.request().method() === 'POST' && response.url().endsWith('/api/v1/repository-syncs'))
  await page.getByRole('button', { name: '开始分析', exact: true }).click()
  const job = await (await posted).json()
  const record = page.getByRole('article', { name: `分析记录 ${job.syncId}`, exact: true })
  await expect(record.getByRole('button', { name: '更多操作', exact: true })).toBeVisible({ timeout: 120000 })
  await completedJob(page.request, job.syncId)
  await record.getByRole('button', { name: '更多操作', exact: true }).click()
  await page.getByRole('menuitem', { name: '打开结果', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/analyses/${job.syncId}/commits`))
  await expect(page.getByRole('search', { name: '提交筛选' })).toBeVisible({ timeout: 30000 })
  await expect(page.getByRole('button', { name: '查看数据集', exact: true })).toBeVisible({ timeout: 30000 })
  return { project, syncId: job.syncId as string }
}
