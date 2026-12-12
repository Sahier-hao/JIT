import { apiRequest } from '@/lib/apiClient'
import {
  contractFailed,
  finiteNumber,
  flag,
  record,
  recordList,
  riskNumber,
  text,
  textOrNull,
  utcTimestamp,
  uuidText,
} from '@/lib/apiContract'

export type ExplanationUnit = 'probability' | 'logit' | 'local-weight' | 'gradient'
export type ExplanationStatus = 'not-generated' | 'supported' | 'not-supported'

export interface ExplanationContext {
  repositoryId: string
  viewSyncId: string
  commitId: string
  risk: number
  modelId?: string | null
  runId?: string | null
  datasetVersion?: string | null
}

export interface FeatureEffect {
  feature: string
  value: number | null
  baseline: number | null
  delta: number
  direction: 'increases' | 'decreases'
  /** 语义融合解释的项类型；旧解释缺省。 */
  kind?: 'semantic-block' | 'expert'
}

export interface ExplanationStability {
  status: 'stable' | 'unstable'
  rounds: number
  topFeatures: string[][]
  baseOrder: string[]
}

export interface ExplanationApproximation {
  kind?: string
  seed?: number
  backgroundSamples?: number
  numSamples?: number
  numFeatures?: number
  localScore?: number
  steps?: number
}

export interface ExplanationCompleteness {
  error: number
  tolerance: number
  steps?: number
  outputSpace?: string
  additive?: boolean
  passed?: boolean
}

export interface RepositoryExplanation {
  explanationStatus: ExplanationStatus
  explanation: FeatureEffect[]
  explanationMethod: string | null
  explanationUnit: ExplanationUnit
  explanationSummary: string | null
  featureSummary: string | null
  explanationReason: string | null
  reasonCode: string | null
  contributionTotal: number | null
  currentOutput: number | null
  baselineOutput: number | null
  completeness: ExplanationCompleteness | null
  approximation: ExplanationApproximation | null
  baselineSource:
    | 'zero'
    | 'mixed'
    | 'model-dataset-mean'
    | 'training-partition-mean'
    | 'training-partition-background'
    | 'model-tree-path-dependent'
    | null
  baselineDatasetVersion: string | null
  baselineHash: string | null
  trainingPartitionSize: number | null
  stability: ExplanationStability | null
  missingBaselineFeatures: string[]
  featureSchemaVersion: string | null
  modelSha256: string | null
  generatedAt: string | null
  limitations: string[]
}

export interface ExplanationMethod {
  method: string
  name: string
  applicableModels: string[]
  unit: ExplanationUnit
  baseline: string
  cost: string
  costClass: 'low' | 'medium' | 'high'
  deterministic: boolean
  approximation: ExplanationApproximation | null
  limitations: string[]
}

export interface SavedExplanationMethod {
  method: string
  status: 'supported' | 'not-supported'
  generatedAt: string | null
}

export interface RepositoryExplanationMethods {
  repositoryId: string
  viewSyncId: string
  commitId: string
  modelId: string | null
  runId: string | null
  datasetVersion: string | null
  defaultMethod: string
  modelAvailable: boolean
  reasonCode: string | null
  modelSha256: string | null
  methods: ExplanationMethod[]
  savedMethods: SavedExplanationMethod[]
}

export interface RepositoryExplanationList {
  repositoryId: string
  viewSyncId: string
  commitId: string
  modelId: string | null
  runId: string | null
  datasetVersion: string | null
  explanations: RepositoryExplanation[]
}

const BASELINE_SOURCES = [
  'zero',
  'mixed',
  'model-dataset-mean',
  'training-partition-mean',
  'training-partition-background',
  'model-tree-path-dependent',
] as const

function parseIdentity(raw: Record<string, unknown>, context: ExplanationContext, withRisk: boolean): void {
  if (
    uuidText(raw.repositoryId) !== context.repositoryId ||
    uuidText(raw.viewSyncId) !== context.viewSyncId ||
    text(raw.commitId) !== context.commitId
  ) contractFailed('模型解释的分析或提交身份不一致')
  if (withRisk && riskNumber(raw.risk) !== context.risk) contractFailed('模型解释的风险身份不一致')
  for (const key of ['modelId', 'runId', 'datasetVersion'] as const) {
    if (context[key] !== undefined && textOrNull(raw[key]) !== context[key]) contractFailed('模型解释的来源不一致')
  }
}

export function unitLabel(unit: ExplanationUnit): string {
  if (unit === 'probability') return '分数变化'
  if (unit === 'logit') return 'log-odds 变化'
  if (unit === 'local-weight') return '局部代理权重'
  return '梯度贡献'
}

