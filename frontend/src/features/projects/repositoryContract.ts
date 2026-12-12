/**
 * 仓库同步的契约层：作业视图、提交分页与失败提示（design D5/D6）。
 *
 * 与其它契约模块同一立场：形状不符不猜测、不部分采用。失败提示只把服务端错误码
 * 翻成"下一步可以做什么"，不改写服务端给出的原因——两者一起显示，便于核对。
 */

import {
  contractFailed,
  finiteNumber,
  record,
  recordList,
  riskNumber,
  text,
  textOrNull,
  utcTimestamp,
  uuidText,
} from '@/lib/apiContract'

export const ACTIVE_STATUSES = ['queued', 'collecting', 'registering', 'training', 'scoring'] as const
export type SyncStatus = (typeof ACTIVE_STATUSES)[number] | 'completed' | 'failed' | 'interrupted' | 'cancelled'
export const STRATEGIES = ['auto', 'generic-model', 'force-train'] as const
export type SyncStrategy = (typeof STRATEGIES)[number]
export const STRATEGY_LABELS: Record<SyncStrategy, string> = {
  auto: '自动（按数据量给建议）',
  'generic-model': '只用现成模型',
  'force-train': '强制用本仓库数据训练',
}
export const STATUS_LABELS: Record<SyncStatus, string> = {
  queued: '排队中',
  collecting: '正在采集',
  registering: '正在登记数据',
  training: '正在训练',
  scoring: '正在打分',
  completed: '已完成',
  failed: '分析失败',
  interrupted: '已中断',
  cancelled: '已取消',
}
export const DEGRADE_LABELS: Record<string, string> = {
  fewRecords: '提交数量太少，不足以训练',
  fewPositives: '能确认的缺陷引入太少，不足以训练',
  noTestPositive: '测试时间段没有正例，无法验证',
  noGenericModel: '模型目录里没有可用于该仓库数据的现成模型',
}

export interface SyncError {
  code: string
  message: string
}

export interface SyncView {
  algorithm?: string | null
  algorithmName?: string | null
  sourceKind?: string | null
  featureSchemaVersion?: string | null
  distributionRule?: string | null
  splitPreset?: string | null
  splitPolicy?: Record<string, unknown> | null
  maturityPolicy?: 'mature-only' | 'include-immature' | 'legacy-unrecorded' | null
  maturity?: Record<string, unknown> | null
  sourceSnapshotId?: string | null
  origin?: string | null
  queuePosition?: number | null
  startedAt?: string | null
  deadlineAt?: string | null
  cancelRequestedAt?: string | null
  resolvedModelId?: string | null
  requestedModelId?: string | null
  syncId: string
  repositoryId: string | null
  repositoryUrl: string
  branch: string
  headCommit?: string | null
  since: string | null
  until: string | null
  commitLimit: number
  requestedStrategy: SyncStrategy
  status: SyncStatus
  stage: SyncStatus
  datasetVersion: string | null
  runId: string | null
  modelId: string | null
  modelStrategy: 'repository-trained' | 'generic-model' | null
  degradeReason: string | null
  trainRecords: number | null
  trainPositives: number | null
  createdAt: string
  updatedAt: string
  requestId: string | null
  error: SyncError | null
}

export interface SyncPage {
  syncs: SyncView[]
  total: number
  limit: number
  offset: number
}

export interface SyncCommit {
  commitId: string
  epoch: number
  risk: number | null
  scoreStatus?: 'scored' | 'unscored'
  scoreReason?: string | null
  addedLines: number
  deletedLines: number
  files: number
  label: 0 | 1
  labelNote: string | null
  defectType?: string | null
  labelStatus?: CommitLabelStatus
  observedThrough?: string | null
  labelEvidence?: CommitLabelEvidence[]
  /** 仓库接口会带提交标题；同步作业的旧接口没有，统一为 null。 */
  subject: string | null
  authorName?: string | null
  originalCommitUrl?: string | null
  metrics: Record<string, number>
  filePaths: string[]
  /** 项目分析分区；旧接口没有时为 null。 */
  partition: CommitPartition | null
}

const COMMIT_LABEL_STATUSES = ['positive', 'unobserved', 'immature', 'unknown'] as const
export type CommitLabelStatus = (typeof COMMIT_LABEL_STATUSES)[number]
export interface CommitLabelEvidence {
  fixCommit: string
  path: string
  fixTime: string | null
  ruleVersion: string | null
  diffAnchor: string | null
  lineRanges: Array<[number, number]> | null
  parentRanges: Array<[number, number]> | null
  defectTypes?: string[]
  defectTypePrimary?: string | null
  defectTypeConfidence?: string | null
}

