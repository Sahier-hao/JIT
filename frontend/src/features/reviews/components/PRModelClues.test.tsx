import { render, screen, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { PRModelClues } from '@/features/reviews/components/PRModelClues'
import { useSnapshotAnalyses } from '@/features/projects/useSnapshotAnalyses'
import { modelChoices, NOW, PROJECT, response } from '@/features/projects/projectActivity.fixture'
const SYNC = '22222222-2222-4222-8222-222222222222'
function job(overrides: Record<string, unknown> = {}) { return { syncId: SYNC, repositoryId: PROJECT, repositoryUrl: 'https://github.com/example/project', branch: 'main', since: null, until: null, commitLimit: 500, requestedStrategy: 'generic-model', status: 'completed', stage: 'completed', datasetVersion: 'data-1', runId: null, modelId: 'model-original', requestedModelId: 'model-original', modelStrategy: 'generic-model', degradeReason: null, trainRecords: null, trainPositives: null, createdAt: NOW, updatedAt: NOW, requestId: null, error: null, sourceKind: 'pr', sourceSnapshotId: 'v1', origin: 'automatic', ...overrides } }
/** 以查询 hook 渲染概览，保留对接口契约与轮询状态的覆盖。 */
function Clues({ snapshotId }: { snapshotId: string }) {
  return <PRModelClues analysis={useSnapshotAnalyses(snapshotId)} exportSnapshotId={snapshotId}/>
}
afterEach(() => vi.restoreAllMocks())
it('keeps legacy HEAD scores readable while disclosing their binding limits', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async path => String(path).endsWith('/repository-models') ? response({ models: modelChoices }) : response({ snapshotId: 'v1', analyses: [{ sync: job(), contextValid: true, bindingKind: 'legacy-head-v1', bindingLimitations: ['未登记独占 base ref'], scores: [{ commitId: 'a'.repeat(40), risk: .7 }] }] }))
  const user = userEvent.setup()
  render(<Clues snapshotId="v1"/>)
  expect(await screen.findByText(/最高 0\.700/)).toBeVisible()
  expect(screen.getByText('模型分数（未校准），不是缺陷概率')).toBeVisible()
  await user.click(screen.getByRole('button', { name: /怎么看代码线索/ }))
  const helpDialog = await screen.findByRole('dialog', { name: '怎么看代码线索' })
  const help = within(helpDialog).getByRole('link', { name: /代码线索先看哪一层/ })
  expect(help).toHaveAttribute('href', '#/docs/reading-results?section=code-clues')
  expect(help).toHaveAttribute('target', '_blank')
  await user.keyboard('{Escape}')
  expect(screen.queryByRole('button', { name: '打开分析' })).not.toBeInTheDocument()
  await user.click(screen.getByText('旧版 HEAD 绑定'))
  expect(screen.getByText(/不能据此认定具有新版任务的独占基准版本/)).toBeVisible()
  expect(screen.getByText('未登记独占 base ref')).toBeVisible()
})
it('does not add legacy warnings to new snapshot-model bindings', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async path => String(path).endsWith('/repository-models') ? response({ models: modelChoices }) : response({ snapshotId: 'v1', analyses: [{ sync: job(), contextValid: true, bindingKind: 'snapshot-model-v1', bindingLimitations: [], scores: [] }] }))
  render(<Clues snapshotId="v1"/>)
  expect(await screen.findByText('尚无分数')).toBeVisible()
  expect(screen.queryByRole('button', { name: '下载分析' })).not.toBeInTheDocument()
  expect(screen.queryByText('旧版 HEAD 绑定')).not.toBeInTheDocument()
})

it('labels a calibrated model as calibrated probability instead of an uncalibrated score', async () => {
  const calibrated = { ...modelChoices[0], calibration: {
    calibrated: true, method: 'platt', methodLabel: 'Platt', calibratorSha256: null,
    parentModelId: null, parentName: null, parentRunId: null,
  } }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async path => String(path).endsWith('/repository-models')
    ? response({ models: [calibrated] })
    : response({ snapshotId: 'v1', analyses: [{ sync: job(), contextValid: true, bindingKind: 'snapshot-model-v1', bindingLimitations: [], scores: [{ commitId: 'a'.repeat(40), risk: .7 }] }] }))
  render(<Clues snapshotId="v1"/>)
  expect(await screen.findByText('校准后概率')).toBeVisible()
  expect(screen.queryByText(/未校准/)).not.toBeInTheDocument()
})

it('uses the displayed analysis and surfaces a renewed access denial', async () => {
  const path = `/api/v1/pr-snapshots/v1/analyses/${SYNC}/export/report`
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input) === path) return Response.json({
      error: { code: 'MODEL_FORBIDDEN', message: '该模型未对当前账户开放' },
    }, { status: 403 })
    if (String(input).endsWith('/repository-models')) return response({ models: modelChoices })
    return response({ snapshotId: 'v1', analyses: [
      { sync: job({ runId: 'saved-run' }), contextValid: true, scores: [{ commitId: 'a'.repeat(40), risk: .4 }] },
    ] })
  })
  const user = userEvent.setup()
  render(<Clues snapshotId="v1"/>)
  await user.click(await screen.findByRole('button', { name: '下载分析' }))
  await user.click(screen.getByRole('menuitem', { name: 'VS Code 报告' }))
  expect(await screen.findByText(/该模型未对当前账户开放/)).toBeVisible()
  expect(fetcher).toHaveBeenCalledWith(path, expect.objectContaining({ method: 'GET' }))
})
