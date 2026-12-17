import { apiRequest } from '@/lib/apiClient'
import { contractFailed, record, recordList, text, textList, textOrNull } from '@/lib/apiContract'

export interface MultilanguageLanguageCapability {
  id: string
  label: string
  repository: string
  records: number
  positives: number
  testMembers: number
  testPositives: number
  commitAveragePrecision: number | null
  commitRocAuc: number | null
  candidateLines: number
  candidatePositives: number
  commitsWithCandidatesPositive: number
  status: string
  reason: string
}

export interface MultilanguageMethodCapability {
  id: string
  label: string
  commitLanguages: string[]
  lineLanguages: string[]
  status: string
  reason: string
  trainingInput: string | null
  workspaceAccess: string | null
}

export interface MultilanguageEvidenceMethod {
  method: string
  label: string
  status: string
  available: boolean
  averagePrecision: number | null
  rocAuc: number | null
  recall20Loc: number | null
  popt: number | null
  seconds: number | null
  records: number | null
  positives: number | null
  reason: string | null
}

export interface MultilanguageRigorInterval {
  low: number | null
  high: number | null
  validRuns: number
}

export interface MultilanguageRigorMetricSet {
  averagePrecision: number | null
  rocAuc: number | null
  recall20Loc: number | null
  popt: number | null
}

export interface MultilanguageRigorIntervalSet {
  averagePrecision: MultilanguageRigorInterval
  rocAuc: MultilanguageRigorInterval
  recall20Loc: MultilanguageRigorInterval
  popt: MultilanguageRigorInterval
}

export interface MultilanguageRigorComparison {
  delta: number | null
  low: number | null
  high: number | null
  validRuns: number
  verdict: string
}

export interface MultilanguageRigorComparisonSet {
  averagePrecision: MultilanguageRigorComparison
  rocAuc: MultilanguageRigorComparison
  recall20Loc: MultilanguageRigorComparison
  popt: MultilanguageRigorComparison
}

export interface MultilanguageRigorMethod {
  metrics: MultilanguageRigorMetricSet
  intervals: MultilanguageRigorIntervalSet
  comparisons: {
    time: MultilanguageRigorComparisonSet
    random: MultilanguageRigorComparisonSet
  }
  comparisonSummary: string | null
}

export interface MultilanguageRigor {
  schema: string
  bootstrap: { runs: number; seed: number; confidence: number }
  intersection: { members: number; positives: number; memberSha256: string }
  methods: Record<string, MultilanguageRigorMethod>
  limitations: string[]
}

export interface MultilanguageEvidencePr {
  number: number
  baseSha: string
  headSha: string
  scoredCommits: number
  totalCommits: number
  scoredLines: number
  filesWithLines: number
}

export interface MultilanguageEvidenceQuality {
  completeness: string
  consistency: string
  accuracy: string
}

export interface MultilanguageEvidenceRepository {
  id: string
  language: string
  repository: string
  revision: string
  datasetVersion: string
  window: string
  records: number
  positives: number
  eligibleRecords: number
  eligiblePositives: number
  testMembers: number
  testPositives: number
  textRecords: number
  textTruncated: number
  quality: MultilanguageEvidenceQuality
  pr: MultilanguageEvidencePr
  branchAnalysis: string | null
  predictionEvaluation: string | null
  totalSeconds: number | null
  methods: MultilanguageEvidenceMethod[]
  limitations: string[]
  rigor: MultilanguageRigor | null
}

export interface MultilanguageEndToEndEvidence {
  schema: string
  validatedAt: string
  protocol: string
  repositories: MultilanguageEvidenceRepository[]
  boundaries: string[]
}

export interface MultilanguageCapabilities {
  schema: string
  generatedAt: string
  protocol: {
    splitPreset: string
    minimumTestPositives: number
    minimumCommitsWithPositives: number
    minimumCandidateLines: number
    minimumRepositoriesForGeneralization: number
    releaseStatus: string
    evidence: string
  }
  modelSelection: 'not-available'
  languages: MultilanguageLanguageCapability[]
  methods: MultilanguageMethodCapability[]
  endToEndEvidence: MultilanguageEndToEndEvidence | null
  boundaries: string[]
}

