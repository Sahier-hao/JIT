import { render, screen } from '@/lib/test-utils'
import { expect, it } from 'vitest'
import { ModelCardView } from '@/features/models/components/ModelCardView'
import type { ModelCard } from '@/features/models/modelCardClient'

function card(overrides: Partial<ModelCard> = {}): ModelCard {
  const metric = (value: number | null, reason: string | null = null) => ({ value, reason })
  return {
    available: true, reason: null, modelId: 'model-1', name: '决策树', method: 'decision-tree-v1',
    featureSchemaVersion: 'kamei14-git-v1', calibrated: false, calibration: null, runId: 'run-1', artifactRunId: 'artifact-1',
    modelSha256: 'a'.repeat(64), datasetVersion: 'data-v1', datasetSha256: 'b'.repeat(64),
    metricSet: 'metric-set-v2', threshold: 0.5, splitRule: '时间切分 70/15/15',
    maturity: null,
    dataScale: { records: 30, featureWidth: 14 },
    trainingPerformance: { durationSeconds: 1.2, recordsPerSecond: 20 },
    diagnostics: { available: false, reason: '模型产物已直接记录三档指标' },
    source: { publisher: 'collected', revision: 'abc' },
    lifecycleState: 'released',
    lifecycleLabel: '已发布',
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    modelInterface: { input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1' },
    evaluation: {
      available: false, reason: '未评估', reportId: null, status: null, summary: null, reasons: [],
      protocol: null, sample: null, languages: [], commitMetrics: null, metricReasons: {},
      lineMetrics: null, latency: null, sampleThresholds: null, approvedBy: null, generatedAt: null,
    },
    research: null,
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
    lifecycleState: 'trial', lifecycleLabel: '试用',
    usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: '由管理员部署的试用包提供' },
    modelInterface: { input: 'pinned-git-commit', languages: ['java', 'python'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
    trial: { input: 'pinned-git-commit', languages: ['java', 'python'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution', prPredictionSupported: true },
    partitions: [],
  })}/>)
  expect(screen.getByText('管理员预装 · 由管理员部署的试用包提供')).toBeVisible()
  expect(screen.getByText('管理员预装模型包')).toBeVisible()
  expect(screen.getByText('固定 Git 提交及代码改动')).toBeVisible()
  expect(screen.getByText('Java、Python')).toBeVisible()
  expect(screen.getByText('LIME 词元贡献')).toBeVisible()
  expect(screen.getByText('试用（trial）')).toBeVisible()
  expect(screen.getAllByText('未评估').length).toBeGreaterThan(0)
  expect(screen.getByText('仅用于 PR 分析')).toBeVisible()
  expect(screen.getByText('PR 审查 → 选模型或换模型')).toBeVisible()
})

it('shows both branch and PR entry points when the runtime declares both', () => {
  render(<ModelCardView card={card({
    lifecycleState: 'trial', lifecycleLabel: '试用',
    repositoryPredictionSupported: true,
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    modelInterface: { input: 'code-text-and-commit-features', languages: ['java'], tasks: ['commit-score'], explanationKind: 'expert-occlusion-semantic-block' },
    trial: { input: 'code-text-and-commit-features', languages: ['java'], tasks: ['commit-score'], explanationKind: 'expert-occlusion-semantic-block', prPredictionSupported: true },
    partitions: [],
  })}/>)
  expect(screen.getByText('可用于分支和 PR')).toBeVisible()
  expect(screen.getByText('分支分析')).toBeVisible()
  expect(screen.getByText('项目分析 → 选模型或换模型')).toBeVisible()
  expect(screen.getByText('PR 审查')).toBeVisible()
  expect(screen.getByText('PR 审查 → 选模型或换模型')).toBeVisible()
  expect(screen.queryByText('仅用于 PR 分析')).not.toBeInTheDocument()
})

it('shows the candidate lifecycle without claiming a release', () => {
  render(<ModelCardView card={card({
    lifecycleState: 'candidate', lifecycleLabel: '候选',
    usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: null },
    modelInterface: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score'], explanationKind: 'lime-token-contribution' },
    trial: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score'], explanationKind: 'lime-token-contribution', prPredictionSupported: true },
    partitions: [],
  })}/>)
  expect(screen.getByText('候选（candidate）')).toBeVisible()
  expect(screen.getAllByText('未评估').length).toBeGreaterThan(0)
  expect(screen.queryByText('发布合格')).not.toBeInTheDocument()
})