export const COMMIT_PARTITIONS = ['train', 'validation', 'test', 'holdout', 'excluded', 'notIncluded', 'unassigned', 'scored', 'unknown'] as const
export type CommitPartition = (typeof COMMIT_PARTITIONS)[number]
export const PARTITION_LABELS: Record<CommitPartition, string> = {
  train: '训练', validation: '验证', test: '测试', holdout: '留出',
  excluded: '未纳入', notIncluded: '未训练', unassigned: '未分段', scored: '已打分', unknown: '分区未知',
}

export interface SyncCommitPage {
  syncId: string
  status: SyncStatus
  total: number
  limit: number
  offset: number
  commits: SyncCommit[]
}

function lineRanges(value: unknown): Array<[number, number]> | null {
  if (value == null) return null
  if (!Array.isArray(value)) contractFailed('修复行号范围无效')
  return value.map(item => {
    if (!Array.isArray(item) || item.length !== 2) contractFailed('修复行号范围无效')
    const start = finiteNumber(item[0])
    const end = finiteNumber(item[1])
    if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 1 || end < start) {
      contractFailed('修复行号范围无效')
    }
    return [start, end] as [number, number]
  })
}

export function parseCommitLabelEvidence(value: unknown): CommitLabelEvidence {
  const item = record(value)
  const anchor = textOrNull(item.diffAnchor)
  return {
    fixCommit: text(item.fixCommit),
    path: text(item.path),
    fixTime: textOrNull(item.fixTime),
    ruleVersion: textOrNull(item.ruleVersion),
    diffAnchor: anchor && /^diff-[a-f0-9]{32}$/.test(anchor) ? anchor : null,
    lineRanges: lineRanges(item.lineRanges),
    parentRanges: lineRanges(item.parentRanges),
    defectTypes: Array.isArray(item.defectTypes) ? item.defectTypes.map(value => text(value)) : [],
    defectTypePrimary: textOrNull(item.defectTypePrimary),
    defectTypeConfidence: textOrNull(item.defectTypeConfidence),
  }
}

/** 一个项目名下的分析记录分页（change `add-project-management`）。 */
export interface RepositorySyncPage {
  repositoryId: string
  syncs: SyncView[]
  total: number
  limit: number
  offset: number
}

function count(value: unknown): number {
  const raw = finiteNumber(value)
  if (!Number.isSafeInteger(raw) || raw < 0) contractFailed()
  return raw
}

function countOrNull(value: unknown): number | null {
  return value === null || value === undefined ? null : count(value)
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  const raw = text(value)
  if (!(allowed as readonly string[]).includes(raw)) contractFailed()
  return raw as T
}

function errorOf(value: unknown): SyncError | null {
  if (value === null || value === undefined) return null
  const raw = record(value)
  return { code: text(raw.code), message: text(raw.message) }
}

function measures(value: unknown): Record<string, number> {
  const raw = record(value)
  const result: Record<string, number> = {}
  for (const [name, item] of Object.entries(raw)) {
    const parsed = finiteNumber(item)
    if (parsed < 0) contractFailed()
    result[name] = parsed
  }
  return result
}