export function parseExplanationUnit(value: unknown): ExplanationUnit {
  const raw = text(value)
  if (!['probability', 'logit', 'local-weight', 'gradient'].includes(raw)) contractFailed('未知解释单位')
  return raw as ExplanationUnit
}

export interface NarrativeSentence {
  text: string
  evidenceIds: string[]
}

export interface ExplanationNarrative {
  format: 'explanation-narrative-v1'
  provider: string | null
  model: string | null
  promptVersion: string
  fallback: boolean
  reasonCode: string | null
  reason: string | null
  sentences: NarrativeSentence[]
  inputSha256: string
  outputSha256: string
  createdAt?: string
}

function parseMethodId(value: unknown): string {
  const raw = text(value)
  if (!/^[a-z0-9][a-z0-9-]{2,63}$/.test(raw)) contractFailed('解释方法标识无效')
  return raw
}

function parseStatus(value: unknown): ExplanationStatus {
  const raw = text(value)
  if (raw !== 'not-generated' && raw !== 'supported' && raw !== 'not-supported') contractFailed('未知解释状态')
  return raw
}

function parseBaselineSource(value: unknown): RepositoryExplanation['baselineSource'] {
  const raw = value === null || value === undefined ? null : text(value)
  if (raw !== null && !(BASELINE_SOURCES as readonly string[]).includes(raw)) contractFailed('未知基线口径')
  return raw as RepositoryExplanation['baselineSource']
}

function parseNullableFinite(value: unknown): number | null {
  return value === null || value === undefined ? null : finiteNumber(value)
}

function parseApproximation(value: unknown): ExplanationApproximation | null {
  if (value === null || value === undefined) return null
  const raw = record(value)
  const result: ExplanationApproximation = {}
  if (raw.kind !== undefined) result.kind = text(raw.kind)
  for (const key of ['seed', 'backgroundSamples', 'numSamples', 'numFeatures', 'steps'] as const) {
    if (raw[key] !== undefined) {
      const parsed = finiteNumber(raw[key])
      if (!Number.isInteger(parsed) || parsed < 0) contractFailed('解释近似预算无效')
      result[key] = parsed
    }
  }
  if (raw.localScore !== undefined) result.localScore = finiteNumber(raw.localScore)
  return result
}

function parseCompleteness(value: unknown): ExplanationCompleteness | null {
  if (value === null || value === undefined) return null
  const raw = record(value)
  const error = finiteNumber(raw.error)
  const tolerance = finiteNumber(raw.tolerance)
  if (error < 0 || tolerance < 0) contractFailed('解释完整性容差无效')
  return {
    error,
    tolerance,
    steps: raw.steps === undefined ? undefined : parseNonNegativeInteger(raw.steps),
    outputSpace: raw.outputSpace === undefined ? undefined : text(raw.outputSpace),
    additive: raw.additive === undefined ? undefined : flag(raw.additive),
    passed: raw.passed === undefined ? undefined : flag(raw.passed),
  }
}

function parseNonNegativeInteger(value: unknown): number {
  const parsed = finiteNumber(value)
  if (!Number.isInteger(parsed) || parsed < 0) contractFailed('非负整数无效')
  return parsed
}

function parseStability(value: unknown): ExplanationStability {
  const raw = record(value)
  const status = text(raw.status)
  if (status !== 'stable' && status !== 'unstable') contractFailed('稳定性状态无效')
  const rounds = parseNonNegativeInteger(raw.rounds)
  if (rounds < 1) contractFailed('稳定性轮次无效')
  const topFeatures = Array.isArray(raw.topFeatures)
    ? raw.topFeatures.map((round) => (Array.isArray(round) ? round.map((item) => text(item)) : contractFailed()))
    : contractFailed()
  const baseOrder = Array.isArray(raw.baseOrder) ? raw.baseOrder.map((item) => text(item)) : contractFailed()
  return { status, rounds, topFeatures, baseOrder }
}

function parseFeatureEffect(item: Record<string, unknown>, unit: ExplanationUnit): FeatureEffect {
  const feature = text(item.feature)
  const direction = text(item.direction)
  const value = item.value == null ? null : finiteNumber(item.value)
  const baseline = item.baseline == null ? null : finiteNumber(item.baseline)
  const delta = finiteNumber(item.delta)
  const kind = item.kind == null
    ? undefined
    : (() => {
        const raw = text(item.kind)
        if (raw !== 'semantic-block' && raw !== 'expert') contractFailed('未知归因项类型')
        return raw as 'semantic-block' | 'expert'
      })()
  const semantic = kind === 'semantic-block' || feature === 'code-semantic'
  if (semantic) {
    if (kind !== undefined && kind !== 'semantic-block') contractFailed('语义块归因类型不一致')
    if (value !== null || baseline !== null) contractFailed('语义块整体贡献不应拆分数值')
  } else if (value === null || baseline === null) {
    contractFailed('解释特征值缺失')
  } else if (value < 0 || baseline < 0) {
    contractFailed('解释特征值无效')
  }
  if (delta === 0) contractFailed('解释贡献不能为零')
  const expected = delta > 0 ? 'increases' : 'decreases'
  if (direction !== expected) contractFailed('解释方向与贡献符号不一致')
  // 分数变化的范围是 [-1,1]；log-odds 变化只要求是有限数，可能超过 1。
  if (unit === 'probability' && Math.abs(delta) > 1) contractFailed('分数变化超出 [-1,1]')
  return { feature, value, baseline, delta, direction: direction as FeatureEffect['direction'], ...(kind ? { kind } : {}) }
}

