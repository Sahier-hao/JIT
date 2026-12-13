import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, flag, hexDigest, record, recordList, text, textOrNull } from '@/lib/apiContract'
import {
  parseDeepSeekSettings,
  type DeepSeekSettings,
} from '@/features/account/deepseekClient'

export type AiReviewStatus = 'running' | 'completed' | 'failed'
export type AiSuggestionRisk = 'low' | 'medium' | 'high'

export interface AiSuggestion {
  line: number
  problem: string
  suggestion: string
  patch: string | null
  risk: AiSuggestionRisk
}

export interface AiReviewInput {
  language: string | null
  target: { side: 'base' | 'head'; startLine: number; endLine: number }
  snippet: {
    startLine: number
    endLine: number
    lineCount: number
    charCount: number
    truncated: boolean
  } | null
  ruleHits: number
  rankedLines: number
  commits: number
  explanationStatus: string | null
  defectTypesStatus: string | null
  promptChars: number | null
}

export interface AiReviewRequest {
  requestId: string
  status: AiReviewStatus
  source: 'llm'
  verified: false
  label: string
  snapshotId: string
  repositoryId: string
  number: number
  baseSha: string
  headSha: string
  path: string
  side: 'base' | 'head'
  startLine: number
  endLine: number
  model: 'deepseek-chat' | 'deepseek-reasoner'
  templateVersion: 'fix-suggest-v1'
  promptSha256: string
  responseSha256: string | null
  usage: {
    promptTokens: number | null
    completionTokens: number | null
    totalTokens: number | null
  }
  droppedCount: number
  createdAt: string
  completedAt: string | null
  errorCode: string | null
  errorMessage: string | null
  isOldVersion: boolean
  input: AiReviewInput
  suggestions: AiSuggestion[]
}

export interface AiReviewResponse {
  request: AiReviewRequest
  reused: boolean
  notice: string
}

export interface AiReviewList {
  snapshotId: string
  requests: AiReviewRequest[]
  notice: string
}

export interface AiReviewCreate {
  snapshotId: string
  path: string
  side: 'base' | 'head'
  startLine: number
  endLine: number
  viewSyncId?: string | null
}

function status(value: unknown): AiReviewStatus {
  const parsed = text(value)
  if (parsed !== 'running' && parsed !== 'completed' && parsed !== 'failed') contractFailed('AI 建议状态无法识别')
  return parsed
}

function side(value: unknown): 'base' | 'head' {
  const parsed = text(value)
  if (parsed !== 'base' && parsed !== 'head') contractFailed('AI 建议代码侧无法识别')
  return parsed
}

function integer(value: unknown, label: string): number {
  const parsed = finiteNumber(value)
  if (!Number.isSafeInteger(parsed) || parsed < 0) contractFailed(label)
  return parsed
}

function optionalInteger(value: unknown): number | null {
  return value === null || value === undefined ? null : integer(value, 'AI 用量无效')
}

function suggestion(raw: unknown): AiSuggestion {
  const value = record(raw)
  const risk = text(value.risk)
  if (risk !== 'low' && risk !== 'medium' && risk !== 'high') contractFailed('AI 建议风险档无法识别')
  const line = finiteNumber(value.line)
  if (!Number.isSafeInteger(line) || line < 1) contractFailed('AI 建议行号无效')
  return {
    line,
    problem: text(value.problem),
    suggestion: text(value.suggestion),
    patch: textOrNull(value.patch),
    risk,
  }
}

function input(raw: unknown): AiReviewInput {
  const value = record(raw)
  const target = record(value.target)
  const snippet = value.snippet == null ? null : record(value.snippet)
  return {
    language: textOrNull(value.language),
    target: {
      side: side(target.side),
      startLine: integer(target.startLine, 'AI 输入行范围无效'),
      endLine: integer(target.endLine, 'AI 输入行范围无效'),
    },
    snippet: snippet === null ? null : {
      startLine: integer(snippet.startLine, 'AI 输入片段行号无效'),
      endLine: integer(snippet.endLine, 'AI 输入片段行号无效'),
      lineCount: integer(snippet.lineCount, 'AI 输入片段行数无效'),
      charCount: integer(snippet.charCount, 'AI 输入片段字符数无效'),
      truncated: flag(snippet.truncated),
    },
    ruleHits: integer(value.ruleHits, 'AI 规则命中数无效'),
    rankedLines: integer(value.rankedLines, 'AI 行级排序数无效'),
    commits: integer(value.commits, 'AI 提交数无效'),
    explanationStatus: textOrNull(value.explanationStatus),
    defectTypesStatus: textOrNull(value.defectTypesStatus),
    promptChars: optionalInteger(value.promptChars),
  }
}

