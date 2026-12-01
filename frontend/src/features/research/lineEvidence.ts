import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, hexDigest, record, recordList, text, textList, textOrNull } from '@/lib/apiContract'

export type LineEvidenceStatus =
  | 'supported'
  | 'unsupported-language'
  | 'generated-or-skipped-path'
  | 'deleted'
  | 'patch-incomplete'
  | 'no-candidates'
  | 'content-unavailable'
  | 'source-unavailable'
  | 'model-unavailable'

export type LineEvidenceLanguage = 'javascript' | 'typescript' | 'java'

export type LineAttributionKind = 'log-odds' | 'token' | 'attention' | 'line-score' | 'none'

export interface LineEvidenceModel {
  id: string
  name: string
  shortName: string
  method: string
  version: string
  languages: string[]
  status: string
  evidence: string | null
  artifactSha256: string | null
  generatedAt: string | null
  training: { repos: string[]; commits: number | null; samples: number | null; positives: number | null }
  holdout: {
    repo: string | null
    repos: string[]
    commits: number | null
    samples: number | null
    positives: number | null
    kind: string | null
  }
  metrics: { rocAuc: number | null; prAuc: number | null; brier: number | null; randomPrAuc: number | null }
  localization: { proxy: boolean; top5: number | null; recallAt20PercentLines: number | null }
  limitations: string[]
}

export interface LineAttribution {
  kind: LineAttributionKind
  label: string
  unit: string | null
  available: boolean
}

export interface LineEvidenceContext {
  sourceKind: 'pr-snapshot' | 'repository-commit'
  resourceId: string
  repositoryId: string | null
  commitId: string
  path: string
  side: 'head'
}

export interface LineEvidenceContribution {
  feature: string
  label: string
  value: number
  weight: number
  contribution: number
  direction: 'increases' | 'decreases'
}

export interface LineEvidenceRow {
  rank: number
  path: string
  side: 'head'
  line: number
  text: string
  score: number
  logit: number
  languageContribution: number
  contributions: LineEvidenceContribution[]
  contributionTotal: number
  otherContribution: number
}

export interface LineReviewEvidence {
  status: LineEvidenceStatus
  reason: string | null
  sourceKind: LineEvidenceContext['sourceKind']
  resourceId: string
  repositoryId: string | null
  commitId: string
  ref: string
  path: string
  side: 'head'
  language: LineEvidenceLanguage | null
  coverage: {
    patchComplete: boolean
    status: string
    addedLines: number | null
    eligibleLines: number
    skippedBlank: number | null
    textSource: 'patch'
    usesFullFile: false
    gitLines: true
    supportedLanguages: string[]
  }
  explanationMethod: string
  explanationUnit: string
  attribution: LineAttribution
  model: LineEvidenceModel | null
  contributionCaveat: string
  artifactSha256: string | null
  intercept: number | null
  lines: LineEvidenceRow[]
  caveats: string[]
}

const STATUSES: LineEvidenceStatus[] = [
  'supported', 'unsupported-language', 'generated-or-skipped-path', 'deleted',
  'patch-incomplete', 'no-candidates', 'content-unavailable', 'source-unavailable',
  'model-unavailable',
]

const ATTRIBUTION_KINDS: LineAttributionKind[] = ['log-odds', 'token', 'attention', 'line-score', 'none']

function integer(value: unknown, minimum = 0): number {
  const parsed = finiteNumber(value)
  if (!Number.isSafeInteger(parsed) || parsed < minimum) contractFailed('行级证据整数无效')
  return parsed
}

function nullableNumber(value: unknown): number | null {
  return value == null ? null : finiteNumber(value)
}

function nullableCount(value: unknown): number | null {
  return value == null ? null : integer(value)
}

function nullableText(value: unknown): string | null {
  return value == null ? null : text(value)
}

function optionalTextList(value: unknown): string[] {
  return value == null ? [] : textList(value)
}

function status(value: unknown): LineEvidenceStatus {
  const parsed = text(value)
  if (!STATUSES.includes(parsed as LineEvidenceStatus)) contractFailed('未知行级证据状态')
  return parsed as LineEvidenceStatus
}

function parseAttribution(value: unknown): LineAttribution {
  const raw = record(value)
  const kind = text(raw.kind)
  if (!ATTRIBUTION_KINDS.includes(kind as LineAttributionKind)) contractFailed('未知行级依据类型')
  const label = text(raw.label)
  if (!label) contractFailed('行级依据缺少标签')
  return {
    kind: kind as LineAttributionKind,
    label,
    unit: nullableText(raw.unit),
    available: raw.available === true,
  }
}

