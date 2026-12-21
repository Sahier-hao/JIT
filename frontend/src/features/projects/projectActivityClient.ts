import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, flag, record, recordList, riskNumber, text, textList, textOrNull } from '@/lib/apiContract'
import { parseItem, type PRItem } from '@/features/reviews/prReviewClient'

const root = (id: string) => `/api/v1/repositories/${encodeURIComponent(id)}`
const count = (v: unknown) => { const n = finiteNumber(v); if (!Number.isSafeInteger(n) || n < 0) contractFailed(); return n }
const optionalCount = (v: unknown) => v == null ? null : count(v)
const identity = (raw: unknown, id: string) => { const b = record(raw); if (b.repositoryId !== id) contractFailed('返回内容不属于当前项目'); return b }
export type PRState = 'open' | 'closed' | 'all'
export interface ProjectPRCommit { sha: string; message: string | null; time: string | null }
export interface ProjectPR extends PRItem { draft: boolean; snapshotId: string | null; headSha: string | null; commits: ProjectPRCommit[]; commitCount: number | null; commitsComplete: boolean | null; checkedAt: string | null; analysisStatus: string | null; modelId: string | null; syncId: string | null; maxRisk: number | null; scoredCommits: number | null; featureSource: Record<string, unknown> | null }
export interface ProjectPRPage { repositoryId: string; supported: boolean; owner: string | null; name: string | null; pullRequests: ProjectPR[]; page: number; hasMore: boolean; checkedAt: string | null; errorCode: string | null }
export function parseProjectPRs(raw: unknown, id: string): ProjectPRPage {
  const b = identity(raw, id)
  return {
    repositoryId: id,
    supported: flag(b.supported),
    owner: textOrNull(b.owner),
    name: textOrNull(b.name),
    pullRequests: recordList(b.pullRequests).map(p => ({
      ...parseItem(p),
      draft: flag(p.draft),
      snapshotId: textOrNull(p.snapshotId),
      headSha: textOrNull(p.headSha),
      commits: p.commits == null ? [] : recordList(p.commits).map(item => ({
        sha: text(item.sha),
        message: textOrNull(item.message),
        time: textOrNull(item.time),
      })),
      commitCount: optionalCount(p.commitCount),
      commitsComplete: p.commitsComplete == null ? null : flag(p.commitsComplete),
      checkedAt: textOrNull(p.checkedAt),
      analysisStatus: textOrNull(p.analysisStatus),
      modelId: textOrNull(p.modelId),
      syncId: textOrNull(p.syncId),
      maxRisk: p.maxRisk == null ? null : riskNumber(p.maxRisk),
      scoredCommits: p.scoredCommits == null ? null : count(p.scoredCommits),
      featureSource: p.featureSource == null ? null : record(p.featureSource),
    })),
    page: count(b.page),
    hasMore: flag(b.hasMore),
    checkedAt: textOrNull(b.checkedAt),
    errorCode: textOrNull(b.errorCode),
  }
}
/** 为当前开放 PR 创建或复用一次可追踪批次；进度通过批次接口读取。 */
// 从按钮追到后台时，搜索路径末尾的 pull-requests/analyze 即可找到对应的 Python 路由。
// 例如只分析前 5 条时，scope 是 { kind: "limit", limit: 5 }。未选模型时省略 modelId，由后台解析。
export async function analyzeAllProjectPRs(repositoryId: string, modelId?: string, scope: PRBatchScope = { kind: 'all' }) {
  const body: Record<string, unknown> = { scope }
  if (modelId) body.modelId = modelId
  return parsePRBatch(await apiRequest({ path: `${root(repositoryId)}/pull-requests/analyze`, method: 'POST', body }), repositoryId)
}

export type PRBatchStatus = 'discovering' | 'running' | 'completed' | 'partial' | 'failed' | 'interrupted' | 'cancelled'
export type PRBatchItemStatus = 'pending' | 'submitted' | 'reused' | 'failed' | 'skipped'
export type PRBatchScope =
  | { kind: 'all' }
  | { kind: 'limit'; limit: number }
  | { kind: 'page'; page: number }
  | { kind: 'retry'; count: number }
