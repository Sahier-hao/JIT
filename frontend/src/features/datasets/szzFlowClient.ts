import { apiRequest } from '@/lib/apiClient'
import { finiteNumber, record, recordList, text, textList } from '@/lib/apiContract'

export interface SzzWindow {
  since: string | null
  until: string | null
  startEpoch: number | null
  endEpoch: number | null
}

export interface SzzFlowStep {
  id: string
  title: string
  detail: string
  value: string | number | null
  unit: string | null
  state: 'observed' | 'empty' | 'truncated' | 'missing'
}

export interface SzzMethod {
  mode: 'full' | 'line' | 'simple'
  rule: string
  title: string
  summary: string
  steps: string[]
  differences: string[]
}

export interface SzzEvidence {
  introducedCommit: string | null
  fixCommit: string | null
  path: string | null
  oldPath: string | null
  lineRanges: number[][] | null
  parentRanges: number[][] | null
  fixTime: string | null
  fixSource: string | null
  issueRefs: number[]
}

export interface SzzSignal {
  fixCommit: string | null
  source: string | null
  issueRefs: number[]
  issues: { number: number | null; title: string | null; state: string | null; labels: string[]; kind: string | null; url: string | null }[]
  fixTime: string | null
  metadataStatus: 'snapshot' | 'missing'
}

export interface SzzGap {
  code: string
  label: string
  count: number | null
  message: string
}

export interface SzzComparison {
  version: string
  rule: string
  mode: 'full' | 'line' | 'simple'
  revision: string | null
  stats: { fixCommits: number; labeledCommits: number; evidencePairs: number; unresolvedRanges: number; truncated: boolean }
  labelCounts: Record<string, number>
}

export interface SzzFlow {
  schema: string
  version: string
  dataset: string | null
  available: boolean
  reason: { code: string; message: string } | null
  rule: string | null
  mode: 'full' | 'line' | 'simple' | null
  source: { publisher: string | null; url: string | null; revision: string | null; branch: string | null }
  windows: {
    sampleWindow: SzzWindow | null
    observationWindow: SzzWindow | null
    observedThrough: number | null
    observedThroughIso: string | null
    maturityDays: number | null
    revision: string | null
    historyStatus: string | null
    coverage: Record<string, unknown>
  }
  labelCounts: Record<string, number>
  stats: Record<string, unknown>
  flow: {
    current: SzzMethod | null
    methods: SzzMethod[]
    steps: SzzFlowStep[]
  }
  evidence: { total: number; offset: number; limit: number; source: string | null; items: SzzEvidence[] }
  signals: { total: number; items: SzzSignal[] }
  gaps: SzzGap[]
  comparisons: SzzComparison[]
}

const optionalNumber = (value: unknown) => value == null ? null : finiteNumber(value)
const optionalText = (value: unknown) => value == null ? null : text(value)
function optionalStringList(value: unknown): string[] {
  return Array.isArray(value) ? textList(value) : []
}
function ranges(value: unknown): number[][] | null {
  if (!Array.isArray(value)) return null
  return value.map(pair => Array.isArray(pair) ? pair.map(item => finiteNumber(item)) : [])
}
function windowValue(raw: unknown): SzzWindow | null {
  if (raw == null) return null
  const value = record(raw)
  return {
    since: optionalText(value.since), until: optionalText(value.until),
    startEpoch: optionalNumber(value.startEpoch), endEpoch: optionalNumber(value.endEpoch),
  }
}
function methodValue(raw: unknown): SzzMethod {
  const value = record(raw)
  const mode = text(value.mode)
  if (!['full', 'line', 'simple'].includes(mode)) throw new Error('SZZ 方法模式未登记')
  return {
    mode: mode as SzzMethod['mode'], rule: text(value.rule), title: text(value.title),
    summary: text(value.summary), steps: optionalStringList(value.steps),
    differences: optionalStringList(value.differences),
  }
}
function evidenceValue(raw: unknown): SzzEvidence {
  const value = record(raw)
  return {
    introducedCommit: optionalText(value.introducedCommit), fixCommit: optionalText(value.fixCommit),
    path: optionalText(value.path), oldPath: optionalText(value.oldPath),
    lineRanges: ranges(value.lineRanges), parentRanges: ranges(value.parentRanges),
    fixTime: optionalText(value.fixTime), fixSource: optionalText(value.fixSource),
    issueRefs: Array.isArray(value.issueRefs) ? value.issueRefs.map(item => finiteNumber(item)) : [],
  }
}
function signalValue(raw: unknown): SzzSignal {
  const value = record(raw)
  return {
    fixCommit: optionalText(value.fixCommit), source: optionalText(value.source),
    issueRefs: Array.isArray(value.issueRefs) ? value.issueRefs.map(item => finiteNumber(item)) : [],
    issues: recordList(value.issues ?? []).map(issue => ({
      number: optionalNumber(issue.number), title: optionalText(issue.title),
      state: optionalText(issue.state), labels: optionalStringList(issue.labels),
      kind: optionalText(issue.kind), url: optionalText(issue.url),
    })),
    fixTime: optionalText(value.fixTime),
    metadataStatus: value.metadataStatus === 'snapshot' ? 'snapshot' : 'missing',
  }
}
function gapValue(raw: unknown): SzzGap {
  const value = record(raw)
  return {
    code: text(value.code), label: text(value.label),
    count: optionalNumber(value.count), message: text(value.message),
  }
}
function comparisonValue(raw: unknown): SzzComparison {
  const value = record(raw)
  const stats = record(value.stats)
  const mode = text(value.mode)
  if (!['full', 'line', 'simple'].includes(mode)) throw new Error('SZZ 对照模式未登记')
  return {
    version: text(value.version), rule: text(value.rule), mode: mode as SzzComparison['mode'],
    revision: optionalText(value.revision),
    stats: {
      fixCommits: finiteNumber(stats.fixCommits), labeledCommits: finiteNumber(stats.labeledCommits),
      evidencePairs: finiteNumber(stats.evidencePairs), unresolvedRanges: finiteNumber(stats.unresolvedRanges),
      truncated: stats.truncated === true,
    },
    labelCounts: Object.fromEntries(Object.entries(record(value.labelCounts ?? {})).map(([key, item]) => [key, finiteNumber(item)])),
  }
}

