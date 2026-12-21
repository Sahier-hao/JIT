import type { ProjectEvent, TrendView } from '@/features/projects/projectActivityClient'
export const PROJECT = '11111111-1111-4111-8111-111111111111'
export const NOW = '2026-10-29T00:00:00Z'
export const GROUP = { groupId: 'g1', branch: 'main', modelId: 'model-original', runId: 'run-original', featureSchemaVersion: 'jit-v1', distributionRule: 'repo-distribution-v1', sourceSyncIds: ['s1', 's2'] }
export const modelChoices = [
  { modelId: 'model-original', name: '原固定模型', method: 'lr', state: 'ready', enabled: true, repositoryPredictionSupported: true, isDefault: false },
  { modelId: 'model-new', name: '新默认模型', method: 'lr', state: 'ready', enabled: true, repositoryPredictionSupported: true, isDefault: true },
  { modelId: 'model-disabled', name: '停用模型', method: 'lr', state: 'ready', enabled: false, repositoryPredictionSupported: true, isDefault: false },
]
export function prPage(overrides: Record<string, unknown> = {}) { return { repositoryId: PROJECT, supported: true, owner: 'example', name: 'project', pullRequests: [{ number: 12, title: '修复边界', author: 'author', url: 'https://github.com/example/project/pull/12', updatedAt: NOW, remoteState: 'open', draft: false, snapshotId: 'v1', analysisStatus: 'completed', modelId: 'model-original', syncId: 's1' }], page: 1, hasMore: false, checkedAt: NOW, ...overrides } }
export function prBatch(overrides: Record<string, unknown> = {}) { return { batchId: 'batch-1', repositoryId: PROJECT, modelId: 'model-original', status: 'partial', discoveryComplete: true, discovered: 2, retryOf: null, scope: { kind: 'all' }, cancelRequested: false, cancelledAt: null, createdAt: NOW, updatedAt: NOW, completedAt: NOW, error: null, counts: { pending: 0, queued: 0, running: 0, completed: 1, failed: 1, cancelled: 0, interrupted: 0, skipped: 0 }, submission: { pending: 0, submitted: 1, reused: 0, failed: 1, skipped: 0 }, items: [
  { number: 12, status: 'submitted', effectiveStatus: 'queued', snapshotId: 'v1', syncId: 's1', modelId: 'model-original', errorCode: null, errorMessage: null, updatedAt: NOW },
  { number: 13, status: 'failed', effectiveStatus: 'failed', snapshotId: null, syncId: null, modelId: 'model-original', errorCode: 'PR_SOURCE_UNAVAILABLE', errorMessage: '该 PR 暂时不可读', updatedAt: NOW },
], ...overrides } }
export function tracking(overrides: Record<string, unknown> = {}) { return { repositoryId: PROJECT, supported: true, enabled: false, modelId: 'model-original', intervalSeconds: 300, status: 'paused', lastCheckedAt: null, nextCheckAt: null, errorCode: null, ...overrides } }
export function trendView(overrides: Partial<TrendView> = {}): TrendView { return { repositoryId: PROJECT, viewId: 'view-fixed', mode: 'group', group: GROUP, sourceSyncIds: ['s1', 's2'], createdAt: NOW, start: '2026-10-01', end: '2026-10-29', grain: 'week', timezone: 'UTC+08:00', minSample: 20, hasNewSources: false,
  summary: { commitCount: 30, scoredCount: 26, unknownCount: 4, highCount: 4, highRate: 4 / 26, riskMean: .37, rateReason: null },
  buckets: [
    { start: '2026-10-01', end: '2026-10-08', commitCount: 24, scoredCount: 22, unknownCount: 2, highCount: 3, highRate: 3 / 22, riskMean: .42, rateReason: null, coverage: 'observed', partitions: null },
    { start: '2026-10-08', end: '2026-10-15', commitCount: null, scoredCount: null, unknownCount: null, highCount: null, highRate: null, riskMean: null, rateReason: '未证明覆盖', coverage: 'unknown', partitions: null },
    { start: '2026-10-15', end: '2026-10-29', commitCount: 6, scoredCount: 4, unknownCount: 2, highCount: 1, highRate: null, riskMean: .55, rateReason: '已评分样本不足 20', coverage: 'observed', partitions: null },
  ], partitionCoverage: { status: 'unknown', reason: 'fixture 未提供分区谱系', preset: null, timezone: null, boundaries: [], partitions: {} }, sources: [{ syncId: 's1', datasetVersion: 'data-1' }, { syncId: 's2', datasetVersion: 'data-2' }], limitations: ['仅代表已保存观测'], ...overrides } }