export interface PRBatchItem {
  number: number
  status: PRBatchItemStatus
  effectiveStatus: string
  snapshotId: string | null
  syncId: string | null
  modelId: string | null
  errorCode: string | null
  errorMessage: string | null
  updatedAt: string
}
export interface PRBatch {
  batchId: string
  repositoryId: string
  modelId: string
  status: PRBatchStatus
  discoveryComplete: boolean
  discovered: number
  retryOf: string | null
  scope: PRBatchScope
  cancelRequested: boolean
  cancelledAt: string | null
  createdAt: string
  updatedAt: string
  completedAt: string | null
  error: { code: string; message: string } | null
  counts: Record<string, number>
  submission: Record<string, number>
  items: PRBatchItem[]
}
const BATCH_STATUSES: PRBatchStatus[] = ['discovering', 'running', 'completed', 'partial', 'failed', 'interrupted', 'cancelled']
const ITEM_STATUSES: PRBatchItemStatus[] = ['pending', 'submitted', 'reused', 'failed', 'skipped']
const counter = (raw: unknown, keys: string[]) => {
  const value = record(raw)
  return Object.fromEntries(keys.map(key => [key, count(value[key])]))
}
const parseScope = (raw: unknown): PRBatchScope => {
  const scope = record(raw)
  if (scope.kind === 'all') return { kind: 'all' }
  if (scope.kind === 'limit') return { kind: 'limit', limit: count(scope.limit) }
  if (scope.kind === 'page') return { kind: 'page', page: count(scope.page) }
  if (scope.kind === 'retry') return { kind: 'retry', count: count(scope.count) }
  return contractFailed('批次范围未登记')
}
// 网络返回值在编译时无法保证结构，所以入口类型是 unknown。先检查字段，再交给组件展示。
// 批次有自己的状态，里面每条 PR 还有各自的状态。一条已提交不代表整批都计算完成。
export function parsePRBatch(raw: unknown, id: string): PRBatch {
  const b = identity(raw, id)
  if (!BATCH_STATUSES.includes(b.status as PRBatchStatus)) contractFailed('批次状态未登记')
  return {
    batchId: text(b.batchId), repositoryId: id, modelId: text(b.modelId),
    status: b.status as PRBatchStatus, discoveryComplete: flag(b.discoveryComplete),
    discovered: count(b.discovered), retryOf: textOrNull(b.retryOf),
    scope: parseScope(b.scope), cancelRequested: flag(b.cancelRequested), cancelledAt: textOrNull(b.cancelledAt),
    createdAt: text(b.createdAt), updatedAt: text(b.updatedAt), completedAt: textOrNull(b.completedAt),
    error: b.error == null ? null : { code: text(record(b.error).code), message: text(record(b.error).message) },
    counts: counter(b.counts, ['pending', 'queued', 'running', 'completed', 'failed', 'cancelled', 'interrupted', 'skipped']),
    submission: counter(b.submission, ['pending', 'submitted', 'reused', 'failed', 'skipped']),
    items: recordList(b.items).map(item => {
      if (!ITEM_STATUSES.includes(item.status as PRBatchItemStatus)) contractFailed('批次条目状态未登记')
      return {
        number: count(item.number), status: item.status as PRBatchItemStatus,
        effectiveStatus: text(item.effectiveStatus), snapshotId: textOrNull(item.snapshotId),
        syncId: textOrNull(item.syncId), modelId: textOrNull(item.modelId),
        errorCode: textOrNull(item.errorCode), errorMessage: textOrNull(item.errorMessage),
        updatedAt: text(item.updatedAt),
      }
    }),
  }
}
// 重新打开项目时按项目找最近一批，后续查询则带上 batchId，才能跟踪同一批任务。
export async function latestProjectPRBatch(repositoryId: string, signal?: AbortSignal): Promise<PRBatch | null> {
  const raw = await apiRequest({ path: `${root(repositoryId)}/pull-request-batches/latest`, method: 'GET', signal })
  return raw == null ? null : parsePRBatch(raw, repositoryId)
}
export async function getProjectPRBatch(repositoryId: string, batchId: string, signal?: AbortSignal) {
  return parsePRBatch(await apiRequest({ path: `${root(repositoryId)}/pull-request-batches/${encodeURIComponent(batchId)}`, method: 'GET', signal }), repositoryId)
}
// 失败和中断是两种不同的重试范围。传原批次编号，后台据此读取原模型和条目。
export async function retryProjectPRBatch(repositoryId: string, batchId: string, kind: 'failed' | 'interrupted' = 'failed') {
  return parsePRBatch(await apiRequest({ path: `${root(repositoryId)}/pull-request-batches/${encodeURIComponent(batchId)}/retry`, method: 'POST', body: { kind } }), repositoryId)
}
export async function cancelProjectPRBatch(repositoryId: string, batchId: string) {
  return parsePRBatch(await apiRequest({ path: `${root(repositoryId)}/pull-request-batches/${encodeURIComponent(batchId)}/cancel`, method: 'POST' }), repositoryId)
}