export function parseSzzFlow(raw: unknown): SzzFlow {
  const value = record(raw)
  const flow = record(value.flow)
  const evidence = record(value.evidence)
  const signals = record(value.signals)
  const source = record(value.source)
  const windows = record(value.windows)
  const coverage = windows.coverage == null ? {} : record(windows.coverage)
  const mode = value.mode == null ? null : text(value.mode)
  if (mode !== null && !['full', 'line', 'simple'].includes(mode)) throw new Error('SZZ 运行模式未登记')
  return {
    schema: text(value.schema), version: text(value.version), dataset: optionalText(value.dataset),
    available: value.available === true,
    reason: value.reason == null ? null : { code: text(record(value.reason).code), message: text(record(value.reason).message) },
    rule: optionalText(value.rule), mode: mode as SzzFlow['mode'],
    source: {
      publisher: optionalText(source.publisher), url: optionalText(source.url),
      revision: optionalText(source.revision), branch: optionalText(source.branch),
    },
    windows: {
      sampleWindow: windowValue(windows.sampleWindow),
      observationWindow: windowValue(windows.observationWindow),
      observedThrough: optionalNumber(windows.observedThrough),
      observedThroughIso: optionalText(windows.observedThroughIso),
      maturityDays: optionalNumber(windows.maturityDays),
      revision: optionalText(windows.revision),
      historyStatus: optionalText(windows.historyStatus),
      coverage,
    },
    labelCounts: Object.fromEntries(Object.entries(record(value.labelCounts ?? {})).map(([key, item]) => [key, finiteNumber(item)])),
    stats: record(value.stats ?? {}),
    flow: {
      current: flow.current == null ? null : methodValue(flow.current),
      methods: recordList(flow.methods ?? []).map(methodValue),
      steps: recordList(flow.steps ?? []).map(rawStep => {
        const step = record(rawStep)
        const state = text(step.state)
        if (!['observed', 'empty', 'truncated', 'missing'].includes(state)) throw new Error('SZZ 步骤状态未登记')
        return {
          id: text(step.id), title: text(step.title), detail: text(step.detail),
          value: typeof step.value === 'number' || typeof step.value === 'string' ? step.value : null,
          unit: optionalText(step.unit), state: state as SzzFlowStep['state'],
        }
      }),
    },
    evidence: {
      total: finiteNumber(evidence.total), offset: finiteNumber(evidence.offset),
      limit: finiteNumber(evidence.limit), source: optionalText(evidence.source),
      items: recordList(evidence.items ?? []).map(evidenceValue),
    },
    signals: {
      total: finiteNumber(signals.total),
      items: recordList(signals.items ?? []).map(signalValue),
    },
    gaps: recordList(value.gaps ?? []).map(gapValue),
    comparisons: recordList(value.comparisons ?? []).map(comparisonValue),
  }
}

export async function fetchDatasetSzz(version: string, offset = 0, limit = 10, signal?: AbortSignal) {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) })
  return parseSzzFlow(await apiRequest({
    path: `/api/v1/user/datasets/${encodeURIComponent(version)}/szz?${query}`,
    method: 'GET', signal,
  }))
}

export async function fetchProjectDatasetSzz(repositoryId: string, syncId: string, offset = 0, limit = 10, signal?: AbortSignal) {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) })
  return parseSzzFlow(await apiRequest({
    path: `/api/v1/repositories/${encodeURIComponent(repositoryId)}/analyses/${encodeURIComponent(syncId)}/dataset/szz?${query}`,
    method: 'GET', signal,
  }))
}

export function rangeText(ranges: number[][] | null): string {
  if (!ranges?.length) return '—'
  return ranges.map(([start, end]) => start === end ? String(start) : `${start}–${end}`).join('、')
}