it('shows a released research model with its evaluation report', () => {
  render(<ModelCardView card={card({
    lifecycleState: 'released', lifecycleLabel: '已发布',
    usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: null },
    modelInterface: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
    trial: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution', prPredictionSupported: true },
    partitions: [],
    evaluation: {
      available: true, reason: null, reportId: 'f'.repeat(64), status: 'qualified',
      summary: '外部 PR 样本上优于基线', reasons: [],
      protocol: { name: 'external-pr-commit-evaluation', version: '1' },
      sample: { repositories: [{ name: 'apache/ant-ivy' }], commitCount: 300, positiveCount: 24, lineCount: 1200 },
      languages: ['java'],
      commitMetrics: { averagePrecision: 0.42, rocAuc: 0.78, recall20Loc: 0.31, popt: 0.86 },
      metricReasons: {},
      lineMetrics: { available: true, top1: 0.2, top5: 0.5, mrr: 0.33, recall20PercentLines: 0.4, reason: null },
      latency: { p50Ms: 120, p95Ms: 300, device: 'cpu', reason: null },
      sampleThresholds: { minCommits: 200, minPositiveCommits: 20, met: true, reasons: [] },
      approvedBy: 'admin', generatedAt: '2026-12-04T00:00:00Z',
      createdBy: 'admin', createdAt: '2026-12-04T00:00:00Z',
    },
  })}/>)
  expect(screen.getByText('已发布（released）')).toBeVisible()
  expect(screen.getByText(/发布合格 · 外部 PR 样本上优于基线/)).toBeVisible()
  expect(screen.getByText(/AP 0.4200/)).toBeVisible()
  expect(screen.getByText(/Recall@20%LOC 31.0%/)).toBeVisible()
  expect(screen.getByText(/p50 120 ms/)).toBeVisible()
  expect(screen.getByText(/apache\/ant-ivy/)).toBeVisible()
})

it('shows user research training metrics and explicit missing partitions', () => {
  render(<ModelCardView card={card({
    lifecycleState: 'trial', lifecycleLabel: '试用',
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: '该语义模型由账户在自建文本数据上训练' },
    modelInterface: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
    trial: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution', prPredictionSupported: true },
    partitions: [],
    research: {
      available: true,
      datasetVersion: 'repo-data-v1',
      datasetVersions: ['repo-data-v1'],
      datasetVersionReason: null,
      split: 'temporal-70-15-15',
      metrics: { averagePrecision: { value: 0.35, reason: null }, rocAuc: { value: 0.72, reason: null } },
      metricsByPartition: {
        train: { label: '拟合诊断', available: true, metrics: { averagePrecision: { value: 0.8, reason: null } }, reason: null },
        validation: { label: '模型选择背景', available: false, metrics: null, reason: '验证分区没有正例' },
        test: { label: '冻结泛化评价', available: true, metrics: { averagePrecision: { value: 0.35, reason: null }, rocAuc: { value: 0.72, reason: null } }, reason: null },
      },
      dataScale: { trainRows: 100, testRows: 20, languages: ['java'] },
      reason: null,
    },
  })}/>)
  expect(screen.getByRole('heading', { name: '训练指标' })).toBeVisible()
  expect(screen.getByText(/AP 0.3500 · ROC-AUC 0.7200/)).toBeVisible()
  expect(screen.getByText('repo-data-v1')).toBeVisible()
  expect(screen.getByText('temporal-70-15-15')).toBeVisible()
  expect(screen.getByText('验证分区没有正例')).toBeVisible()
  expect(screen.getByText('账户自训模型包')).toBeVisible()
})

