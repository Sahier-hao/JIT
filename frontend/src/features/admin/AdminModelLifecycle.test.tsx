import { render, screen, waitFor, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { AdminWorkspace } from '@/features/admin/AdminWorkspace'

afterEach(() => vi.restoreAllMocks())

const MODEL = {
  modelId: 'm1', name: 'JITLine · Java 试用', method: 'jitline-author-v1', state: 'ready',
  featureSchemaVersion: 'jitline-git-java-v1', enabled: true, isDefault: false, shared: true,
  releaseState: 'trial', lifecycleState: 'trial', lifecycleLabel: '试用',
}
const LIFECYCLE = {
  modelId: 'm1', state: 'ready', lifecycleState: 'trial', lifecycleLabel: '试用',
  evaluation: { available: false, reason: '未评估' }, reports: [], events: [],
}
const REPORT = {
  kind: 'research-model-evaluation-report', reportVersion: 1,
  model: { modelId: 'm1', artifactRunId: 'a1', modelSha256: 'b'.repeat(64) },
}

function api() {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (path, options) => {
    const url = String(path)
    if (url.endsWith('/api/admin/session')) return Response.json({ authenticated: true, username: 'admin' })
    if (url.endsWith('/api/v1/models?view=registered')) return Response.json({
      models: [{ ...MODEL }], methods: [], readiness: { ready: true, issues: [] },
    })
    if (url.endsWith('/lifecycle') && options?.method === 'POST') {
      return Response.json({ modelId: 'm1', changed: true, fromState: 'trial', toState: 'released',
        lifecycleState: 'released', lifecycleLabel: '已发布', evaluation: { available: true, status: 'qualified' } })
    }
    if (url.endsWith('/lifecycle')) return Response.json(LIFECYCLE)
    return Response.json({ candidates: [] })
  })
}

it('marks a research model candidate, requires a report before publishing and records the action', async () => {
  const fetch = api()
  render(<AdminWorkspace route={{ name: 'admin', view: 'models' }} navigate={vi.fn()}/>)
  const user = userEvent.setup()
  const detail = within(await screen.findByRole('region', { name: '选中模型' }))
  expect(await detail.findByText('生命周期')).toBeVisible()
  expect(await detail.findByText('未评估')).toBeVisible()
  expect(detail.getByRole('button', { name: '标记为候选' })).toBeEnabled()

  await user.click(detail.getByRole('button', { name: '标记为候选' }))
  await waitFor(() => expect(fetch.mock.calls.some(([path, options]) =>
    String(path).endsWith('/lifecycle') && options?.method === 'POST'
    && JSON.parse(String(options?.body)).state === 'candidate')).toBe(true))

  await user.click(detail.getByRole('button', { name: '发布' }))
  const dialog = within(await screen.findByRole('alertdialog'))
  expect(dialog.getByText('请选择或上传评价报告。')).toBeVisible()
  expect(dialog.getByRole('button', { name: '确认发布' })).toBeDisabled()
  await user.upload(dialog.getByLabelText('或上传 JSON 报告'),
    new File([JSON.stringify(REPORT)], 'report.json', { type: 'application/json' }))
  expect(await dialog.findByText(/已选择 report.json/)).toBeVisible()
  await user.click(dialog.getByRole('button', { name: '确认发布' }))

  await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
  expect(await detail.findByText('模型已发布；现有 PR 分析结果未改变。')).toBeVisible()
  const posted = fetch.mock.calls.filter(([, options]) => options?.method === 'POST')
    .map(([, options]) => JSON.parse(String(options?.body)))
  expect(posted.at(-1)).toMatchObject({ state: 'released', report: REPORT })
})