/** 为项目 PR 读取固定快照并创建一次分析；不指定模型时由服务端使用默认模型。 */
export async function analyzeProjectPR(repositoryId: string, number: number, modelId?: string, retry = false, signal?: AbortSignal) {
  const body: Record<string, unknown> = {}
  if (modelId) body.modelId = modelId
  if (retry) body.retry = true
  return apiRequest({ path: `/api/v1/repositories/${encodeURIComponent(repositoryId)}/pull-requests/${number}/analyze`, method: 'POST', body, signal })
}

export async function projectPROpenCount(repositoryId: string, signal?: AbortSignal) {
  const raw = record(await apiRequest({ path: `${root(repositoryId)}/pull-requests/count`, method: 'GET', signal }))
  return count(raw.count)
}

export async function projectPRs(id: string, state: PRState, page: number, refresh = false, signal?: AbortSignal) {
  const result = parseProjectPRs(await apiRequest({ path: `${root(id)}/pull-requests${refresh ? '/refresh' : ''}?state=${state}&page=${page}`, method: refresh ? 'POST' : 'GET', signal }), id)
  if (result.page !== page) contractFailed('PR 清单页码不一致')
  return result
}
export interface PRTracking { repositoryId: string; supported: boolean; enabled: boolean; modelId: string | null; intervalSeconds: number; status: string; lastCheckedAt: string | null; nextCheckAt: string | null; errorCode: string | null }
export function parseTracking(raw: unknown, id: string): PRTracking {
  const b = identity(raw, id)
  return { repositoryId: id, supported: flag(b.supported), enabled: flag(b.enabled), modelId: textOrNull(b.modelId), intervalSeconds: count(b.intervalSeconds), status: text(b.status), lastCheckedAt: textOrNull(b.lastCheckedAt), nextCheckAt: textOrNull(b.nextCheckAt), errorCode: textOrNull(b.errorCode) }
}
export async function getTracking(id: string, signal?: AbortSignal) { return parseTracking(await apiRequest({ path: `${root(id)}/pr-tracking`, method: 'GET', signal }), id) }
export async function updateTracking(id: string, body: { enabled: boolean; modelId?: string; intervalSeconds?: number; confirmExisting?: boolean }) { return parseTracking(await apiRequest({ path: `${root(id)}/pr-tracking`, method: 'PATCH', body }), id) }
export async function checkTracking(id: string) { return parseTracking(await apiRequest({ path: `${root(id)}/pr-tracking/check`, method: 'POST' }), id) }
export interface CheckPublication {
  repositoryId: string
  enabled: boolean
  canManage: boolean
  reason: string | null
  githubLogin: string | null
  installation: { installationId: string; accountLogin: string; accountType: string } | null
  lastPublication: { status: string; errorCode: string | null; errorMessage: string | null; attempts: number; updatedAt: string } | null
  checkName: string
}
function parseCheckPublication(raw: unknown, id: string): CheckPublication {
  const b = identity(raw, id)
  const installation = b.installation == null ? null : record(b.installation)
  const publication = b.lastPublication == null ? null : record(b.lastPublication)
  return {
    repositoryId: id,
    enabled: flag(b.enabled),
    canManage: flag(b.canManage),
    reason: textOrNull(b.reason),
    githubLogin: textOrNull(b.githubLogin),
    installation: installation ? {
      installationId: text(installation.installationId),
      accountLogin: text(installation.accountLogin),
      accountType: text(installation.accountType),
    } : null,
    lastPublication: publication ? {
      status: text(publication.status),
      errorCode: textOrNull(publication.errorCode),
      errorMessage: textOrNull(publication.errorMessage),
      attempts: count(publication.attempts),
      updatedAt: text(publication.updatedAt),
    } : null,
    checkName: text(b.checkName),
  }
}
export async function getCheckPublication(id: string, signal?: AbortSignal) {
  return parseCheckPublication(await apiRequest({ path: `${root(id)}/check-publication`, method: 'GET', signal }), id)
}
export async function updateCheckPublication(id: string, enabled: boolean, confirmPublic: boolean) {
  return parseCheckPublication(await apiRequest({ path: `${root(id)}/check-publication`, method: 'PUT', body: { enabled, confirmPublic } }), id)
}
export interface ProjectEvent { eventId: string; repositoryId: string; kind: string; createdAt: string; number: number | null; snapshotId: string | null; syncId: string | null; modelId: string | null; title: string; message: string; owner: string | null; name: string | null }
export interface EventPage { events: ProjectEvent[]; total: number; limit: number; offset: number }
export async function projectEvents(id?: string, offset = 0, signal?: AbortSignal): Promise<EventPage> {
  const b = record(await apiRequest({ path: `${id ? `${root(id)}/events` : '/api/v1/project-events'}?limit=20&offset=${offset}`, method: 'GET', signal }))
  const events = recordList(b.events).map(e => ({ eventId: text(e.eventId), repositoryId: text(e.repositoryId), kind: text(e.kind), createdAt: text(e.createdAt), number: optionalCount(e.number), snapshotId: textOrNull(e.snapshotId), syncId: textOrNull(e.syncId), modelId: textOrNull(e.modelId), title: text(e.title), message: text(e.message), owner: textOrNull(e.owner), name: textOrNull(e.name) }))
  if (id && events.some(e => e.repositoryId !== id)) contractFailed('项目动态归属不一致')
  if (b.offset !== offset) contractFailed('动态分页不一致')
  return { events, total: count(b.total), limit: count(b.limit), offset: count(b.offset) }
}
export interface TrendGroup { groupId: string | null; branch: string | null; modelId: string | null; runId: string | null; featureSchemaVersion: string | null; distributionRule: string | null; sourceSyncIds: string[] }
function parseGroup(raw: unknown): TrendGroup { const g = record(raw); return { groupId: textOrNull(g.groupId), branch: textOrNull(g.branch), modelId: textOrNull(g.modelId), runId: textOrNull(g.runId), featureSchemaVersion: textOrNull(g.featureSchemaVersion), distributionRule: textOrNull(g.distributionRule), sourceSyncIds: textList(g.sourceSyncIds) } }
export async function trendGroups(id: string, signal?: AbortSignal) { const b = identity(await apiRequest({ path: `${root(id)}/trend-groups`, method: 'GET', signal }), id); return { groups: recordList(b.groups).map(parseGroup), limitations: textList(b.limitations) } }
export interface TrendMeasures { commitCount: number | null; scoredCount: number | null; unknownCount: number | null; highCount: number | null; highRate: number | null; riskMean: number | null; rateReason: string | null }
export interface TrendPartitionCounts { train: number; validation: number; test: number; recentUnseen: number; unknown: number }
export interface TrendPartitionCoverage { status: 'verified' | 'external' | 'unknown'; reason: string | null; preset: string | null; timezone: string | null; boundaries: Array<{ epoch: number; time: string }>; partitions: Record<string, Record<string, unknown>>; recentUnseenFrom?: string }
export interface TrendBucket extends TrendMeasures { start: string; end: string; coverage: unknown; partitions: TrendPartitionCounts | null }
export interface TrendView { repositoryId: string; viewId: string; mode: 'group' | 'single'; group: TrendGroup; sourceSyncIds: string[]; createdAt: string; start: string; end: string; grain: 'day' | 'week' | 'month'; timezone: string; minSample: number; hasNewSources: boolean; summary: TrendMeasures; buckets: TrendBucket[]; partitionCoverage: TrendPartitionCoverage; sources: Record<string, unknown>[]; limitations: string[] }
function measures(raw: unknown): TrendMeasures { const b = record(raw); const m = { commitCount: optionalCount(b.commitCount), scoredCount: optionalCount(b.scoredCount), unknownCount: optionalCount(b.unknownCount), highCount: optionalCount(b.highCount), highRate: b.highRate == null ? null : riskNumber(b.highRate), riskMean: b.riskMean == null ? null : riskNumber(b.riskMean), rateReason: textOrNull(b.rateReason) }; if (m.highCount != null && m.scoredCount != null && m.highCount > m.scoredCount || m.commitCount != null && m.scoredCount != null && m.unknownCount != null && m.scoredCount + m.unknownCount > m.commitCount) contractFailed('趋势计数不一致'); if (m.riskMean != null && (m.scoredCount == null || m.scoredCount < 1)) contractFailed('无已评分提交时不应提供平均风险'); return m }
function partitionCounts(raw: unknown): TrendPartitionCounts | null {
  if (raw == null) return null
  const value = record(raw)
  return { train: count(value.train), validation: count(value.validation), test: count(value.test), recentUnseen: count(value.recentUnseen), unknown: count(value.unknown) }
}
function partitionCoverage(raw: unknown): TrendPartitionCoverage {
  if (raw == null) return { status: 'unknown', reason: '旧趋势来源未提供分区谱系', preset: null, timezone: null, boundaries: [], partitions: {} }
  const value = record(raw)
  const status = text(value.status)
  if (!['verified', 'external', 'unknown'].includes(status)) contractFailed('趋势分区状态未登记')
  return {
    status: status as TrendPartitionCoverage['status'], reason: textOrNull(value.reason),
    preset: textOrNull(value.preset), timezone: textOrNull(value.timezone),
    boundaries: Array.isArray(value.boundaries) ? value.boundaries.map(item => {
      const boundary = record(item); return { epoch: finiteNumber(boundary.epoch), time: text(boundary.time) }
    }) : [], partitions: value.partitions == null ? {} : Object.fromEntries(Object.entries(record(value.partitions)).map(([key, item]) => [key, record(item)])),
    ...(value.recentUnseenFrom == null ? {} : { recentUnseenFrom: text(value.recentUnseenFrom) }),
  }
}
export function parseTrendView(raw: unknown, id: string, viewId?: string): TrendView {
  const b = identity(raw, id)
  if (viewId && b.viewId !== viewId) contractFailed('趋势固定来源不一致')
  if (!['day', 'week', 'month'].includes(String(b.grain))) contractFailed()
  const minSample = count(b.minSample), summary = measures(b.summary), buckets = recordList(b.buckets).map(v => ({ ...measures(v), start: text(v.start), end: text(v.end), coverage: v.coverage, partitions: partitionCounts(v.partitions) }))
  if ([summary, ...buckets].some(m => m.highRate != null && (m.scoredCount == null || m.scoredCount < Math.max(20, minSample)))) contractFailed('小样本比例不应作为有效趋势展示')
  if (!['group', 'single'].includes(String(b.mode))) contractFailed('趋势来源模式未登记')
  return { repositoryId: id, viewId: text(b.viewId), mode: b.mode as TrendView['mode'], group: parseGroup(b.group), sourceSyncIds: textList(b.sourceSyncIds), createdAt: text(b.createdAt), start: text(b.start), end: text(b.end), grain: b.grain as TrendView['grain'], timezone: text(b.timezone), minSample, hasNewSources: flag(b.hasNewSources), summary, buckets, partitionCoverage: partitionCoverage(b.partitionCoverage), sources: recordList(b.sources), limitations: textList(b.limitations) }
}
export type TrendQuery = { groupId?: string; sourceSyncId?: string; start?: string; end?: string; grain?: TrendView['grain'] }
export async function createTrendView(id: string, query: TrendQuery) { return parseTrendView(await apiRequest({ path: `${root(id)}/trend-views`, method: 'POST', body: query }), id) }
export async function getTrendView(id: string, viewId: string, signal?: AbortSignal) { return parseTrendView(await apiRequest({ path: `${root(id)}/trend-views/${encodeURIComponent(viewId)}`, method: 'GET', signal }), id, viewId) }
export interface TrendCommit { commitId: string; epoch: number; risk: number | null; subject: string | null; sourceSyncId: string; partition: 'train' | 'validation' | 'test' | 'recent-unseen' | 'unknown' }
export async function trendCommits(id: string, view: TrendView, bucket: Pick<TrendBucket, 'start' | 'end'>, offset = 0, signal?: AbortSignal) {
  const query = new URLSearchParams({ start: bucket.start, end: bucket.end, limit: '50', offset: String(offset) })
  const b = identity(await apiRequest({ path: `${root(id)}/trend-views/${encodeURIComponent(view.viewId)}/commits?${query}`, method: 'GET', signal }), id)
  if (b.viewId !== view.viewId || b.offset !== offset) contractFailed('趋势下钻来源不一致')
  const commits = recordList(b.commits).map(c => ({ commitId: text(c.commitId), epoch: finiteNumber(c.epoch), risk: c.risk == null ? null : riskNumber(c.risk), subject: textOrNull(c.subject), sourceSyncId: text(c.sourceSyncId), partition: (() => { const value = text(c.partition); if (!['train', 'validation', 'test', 'recent-unseen', 'unknown'].includes(value)) contractFailed('趋势提交分区未登记'); return value as TrendCommit['partition'] })() }))
  if (commits.some(c => !view.sourceSyncIds.includes(c.sourceSyncId))) contractFailed('提交来源不在固定趋势中')
  return { commits, total: count(b.total), offset: count(b.offset), limit: count(b.limit) }
}