export function parseSync(value: unknown): SyncView {
  const raw = record(value)
  const modelStrategy = textOrNull(raw.modelStrategy)
  if (modelStrategy !== null && modelStrategy !== 'repository-trained' && modelStrategy !== 'generic-model') contractFailed()
  const branch = text(raw.branch)
  if (branch === '') contractFailed()
  const queuePosition = countOrNull(raw.queuePosition)
  if (queuePosition === 0) contractFailed()
  const timestampOrNull = (value: unknown) => value == null ? null : utcTimestamp(value)
  return {
    algorithm: textOrNull(raw.algorithm),
    algorithmName: textOrNull(raw.algorithmName),
    sourceKind: textOrNull(raw.sourceKind),
    featureSchemaVersion: textOrNull(raw.featureSchemaVersion),
    distributionRule: textOrNull(raw.distributionRule),
    splitPreset: textOrNull(raw.splitPreset),
    splitPolicy: raw.splitPolicy == null ? null : record(raw.splitPolicy),
    maturityPolicy: raw.maturityPolicy == null ? null : oneOf(raw.maturityPolicy, ['mature-only', 'include-immature', 'legacy-unrecorded'] as const),
    maturity: raw.maturity == null ? null : record(raw.maturity),
    sourceSnapshotId: textOrNull(raw.sourceSnapshotId),
    origin: textOrNull(raw.origin),
    queuePosition,
    startedAt: timestampOrNull(raw.startedAt),
    deadlineAt: timestampOrNull(raw.deadlineAt),
    cancelRequestedAt: timestampOrNull(raw.cancelRequestedAt),
    syncId: uuidText(raw.syncId),
    repositoryId: textOrNull(raw.repositoryId),
    repositoryUrl: text(raw.repositoryUrl),
    requestedModelId: raw.requestedModelId == null ? null : text(raw.requestedModelId),
    resolvedModelId: raw.resolvedModelId == null ? null : text(raw.resolvedModelId),
    branch,
    headCommit: textOrNull(raw.headCommit),
    since: textOrNull(raw.since),
    until: textOrNull(raw.until),
    commitLimit: count(raw.commitLimit),
    requestedStrategy: oneOf(raw.requestedStrategy, STRATEGIES),
    status: oneOf(raw.status, [...ACTIVE_STATUSES, 'completed', 'failed', 'interrupted', 'cancelled'] as const),
    stage: oneOf(raw.stage, [...ACTIVE_STATUSES, 'completed', 'failed', 'interrupted', 'cancelled'] as const),
    datasetVersion: textOrNull(raw.datasetVersion),
    runId: textOrNull(raw.runId),
    modelId: textOrNull(raw.modelId),
    modelStrategy,
    degradeReason: textOrNull(raw.degradeReason),
    trainRecords: countOrNull(raw.trainRecords),
    trainPositives: countOrNull(raw.trainPositives),
    createdAt: utcTimestamp(raw.createdAt),
    updatedAt: utcTimestamp(raw.updatedAt),
    requestId: textOrNull(raw.requestId),
    error: errorOf(raw.error),
  }
}

export function parseSyncPage(value: unknown): SyncPage {
  const raw = record(value)
  return {
    syncs: recordList(raw.syncs).map(parseSync),
    total: count(raw.total),
    limit: count(raw.limit),
    offset: count(raw.offset),
  }
}

/** 项目分析记录：页内每条记录的归属必须与请求的项目一致，否则整页判为不可用。 */
export function parseRepositorySyncPage(value: unknown, repositoryId: string): RepositorySyncPage {
  const raw = record(value)
  if (uuidText(raw.repositoryId, '项目标识') !== repositoryId) contractFailed('分析记录归属不一致，请刷新')
  const syncs = recordList(raw.syncs).map(parseSync)
  for (const sync of syncs) {
    if (sync.repositoryId !== null && sync.repositoryId !== repositoryId) contractFailed('分析记录归属不一致，请刷新')
  }
  return {
    repositoryId,
    syncs,
    total: count(raw.total),
    limit: count(raw.limit),
    offset: count(raw.offset),
  }
}

/** 单条提交：清单视图逐条读取详情时复用同一套校验，不另写一份形状判断。 */
export function parseSyncCommit(value: unknown): SyncCommit {
  const raw = record(value)
  const label = count(raw.label)
  if (label !== 0 && label !== 1) contractFailed()
  return {
    commitId: text(raw.commitId),
    epoch: count(raw.epoch),
    risk: raw.risk == null ? null : riskNumber(raw.risk),
    scoreStatus: raw.scoreStatus === 'scored' || raw.scoreStatus === 'unscored' ? raw.scoreStatus : undefined,
    scoreReason: textOrNull(raw.scoreReason),
    addedLines: count(raw.addedLines),
    deletedLines: count(raw.deletedLines),
    files: count(raw.files),
    label,
    labelNote: textOrNull(raw.labelNote),
    defectType: textOrNull(raw.defectType),
    labelStatus: raw.labelStatus == null ? (label === 1 ? 'positive' : 'unknown') : oneOf(raw.labelStatus, COMMIT_LABEL_STATUSES),
    observedThrough: textOrNull(raw.observedThrough),
    labelEvidence: raw.labelEvidence == null ? [] : recordList(raw.labelEvidence).map(parseCommitLabelEvidence),
    subject: textOrNull(raw.subject),
    authorName: textOrNull(raw.authorName),
    originalCommitUrl: textOrNull(raw.originalCommitUrl),
    metrics: measures(raw.features),
    filePaths: raw.filePaths == null
      ? []
      : Array.isArray(raw.filePaths)
        ? raw.filePaths.map(item => text(item))
        : contractFailed('提交文件路径格式无效'),
    partition: raw.partition == null ? null : oneOf(raw.partition, COMMIT_PARTITIONS),
  }
}