function count(value: unknown): number {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) contractFailed()
  return value
}

function ratio(value: unknown): number | null {
  if (value === null) return null
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 1) contractFailed()
  return value
}

function boolean(value: unknown): boolean {
  if (typeof value !== 'boolean') contractFailed()
  return value
}

function seconds(value: unknown): number | null {
  if (value === null) return null
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) contractFailed()
  return value
}

function countOrNull(value: unknown): number | null {
  if (value === null) return null
  return count(value)
}

function finiteOrNull(value: unknown): number | null {
  if (value === null) return null
  if (typeof value !== 'number' || !Number.isFinite(value)) contractFailed()
  return value
}

function rigorInterval(value: unknown): MultilanguageRigorInterval {
  const item = record(value)
  const low = ratio(item.low)
  const high = ratio(item.high)
  if (low !== null && high !== null && low > high) contractFailed()
  return { low, high, validRuns: count(item.validRuns) }
}

function rigorComparison(value: unknown): MultilanguageRigorComparison {
  const item = record(value)
  return {
    delta: finiteOrNull(item.delta),
    low: finiteOrNull(item.low),
    high: finiteOrNull(item.high),
    validRuns: count(item.validRuns),
    verdict: text(item.verdict),
  }
}

function rigorComparisonSet(value: unknown): MultilanguageRigorComparisonSet {
  const item = record(value)
  return {
    averagePrecision: rigorComparison(item.averagePrecision),
    rocAuc: rigorComparison(item.rocAuc),
    recall20Loc: rigorComparison(item.recall20Loc),
    popt: rigorComparison(item.popt),
  }
}

function rigorMethod(value: unknown): MultilanguageRigorMethod {
  const item = record(value)
  const metrics = record(item.metrics)
  const intervals = record(item.intervals)
  const comparisons = record(item.comparisons)
  return {
    metrics: {
      averagePrecision: ratio(metrics.averagePrecision),
      rocAuc: ratio(metrics.rocAuc),
      recall20Loc: ratio(metrics.recall20Loc),
      popt: ratio(metrics.popt),
    },
    intervals: {
      averagePrecision: rigorInterval(intervals.averagePrecision),
      rocAuc: rigorInterval(intervals.rocAuc),
      recall20Loc: rigorInterval(intervals.recall20Loc),
      popt: rigorInterval(intervals.popt),
    },
    comparisons: {
      time: rigorComparisonSet(comparisons.time),
      random: rigorComparisonSet(comparisons.random),
    },
    comparisonSummary: textOrNull(item.comparisonSummary),
  }
}

function rigorEvidence(value: unknown): MultilanguageRigor | null {
  if (value === null || value === undefined) return null
  const item = record(value)
  const bootstrap = record(item.bootstrap)
  const intersection = record(item.intersection)
  const methods = record(item.methods)
  return {
    schema: text(item.schema),
    bootstrap: {
      runs: count(bootstrap.runs),
      seed: count(bootstrap.seed),
      confidence: (() => {
        const confidence = bootstrap.confidence
        if (typeof confidence !== 'number' || !Number.isFinite(confidence) || confidence <= 0 || confidence >= 1) contractFailed()
        return confidence
      })(),
    },
    intersection: {
      members: count(intersection.members),
      positives: count(intersection.positives),
      memberSha256: text(intersection.memberSha256),
    },
    methods: Object.fromEntries(Object.entries(methods).map(([method, entry]) => [method, rigorMethod(entry)])),
    limitations: textList(item.limitations),
  }
}

