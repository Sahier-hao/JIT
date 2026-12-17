import { render, screen, waitFor, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { AlgorithmLibraryPage } from '@/features/training/pages/AlgorithmLibraryPage'
import type { MethodChoice } from '@/features/models/modelClient'

afterEach(() => vi.restoreAllMocks())

const DEFINITIONS: [string, string, 'classic' | 'deep', string][] = [
  ['logistic-regression-l2-v1', '逻辑回归 · L2', 'classic', 'linear'],
  ['decision-tree-v1', '决策树 · CART', 'classic', 'tree'],
  ['random-forest-v1', '随机森林 · 200 棵 CART', 'classic', 'forest'],
  ['gaussian-naive-bayes-v1', '高斯朴素贝叶斯', 'classic', 'probabilistic'],
  ['gradient-boosting-v1', '梯度提升树 · 200 棵小树', 'classic', 'boosting'],
  ['mlp-v1', '多层感知机', 'deep', 'mlp'],
  ['tabular-resnet-v1', '表格残差网络', 'deep', 'resnet'],
  ['ft-transformer-v1', '特征 token Transformer', 'deep', 'transformer'],
  ['wide-deep-v1', '宽深双塔', 'deep', 'wide-deep'],
]

const CAPABILITIES = {
  schema: 'multilanguage-jit-capabilities-v1',
  generatedAt: '2026-11-29',
  protocol: {
    splitPreset: 'temporal-70-15-15',
    minimumTestPositives: 20,
    minimumCommitsWithPositives: 20,
    minimumCandidateLines: 1000,
    minimumRepositoriesForGeneralization: 2,
    releaseStatus: 'not-release-qualified',
    evidence: 'docs/evidence/add-multilanguage-jit-validation/README.md',
  },
  modelSelection: 'not-available',
  selectableModels: [],
  languages: [{
    id: 'java', label: 'Java', repository: 'apache/commons-lang',
    records: 2899, positives: 158, testMembers: 435, testPositives: 17,
    commitAveragePrecision: 0.1087, commitRocAuc: 0.6804,
    candidateLines: 76290, candidatePositives: 731,
    commitsWithCandidatesPositive: 132, status: 'exploratory',
    reason: '测试正例 17，低于冻结门槛 20；且只有单仓库',
  }, {
    id: 'javascript', label: 'JavaScript', repository: 'expressjs/express',
    records: 5457, positives: 808, testMembers: 817, testPositives: 78,
    commitAveragePrecision: 0.1952, commitRocAuc: 0.7057,
    candidateLines: 28315, candidatePositives: 3562,
    commitsWithCandidatesPositive: 655, status: 'single-repository-research',
    reason: '仓库内样本满足门槛，但只有单仓库',
  }],
  methods: [{
    id: 'kamei', label: 'Kamei 提交级基线',
    commitLanguages: ['java', 'javascript'], lineLanguages: [],
    status: 'research-baseline', reason: '七语言均为单仓库研究证据',
  }, {
    id: 'deepjit', label: 'DeepJIT', commitLanguages: ['java'], lineLanguages: [],
    status: 'author-input-only', reason: '仅 Java 作者输入完成真实推理',
    trainingInput: '提交说明与提交标签', workspaceAccess: '由管理员部署已验证的消息模型包',
  }],
  boundaries: ['没有新的语言模型通过发布资格。', '仓库内时间切分不是未见仓库泛化。'],
}

function mockBackend(capabilities: unknown = CAPABILITIES) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/training-methods')) return Response.json({
      schema: 'kamei14-git-v2',
      methods: DEFINITIONS.map(method),
    })
    if (url.includes('/capabilities/multilanguage')) return Response.json(capabilities)
    if (url.includes('/repository-models')) return Response.json({ models: [{
      modelId: 'trial-1', name: 'JITLine · 多语言试用', method: 'jitline',
      featureSchemaVersion: 'jitline-git-multilanguage-v1', state: 'ready',
      enabled: true, isDefault: false, lifecycleState: 'trial', lifecycleLabel: '试用',
      research: true, mine: false, shared: true, repositoryPredictionSupported: false,
      prPredictionSupported: true,
      usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: null },
      interface: { input: 'pinned-git-commit',
        languages: ['c', 'cpp', 'go', 'javascript', 'python', 'typescript'],
        tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
    }] })
    return Response.json({})
  })
}

function method([id, name, category, kind]: typeof DEFINITIONS[number], index: number): MethodChoice {
  return {
    method: id, name, label: name, category, available: id !== 'tabular-resnet-v1',
    supportedSchema: true, reason: id === 'tabular-resnet-v1' ? '缺少依赖：torch' : null,
    requires: category === 'deep' ? ['torch'] : [], detail: '冻结训练参数',
    preprocess: category === 'deep' ? ['scale'] : [],
    explanation: { method: 'occlusion-mean-v1', reason: null },
    guide: {
      summary: `${name} 的结构说明。`, strengths: ['结构清楚'], tradeoffs: ['需要验证'],
      whenToUse: '用于算法对照。',
      visual: {
        kind, input: '提交特征', output: '风险分',
        stages: ['输入处理', '模型计算', '风险输出'],
      },
    },
    params: index === 0 ? [{
      name: 'C', label: '正则强度倒数 C', description: '值越大限制越弱。',
      type: 'float', min: 0.01, max: 100, default: 1,
    }] : [],
  }
}

