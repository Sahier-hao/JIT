import { finiteNumber, record, recordList, text, textList } from '@/lib/apiContract'
import type { CurationRule } from '@/features/datasets/curationContract'

export type QualityStatus = 'pass' | 'attention' | 'problem' | 'not_recorded'

export interface QualityReference {
  title: string
  url: string | null
}

export interface QualityExample {
  commitId: string
  detail: string
}

export interface QualityCheck {
  id: string
  dimension: string
  title: string
  description: string
  hits: number | null
  total: number | null
  ratio: number | null
  status: QualityStatus
  thresholds: { passAt: number; attentionAt: number } | null
  examples: QualityExample[]
  references: QualityReference[]
  cleaningRules: CurationRule[] | null
  note: string | null
}

export interface QualityDimension {
  id: string
  title: string
  status: QualityStatus
  summary: Record<QualityStatus, number>
  checks: QualityCheck[]
}

export interface QualityComparisonCheck {
  id: string
  dimension: string
  sourceStatus: QualityStatus | null
  status: QualityStatus
  sourceHits: number | null
  hits: number | null
  deltaHits: number | null
  sourceRatio: number | null
  ratio: number | null
  deltaRatio: number | null
}

export interface QualityComparisonDimension {
  id: string
  title: string
  sourceStatus: QualityStatus | null
  status: QualityStatus
  sourceSummary: Record<string, number> | null
  summary: Record<string, number>
}

export interface QualityComparison {
  available: boolean
  sourceVersion: string | null
  sourceManifestSha256: string | null
  reason: string | null
  checks: QualityComparisonCheck[]
  dimensions: QualityComparisonDimension[]
}

export interface QualitySource {
  kind: string
  schemaName: string
  rawRows: number
  includedRows: number
  evaluatedRows: number
  parseErrors: number
  evidenceSource: string | null
  curationSourceVersion: string | null
}

export interface QualityReport {
  reportId: string
  datasetVersion: string
  manifestSha256: string
  generatedAt: string
  schemaName: string
  source: QualitySource
  dimensions: QualityDimension[]
  checks: QualityCheck[]
  limitations: string[]
  comparison: QualityComparison | null
}

export interface CurationRecipe {
  version: number
  rules: CurationRule[]
}

const STATUSES: QualityStatus[] = ['pass', 'attention', 'problem', 'not_recorded']

function status(value: unknown): QualityStatus {
  const raw = text(value)
  if (!STATUSES.includes(raw as QualityStatus)) {
    throw new Error('质量报告状态无效')
  }
  return raw as QualityStatus
}

function optionalNumber(value: unknown): number | null {
  return value == null ? null : finiteNumber(value)
}

function optionalText(value: unknown): string | null {
  return value == null ? null : text(value)
}

function ruleView(raw: unknown): CurationRule {
  const value = record(raw)
  const optional = (key: string) => value[key] == null ? undefined : finiteNumber(value[key])
  const optionalString = (key: string) => value[key] == null ? undefined : text(value[key])
  return {
    id: text(value.id),
    field: optionalString('field'),
    fields: value.fields == null ? undefined : textList(value.fields),
    value: optional('value'),
    min: optional('min'),
    max: optional('max'),
    lower: optional('lower'),
    upper: optional('upper'),
    start: optionalString('start'),
    end: optionalString('end'),
  }
}

function referenceView(raw: unknown): QualityReference {
  const value = record(raw)
  return { title: text(value.title), url: value.url == null ? null : text(value.url) }
}

function checkView(raw: unknown): QualityCheck {
  const value = record(raw)
  const thresholds = value.thresholds == null ? null : record(value.thresholds)
  return {
    id: text(value.id),
    dimension: text(value.dimension),
    title: text(value.title),
    description: text(value.description),
    hits: optionalNumber(value.hits),
    total: optionalNumber(value.total),
    ratio: optionalNumber(value.ratio),
    status: status(value.status),
    thresholds: thresholds == null ? null : {
      passAt: finiteNumber(thresholds.passAt),
      attentionAt: finiteNumber(thresholds.attentionAt),
    },
    examples: recordList(value.examples ?? []).slice(0, 10).map(item => ({
      commitId: text(item.commitId), detail: text(item.detail),
    })),
    references: recordList(value.references ?? []).map(referenceView),
    cleaningRules: value.cleaningRules == null ? null : recordList(value.cleaningRules).map(ruleView),
    note: optionalText(value.note),
  }
}