export function event(overrides: Partial<ProjectEvent> = {}): ProjectEvent { return { eventId: 'event-1', repositoryId: PROJECT, kind: 'analysis-ready', createdAt: NOW, number: 12, snapshotId: 'v2', syncId: 's2', modelId: 'model-original', title: '新版本分析就绪', message: '固定版本结果可供核对，未知分数不计为低风险。', owner: 'example', name: 'project', ...overrides } }
export const MULTI_SIX_LANGUAGES = ['c', 'cpp', 'go', 'javascript', 'python', 'typescript']
export const MULTI_SEVEN_LANGUAGES = [...MULTI_SIX_LANGUAGES, 'java']
const trialBase = {
  state: 'ready', enabled: true, repositoryPredictionSupported: false, prPredictionSupported: true,
  isDefault: false, research: true, lifecycleState: 'trial', lifecycleLabel: '试用',
  usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: null },
}
export const languageModelChoices = [
  {
    ...trialBase, modelId: 'jitline-multi', name: 'JITLine · 多语言试用', method: 'jitline-multilanguage-trial-v1',
    interface: { input: 'pinned-git-commit', languages: MULTI_SIX_LANGUAGES, tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
  },
  {
    ...trialBase, modelId: 'jitsmart', name: 'JIT-Smart · 跨语言试用', method: 'jitsmart-git-multilanguage-v1',
    interface: { input: 'pinned-git-commit', languages: MULTI_SEVEN_LANGUAGES, tasks: ['commit-score', 'line-ranking'], explanationKind: 'line-classifier-score' },
  },
  {
    ...trialBase, modelId: 'jitfine', name: 'JIT-Fine · 跨语言试用', method: 'jitfine-git-multilanguage-v1',
    interface: { input: 'pinned-git-commit', languages: MULTI_SEVEN_LANGUAGES, tasks: ['commit-score', 'line-attention'], explanationKind: 'cls-attention' },
  },
  {
    ...trialBase, modelId: 'deepjit', name: 'DeepJIT · 跨语言试用', method: 'deepjit-message-multilanguage-v1',
    interface: { input: 'pinned-git-commit', languages: MULTI_SEVEN_LANGUAGES, tasks: ['commit-score'], explanationKind: 'commit-message' },
  },
  {
    ...trialBase, modelId: 'jitline-java', name: 'JITLine · Java 试用', method: 'jitline-author-v1',
    interface: { input: 'pinned-git-commit', languages: ['java'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution' },
  },
  {
    modelId: 'table-default', name: '逻辑回归 · 默认', method: 'logistic-regression-l2-v1', state: 'ready', enabled: true,
    repositoryPredictionSupported: true, prPredictionSupported: true, isDefault: true, shared: true,
    lifecycleState: 'released', lifecycleLabel: '已发布',
    usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    interface: { input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1' },
  },
]
export function overview(languages: Array<{ name: string; percent: number; bytes?: number }> = [{ name: 'Java', percent: 97.4, bytes: 974 }]) {
  return {
    repositoryId: PROJECT, supported: true, url: 'https://github.com/example/project', displayName: 'project',
    metadata: null,
    languages: languages.map((item, index) => ({ name: item.name, bytes: item.bytes ?? Math.max(1, 1000 - index), percent: item.percent })),
    activity: [], activityCoverage: null, recentCommits: [], fetchedAt: NOW, errorCode: null, stale: false, retryAfter: null,
  }
}
export const response = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