it('shows the semantic encoder and three-scheme evidence on a trial card', () => {
  const metric = (value: number) => ({ value, reason: null })
  const scheme = (ap: number) => ({ metrics: {
    averagePrecision: metric(ap), rocAuc: metric(0.8), popt: metric(0.6), recall20Loc: metric(0.3),
  } })
  render(<ModelCardView card={card({
    method: 'codebert-semantic-user-v1', featureSchemaVersion: 'codebert-semantic-pr-v1',
    trial: { input: 'code-text-and-commit-features', languages: ['java'], tasks: ['commit-score'], explanationKind: 'expert-occlusion-semantic-block', prPredictionSupported: true },
    research: {
      available: true, datasetVersion: 'data-v1', datasetVersions: ['data-v1'], datasetVersionReason: null,
      split: 'temporal-70-15-15', metrics: metric(0.4),
      metricsByPartition: {
        train: { label: '训练', available: true, metrics: metric(0.5), reason: null },
        validation: { label: '验证', available: true, metrics: metric(0.4), reason: null },
        test: { label: '测试', available: true, metrics: metric(0.4), reason: null },
      },
      dataScale: { trainRows: 725, testRows: 156, languages: ['java'] }, reason: null,
      encoder: { model: 'microsoft/codebert-base', revision: '3b0952feddeffad0063f274080e3c23d75e7eb39', weightsSha256: '28b61fd8fa069f6bc966f4cb9572a4026ab2a784fca8fb224020d91b744e32d6' },
      truncation: { rule: 'diff-bound-v1', maxLinesPerFile: 80, maxBytesPerCommit: 8192 },
      timing: { encodingSeconds: 120 }, embedding: { cacheStatus: 'built' },
      schemes: { 'expert-only': scheme(0.2), 'semantic-only': scheme(0.1), fused: scheme(0.4) },
    },
  })}/>)
  expect(screen.getByText('代码文本 + 提交特征')).toBeVisible()
  expect(screen.getByText('编码器')).toBeVisible()
  expect(screen.getByText(/microsoft\/codebert-base/)).toBeVisible()
  expect(screen.getByText('截断规则')).toBeVisible()
  expect(screen.getByText('仅语义')).toBeVisible()
  expect(screen.getByText('语义 + 专家')).toBeVisible()
})

it('shows calibration parent, before/after metrics, reliability curve and equivalent table', () => {
  const report = (brier: number, ece: number, mean: number, observed: number) => ({
    status: 'computed', label: '测试分区', reason: null, records: 100, positives: 30, negatives: 70,
    brier, logLoss: 0.4, ece,
    buckets: Array.from({ length: 10 }, (_, index) => ({
      index, range: [index / 10, (index + 1) / 10] as [number, number],
      records: index === 9 ? 30 : 8,
      share: index === 9 ? 0.3 : 0.08,
      meanPredicted: index === 9 ? mean : (index + 0.5) / 10,
      observedRate: index === 9 ? observed : (index + 0.5) / 10,
      difference: index === 9 ? Math.abs(mean - observed) : 0,
    })),
  })
  render(<ModelCardView card={card({
    calibrated: true, name: '决策树（isotonic 保序回归校准）',
    calibration: {
      parentModelId: '11111111-1111-1111-1111-111111111111', parentName: '决策树',
      parentRunId: 'a'.repeat(64), parentModelSha256: 'b'.repeat(64),
      method: 'isotonic', methodLabel: 'isotonic 保序回归', calibratorSha256: 'c'.repeat(64),
      selectionRule: '验证集 Brier 较小者优先；相同则 log loss；仍相同选择 Platt。',
      selectionCompared: 'brier',
      before: report(0.19, 0.06, 0.62, 0.5), after: report(0.18, 0.03, 0.58, 0.5),
      validation: { status: 'computed', label: '验证分区', reason: null, records: 100, positives: 30, negatives: 70, brier: 0.17, logLoss: 0.4, ece: 0.02, buckets: [] },
      candidates: [
        { method: 'platt', label: 'Platt / sigmoid', valid: true, reason: null, strictlyMonotonic: true, validation: report(0.18, 0.04, 0.6, 0.5) },
        { method: 'isotonic', label: 'isotonic 保序回归', valid: true, reason: null, strictlyMonotonic: false, validation: report(0.17, 0.02, 0.6, 0.5) },
      ],
      ranking: {
        members: 100, tieRule: 'risk-desc,time-desc,id-asc',
        before: { averagePrecision: { value: 0.6, reason: null }, popt: { value: 0.9, reason: null } },
        after: { averagePrecision: { value: 0.59, reason: null }, popt: { value: 0.89, reason: null } },
        ties: { createdRecords: 12, groups: 2, maxGroup: 8 },
      },
      thresholds: { high: 0.25, medium: 0.1, meaning: '审查优先档，不是确诊概率。' },
      createdAt: null,
    },
  })}/>)
  expect(screen.getByRole('heading', { name: '概率校准' })).toBeVisible()
  expect(screen.getByText(/测试集 Brier 0.1900 → 0.1800/)).toBeVisible()
  expect(screen.getByText('父模型')).toBeVisible()
  expect(screen.getByRole('img', { name: '校准可靠性曲线' })).toBeVisible()
  expect(screen.getByText('区间')).toBeVisible()
  expect(screen.getByText(/12 条记录进入 2 个并列组/)).toBeVisible()
  expect(screen.getByRole('heading', { name: '分区指标（校准后）' })).toBeVisible()
})