function parseTextList(value: unknown, message: string): string[] {
  if (!Array.isArray(value)) contractFailed(message)
  return value.map((item) => text(item, message))
}

export function parseRepositoryExplanation(
  value: unknown,
  context: ExplanationContext,
  expectation?: { method?: string },
): RepositoryExplanation {
  const raw = record(value)
  parseIdentity(raw, context, true)
  const unit = parseExplanationUnit(raw.explanationUnit)
  const method = textOrNull(raw.explanationMethod)
  if (method !== null) parseMethodId(method)
  if (expectation?.method !== undefined && method !== expectation.method) contractFailed('解释方法不一致')
  const status = parseStatus(raw.explanationStatus)
  const items = recordList(raw.explanation).map((item) => parseFeatureEffect(item, unit))
  if (
    items.length > 15 ||
    new Set(items.map((item) => item.feature)).size !== items.length ||
    items.some((item, index) => index > 0 && Math.abs(item.delta) > Math.abs(items[index - 1].delta))
  ) contractFailed('解释项排序或去重无效')
  if (status !== 'supported' && items.length) contractFailed('未支持解释不应包含贡献项')
  const summary = textOrNull(raw.explanationSummary)
  const baselineSource = parseBaselineSource(raw.baselineSource)
  if (status === 'supported' && (!method || !summary)) contractFailed('已支持解释缺少方法或结论')
  if (status === 'supported' && baselineSource === null) contractFailed('已支持解释缺少基线口径')
  const contributionTotal = parseNullableFinite(raw.contributionTotal)
  if (unit === 'logit' && status === 'supported' && contributionTotal === null) contractFailed('logit 解释缺少总贡献')
  const completeness = parseCompleteness(raw.completeness)
  if (completeness && !completeness.passed && status === 'supported') contractFailed('完整性未通过的贡献不能标为支持')
  const stability = raw.stability === null || raw.stability === undefined ? null : parseStability(raw.stability)
  return {
    explanationStatus: status,
    explanation: items,
    explanationMethod: method,
    explanationUnit: unit,
    explanationSummary: summary,
    featureSummary: textOrNull(raw.featureSummary),
    explanationReason: textOrNull(raw.explanationReason),
    reasonCode: textOrNull(raw.reasonCode),
    contributionTotal,
    currentOutput: parseNullableFinite(raw.currentOutput),
    baselineOutput: parseNullableFinite(raw.baselineOutput),
    completeness,
    approximation: parseApproximation(raw.approximation),
    baselineSource,
    baselineDatasetVersion: textOrNull(raw.baselineDatasetVersion),
    baselineHash: raw.baselineHash === null || raw.baselineHash === undefined ? null : textOrNull(raw.baselineHash),
    trainingPartitionSize:
      raw.trainingPartitionSize === null || raw.trainingPartitionSize === undefined ? null : parseNonNegativeInteger(raw.trainingPartitionSize),
    stability,
    missingBaselineFeatures: parseTextList(raw.missingBaselineFeatures, '缺失基线字段无效'),
    featureSchemaVersion: textOrNull(raw.featureSchemaVersion),
    modelSha256: textOrNull(raw.modelSha256),
    generatedAt: raw.generatedAt == null ? null : utcTimestamp(raw.generatedAt),
    limitations: parseTextList(raw.limitations, '解释限制说明无效'),
  }
}

