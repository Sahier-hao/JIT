import { record, textOrNull } from '@/lib/apiContract'

export interface CalibrationIdentity {
  calibrated: boolean
  method: string | null
  methodLabel: string | null
  calibratorSha256: string | null
  parentModelId: string | null
  parentName: string | null
  parentRunId: string | null
}

export interface CalibrationBucket {
  index: number
  range: [number, number]
  records: number
  share: number | null
  meanPredicted: number | null
  observedRate: number | null
  difference: number | null
}

export interface CalibrationReport {
  status: string
  label: string | null
  reason: string | null
  records: number | null
  positives: number | null
  negatives: number | null
  brier: number | null
  logLoss: number | null
  ece: number | null
  buckets: CalibrationBucket[]
}

export interface CalibrationCandidate {
  method: string
  label: string
  valid: boolean
  reason: string | null
  strictlyMonotonic: boolean | null
  validation: CalibrationReport | null
}

export interface CalibrationMetric {
  value: number | null
  reason: string | null
}

export interface CalibrationEvidence {
  parentModelId: string | null
  parentName: string | null
  parentRunId: string | null
  parentModelSha256: string | null
  method: string | null
  methodLabel: string | null
  calibratorSha256: string | null
  selectionRule: string | null
  selectionCompared: string | null
  validation: CalibrationReport | null
  before: CalibrationReport | null
  after: CalibrationReport | null
  candidates: CalibrationCandidate[]
  ranking: {
    members: number | null
    tieRule: string | null
    before: Record<string, CalibrationMetric>
    after: Record<string, CalibrationMetric>
    ties: { createdRecords: number | null; groups: number | null; maxGroup: number | null }
  } | null
  thresholds: { high: number | null; medium: number | null; meaning: string | null }
  createdAt: string | null
}

function number(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function integer(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) ? value : null
}

function object(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : {}
}

export function calibrationMethodLabel(method: string | null): string {
  if (method === 'platt') return 'Platt / sigmoid'
  if (method === 'isotonic') return 'isotonic 保序回归'
  return method ?? '未记录'
}

export function parseCalibrationIdentity(raw: unknown): CalibrationIdentity | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  if (value.calibrated !== true) return null
  return {
    calibrated: true,
    method: textOrNull(value.method),
    methodLabel: textOrNull(value.methodLabel),
    calibratorSha256: textOrNull(value.calibratorSha256),
    parentModelId: textOrNull(value.parentModelId),
    parentName: textOrNull(value.parentName),
    parentRunId: textOrNull(value.parentRunId),
  }
}

function parseBucket(raw: unknown): CalibrationBucket {
  const value = object(raw)
  const range = Array.isArray(value.range) ? value.range : []
  return {
    index: integer(value.index) ?? 0,
    range: [number(range[0]) ?? 0, number(range[1]) ?? 0],
    records: integer(value.records) ?? 0,
    share: number(value.share),
    meanPredicted: number(value.meanPredicted),
    observedRate: number(value.observedRate),
    difference: number(value.difference),
  }
}

export function parseCalibrationReport(raw: unknown): CalibrationReport {
  const value = object(raw)
  return {
    status: textOrNull(value.status) ?? 'unavailable',
    label: textOrNull(value.label),
    reason: textOrNull(value.reason),
    records: integer(value.records),
    positives: integer(value.positives),
    negatives: integer(value.negatives),
    brier: number(value.brier),
    logLoss: number(value.logLoss),
    ece: number(value.ece),
    buckets: Array.isArray(value.buckets) ? value.buckets.map(parseBucket) : [],
  }
}

function parseMetricMap(raw: unknown): Record<string, CalibrationMetric> {
  const result: Record<string, CalibrationMetric> = {}
  for (const [key, value] of Object.entries(object(raw))) {
    const entry = object(value)
    result[key] = { value: number(entry.value), reason: textOrNull(entry.reason) }
  }
  return result
}

function parseCandidate(raw: unknown): CalibrationCandidate {
  const value = object(raw)
  return {
    method: textOrNull(value.method) ?? '',
    label: textOrNull(value.label) ?? calibrationMethodLabel(textOrNull(value.method)),
    valid: value.valid === true,
    reason: textOrNull(value.reason),
    strictlyMonotonic: typeof value.strictlyMonotonic === 'boolean' ? value.strictlyMonotonic : null,
    validation: value.validation == null ? null : parseCalibrationReport(value.validation),
  }
}

export function parseCalibrationEvidence(raw: unknown): CalibrationEvidence | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  if (!textOrNull(value.parentModelId) && !textOrNull(value.method)) return null
  const test = object(value.test)
  const ranking = object(value.ranking)
  const ties = object(ranking.ties)
  const thresholds = object(value.thresholds)
  return {
    parentModelId: textOrNull(value.parentModelId),
    parentName: textOrNull(value.parentName),
    parentRunId: textOrNull(value.parentRunId),
    parentModelSha256: textOrNull(value.parentModelSha256),
    method: textOrNull(value.method),
    methodLabel: textOrNull(value.methodLabel) ?? calibrationMethodLabel(textOrNull(value.method)),
    calibratorSha256: textOrNull(value.calibratorSha256),
    selectionRule: textOrNull(value.selectionRule),
    selectionCompared: textOrNull(value.selectionCompared),
    validation: value.validation == null ? null : parseCalibrationReport(value.validation),
    before: test.before == null ? null : parseCalibrationReport(test.before),
    after: test.after == null ? null : parseCalibrationReport(test.after),
    candidates: Array.isArray(value.candidates) ? value.candidates.map(parseCandidate) : [],
    ranking: Object.keys(ranking).length ? {
      members: integer(ranking.members),
      tieRule: textOrNull(ranking.tieRule),
      before: parseMetricMap(ranking.before),
      after: parseMetricMap(ranking.after),
      ties: {
        createdRecords: integer(ties.createdRecords),
        groups: integer(ties.groups),
        maxGroup: integer(ties.maxGroup),
      },
    } : null,
    thresholds: {
      high: number(thresholds.high),
      medium: number(thresholds.medium),
      meaning: textOrNull(thresholds.meaning),
    },
    createdAt: textOrNull(value.createdAt),
  }
}

export function metricText(metric: CalibrationMetric | undefined, digits = 4): string {
  if (!metric || metric.value === null) return metric?.reason ? `—（${metric.reason}）` : '—'
  return metric.value.toFixed(digits)
}

export function calibrationMethodName(method: string | null): string {
  return calibrationMethodLabel(method)
}