export function parseSyncCommitPage(value: unknown): SyncCommitPage {
  const raw = record(value)
  return {
    syncId: uuidText(raw.syncId),
    status: oneOf(raw.status, [...ACTIVE_STATUSES, 'completed', 'failed', 'interrupted', 'cancelled'] as const),
    total: count(raw.total),
    limit: count(raw.limit),
    offset: count(raw.offset),
    commits: recordList(raw.commits).map(parseSyncCommit),
  }
}

/** 请求体：留空的字段不提交，由服务端取默认值（D5）。 */
export function syncBody(form: {
  modelId?: string
  algorithm?: string
  repositoryUrl: string
  branch: string
  since?: string
  until?: string
  commitLimit?: string
  strategy: SyncStrategy
  splitPreset?: string
  maturityPolicy?: 'mature-only' | 'include-immature'
}): Record<string, unknown> {
  const body: Record<string, unknown> = { repositoryUrl: form.repositoryUrl.trim(), strategy: form.strategy }
  if (form.modelId) body.modelId = form.modelId
  if (form.algorithm) body.algorithm = form.algorithm
  if (form.branch.trim() !== '') body.branch = form.branch.trim()
  if (form.since?.trim()) body.since = form.since.trim()
  if (form.until?.trim()) body.until = form.until.trim()
  if (form.commitLimit?.trim()) body.commitLimit = Number(form.commitLimit.trim())
  if (form.splitPreset?.trim()) body.splitPreset = form.splitPreset.trim()
  if (form.maturityPolicy) body.maturityPolicy = form.maturityPolicy
  return body
}

export interface FailureHint {
  title: string
  next: string
}

/** 失败码 → 人话与下一步；未登记的错误码保留服务端原文，不假装知道原因（D6）。 */
export function failHint(error: SyncError | null): FailureHint | null {
  if (error === null) return null
  switch (error.code) {
    case 'SYNC_CANCELLED':
      return { title: '分析已取消', next: '已有成功结果保持不变，可恢复原参数后重新分析。' }
    case 'SYNC_WORKER_EXITED':
      return { title: '分析进程已退出', next: '恢复原参数重新分析；若持续发生，请将请求编号反馈给维护者。' }
    case 'MODEL_DISABLED':
      return { title: '原选模型已停用', next: '刷新分析选项中的模型列表并重新选择，再发起新分析。已有结果仍可查看。' }
    case 'DEFAULT_MODEL_REQUIRED':
      return { title: '尚无可用默认模型', next: '明确选择一个已启用的兼容模型，或请管理员设置默认模型后重新发起。' }
    case 'REPOSITORY_UNAVAILABLE':
      return { title: '仓库打不开或分支不存在', next: '确认地址是公开的 HTTP(S) 仓库、分支名拼写正确，或换一个仓库再试。' }
    case 'DATASET_INVALID':
      return { title: '这个范围内采不到可用的提交', next: '确认分支存在且仓库可读，或换一个分支后重试。' }
    case 'SPLIT_INVALID':
      return { title: '数据无法按时间切分', next: '改用「只用现成模型」，或换成提交历史更长的仓库。' }
    case 'MODEL_NOT_READY':
      return { title: '没有可用的现成模型', next: '改用「自动」或「强制用本仓库数据训练」，或者先在模型中心登记一个六字段模型。' }
    case 'SYNC_TIMEOUT':
      return { title: '同步超时，已停止', next: '稍后重试；仓库历史过大时执行时限会停止本次分析。' }
    case 'SYNC_INTERRUPTED':
      return { title: '服务重启打断了这次同步', next: '重新同步即可；已经登记的数据集不会因此丢失。' }
    case 'DATASET_UNAVAILABLE':
      return { title: '数据集读写失败', next: '确认后端数据目录可写，然后重新同步。' }
    case 'INPUT_INVALID':
      return { title: '输入有误', next: '按提示修正仓库地址或分支后重试。' }
    case 'UNAUTHORIZED':
    case 'FORBIDDEN':
      return { title: '凭据无效或权限不足', next: '在左侧重新填入团队访问凭据。' }
    default:
      return { title: '同步未完成', next: '稍后重试；若持续失败，把下面的错误码和请求编号一并反馈。' }
  }
}

/** 仓库名：地址末段去掉 `.git`，用于界面标题与数据集名，不参与任何身份判定。 */
export function repositoryName(url: string): string {
  const trimmed = url.replace(/\/+$/, '')
  const last = trimmed.slice(trimmed.lastIndexOf('/') + 1)
  return last.endsWith('.git') ? last.slice(0, -4) : last
}
