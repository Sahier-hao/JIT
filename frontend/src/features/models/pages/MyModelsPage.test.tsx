import { render, screen, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { response } from '@/features/projects/projectActivity.fixture'
import { MyModelsPage } from '@/features/models/pages/MyModelsPage'

afterEach(() => vi.restoreAllMocks())

it('browses model groups and keeps purpose, lifecycle and evaluation available', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input).endsWith('/api/v1/user/models')) return response({ models: [
      { modelId: 'v2-model', name: 'Wide&Deep · v2', method: 'wide-deep-v1', featureSchemaVersion: 'kamei14-git-v2',
        state: 'ready', enabled: true, parameters: null, datasetVersion: 'repo-v2', mine: true, shared: false,
        repositoryPredictionSupported: true, prPredictionSupported: true, lifecycleState: 'released', lifecycleLabel: '已发布',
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
    if (String(input).endsWith('/api/v1/model-cards/v2-model')) return response({
      modelId: 'v2-model', name: 'Wide&Deep · v2', method: 'wide-deep-v1', available: true,
      input: 'commit-features', languages: [], tasks: [],
      evaluation: { available: true, status: 'approved', summary: '冻结测试集评价已通过。', languages: ['python'], generatedAt: '2026-12-01T00:00:00Z' },
      limitations: [],
    })
    return response({})
  })
  const navigate = vi.fn()
  render(<MyModelsPage navigate={navigate} onLoginRequired={vi.fn()}/>)
  const mine = await screen.findByRole('region', { name: '我的模型' })
  expect(within(mine).getByText('Wide&Deep · v2')).toBeVisible()
  expect((await screen.findAllByText('可用于分支和 PR')).length).toBeGreaterThanOrEqual(1)
  expect(screen.getAllByText('可训练').length).toBeGreaterThanOrEqual(1)
  expect(await screen.findByText('冻结测试集评价已通过。')).toBeVisible()
  expect(screen.getByText('已批准')).toBeVisible()

  await userEvent.click(within(mine).getByText('语义模型'))
  expect(await screen.findByText('只能导入')).toBeVisible()
  expect(screen.getAllByText('不可用于仓库分析').length).toBeGreaterThanOrEqual(1)

  await userEvent.click(within(mine).getByText('Wide&Deep · v1'))
  expect(await screen.findByText(/旧版 kamei14-git-v1 口径/)).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: '用 v2 口径重训' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'my-training', schema: 'kamei14-git-v2' })

  await userEvent.click(screen.getByRole('tab', { name: /语义模型/ }))
  const research = await screen.findByRole('region', { name: '语义模型' })
  expect(within(research).getByText('JITLine · 多语言试用')).toBeVisible()
  expect(within(research).getByText('试用')).toBeVisible()
  expect(screen.getByText('C、C++、Go、JavaScript、Python、TypeScript')).toBeVisible()
  expect(screen.getByText('覆盖语言')).toBeVisible()
  expect(screen.getAllByText('仅用于 PR 分析').length).toBeGreaterThanOrEqual(1)
  await userEvent.click(screen.getByRole('button', { name: '查看完整详情' }))
  expect(await screen.findByText('C++、Python')).toBeVisible()
  expect(screen.getAllByText('LIME 词元贡献').length).toBeGreaterThanOrEqual(1)
  await userEvent.click(within(screen.getByRole('dialog')).getAllByRole('button', { name: '关闭' }).at(-1)!)
  await userEvent.click(screen.getByRole('button', { name: '去 PR 使用' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'repositories' })
})

it('starts a probability calibration for an eligible own model and opens the derived model', async () => {
  let calibrated = false
  const parent = {
    modelId: 'parent-model', name: '逻辑回归 · v2', method: 'logistic-regression-l2-v1',
    featureSchemaVersion: 'kamei14-git-v2', state: 'ready', enabled: true,
    mine: true, shared: false, repositoryPredictionSupported: true,
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    calibration: null,
    calibrationEligibility: {
      available: true, code: null, reason: null, calibrated: false, parentModelId: null, method: null,
      validation: { records: 1356, positives: 463, negatives: 893 },
      test: { records: 1358, positives: 471, negatives: 887 },
    },
  }
  const derived = {
    ...parent, modelId: 'calibrated-model', name: '逻辑回归 · v2（isotonic 保序回归校准）',
    calibration: { calibrated: true, method: 'isotonic', methodLabel: 'isotonic 保序回归',
      calibratorSha256: 'a'.repeat(64), parentModelId: 'parent-model', parentName: '逻辑回归 · v2', parentRunId: 'run-1' },
    calibrationEligibility: { ...parent.calibrationEligibility, available: false, calibrated: true,
      reason: '该模型已是校准派生模型' },
  }
  const calls: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    calls.push(`${init?.method ?? 'GET'} ${url}`)
    if (url.endsWith('/api/v1/user/models/parent-model/calibrations')) {
      calibrated = true
      return response({ created: true, model: derived })
    }
    if (url.endsWith('/api/v1/user/models')) {
      return response({ models: calibrated ? [parent, derived] : [parent] })
    }
    return response({})
  })
  render(<MyModelsPage navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  await userEvent.click(await screen.findByRole('button', { name: '概率校准' }))
  expect(screen.getByRole('dialog')).toBeVisible()
  expect(screen.getByText(/验证 1356 条/)).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: '开始校准' }))
  expect(await screen.findByText('已创建校准派生模型')).toBeVisible()
  expect((await screen.findAllByText(/isotonic 保序回归校准/)).length).toBeGreaterThan(0)
  expect(screen.getAllByText('校准后概率').length).toBeGreaterThanOrEqual(1)
  expect(calls).toContain('POST /api/v1/user/models/parent-model/calibrations')
})

it('offers branch and PR entries for a research model that supports both', async () => {
  const model = {
    modelId: 'semantic-model', name: '语义融合模型', method: 'codebert-semantic-lr-user-train-v1',
    featureSchemaVersion: 'codebert-semantic-pr-v1', state: 'ready', enabled: true,
    mine: true, shared: false, repositoryPredictionSupported: true, prPredictionSupported: true,
    research: true, lifecycleState: 'trial', lifecycleLabel: '试用',
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    interface: { input: 'code-text-and-commit-features', languages: ['java'], tasks: ['commit-score'], explanationKind: 'expert-occlusion-semantic-block' },
  }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.endsWith('/api/v1/user/models')) return response({ models: [model] })
    if (url.includes('/api/v1/model-cards/semantic-model')) return response({
      ...model, available: true, input: model.interface.input, languages: model.interface.languages,
      tasks: model.interface.tasks, explanationKind: model.interface.explanationKind, limitations: [],
      evaluation: { available: false, reason: '未评估' },
      compatibility: { repositoryPredictionSupported: true, prPredictionSupported: true },
    })
    return response({})
  })
  const navigate = vi.fn()
  render(<MyModelsPage navigate={navigate} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('语义模型可用于项目分支分析和 PR 审查；分数不是缺陷概率。')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: '去项目分析' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'repositories' })
  expect(screen.getByRole('button', { name: '去 PR 使用' })).toBeVisible()
})