function parseModel(value: unknown): LineEvidenceModel {
  const raw = record(value)
  const training = record(raw.training)
  const holdout = record(raw.holdout)
  const metrics = record(raw.metrics)
  const localization = record(raw.localization)
  const languages = textList(raw.languages)
  if (!languages.length) contractFailed('行级模型缺少语言覆盖')
  return {
    id: text(raw.id),
    name: text(raw.name),
    shortName: text(raw.shortName),
    method: text(raw.method),
    version: text(raw.version),
    languages,
    status: text(raw.status),
    evidence: nullableText(raw.evidence),
    artifactSha256: raw.artifactSha256 == null ? null : hexDigest(raw.artifactSha256),
    generatedAt: nullableText(raw.generatedAt),
    training: {
      repos: textList(training.repos),
      commits: nullableNumber(training.commits),
      samples: nullableNumber(training.samples),
      positives: nullableNumber(training.positives),
    },
    holdout: {
      repo: nullableText(holdout.repo),
      repos: textList(holdout.repos),
      commits: nullableNumber(holdout.commits),
      samples: nullableNumber(holdout.samples),
      positives: nullableNumber(holdout.positives),
      kind: nullableText(holdout.kind),
    },
    metrics: {
      rocAuc: nullableNumber(metrics.rocAuc),
      prAuc: nullableNumber(metrics.prAuc),
      brier: nullableNumber(metrics.brier),
      randomPrAuc: nullableNumber(metrics.randomPrAuc),
    },
    localization: {
      proxy: localization.proxy === true,
      top5: nullableNumber(localization.top5),
      recallAt20PercentLines: nullableNumber(localization.recallAt20PercentLines),
    },
    limitations: textList(raw.limitations),
  }
}

function contribution(value: unknown): LineEvidenceContribution {
  const item = record(value)
  const feature = text(item.feature)
  const label = text(item.label)
  const valueNumber = finiteNumber(item.value)
  const weight = finiteNumber(item.weight)
  const effect = finiteNumber(item.contribution)
  const direction = text(item.direction)
  if (effect === 0) contractFailed('行级特征贡献不能为零')
  if (valueNumber < 0) contractFailed('行级特征值不能为负')
  if (direction !== (effect > 0 ? 'increases' : 'decreases')) contractFailed('行级特征方向不一致')
  return {
    feature,
    label,
    value: valueNumber,
    weight,
    contribution: effect,
    direction,
  }
}

