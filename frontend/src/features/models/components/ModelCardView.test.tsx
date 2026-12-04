import { render, screen } from '@/lib/test-utils'
import { expect, it } from 'vitest'
import { ModelCardView } from '@/features/models/components/ModelCardView'
import type { ModelCard } from '@/features/models/modelCardClient'

function card(overrides: Partial<ModelCard> = {}): ModelCard {
  const metric = (value: number | null, reason: string | null = null) => ({ value, reason })
  return {
    available: true, reason: null, modelId: 'model-1', name: '决策树', method: 'decision-tree-v1',
    featureSchemaVersion: 'kamei14-git-v1', runId: 'run-1', artifactRunId: 'artifact-1',
    modelSha256: 'a'.repeat(64), datasetVersion: 'data-v1', datasetSha256: 'b'.repeat(64),
    metricSet: 'metric-set-v2', threshold: 0.5, splitRule: '时间切分 70/15/15',
    maturity: null,
    dataScale: { records: 30, featureWidth: 14 },
    trainingPerformance: { durationSeconds: 1.2, recordsPerSecond: 20 },
    diagnostics: { available: false, reason: '模型产物已直接记录三档指标' },
    source: { publisher: 'collected', revision: 'abc' },
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    modelInterface: { input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1' },
    partitions: [
      { name: 'train', label: '拟合诊断', available: true, source: 'artifact', reason: null, metrics: { averagePrecision: metric(0.8), rocAuc: metric(0.9) }, records: 20, positives: 4, negatives: 16, start: null, end: null },
      { name: 'validation', label: '模型选择背景', available: true, source: 'artifact', reason: null, metrics: { averagePrecision: metric(0.7), rocAuc: metric(0.8) }, records: 5, positives: 2, negatives: 3, start: null, end: null },
      { name: 'test', label: '冻结泛化评价', available: true, source: 'artifact', reason: null, metrics: { averagePrecision: metric(0.6), rocAuc: metric(0.7) }, records: 5, positives: 2, negatives: 3, start: null, end: null },
    ],
    limitations: ['历史标签只表示未观测与已观测，不是完整缺陷事实。'],
    benefit: {
      available: true, reason: null, reportVersion: 3,
      protocol: { name: 'review-benefit-v3', budgetRule: 'continue-whole-commit' },
      comparisons: {
        modelVsTime: { recall20LocInterval: { validRuns: 1000, reason: null } },
        modelVsLoc: { recall20LocInterval: { validRuns: 0, reason: '时间块不足' } },
      },
      conclusion: { sentence: '模型排序低于时间顺序和随机策略。' },
      test: { records: 5, positives: 2, budgetLoc: 20, totalLoc: 100 },
      boundary: { crossModelRanking: false },
      strategies: {
        model: { recall20Loc: metric(0.1), popt: metric(0.2), ifa: metric(3), coverage: { issuesCovered: 1, positives: 2 } },
        time: { recall20Loc: metric(0.3), popt: metric(0.4), ifa: metric(1), coverage: { issuesCovered: 2, positives: 2 } },
        random: { recall20Loc: { mean: 0.25, std: 0.05, reason: null }, popt: { mean: 0.35, std: 0.04, reason: null }, ifa: { mean: 2, std: 1, reason: null } },
      },
      limitations: ['回顾性评估，不代表在线效果。'],
    },
    release: {
      available: false,
      reason: '尚无匹配的发布资格报告',
      reportId: null,
      status: 'not-evaluated',
      policy: null,
      gates: [],
      macro: null,
      projects: [],
      approvedDefault: null,
    },
    ...overrides,
  }
}

it('separates fit, validation and frozen test evidence and shows adverse benefit', () => {
  render(<ModelCardView card={card()}/>)
  expect(screen.getByRole('heading', { name: '拟合诊断' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '使用条件' })).toBeVisible()
  expect(screen.getByText('可训练')).toBeVisible()
  expect(screen.getByText('提交度量')).toBeVisible()
  expect(screen.getByText('遮挡式特征归因')).toBeVisible()
  expect(screen.getByRole('heading', { name: '模型选择背景' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '冻结泛化评价' })).toBeVisible()
  expect(screen.getByText('模型排序低于时间顺序和随机策略。')).toBeVisible()
  expect(screen.getByText('25.0%')).toBeVisible()
  expect(screen.queryByRole('button', { name: /设为默认|停用|重训/ })).not.toBeInTheDocument()
})

it('keeps unavailable reasons and missing partition evidence explicit', () => {
  render(<ModelCardView card={card({
    available: false,
    reason: '模型产物损坏',
    partitions: [
      { name: 'train', label: '拟合诊断', available: false, source: 'not-recorded', reason: '旧模型未记录训练指标', metrics: null, records: 20, positives: 4, negatives: 16, start: null, end: null },
      { name: 'validation', label: '模型选择背景', available: false, source: 'not-recorded', reason: '旧模型未记录验证指标', metrics: null, records: 5, positives: 2, negatives: 3, start: null, end: null },
      { name: 'test', label: '冻结泛化评价', available: true, source: 'artifact', reason: null, metrics: { averagePrecision: { value: null, reason: '测试分区没有正例' } }, records: 5, positives: 0, negatives: 5, start: null, end: null },
    ],
  })}/>)
  expect(screen.getAllByText('模型产物损坏').length).toBeGreaterThan(0)
  expect(screen.getByText('旧模型未记录训练指标')).toBeVisible()
  expect(screen.getByText('测试分区没有正例')).toBeVisible()
})

it('shows release qualification separately from training and lists the failed project gate', () => {
  render(<ModelCardView card={card({
    release: {
      available: true,
      reason: null,
      reportId: 'e'.repeat(64),
      status: 'unqualified',
      policy: { id: 'jit-release-v1' },
      gates: [
        { id: 'project:vue', passed: false, reasons: ['rocAuc is below 0.65'] },
        { id: 'macro-effort', passed: true, reasons: [] },
      ],
      macro: {
        metrics: { recall20Loc: 0.1, popt: 0.9 },
        baselines: {
          recall20Loc: { time: 0.2, random: 0.15 },
          popt: { time: 0.6, random: 0.5 },
        },
      },
      projects: [
        { project: 'commons', metrics: { averagePrecision: { value: 0.4, reason: null }, rocAuc: { value: 0.7, reason: null } } },
        { project: 'vue', metrics: { averagePrecision: { value: 0.6, reason: null }, rocAuc: { value: 0.72, reason: null } } },
      ],
      approvedDefault: null,
    },
  })}/>)
  expect(screen.getByRole('heading', { name: '发布资格' })).toBeVisible()
  expect(screen.getByText('未通过正式发布门槛')).toBeVisible()
  expect(screen.getByText(/project:vue/)).toBeVisible()
  expect(screen.getByText(/rocAuc is below 0.65/)).toBeVisible()
  expect(screen.getByText('未批准')).toBeVisible()
  expect(screen.getByText(/commons · 0.4000/)).toBeVisible()
  expect(screen.getByText('-0.1000')).toBeVisible()
  expect(screen.getByText('+0.3000')).toBeVisible()
})

it('marks an import-only model and keeps the reason visible', () => {
  render(<ModelCardView card={card({
    usage: { kind: 'import-only', label: '只能导入', trainable: false, reason: '需要离线生成的语义向量' },
    modelInterface: { input: null, languages: null, tasks: [], explanationKind: null },
  })}/>)
  expect(screen.getByText('只能导入 · 需要离线生成的语义向量')).toBeVisible()
  expect(screen.queryByRole('button', { name: /重训/ })).not.toBeInTheDocument()
})

it('shows a preinstalled trial with its declared language coverage', () => {
  render(<ModelCardView card={card({
    usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: '由管理员部署的试用包提供' },
    modelInterface: { input: 'pinned-git-commit', languages: ['java', 'python'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
    trial: { input: 'pinned-git-commit', languages: ['java', 'python'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution', prPredictionSupported: true },
    partitions: [],
  })}/>)
  expect(screen.getByText('管理员预装 · 由管理员部署的试用包提供')).toBeVisible()
  expect(screen.getByText('固定 Git 提交及代码改动')).toBeVisible()
  expect(screen.getByText('Java、Python')).toBeVisible()
  expect(screen.getByText('LIME 词元贡献')).toBeVisible()
})
