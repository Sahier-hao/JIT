import { render, screen, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { response } from '@/features/projects/projectActivity.fixture'
import { MyModelsPage } from '@/features/models/pages/MyModelsPage'

afterEach(() => vi.restoreAllMocks())

it('marks model purpose and offers v2 retraining for legacy models', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input).endsWith('/api/v1/user/models')) return response({ models: [
      { modelId: 'v2-model', name: 'Wide&Deep · v2', method: 'wide-deep-v1', featureSchemaVersion: 'kamei14-git-v2',
        state: 'ready', enabled: true, parameters: null, datasetVersion: 'repo-v2', mine: true, shared: false,
        repositoryPredictionSupported: true, prPredictionSupported: true,
        usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
        interface: { input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1' } },
      { modelId: 'v1-model', name: 'Wide&Deep · v1', method: 'wide-deep-v1', featureSchemaVersion: 'kamei14-git-v1',
        state: 'ready', enabled: true, parameters: null, datasetVersion: 'old-v1', mine: true, shared: false,
        usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null } },
      { modelId: 'semantic-model', name: '语义模型', method: 'logistic-regression-l2-v1', featureSchemaVersion: 'kamei14-semantic-codebert-v1',
        state: 'ready', enabled: true, mine: true, shared: false, repositoryPredictionSupported: false,
        usage: { kind: 'import-only', label: '只能导入', trainable: false, reason: '需要离线生成的语义向量' } },
      { modelId: 'jitline', name: 'JITLine · 多语言试用', method: 'jitline', featureSchemaVersion: 'jitline-git-multilanguage-v1',
        state: 'ready', enabled: true, mine: false, shared: true, repositoryPredictionSupported: false, prPredictionSupported: true,
        research: true, lifecycleState: 'trial', lifecycleLabel: '试用',
        usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: '由管理员部署的试用包提供' },
        interface: { input: 'pinned-git-commit', languages: ['c', 'cpp', 'go', 'javascript', 'python', 'typescript'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' } },
    ] })
    if (String(input).endsWith('/api/v1/model-cards/jitline')) return response({
      modelId: 'jitline', name: 'JITLine · 多语言试用', method: 'jitline', available: true,
      featureSchemaVersion: 'jitline-git-multilanguage-v1', input: 'pinned-git-commit', languages: ['cpp', 'python'],
      tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution', limitations: [],
      compatibility: { prPredictionSupported: true },
    })
    return response({})
  })
  const navigate = vi.fn()
  render(<MyModelsPage navigate={navigate} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('可用于分支和 PR')).toBeVisible()
  expect(screen.getAllByText('可训练')).toHaveLength(2)
  expect(screen.getByText('只能导入')).toBeVisible()
  expect(screen.getByText('管理员预装')).toBeVisible()
  expect(screen.getAllByText('不可用于仓库分析').length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText(/旧版 kamei14-git-v1 口径/)).toBeVisible()
  expect(screen.getByText('仅用于 PR 分析')).toBeVisible()
  const research = within(screen.getByRole('region', { name: '研究模型' }))
  expect(research.getByText('试用')).toBeVisible()
  expect(research.getByText(/覆盖语言 C、C\+\+、Go、JavaScript、Python、TypeScript/)).toBeVisible()
  await userEvent.click(research.getByRole('button', { name: '查看模型详情' }))
  expect(await screen.findByText('C++、Python')).toBeVisible()
  expect(screen.getByText('LIME 词元贡献')).toBeVisible()
  await userEvent.click(within(screen.getByRole('dialog')).getAllByRole('button', { name: '关闭' }).at(-1)!)
  await userEvent.click(research.getByRole('button', { name: '去 PR 使用' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'repositories' })
  await userEvent.click(screen.getByRole('button', { name: '用 v2 口径重训' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'my-training', schema: 'kamei14-git-v2' })
})