function summaryView(raw: unknown): Record<QualityStatus, number> {
  const value = record(raw)
  return {
    pass: finiteNumber(value.pass ?? 0),
    attention: finiteNumber(value.attention ?? 0),
    problem: finiteNumber(value.problem ?? 0),
    not_recorded: finiteNumber(value.not_recorded ?? 0),
  }
}

function dimensionView(raw: unknown): QualityDimension {
  const value = record(raw)
  return {
    id: text(value.id),
    title: text(value.title),
    status: status(value.status),
    summary: summaryView(value.summary),
    checks: recordList(value.checks ?? []).map(checkView),
  }
}

function comparisonView(raw: unknown): QualityComparison {
  const value = record(raw)
  return {
    available: value.available === true,
    sourceVersion: optionalText(value.sourceVersion),
    sourceManifestSha256: optionalText(value.sourceManifestSha256),
    reason: optionalText(value.reason),
    checks: recordList(value.checks ?? []).map(item => ({
      id: text(item.id),
      dimension: text(item.dimension),
      sourceStatus: item.sourceStatus == null ? null : status(item.sourceStatus),
      status: status(item.status),
      sourceHits: optionalNumber(item.sourceHits),
      hits: optionalNumber(item.hits),
      deltaHits: optionalNumber(item.deltaHits),
      sourceRatio: optionalNumber(item.sourceRatio),
      ratio: optionalNumber(item.ratio),
      deltaRatio: optionalNumber(item.deltaRatio),
    })),
    dimensions: recordList(value.dimensions ?? []).map(item => ({
      id: text(item.id),
      title: text(item.title),
      sourceStatus: item.sourceStatus == null ? null : status(item.sourceStatus),
      status: status(item.status),
      sourceSummary: item.sourceSummary == null ? null : record(item.sourceSummary) as Record<string, number>,
      summary: item.summary == null ? {} : record(item.summary) as Record<string, number>,
    })),
  }
}

export function parseQualityReport(raw: unknown): QualityReport {
  const value = record(raw)
  const source = record(value.source)
  return {
    reportId: text(value.reportId),
    datasetVersion: text(value.datasetVersion),
    manifestSha256: text(value.manifestSha256),
    generatedAt: text(value.generatedAt),
    schemaName: text(value.schemaName),
    source: {
      kind: text(source.kind),
      schemaName: text(source.schemaName),
      rawRows: finiteNumber(source.rawRows),
      includedRows: finiteNumber(source.includedRows),
      evaluatedRows: finiteNumber(source.evaluatedRows),
      parseErrors: finiteNumber(source.parseErrors ?? 0),
      evidenceSource: optionalText(source.evidenceSource),
      curationSourceVersion: optionalText(source.curationSourceVersion),
    },
    dimensions: recordList(value.dimensions ?? []).map(dimensionView),
    checks: recordList(value.checks ?? []).map(checkView),
    limitations: textList(value.limitations ?? []),
    comparison: value.comparison == null ? null : comparisonView(value.comparison),
  }
}

function toBase64Url(value: string): string {
  const bytes = new TextEncoder().encode(value)
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/u, '')
}

function fromBase64Url(value: string): string {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/')
    + '==='.slice((value.length + 3) % 4)
  const binary = atob(padded)
  return new TextDecoder().decode(Uint8Array.from(binary, char => char.charCodeAt(0)))
}

export function encodeCurationRecipe(recipe: CurationRecipe): string {
  return toBase64Url(JSON.stringify(recipe))
}

export function decodeCurationRecipe(value: string | undefined): CurationRecipe | null {
  if (!value) return null
  try {
    const parsed: unknown = JSON.parse(fromBase64Url(value))
    const recipe = record(parsed)
    const version = finiteNumber(recipe.version)
    if (version !== 1 && version !== 2) return null
    return { version, rules: recordList(recipe.rules).map(ruleView) }
  } catch {
    return null
  }
}
