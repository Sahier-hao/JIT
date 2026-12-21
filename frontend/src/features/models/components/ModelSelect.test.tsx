import { render, screen } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { ModelSelect } from '@/features/models/components/ModelSelect'
import type { ModelChoice } from '@/features/models/modelClient'

function model(overrides: Partial<ModelChoice>): ModelChoice {
  return {
    modelId: 'model-1',
    name: '模型',
    method: 'method-v1',
    state: 'ready',
    enabled: true,
    isDefault: false,
    mine: false,
    shared: true,
    repositoryPredictionSupported: true,
    prPredictionSupported: true,
    lifecycleState: 'released',
    lifecycleLabel: '已发布',
    research: false,
    calibration: null,
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    modelInterface: { input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1' },
    ...overrides,
  }
}

it('groups paper trial models separately from shared models', async () => {
  const user = userEvent.setup()
  render(<ModelSelect
    models={[
      model({
        modelId: 'trial', name: 'JITLine · 多语言试用',
        repositoryPredictionSupported: true, prPredictionSupported: true, research: true,
        lifecycleState: 'trial', lifecycleLabel: '试用',
        usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: '由管理员部署的试用包提供' },
        modelInterface: {
          input: 'pinned-git-commit',
          languages: ['c', 'cpp', 'go', 'javascript', 'python', 'typescript'],
          tasks: ['commit-score', 'line-ranking'],
          explanationKind: 'lime-token-contribution',
        },
      }),
      model({ modelId: 'shared', name: '共享逻辑回归' }),
      model({ modelId: 'mine', name: '我的决策树', mine: true, shared: false }),
    ]}
    value="" onValueChange={vi.fn()} label="模型"
  />)

  await user.click(screen.getByRole('combobox', { name: '模型' }))

  expect(await screen.findByText('语义模型（试用）')).toBeVisible()
  expect(await screen.findByRole('option', { name: 'JITLine · 多语言试用 · 六语言（不含 Java）' })).toBeVisible()
  expect(await screen.findByRole('option', { name: '共享逻辑回归' })).toBeVisible()
  expect(await screen.findByRole('option', { name: '我的决策树' })).toBeVisible()
})

it('moves released research models into their own group and shows Java coverage', async () => {
  const user = userEvent.setup()
  render(<ModelSelect
    models={[
      model({
        modelId: 'released', name: 'JITLine · Java',
        repositoryPredictionSupported: true, prPredictionSupported: true, research: true,
        lifecycleState: 'released', lifecycleLabel: '已发布',
        usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: null },
        modelInterface: {
          input: 'pinned-git-commit', languages: ['java'],
          tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution',
        },
      }),
      model({ modelId: 'shared', name: '共享逻辑回归' }),
    ]}
    value="" onValueChange={vi.fn()} label="模型"
  />)
  await user.click(screen.getByRole('combobox', { name: '模型' }))
  expect(await screen.findByText('语义模型（已发布）')).toBeVisible()
  expect(screen.queryByText('语义模型（试用）')).not.toBeInTheDocument()
  expect(await screen.findByRole('option', { name: 'JITLine · Java · Java' })).toBeVisible()
})
