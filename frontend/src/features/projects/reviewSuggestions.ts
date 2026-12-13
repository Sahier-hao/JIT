import { parseExplanationUnit, type ExplanationUnit } from '@/features/projects/repositoryExplanation'
import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, flag, record, recordList, text, textOrNull } from '@/lib/apiContract'

export type SuggestionSource = 'rule' | 'template' | 'llm'
export type SuggestionStatus = 'supported' | 'not-generated' | 'not-supported'
export type DefectTypeStatus = 'available' | 'no-evidence' | 'no-type-info' | 'file-not-covered'

export interface SuggestionSourceState {
  implemented: boolean
  version: string | null
}

export interface ReviewSuggestion {
  source: SuggestionSource
  templateVersion: string
  suggestionId: string
  title: string
  rationale: string
  feature: string
  featureLabel: string
  value: number | null
  baseline: number | null
  delta: number
  direction: 'increases' | 'decreases'
  explanationMethod: string | null
}

export interface DefectTypeItem {
  type: string
  label: string
  count: number
  confidence: string
  confidenceLabel: string
  fixCommits: string[]
}

export interface DefectTypeSummary {
  status: DefectTypeStatus
  scope: 'file' | 'commit'
  path: string | null
  types: DefectTypeItem[]
  evidenceCount: number
}

export interface ReviewSuggestions {
  repositoryId: string
  viewSyncId: string
  commitId: string
  path: string | null
  explanation: {
    status: SuggestionStatus
    method: string | null
    unit: ExplanationUnit | null
    generatedAt: string | null
    reasonCode: string | null
    reason: string | null
  }
  templateVersion: string
  suggestionSources: Record<SuggestionSource, SuggestionSourceState>
  suggestions: ReviewSuggestion[]
  defectTypes: DefectTypeSummary
  limitations: string[]
}

export interface SuggestionContext {
  repositoryId: string
  viewSyncId: string
  commitId: string
  method?: string | null
  path?: string | null
}

const numberOrNull = (value: unknown): number | null => value == null ? null : finiteNumber(value)

function parseSource(value: unknown): SuggestionSource {
  const source = text(value)
  if (source !== 'rule' && source !== 'template' && source !== 'llm') contractFailed('建议来源无法识别')
  return source
}

function parseSuggestion(raw: unknown): ReviewSuggestion {
  const item = record(raw)
  const direction = text(item.direction)
  if (direction !== 'increases' && direction !== 'decreases') contractFailed('建议方向无法识别')
  return {
    source: parseSource(item.source),
    templateVersion: text(item.templateVersion),
    suggestionId: text(item.suggestionId),
    title: text(item.title),
    rationale: text(item.rationale),
    feature: text(item.feature),
    featureLabel: text(item.featureLabel),
    value: numberOrNull(item.value),
    baseline: numberOrNull(item.baseline),
    delta: finiteNumber(item.delta),
    direction,
    explanationMethod: textOrNull(item.explanationMethod),
  }
}

function parseDefectTypes(raw: unknown): DefectTypeSummary {
  const item = record(raw)
  const status = text(item.status)
  if (!['available', 'no-evidence', 'no-type-info', 'file-not-covered'].includes(status)) contractFailed('缺陷类型状态无法识别')
  const scope = text(item.scope)
  if (scope !== 'file' && scope !== 'commit') contractFailed('缺陷类型范围无法识别')
  return {
    status: status as DefectTypeStatus,
    scope,
    path: textOrNull(item.path),
    evidenceCount: finiteNumber(item.evidenceCount),
    types: recordList(item.types).map(value => {
      const type = record(value)
      const confidence = text(type.confidence)
      if (!['high', 'medium', 'low', 'none'].includes(confidence)) contractFailed('缺陷类型置信档无法识别')
      return {
        type: text(type.type),
        label: text(type.label),
        count: finiteNumber(type.count),
        confidence,
        confidenceLabel: text(type.confidenceLabel),
        fixCommits: Array.isArray(type.fixCommits) ? type.fixCommits.map(commit => text(commit)) : [],
      }
    }),
  }
}

function parseSuggestions(raw: unknown, context: SuggestionContext): ReviewSuggestions {
  const body = record(raw)
  if (body.repositoryId !== context.repositoryId || body.viewSyncId !== context.viewSyncId
    || body.commitId !== context.commitId) contractFailed('建议来源与当前提交不一致')
  const explanation = record(body.explanation)
  const status = text(explanation.status)
  if (!['supported', 'not-generated', 'not-supported'].includes(status)) contractFailed('建议解释状态无法识别')
  const path = context.path || null
  const defectTypes = parseDefectTypes(body.defectTypes)
  if (body.path !== path || defectTypes.path !== path || defectTypes.scope !== (path ? 'file' : 'commit')) {
    contractFailed('建议证据与当前文件不一致')
  }
  const method = textOrNull(explanation.method)
  if (context.method && method !== context.method) contractFailed('建议与当前解释方法不一致')
  const suggestions = recordList(body.suggestions).map(parseSuggestion)
  for (const item of suggestions) {
    if (status !== 'supported' || !method || !explanation.unit || item.explanationMethod !== method
      || item.source !== 'template' || item.templateVersion !== body.templateVersion
      || item.value == null || item.baseline == null || !item.delta
      || (item.delta > 0) !== (item.direction === 'increases')) {
      contractFailed('模板建议与解释证据不一致')
    }
  }
  const sources = record(body.suggestionSources)
  const suggestionSources = Object.fromEntries((['rule', 'template', 'llm'] as const).map(key => {
    const value = record(sources[key])
    return [key, { implemented: flag(value.implemented), version: textOrNull(value.version) }]
  })) as Record<SuggestionSource, SuggestionSourceState>
  return {
    repositoryId: text(body.repositoryId),
    viewSyncId: text(body.viewSyncId),
    commitId: text(body.commitId),
    path: textOrNull(body.path),
    explanation: {
      status: status as SuggestionStatus,
      method,
      unit: explanation.unit == null ? null : parseExplanationUnit(explanation.unit),
      generatedAt: textOrNull(explanation.generatedAt),
      reasonCode: textOrNull(explanation.reasonCode),
      reason: textOrNull(explanation.reason),
    },
    templateVersion: text(body.templateVersion),
    suggestionSources,
    suggestions,
    defectTypes,
    limitations: Array.isArray(body.limitations) ? body.limitations.map(value => text(value)) : [],
  }
}

export async function requestReviewSuggestions(context: SuggestionContext, signal?: AbortSignal): Promise<ReviewSuggestions> {
  const query = new URLSearchParams({ viewSyncId: context.viewSyncId })
  if (context.method) query.set('method', context.method)
  if (context.path) query.set('path', context.path)
  const raw = await apiRequest({
    path: `/api/v1/repositories/${encodeURIComponent(context.repositoryId)}/commits/${encodeURIComponent(context.commitId)}/review-suggestions?${query.toString()}`,
    method: 'GET',
    signal,
  })
  return parseSuggestions(raw, context)
}

export { parseSuggestions }