export function parseRepositoryExplanationMethods(
  value: unknown,
  context: ExplanationContext,
): RepositoryExplanationMethods {
  const raw = record(value)
  parseIdentity(raw, context, false)
  const methods = recordList(raw.methods).map((item): ExplanationMethod => {
    const methodId = parseMethodId(item.method)
    const unit = parseExplanationUnit(item.unit)
    const applicableModels = Array.isArray(item.applicableModels) && item.applicableModels.length
      ? item.applicableModels.map((model) => text(model))
      : contractFailed('方法适用模型无效')
    const limitations = Array.isArray(item.limitations) && item.limitations.length
      ? item.limitations.map((note) => text(note))
      : contractFailed('方法限制说明无效')
    return {
      method: methodId,
      name: text(item.name),
      applicableModels,
      unit,
      baseline: text(item.baseline),
      cost: text(item.cost),
      costClass: (() => {
        const value = item.costClass === undefined ? 'medium' : text(item.costClass)
        if (value !== 'low' && value !== 'medium' && value !== 'high') contractFailed('方法成本等级无效')
        return value
      })(),
      deterministic: flag(item.deterministic),
      approximation: parseApproximation(item.approximation),
      limitations,
    }
  })
  const savedMethods = recordList(raw.savedMethods).map((item): SavedExplanationMethod => {
    const status = text(item.status)
    if (status !== 'supported' && status !== 'not-supported') contractFailed('已保存方法状态无效')
    return {
      method: parseMethodId(item.method),
      status,
      generatedAt: item.generatedAt == null ? null : utcTimestamp(item.generatedAt),
    }
  })
  return {
    repositoryId: uuidText(raw.repositoryId),
    viewSyncId: uuidText(raw.viewSyncId),
    commitId: text(raw.commitId),
    modelId: textOrNull(raw.modelId),
    runId: textOrNull(raw.runId),
    datasetVersion: textOrNull(raw.datasetVersion),
    defaultMethod: text(raw.defaultMethod),
    modelAvailable: flag(raw.modelAvailable),
    reasonCode: textOrNull(raw.reasonCode),
    modelSha256: textOrNull(raw.modelSha256),
    methods,
    savedMethods,
  }
}

export function parseRepositoryExplanationList(
  value: unknown,
  context: ExplanationContext,
): RepositoryExplanationList {
  const raw = record(value)
  parseIdentity(raw, context, false)
  return {
    repositoryId: uuidText(raw.repositoryId),
    viewSyncId: uuidText(raw.viewSyncId),
    commitId: text(raw.commitId),
    modelId: textOrNull(raw.modelId),
    runId: textOrNull(raw.runId),
    datasetVersion: textOrNull(raw.datasetVersion),
    explanations: recordList(raw.explanations).map((item) => parseRepositoryExplanation(item, context)),
  }
}

function explanationPath(context: ExplanationContext, resource: string, method?: string): string {
  const params = new URLSearchParams({ viewSyncId: context.viewSyncId })
  if (method) params.set('method', method)
  return `/api/v1/repositories/${encodeURIComponent(context.repositoryId)}/commits/${encodeURIComponent(context.commitId)}/${resource}?${params.toString()}`
}

export function requestRepositoryExplanation(
  context: ExplanationContext,
  options: { generate?: boolean; method?: string; signal?: AbortSignal } = {},
): Promise<RepositoryExplanation> {
  return apiRequest({
    path: explanationPath(context, 'explanation', options.method),
    method: options.generate ? 'POST' : 'GET',
    signal: options.signal,
  }).then((body) => parseRepositoryExplanation(body, context, options.method ? { method: options.method } : undefined))
}

export function requestRepositoryExplanationMethods(
  context: ExplanationContext,
  signal?: AbortSignal,
): Promise<RepositoryExplanationMethods> {
  return apiRequest({ path: explanationPath(context, 'explanation-methods'), method: 'GET', signal }).then((body) =>
    parseRepositoryExplanationMethods(body, context),
  )
}

export function requestRepositoryExplanations(
  context: ExplanationContext,
  signal?: AbortSignal,
): Promise<RepositoryExplanationList> {
  return apiRequest({ path: explanationPath(context, 'explanations'), method: 'GET', signal }).then((body) =>
    parseRepositoryExplanationList(body, context),
  )
}

export function requestRepositoryExplanationNarrative(
  context: ExplanationContext,
  enabled: boolean,
  signal?: AbortSignal,
): Promise<ExplanationNarrative> {
  return apiRequest({
    path: explanationPath(context, 'explanations/narrative'),
    method: 'POST',
    body: { enabled },
    signal,
  }).then((body) => {
    const raw = record(body)
    const format = text(raw.format)
    if (format !== 'explanation-narrative-v1') contractFailed('叙述格式无效')
    const sentences = recordList(raw.sentences).map((sentence) => ({
      text: text(sentence.text),
      evidenceIds: parseTextList(sentence.evidenceIds, '叙述证据引用无效'),
    }))
    return {
      format,
      provider: textOrNull(raw.provider),
      model: textOrNull(raw.model),
      promptVersion: text(raw.promptVersion),
      fallback: flag(raw.fallback),
      reasonCode: textOrNull(raw.reasonCode),
      reason: textOrNull(raw.reason),
      sentences,
      inputSha256: text(raw.inputSha256),
      outputSha256: text(raw.outputSha256),
      createdAt: raw.createdAt == null ? undefined : utcTimestamp(raw.createdAt),
    }
  })
}