export function parseAiReviewRequest(raw: unknown): AiReviewRequest {
  const value = record(raw)
  const usage = record(value.usage)
  const model = text(value.model)
  if (model !== 'deepseek-chat' && model !== 'deepseek-reasoner') contractFailed('AI 建议模型无法识别')
  if (value.source !== 'llm' || value.verified !== false) contractFailed('AI 建议来源标识无效')
  if (value.templateVersion !== 'fix-suggest-v1') contractFailed('AI 建议模板版本无效')
  const responseSha256 = textOrNull(value.responseSha256)
  return {
    requestId: text(value.requestId),
    status: status(value.status),
    source: 'llm',
    verified: false,
    label: text(value.label),
    snapshotId: text(value.snapshotId),
    repositoryId: text(value.repositoryId),
    number: integer(value.number, 'AI 建议 PR 编号无效'),
    baseSha: text(value.baseSha),
    headSha: text(value.headSha),
    path: text(value.path),
    side: side(value.side),
    startLine: integer(value.startLine, 'AI 建议起始行无效'),
    endLine: integer(value.endLine, 'AI 建议结束行无效'),
    model,
    templateVersion: 'fix-suggest-v1',
    promptSha256: hexDigest(value.promptSha256),
    responseSha256: responseSha256 === null ? null : hexDigest(responseSha256),
    usage: {
      promptTokens: optionalInteger(usage.promptTokens),
      completionTokens: optionalInteger(usage.completionTokens),
      totalTokens: optionalInteger(usage.totalTokens),
    },
    droppedCount: integer(value.droppedCount, 'AI 建议丢弃数无效'),
    createdAt: text(value.createdAt),
    completedAt: textOrNull(value.completedAt),
    errorCode: textOrNull(value.errorCode),
    errorMessage: textOrNull(value.errorMessage),
    isOldVersion: flag(value.isOldVersion),
    input: input(value.input),
    suggestions: recordList(value.suggestions).map(suggestion),
  }
}

function response(raw: unknown): AiReviewResponse {
  const value = record(raw)
  return {
    request: parseAiReviewRequest(value.request),
    reused: flag(value.reused),
    notice: text(value.notice),
  }
}

export async function readAiContext(snapshotId: string, signal?: AbortSignal): Promise<DeepSeekSettings> {
  return parseDeepSeekSettings(await apiRequest({
    path: `/api/v1/user/deepseek?snapshotId=${encodeURIComponent(snapshotId)}`,
    method: 'GET', signal,
  }))
}

export async function createAiRequest(inputValue: AiReviewCreate): Promise<AiReviewResponse> {
  return response(await apiRequest({
    path: '/api/v1/user/ai-review-requests',
    method: 'POST',
    body: {
      snapshotId: inputValue.snapshotId,
      path: inputValue.path,
      side: inputValue.side,
      startLine: inputValue.startLine,
      endLine: inputValue.endLine,
      ...(inputValue.viewSyncId ? { viewSyncId: inputValue.viewSyncId } : {}),
    },
  }))
}

export async function listAiRequests(snapshotId: string, path: string, signal?: AbortSignal): Promise<AiReviewList> {
  const query = new URLSearchParams({ snapshotId })
  if (path) query.set('path', path)
  const value = record(await apiRequest({
    path: `/api/v1/user/ai-review-requests?${query.toString()}`,
    method: 'GET', signal,
  }))
  if (value.snapshotId !== snapshotId) contractFailed('AI 建议快照不一致')
  return {
    snapshotId: text(value.snapshotId),
    requests: recordList(value.requests).map(parseAiReviewRequest),
    notice: text(value.notice),
  }
}

export { parseDeepSeekSettings }
