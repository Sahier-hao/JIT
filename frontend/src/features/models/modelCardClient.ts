import { apiRequest } from '@/lib/apiClient'
import { finiteNumber, record, text, textList, textOrNull } from '@/lib/apiContract'
import { parseModelInterface, parseModelUsage, type ModelInterface, type ModelUsage } from '@/features/models/modelUsage'
import { parseCalibrationEvidence, type CalibrationEvidence } from '@/features/models/calibration'

export type ModelMetricMap = Record<string, unknown>

export interface ModelCardPartition {
  name: 'train' | 'validation' | 'test'
  label: string
  available: boolean
  source: string
  reason: string | null
  metrics: ModelMetricMap | null
  records: number | null
  positives: number | null
  negatives: number | null
  start: string | null
  end: string | null
}

export interface ModelCardBenefit {
  available: boolean
  reason: string | null
  reportVersion: number | null
  protocol: ModelMetricMap | null
  conclusion: ModelMetricMap | null
  strategies: ModelMetricMap | null
  comparisons: ModelMetricMap | null
  test: ModelMetricMap | null
  boundary: ModelMetricMap | null
  limitations: string[]
}

export interface ModelCardRelease {
  available: boolean
  reason: string | null
  reportId: string | null
  status: string | null
  policy: ModelMetricMap | null
  gates: ModelMetricMap[]
  macro: ModelMetricMap | null
  projects: ModelMetricMap[]
  approvedDefault: ModelMetricMap | null
}

export interface ModelCardEvaluation {
  available: boolean
  reason: string | null
  reportId: string | null
  status: string | null
  summary: string | null
  reasons: string[]
  protocol: ModelMetricMap | null
  sample: ModelMetricMap | null
  languages: string[]
  commitMetrics: ModelMetricMap | null
  metricReasons: ModelMetricMap
  lineMetrics: ModelMetricMap | null
  latency: ModelMetricMap | null
  sampleThresholds: ModelMetricMap | null
  approvedBy: string | null
  generatedAt: string | null
  createdBy?: string | null
  createdAt?: string | null
}

export interface ModelCardResearchPartition {
  label: string
  available: boolean
  metrics: ModelMetricMap | null
  reason: string | null
}

export interface ModelCardResearch {
  available: boolean
  datasetVersion: string | null
  datasetVersions: string[]
  datasetVersionReason: string | null
  split: string | null
  metrics: ModelMetricMap | null
  metricsByPartition: Record<'train' | 'validation' | 'test', ModelCardResearchPartition>
  dataScale: ModelMetricMap | null
  reason: string | null
  schemes?: Record<string, unknown> | null
  encoder?: Record<string, unknown> | null
  truncation?: Record<string, unknown> | null
  timing?: Record<string, unknown> | null
  embedding?: Record<string, unknown> | null
}

export interface ModelCard {
  available: boolean
  reason: string | null
  modelId: string
  name: string
  method: string | null
  featureSchemaVersion: string | null
  calibrated: boolean
  calibration: CalibrationEvidence | null
  runId: string | null
  artifactRunId: string | null
  modelSha256: string | null
  datasetVersion: string | null
  datasetSha256: string | null
  metricSet: string | null
  threshold: number | null
  splitRule: string | null
  maturity: ModelMetricMap | null
  dataScale: ModelMetricMap | null
  trainingPerformance: ModelMetricMap | null
  diagnostics: ModelMetricMap | null
  source: ModelMetricMap | null
  repositoryPredictionSupported?: boolean
  lifecycleState: string | null
  lifecycleLabel: string | null
  usage: ModelUsage | null
  modelInterface: ModelInterface | null
  trial?: { input: string; languages: string[]; tasks: string[]; explanationKind: string | null; prPredictionSupported: boolean }
  evaluation: ModelCardEvaluation
  research: ModelCardResearch | null
  partitions: ModelCardPartition[]
  limitations: string[]
  benefit: ModelCardBenefit
  release: ModelCardRelease
}

function numberOrNull(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) ? finiteNumber(value) : null
}

function partitionValue(name: ModelCardPartition['name'], raw: unknown): ModelCardPartition {
  const value = record(raw)
  return {
    name,
    label: text(value.label),
    available: value.available === true,
    source: text(value.source),
    reason: textOrNull(value.reason),
    metrics: value.metrics == null ? null : record(value.metrics),
    records: numberOrNull(value.records),
    positives: numberOrNull(value.positives),
    negatives: numberOrNull(value.negatives),
    start: textOrNull(value.start),
    end: textOrNull(value.end),
  }
}

function parseEvaluation(raw: unknown): ModelCardEvaluation {
  const value = raw == null ? {} : record(raw)
  const available = value.available === true
  return {
    available,
    reason: textOrNull(value.reason),
    reportId: textOrNull(value.reportId),
    status: textOrNull(value.status),
    summary: textOrNull(value.summary),
    reasons: Array.isArray(value.reasons) ? textList(value.reasons) : [],
    protocol: value.protocol == null ? null : record(value.protocol),
    sample: value.sample == null ? null : record(value.sample),
    languages: Array.isArray(value.languages) ? textList(value.languages) : [],
    commitMetrics: value.commitMetrics == null ? null : record(value.commitMetrics),
    metricReasons: value.metricReasons == null ? {} : record(value.metricReasons),
    lineMetrics: value.lineMetrics == null ? null : record(value.lineMetrics),
    latency: value.latency == null ? null : record(value.latency),
    sampleThresholds: value.sampleThresholds == null ? null : record(value.sampleThresholds),
    approvedBy: textOrNull(value.approvedBy),
    generatedAt: textOrNull(value.generatedAt),
    createdBy: textOrNull(value.createdBy),
    createdAt: textOrNull(value.createdAt),
  }
}