export function parseLineReviewEvidence(value: unknown, expected: LineEvidenceContext): LineReviewEvidence {
  const raw = record(value)
  if (text(raw.schema) !== 'line-review-evidence-v1') contractFailed('行级证据格式无效')
  if (text(raw.sourceKind) !== expected.sourceKind || text(raw.resourceId) !== expected.resourceId
    || text(raw.commitId) !== expected.commitId || text(raw.path) !== expected.path
    || text(raw.side) !== expected.side) contractFailed('行级证据对象身份不一致')
  if (textOrNull(raw.repositoryId) !== expected.repositoryId) contractFailed('行级证据仓库身份不一致')
  const parsedStatus = status(raw.status)
  const language = raw.language == null ? null : text(raw.language)
  if (language !== null && language !== 'javascript' && language !== 'typescript' && language !== 'java') {
    contractFailed('未知行级证据语言')
  }
  const explanationMethod = text(raw.explanationMethod)
  const explanationUnit = text(raw.explanationUnit)
  if (!explanationMethod || !explanationUnit) contractFailed('行级证据方法或单位无效')
  const coverageRaw = record(raw.coverage)
  if (coverageRaw.textSource !== 'patch' || coverageRaw.usesFullFile !== false) {
    contractFailed('行级证据文本来源无效')
  }
  const coverage = {
    patchComplete: coverageRaw.patchComplete === true,
    status: text(coverageRaw.status),
    addedLines: nullableCount(coverageRaw.addedLines),
    eligibleLines: integer(coverageRaw.eligibleLines),
    skippedBlank: nullableCount(coverageRaw.skippedBlank),
    textSource: 'patch' as const,
    usesFullFile: false as const,
    gitLines: true as const,
    supportedLanguages: optionalTextList(coverageRaw.supportedLanguages),
  }
  const model = raw.model == null ? null : parseModel(raw.model)
  const attribution = raw.attribution == null
    ? { kind: 'log-odds' as const, label: '行内特征 log-odds 贡献', unit: 'logit', available: true }
    : parseAttribution(raw.attribution)
  const artifactSha256 = raw.artifactSha256 == null ? null : hexDigest(raw.artifactSha256)
  if (model && model.artifactSha256 !== artifactSha256) contractFailed('行级模型产物身份不一致')
  if (model && model.method !== explanationMethod) contractFailed('行级模型方法身份不一致')
  if (attribution.kind === 'log-odds' && !attribution.available) contractFailed('线性依据必须标记可用')
  const intercept = nullableNumber(raw.intercept)
  const caveat = text(raw.contributionCaveat)
  const lines = recordList(raw.lines).map((item, index) => {
    const row = record(item)
    if (text(row.path) !== expected.path || text(row.side) !== 'head') contractFailed('行级证据路径或侧别不一致')
    const rank = integer(row.rank, 1)
    const line = integer(row.line, 1)
    const score = finiteNumber(row.score)
    if (rank !== index + 1 || score < 0 || score > 1) contractFailed('行级证据排名或研究分无效')
    const contributions = recordList(row.contributions).map(contribution)
    if (contributions.length > 3
      || new Set(contributions.map(item => item.feature)).size !== contributions.length
      || contributions.some((item, itemIndex) => itemIndex > 0
        && Math.abs(item.contribution) > Math.abs(contributions[itemIndex - 1].contribution))) {
      contractFailed('行级特征贡献排序或去重无效')
    }
    return {
      rank,
      path: text(row.path),
      side: 'head' as const,
      line,
      text: typeof row.text === 'string' ? row.text : '',
      score,
      logit: finiteNumber(row.logit),
      languageContribution: finiteNumber(row.languageContribution),
      contributions,
      contributionTotal: finiteNumber(row.contributionTotal),
      otherContribution: finiteNumber(row.otherContribution),
    }
  })
  if (new Set(lines.map(item => item.line)).size !== lines.length
    || lines.some((item, index) => index > 0 && (item.score > lines[index - 1].score
      || item.score === lines[index - 1].score && item.line <= lines[index - 1].line))) {
    contractFailed('行级候选行不唯一或排序无效')
  }
  if (parsedStatus !== 'supported' && lines.length) contractFailed('不可用行级证据不应包含候选行')
  if (parsedStatus === 'supported'
    && (!language || !artifactSha256 || intercept === null || !lines.length || !caveat)) {
    contractFailed('可用行级证据缺少模型、候选或说明')
  }
  return {
    status: parsedStatus,
    reason: textOrNull(raw.reason),
    sourceKind: expected.sourceKind,
    resourceId: expected.resourceId,
    repositoryId: expected.repositoryId,
    commitId: expected.commitId,
    ref: text(raw.ref),
    path: expected.path,
    side: 'head',
    language: language as LineReviewEvidence['language'],
    coverage,
    explanationMethod,
    explanationUnit,
    attribution,
    model,
    contributionCaveat: caveat,
    artifactSha256,
    intercept,
    lines,
    caveats: textList(raw.caveats),
  }
}

export async function requestPRLineEvidence(
  context: LineEvidenceContext,
  signal?: AbortSignal,
): Promise<LineReviewEvidence> {
  if (context.sourceKind !== 'pr-snapshot') contractFailed('PR 行级证据上下文无效')
  const params = new URLSearchParams({ path: context.path, side: context.side })
  const body = await apiRequest({
    path: `/api/v1/pr-snapshots/${encodeURIComponent(context.resourceId)}/line-evidence?${params}`,
    method: 'GET',
    signal,
  })
  return parseLineReviewEvidence(body, context)
}

export async function requestCommitLineEvidence(
  context: LineEvidenceContext,
  viewSyncId: string,
  signal?: AbortSignal,
): Promise<LineReviewEvidence> {
  if (context.sourceKind !== 'repository-commit') contractFailed('提交行级证据上下文无效')
  const params = new URLSearchParams({ viewSyncId, path: context.path })
  const body = await apiRequest({
    path: `/api/v1/repositories/${encodeURIComponent(context.resourceId)}/commits/${encodeURIComponent(context.commitId)}/line-evidence?${params}`,
    method: 'GET',
    signal,
  })
  return parseLineReviewEvidence(body, context)
}