it('browses visual algorithm structures and method details', async () => {
  const fetch = mockBackend()
  const user = userEvent.setup()
  render(<AlgorithmLibraryPage onLoginRequired={vi.fn()}/>)

  expect(await screen.findByRole('heading', { name: '算法库', level: 1 })).toBeVisible()
  expect(await screen.findByText('9 个方法')).toBeVisible()
  await user.click(screen.getByRole('button', { name: '论文与来源' }))
  const refsDialog = await screen.findByRole('dialog', { name: '论文与来源' })
  expect(within(refsDialog).getByRole('link', { name: /提交级方法论文与来源/ }))
    .toHaveAttribute('href', '#/docs/references?section=commit-level-methods')
  await user.keyboard('{Escape}')
  expect(screen.getByRole('img', { name: /逻辑回归 · L2 算法结构图/ })).toBeVisible()
  expect(screen.getByText('正则强度倒数 C')).toBeVisible()

  await user.click(screen.getByRole('button', { name: /决策树 · CART/ }))
  expect(screen.getByRole('img', { name: /决策树 · CART 算法结构图/ })).toBeVisible()

  await user.click(screen.getByRole('radio', { name: /深度 4/ }))
  await waitFor(() => expect(screen.queryByRole('button', { name: /逻辑回归 · L2/ })).not.toBeInTheDocument())
  await user.click(screen.getByRole('button', { name: /表格残差网络/ }))
  expect(screen.getByRole('img', { name: /表格残差网络 算法结构图/ })).toBeVisible()
  expect(screen.getByText('缺少依赖：torch')).toBeVisible()
  expect(screen.getByText('特征标准化')).toBeVisible()
  expect(await screen.findByText('研究与试用')).toBeVisible()
  expect(screen.getByRole('link', { name: '查看证据' })).toHaveAttribute('href',
    '#/docs/multilanguage-capabilities?section=unified-intersection-validation')
  expect(screen.getByText('apache/commons-lang')).toBeVisible()
  expect(screen.getByText('提交说明与提交标签')).toBeVisible()
  expect(screen.getByText('由管理员部署已验证的消息模型包')).toBeVisible()
  expect(await screen.findByText('JITLine · 多语言试用')).toBeVisible()
  expect(screen.getByText(/六语言 · 试用/)).toBeVisible()
  expect(fetch).toHaveBeenCalledTimes(3)
})

it('opens the method named by the address and hands it to training', async () => {
  mockBackend()
  const navigate = vi.fn()
  render(<AlgorithmLibraryPage method="random-forest-v1" navigate={navigate} onLoginRequired={vi.fn()}/>)

  expect(await screen.findByRole('heading', { name: '随机森林 · 200 棵 CART', level: 2 })).toBeVisible()
  expect(screen.getByRole('img', { name: /随机森林 · 200 棵 CART 算法结构图/ })).toBeVisible()

  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '以此方法训练' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'my-training', method: 'random-forest-v1' })

  await user.click(screen.getByRole('button', { name: /决策树 · CART/ }))
  expect(navigate).toHaveBeenCalledWith({ name: 'algorithms', method: 'decision-tree-v1' })
})