function parseResearchPartition(raw: unknown): ModelCardResearchPartition {
  const value = record(raw)
  return {
    label: text(value.label),
    available: value.available === true,
    metrics: value.metrics == null ? null : record(value.metrics),
    reason: textOrNull(value.reason),
  }
}

function parseResearch(raw: unknown): ModelCardResearch | null {
  if (raw == null || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  const partitions = record(value.metricsByPartition)
  return {
    available: value.available === true,
    datasetVersion: textOrNull(value.datasetVersion),
    datasetVersions: Array.isArray(value.datasetVersions) ? textList(value.datasetVersions) : [],
    datasetVersionReason: textOrNull(value.datasetVersionReason),
    split: textOrNull(value.split),
    metrics: value.metrics == null ? null : record(value.metrics),
    metricsByPartition: {
      train: parseResearchPartition(partitions.train),
      validation: parseResearchPartition(partitions.validation),
      test: parseResearchPartition(partitions.test),
    },
    dataScale: value.dataScale == null ? null : record(value.dataScale),
    reason: textOrNull(value.reason),
    schemes: value.schemes == null ? null : record(value.schemes),
    encoder: value.encoder == null ? null : record(value.encoder),
    truncation: value.truncation == null ? null : record(value.truncation),
    timing: value.timing == null ? null : record(value.timing),
    embedding: value.embedding == null ? null : record(value.embedding),
  }
}

export function parseModelCard(raw: unknown): ModelCard {
  const value = record(raw)
  const available = value.available === true
  const hasPartitions = available && typeof value.input !== 'string'
  const metrics = hasPartitions ? record(value.metricsByPartition) : {}
  const partitions = hasPartitions ? record(value.partitions) : {}
  const benefit = hasPartitions || value.benefit != null ? record(value.benefit) : {}
  const release = value.release == null ? {} : record(value.release)
  const compatibility = record(value.compatibility ?? {})
  return {
    available,
    reason: textOrNull(value.reason),
    modelId: text(value.modelId),
    name: text(value.name),
    method: textOrNull(value.method),
    featureSchemaVersion: textOrNull(value.featureSchemaVersion),
    calibrated: value.calibrated === true,
    calibration: parseCalibrationEvidence(value.calibration),
    runId: textOrNull(value.runId),
    artifactRunId: textOrNull(value.artifactRunId),
    modelSha256: textOrNull(value.modelSha256),
    datasetVersion: textOrNull(value.datasetVersion),
    datasetSha256: textOrNull(value.datasetSha256),
    metricSet: textOrNull(value.metricSet),
    threshold: numberOrNull(value.threshold),
    splitRule: textOrNull(value.splitRule),
    maturity: value.maturity == null ? null : record(value.maturity),
    dataScale: value.dataScale == null ? null : record(value.dataScale),
    trainingPerformance: value.trainingPerformance == null ? null : record(value.trainingPerformance),
    diagnostics: value.diagnostics == null ? null : record(value.diagnostics),
    source: value.source == null ? null : record(value.source),
    repositoryPredictionSupported: typeof compatibility.repositoryPredictionSupported === 'boolean' ? compatibility.repositoryPredictionSupported : undefined,
    lifecycleState: textOrNull(value.lifecycleState),
    lifecycleLabel: textOrNull(value.lifecycleLabel),
    usage: parseModelUsage(value.usage),
    modelInterface: parseModelInterface(value.interface),
    evaluation: parseEvaluation(value.evaluation),
    research: parseResearch(value.research),
    trial: typeof value.input === 'string' ? {
      input: value.input,
      languages: textList(value.languages),
      tasks: textList(value.tasks),
      explanationKind: textOrNull(value.explanationKind),
      prPredictionSupported: compatibility.prPredictionSupported === true,
    } : undefined,
    partitions: hasPartitions ? (['train', 'validation', 'test'] as const).map(name => {
      const metric = record(metrics[name])
      const split = record(partitions[name])
      return partitionValue(name, {
        ...split,
        ...metric,
        records: split.records,
        positives: split.positives,
        negatives: split.negatives,
      })
    }) : [],
    limitations: textList(value.limitations),
    benefit: {
      available: benefit.available === true,
      reason: textOrNull(benefit.reason),
      reportVersion: numberOrNull(benefit.reportVersion),
      protocol: benefit.protocol == null ? null : record(benefit.protocol),
      conclusion: benefit.conclusion == null ? null : record(benefit.conclusion),
      strategies: benefit.strategies == null ? null : record(benefit.strategies),
      comparisons: benefit.comparisons == null ? null : record(benefit.comparisons),
      test: benefit.test == null ? null : record(benefit.test),
      boundary: benefit.boundary == null ? null : record(benefit.boundary),
      limitations: Array.isArray(benefit.limitations) ? textList(benefit.limitations) : [],
    },
    release: {
      available: release.available === true,
      reason: textOrNull(release.reason),
      reportId: textOrNull(release.reportId),
      status: textOrNull(release.status),
      policy: release.policy == null ? null : record(release.policy),
      gates: Array.isArray(release.gates) ? release.gates.map(value => record(value)) : [],
      macro: release.macro == null ? null : record(release.macro),
      projects: Array.isArray(release.projects) ? release.projects.map(value => record(value)) : [],
      approvedDefault: release.approvedDefault == null ? null : record(release.approvedDefault),
    },
  }
}

export async function fetchModelCard(modelId: string, signal?: AbortSignal): Promise<ModelCard> {
  return parseModelCard(await apiRequest({
    path: `/api/v1/model-cards/${encodeURIComponent(modelId)}`,
    method: 'GET',
    signal,
  }))
}