function endToEndEvidence(value: unknown): MultilanguageEndToEndEvidence | null {
  if (value === null || value === undefined) return null
  const item = record(value)
  return {
    schema: text(item.schema),
    validatedAt: text(item.validatedAt),
    protocol: text(item.protocol),
    repositories: recordList(item.repositories).map(repo => ({
      id: text(repo.id),
      language: text(repo.language),
      repository: text(repo.repository),
      revision: text(repo.revision),
      datasetVersion: text(repo.datasetVersion),
      window: text(repo.window),
      records: count(repo.records),
      positives: count(repo.positives),
      eligibleRecords: count(repo.eligibleRecords),
      eligiblePositives: count(repo.eligiblePositives),
      testMembers: count(repo.testMembers),
      testPositives: count(repo.testPositives),
      textRecords: count(repo.textRecords),
      textTruncated: count(repo.textTruncated),
      quality: (() => {
        const quality = record(repo.quality)
        return {
          completeness: text(quality.completeness),
          consistency: text(quality.consistency),
          accuracy: text(quality.accuracy),
        }
      })(),
      pr: (() => {
        const pr = record(repo.pr)
        return {
          number: count(pr.number),
          baseSha: text(pr.baseSha),
          headSha: text(pr.headSha),
          scoredCommits: count(pr.scoredCommits),
          totalCommits: count(pr.totalCommits),
          scoredLines: count(pr.scoredLines),
          filesWithLines: count(pr.filesWithLines),
        }
      })(),
      branchAnalysis: textOrNull(repo.branchAnalysis),
      predictionEvaluation: textOrNull(repo.predictionEvaluation),
      totalSeconds: seconds(repo.totalSeconds),
      methods: recordList(repo.methods).map(method => ({
        method: text(method.method),
        label: text(method.label),
        status: text(method.status),
        available: boolean(method.available),
        averagePrecision: ratio(method.averagePrecision),
        rocAuc: ratio(method.rocAuc),
        recall20Loc: ratio(method.recall20Loc),
        popt: ratio(method.popt),
        seconds: seconds(method.seconds),
        records: countOrNull(method.records),
        positives: countOrNull(method.positives),
        reason: textOrNull(method.reason),
      })),
      limitations: textList(repo.limitations),
      rigor: rigorEvidence(repo.rigor),
    })),
    boundaries: textList(item.boundaries),
  }
}

export async function multilanguageCapabilities(signal?: AbortSignal): Promise<MultilanguageCapabilities> {
  const body = record(await apiRequest({
    path: '/api/v1/capabilities/multilanguage',
    method: 'GET',
    signal,
  }))
  const protocol = record(body.protocol)
  if (text(body.schema) !== 'multilanguage-jit-capabilities-v1'
    || text(body.modelSelection) !== 'not-available'
    || !Array.isArray(body.selectableModels)
    || body.selectableModels.length !== 0) contractFailed()
  return {
    schema: text(body.schema),
    generatedAt: text(body.generatedAt),
    protocol: {
      splitPreset: text(protocol.splitPreset),
      minimumTestPositives: count(protocol.minimumTestPositives),
      minimumCommitsWithPositives: count(protocol.minimumCommitsWithPositives),
      minimumCandidateLines: count(protocol.minimumCandidateLines),
      minimumRepositoriesForGeneralization: count(protocol.minimumRepositoriesForGeneralization),
      releaseStatus: text(protocol.releaseStatus),
      evidence: text(protocol.evidence),
    },
    modelSelection: 'not-available',
    languages: recordList(body.languages).map(item => ({
      id: text(item.id),
      label: text(item.label),
      repository: text(item.repository),
      records: count(item.records),
      positives: count(item.positives),
      testMembers: count(item.testMembers),
      testPositives: count(item.testPositives),
      commitAveragePrecision: ratio(item.commitAveragePrecision),
      commitRocAuc: ratio(item.commitRocAuc),
      candidateLines: count(item.candidateLines),
      candidatePositives: count(item.candidatePositives),
      commitsWithCandidatesPositive: count(item.commitsWithCandidatesPositive),
      status: text(item.status),
      reason: text(item.reason),
    })),
    methods: recordList(body.methods).map(item => ({
      id: text(item.id),
      label: text(item.label),
      commitLanguages: textList(item.commitLanguages),
      lineLanguages: textList(item.lineLanguages),
      status: text(item.status),
      reason: text(item.reason),
      trainingInput: textOrNull(item.trainingInput),
      workspaceAccess: textOrNull(item.workspaceAccess),
    })),
    endToEndEvidence: endToEndEvidence(body.endToEndEvidence),
    boundaries: textList(body.boundaries),
  }
}