it('focuses the selected method parameter region and falls back for unknown methods', async () => {
  mockBackend()
  const view = render(<AlgorithmLibraryPage method="logistic-regression-l2-v1"
    onLoginRequired={vi.fn()}/>)

  const region = await screen.findByRole('region', { name: '可配置参数' })
  await waitFor(() => expect(region).toHaveFocus())
  expect(region).toHaveAttribute('tabindex', '-1')

  view.rerender(<AlgorithmLibraryPage method="missing-method" onLoginRequired={vi.fn()}/>)
  expect(await screen.findByRole('heading', { name: '逻辑回归 · L2', level: 2 })).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

it('keeps an unavailable method from starting a training', async () => {
  mockBackend()
  render(<AlgorithmLibraryPage method="tabular-resnet-v1" navigate={vi.fn()} onLoginRequired={vi.fn()}/>)

  expect(await screen.findByRole('heading', { name: '表格残差网络', level: 2 })).toBeVisible()
  expect(screen.queryByRole('button', { name: '以此方法训练' })).not.toBeInTheDocument()
})

it('shows end-to-end multilanguage evidence with real failures', async () => {
  mockBackend({
    ...CAPABILITIES,
    endToEndEvidence: {
      schema: 'multilanguage-jit-e2e-evidence-v1',
      validatedAt: '2026-12-13',
      protocol: 'temporal-70-15-15 · 普通用户流程',
      repositories: [{
        id: 'python-flask', language: 'Python', repository: 'pallets/flask',
        revision: '49943b5a94413a530761350f04e896f76e8d620e',
        datasetVersion: 'kamei14-git-v2-flask-2016-01-02_2024-11-27',
        window: '2016-01-02–2024-11-27',
        records: 1769, positives: 124, eligibleRecords: 1731, eligiblePositives: 124,
        testMembers: 260, testPositives: 18, textRecords: 1829, textTruncated: 195,
        quality: { completeness: 'problem', consistency: 'problem', accuracy: 'problem' },
        pr: {
          number: 5918, baseSha: 'd8eaaba824655046958d1a97f11780de460c3271',
          headSha: 'a82e942870b6472bb40017349cca772c242eb1ad',
          scoredCommits: 3, totalCommits: 4, scoredLines: 12, filesWithLines: 2,
        },
        branchAnalysis: '完成 1731 条成熟提交评分',
        predictionEvaluation: '测试分区 260 / 18，F1 0.4211',
        totalSeconds: 812.4,
        methods: [{
          method: 'logistic-regression-l2-v1', label: '逻辑回归 · L2', status: 'completed',
          available: true, averagePrecision: 0.4123, rocAuc: 0.7312,
          recall20Loc: 0.3556, popt: 0.7021, seconds: 12.5, records: 265, positives: 15, reason: null,
        }, {
          method: 'codebert-semantic-lr-user-train-v1', label: 'CodeBERT 语义 + 专家 · 逻辑回归',
          status: 'failed', available: false, averagePrecision: null, rocAuc: null,
          recall20Loc: null, popt: null, seconds: 63.2, records: null, positives: null,
          reason: '文本旁车缺少可编码 diff',
        }],
        limitations: ['单仓库仓库内时间切分，不是未见仓库泛化'],
        rigor: {
          schema: 'multilanguage-jit-rigor-v1',
          bootstrap: { runs: 1000, seed: 2026, confidence: 0.95 },
          intersection: { members: 94, positives: 11, memberSha256: 'abc123' },
          methods: {
            'logistic-regression-l2-v1': {
              metrics: {
                averagePrecision: 0.4, rocAuc: 0.7, recall20Loc: 0.3, popt: 0.8,
              },
              intervals: {
                averagePrecision: { low: 0.3, high: 0.5, validRuns: 1000 },
                rocAuc: { low: 0.6, high: 0.8, validRuns: 1000 },
                recall20Loc: { low: 0.1, high: 0.5, validRuns: 1000 },
                popt: { low: 0.7, high: 0.9, validRuns: 1000 },
              },
              comparisons: {
                time: {
                  averagePrecision: { delta: 0.05, low: -0.02, high: 0.12, validRuns: 1000, verdict: 'no-significant-difference' },
                  rocAuc: { delta: 0.02, low: -0.05, high: 0.09, validRuns: 1000, verdict: 'no-significant-difference' },
                  recall20Loc: { delta: 0.01, low: -0.08, high: 0.1, validRuns: 1000, verdict: 'no-significant-difference' },
                  popt: { delta: 0.01, low: -0.03, high: 0.05, validRuns: 1000, verdict: 'no-significant-difference' },
                },
                random: {
                  averagePrecision: { delta: 0.08, low: 0.01, high: 0.15, validRuns: 1000, verdict: 'better' },
                  rocAuc: { delta: 0.03, low: -0.04, high: 0.1, validRuns: 1000, verdict: 'no-significant-difference' },
                  recall20Loc: { delta: 0.02, low: -0.06, high: 0.1, validRuns: 1000, verdict: 'no-significant-difference' },
                  popt: { delta: 0.02, low: -0.02, high: 0.06, validRuns: 1000, verdict: 'no-significant-difference' },
                },
              },
              comparisonSummary: '相对时间顺序：四项指标均无显著差异',
            },
          },
          limitations: ['区间来自测试提交的有放回重采样'],
        },
      }],
      boundaries: ['端到端验证不产生新的可选模型。'],
    },
  })
  render(<AlgorithmLibraryPage onLoginRequired={vi.fn()}/>)

  expect(await screen.findByRole('heading', { name: '端到端验证' })).toBeVisible()
  expect(screen.getByText('pallets/flask')).toBeVisible()
  expect(screen.getByText('0.4123')).toBeVisible()
  expect(screen.getByText('0.7312')).toBeVisible()
  expect(screen.getByText(/PR #5918/)).toBeVisible()
  expect(screen.getByText('文本旁车缺少可编码 diff')).toBeVisible()
  expect(screen.getByText('端到端验证不产生新的可选模型。')).toBeVisible()
  expect(screen.getByText(/统一交集 94 条 \/ 11 正例/)).toBeVisible()
  expect(screen.getByText(/AP 0.4000 \[0.3000, 0.5000\]/)).toBeVisible()
  expect(screen.getByText('相对时间顺序：四项指标均无显著差异')).toBeVisible()
})
