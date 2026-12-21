/** 报告解析与身份核对；不依赖 vscode，便于用 node 测试。 */

export interface AnalysisCommit {
  commitId: string
  risk: number
  subject: string
  authorName: string
  time: string
  addedLines: number
  deletedLines: number
  files: number
  filePaths: string[]
  explanation: AnalysisExplanation | null
  explanations: AnalysisExplanation[]
  lineEvidence: AnalysisLineEvidence
}

export interface AnalysisCandidate {
  side: string
  path: string
  line: number
  ruleId: string
  ruleVersion: string
  message: string
  evidence: string
  codeText?: string
  evidenceKind?: 'model-line' | 'rule'
  lineEvidenceStatus?: string
  researchScore?: number | null
  suggestion?: { title: string; rationale: string; manualChecks: string[] } | null
}

export interface AnalysisExplanationItem {
  feature: string
  value: number
  baseline: number
  delta: number
  direction: 'increases' | 'decreases'
}

export type AnalysisExplanationUnit = 'probability' | 'logit' | 'local-weight' | 'gradient'

export interface AnalysisExplanation {
  status: 'supported' | 'not-supported'
  method: string | null
  unit: AnalysisExplanationUnit | null
  items: AnalysisExplanationItem[]
  summary: string
  contributionTotal: number | null
  baselineSource: string | null
  stability: 'stable' | 'unstable' | null
  limitations: string[]
}

export interface AnalysisMethod {
  method: string
  name: string
  unit: AnalysisExplanationUnit
  baseline: string
  cost: string
  costClass: 'low' | 'medium' | 'high'
  deterministic: boolean
  limitations: string[]
}

export interface AnalysisLineEvidence {
  status: 'available' | 'not-available'
  reason: string | null
  researchScore: number | null
  researchScoreLabel: string
  language: string | null
  supportedLanguages: string[]
  locationSource: string | null
  model: {
    id: string | null
    name: string | null
    version: string | null
    artifactSha256: string | null
  } | null
  attribution: {
    kind: string | null
    label: string | null
    unit: string | null
    available: boolean
  } | null
  caveats: string[]
  contributions: AnalysisExplanationItem[]
  lines: {
    path: string
    line: number
    text: string
    score: number
    contributions: AnalysisExplanationItem[]
  }[]
}

export type AnalysisLineTier = 'top' | 'elevated' | 'baseline'

export interface AnalysisLineRankingLine {
  path: string
  line: number
  score: number
  rank: number
  tier: AnalysisLineTier
  tieGroupSize: number
  commitId: string
  text: string
}

export interface AnalysisLineRankingFile {
  path: string
  status: string
  reasonCodes: string[]
  scoredLines: number
  unscoredLines: number
  unmappedLines: number
  patchComplete: boolean
}

export interface AnalysisLineRanking {
  snapshotId: string
  baseSha: string
  headSha: string
  syncId: string
  model: { modelId: string; name: string; method: string; sha256: string }
  rule: { topPercent: number; elevatedPercent: number }
  population: { scoredLines: number; top: number; elevated: number; baseline: number; allTied: boolean }
  lines: AnalysisLineRankingLine[]
  files: AnalysisLineRankingFile[]
}

export interface CommitAnalysisReport {
  format: 'jit-commit-analysis-v1' | 'jit-commit-analysis-v2' | 'jit-pr-check-v1'
  analysisId: string
  contentSha256: string | null
  repository: { path: string; baseSha: string; headSha: string; commitsInRange: number }
  model: { modelId: string | null; name: string | null; runId: string; method: string | null; featureSchema: string | null }
  coverage: {
    commitsTotal: number
    commitsScored: number
    candidateFiles: number
    candidatesSkipped?: { path: string; reason: string }[]
  }
  explanationsStatus?: 'supported' | 'not-supported'
  commits: AnalysisCommit[]
  methodDirectory: AnalysisMethod[]
  candidates: AnalysisCandidate[]
  lineRanking?: AnalysisLineRanking | null
  limitations: string[]
}

export interface IdentityResult {
  state: 'match' | 'dirty' | 'stale' | 'unknown'
  message: string
}

function fail(message: string): never {
  throw new Error(message)
}

function text(value: unknown, field: string): string {
  if (typeof value !== 'string' || value.length === 0) fail(`报告字段 ${field} 无效`)
  return value
}

function number(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) fail(`报告字段 ${field} 不是数值`)
  return value
}

function integer(value: unknown, field: string, minimum = 0): number {
  const parsed = number(value, field)
  if (!Number.isSafeInteger(parsed) || parsed < minimum) fail(`报告字段 ${field} 不是有效整数`)
  return parsed
}

function list(value: unknown): unknown[] {
  if (!Array.isArray(value)) fail('报告列表字段无效')
  return value
}

function object(value: unknown, field: string): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) fail(`报告字段 ${field} 无效`)
  return value as Record<string, unknown>
}

function safeRelativePath(value: unknown): string {
  if (typeof value !== 'string' || !value || value.startsWith('/') || value.startsWith('\\')
    || /^[A-Za-z]:/.test(value)) {
    fail(`候选路径无效：${String(value)}`)
  }
  const parts = value.split(/[\\/]+/)
  if (parts.some(part => part === '..')) fail(`候选路径不能越过工作区：${value}`)
  return parts.join('/')
}

function explanationUnit(value: unknown): AnalysisExplanationUnit | null {
  if (value == null) return null
  if (value !== 'probability' && value !== 'logit' && value !== 'local-weight' && value !== 'gradient') {
    fail('解释单位无效')
  }
  return value
}

function explanationItem(item: unknown, field = 'explanation'): AnalysisExplanationItem {
  if (typeof item !== 'object' || item === null || Array.isArray(item)) {
    fail(`${field} 特征项无效`)
  }
  const entry = item as Record<string, unknown>
  if (entry.direction !== 'increases' && entry.direction !== 'decreases') {
    fail(`${field} 方向无效`)
  }
  return {
    feature: text(entry.feature, `${field}.feature`),
    value: number(entry.value, `${field}.value`),
    baseline: number(entry.baseline, `${field}.baseline`),
    delta: number(entry.delta, `${field}.delta`),
    direction: entry.direction,
  }
}

function optionalString(value: unknown, field: string): string | null {
  if (value == null) return null
  return text(value, field)
}

function stringList(value: unknown, field: string): string[] {
  if (value == null) return []
  if (!Array.isArray(value)) fail(`${field} 必须是字符串列表`)
  return value.map((item, index) => text(item, `${field}[${index}]`))
}

function lineModel(value: unknown): AnalysisLineEvidence['model'] {
  if (value == null) return null
  const raw = object(value, 'lineEvidence.model')
  const artifactSha256 = raw.artifactSha256 == null ? null : text(raw.artifactSha256, 'lineEvidence.model.artifactSha256')
  if (artifactSha256 !== null && !/^[a-f0-9]{64}$/.test(artifactSha256)) {
    fail('lineEvidence.model.artifactSha256 格式无效')
  }
  return {
    id: optionalString(raw.id, 'lineEvidence.model.id'),
    name: optionalString(raw.name, 'lineEvidence.model.name'),
    version: optionalString(raw.version, 'lineEvidence.model.version'),
    artifactSha256,
  }
}

function lineAttribution(value: unknown): AnalysisLineEvidence['attribution'] {
  if (value == null) return null
  const raw = object(value, 'lineEvidence.attribution')
  if (raw.available != null && typeof raw.available !== 'boolean') {
    fail('lineEvidence.attribution.available 无效')
  }
  return {
    kind: optionalString(raw.kind, 'lineEvidence.attribution.kind'),
    label: optionalString(raw.label, 'lineEvidence.attribution.label'),
    unit: optionalString(raw.unit, 'lineEvidence.attribution.unit'),
    available: raw.available === true,
  }
}

function methodDeclaration(value: unknown): AnalysisMethod {
  const raw = object(value, 'methodDirectory')
  const unit = explanationUnit(raw.unit)
  if (!unit) fail('方法目录缺少解释单位')
  const costClass = text(raw.costClass, 'methodDirectory.costClass')
  if (costClass !== 'low' && costClass !== 'medium' && costClass !== 'high') fail('方法成本等级无效')
  if (typeof raw.deterministic !== 'boolean') fail('方法确定性无效')
  return {
    method: text(raw.method, 'methodDirectory.method'),
    name: text(raw.name, 'methodDirectory.name'),
    unit,
    baseline: text(raw.baseline, 'methodDirectory.baseline'),
    cost: text(raw.cost, 'methodDirectory.cost'),
    costClass,
    deterministic: raw.deterministic,
    limitations: Array.isArray(raw.limitations)
      ? raw.limitations.filter((item): item is string => typeof item === 'string') : [],
  }
}

function explanation(value: unknown, commitId: string): AnalysisExplanation | null {
  if (value == null) return null
  if (typeof value !== 'object' || Array.isArray(value)) fail(`提交 ${commitId} 的解释无效`)
  const raw = value as Record<string, unknown>
  if (raw.status !== 'supported' && raw.status !== 'not-supported') {
    fail(`提交 ${commitId} 的解释状态无效`)
  }
  if (!Array.isArray(raw.items)) fail(`提交 ${commitId} 的解释贡献列表无效`)
  const items = raw.items.map((item, index) => explanationItem(
    item, `提交 ${commitId} 的解释项 ${index}`,
  ))
  if (items.length > 5) fail(`提交 ${commitId} 的解释项超过 5 条`)
  if (raw.status === 'supported' && (typeof raw.method !== 'string' || !raw.method.trim())) {
    fail(`提交 ${commitId} 的已支持解释缺少方法`)
  }
  if (raw.status === 'not-supported' && items.length) {
    fail(`提交 ${commitId} 的未支持解释不应包含贡献项`)
  }
  const unit = explanationUnit(raw.unit ?? raw.explanationUnit)
  const stability = typeof raw.stability === 'string'
    ? raw.stability
    : raw.stability == null ? null : text(object(raw.stability, 'stability').status, 'stability.status')
  if (stability !== null && stability !== 'stable' && stability !== 'unstable') fail('稳定性状态无效')
  return {
    status: raw.status,
    method: typeof raw.method === 'string' && raw.method.trim() ? raw.method : null,
    unit,
    items,
    summary: text(raw.summary, 'explanation.summary'),
    contributionTotal: raw.contributionTotal == null ? null : number(raw.contributionTotal, 'contributionTotal'),
    baselineSource: typeof raw.baselineSource === 'string' ? raw.baselineSource : null,
    stability,
    limitations: Array.isArray(raw.limitations)
      ? raw.limitations.filter((item): item is string => typeof item === 'string') : [],
  }
}

function skippedCandidates(coverage: Record<string, unknown>): { path: string; reason: string }[] {
  if (!Array.isArray(coverage.candidatesSkipped)) return []
  const result: { path: string; reason: string }[] = []
  for (const item of coverage.candidatesSkipped) {
    if (item === null || typeof item !== 'object' || Array.isArray(item)) continue
    const raw = item as Record<string, unknown>
    if (typeof raw.path !== 'string' || !raw.path.trim()) continue
    let candidatePath: string
    try {
      candidatePath = safeRelativePath(raw.path)
    } catch {
      continue
    }
    const reason = typeof raw.reason === 'string' && raw.reason.trim() ? raw.reason.trim() : 'unknown'
    result.push({ path: candidatePath, reason })
  }
  return result
}

/** 把报告解析为固定结构；格式或关键字段不合法时直接拒绝。内容一律视为数据。 */
export function parseReport(raw: unknown): CommitAnalysisReport {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) fail('报告不是 JSON 对象')
  const value = raw as Record<string, unknown>
  if (value.format === 'jit-pr-check-v1') return parseSavedPR(value)
  if (value.format !== 'jit-commit-analysis-v1' && value.format !== 'jit-commit-analysis-v2') {
    fail('不是受支持的 JIT 提交分析报告')
  }
  const format = value.format
  const repository = value.repository as Record<string, unknown>
  const model = value.model as Record<string, unknown>
  const coverage = value.coverage as Record<string, unknown>
  if (!repository || !model || !coverage) fail('报告缺少仓库、模型或覆盖信息')
  const skipped = skippedCandidates(coverage)
  return {
    format,
    analysisId: text(value.analysisId, 'analysisId'),
    contentSha256: text(value.contentSha256, 'contentSha256'),
    repository: {
      path: text(repository.path, 'repository.path'),
      baseSha: text(repository.baseSha, 'repository.baseSha'),
      headSha: text(repository.headSha, 'repository.headSha'),
      commitsInRange: number(repository.commitsInRange, 'repository.commitsInRange'),
    },
    model: {
      modelId: typeof model.modelId === 'string' ? model.modelId : null,
      name: typeof model.name === 'string' ? model.name : null,
      runId: text(model.runId, 'model.runId'),
      method: text(model.method, 'model.method'),
      featureSchema: text(model.featureSchema, 'model.featureSchema'),
    },
    coverage: {
      commitsTotal: number(coverage.commitsTotal, 'coverage.commitsTotal'),
      commitsScored: number(coverage.commitsScored, 'coverage.commitsScored'),
      candidateFiles: number(coverage.candidateFiles ?? 0, 'coverage.candidateFiles'),
      ...(skipped.length ? { candidatesSkipped: skipped } : {}),
    },
    commits: list(value.commits).map(item => {
      const commit = item as Record<string, unknown>
      const explanations = format === 'jit-commit-analysis-v2'
        ? list(commit.explanations).map(entry => explanation(entry, text(commit.commitId, 'commit.commitId')))
          .filter((entry): entry is AnalysisExplanation => entry !== null)
        : [explanation(commit.explanation, text(commit.commitId, 'commit.commitId'))]
          .filter((entry): entry is AnalysisExplanation => entry !== null)
      const line = commit.lineEvidence == null ? null : object(commit.lineEvidence, 'lineEvidence')
      const lineStatus = line ? text(line.status, 'lineEvidence.status') : 'not-available'
      if (lineStatus !== 'available' && lineStatus !== 'not-available') fail('行级研究证据状态无效')
      if (lineStatus === 'available' && (line!.researchScore == null || !Array.isArray(line!.contributions))) {
        fail('行级研究证据缺少排序分或贡献')
      }
      return {
        commitId: text(commit.commitId, 'commit.commitId'),
        risk: number(commit.risk, 'commit.risk'),
        subject: typeof commit.subject === 'string' ? commit.subject : '',
        authorName: typeof commit.authorName === 'string' ? commit.authorName : '',
        time: typeof commit.time === 'string' ? commit.time : '',
        addedLines: number(commit.addedLines ?? 0, 'commit.addedLines'),
        deletedLines: number(commit.deletedLines ?? 0, 'commit.deletedLines'),
        files: number(commit.files ?? 0, 'commit.files'),
        filePaths: Array.isArray(commit.filePaths) ? commit.filePaths.map(path => safeRelativePath(path)) : [],
        explanation: explanations.find(entry => entry.status === 'supported') ?? explanations[0] ?? null,
        explanations,
        lineEvidence: {
          status: lineStatus,
          reason: line && typeof line.reason === 'string' ? line.reason : null,
          researchScore: line?.researchScore == null ? null : number(line.researchScore, 'researchScore'),
          researchScoreLabel: '研究排序分，不是缺陷概率',
          language: line == null ? null : optionalString(line.language, 'lineEvidence.language'),
          supportedLanguages: line == null ? [] : stringList(line.supportedLanguages, 'lineEvidence.supportedLanguages'),
          locationSource: line == null ? null : optionalString(line.locationSource, 'lineEvidence.locationSource'),
          model: line == null ? null : lineModel(line.model),
          attribution: line == null ? null : lineAttribution(line.attribution),
          caveats: line == null ? [] : stringList(line.caveats, 'lineEvidence.caveats'),
          contributions: line?.contributions == null
            ? [] : list(line.contributions).map(entry => explanationItem(entry, 'lineEvidence.contributions')),
          lines: line?.lines == null ? [] : list(line.lines).map(entry => {
            const item = object(entry, 'lineEvidence.lines')
            return {
              path: safeRelativePath(item.path),
              line: number(item.line, 'lineEvidence.line'),
              text: typeof item.text === 'string' ? item.text : '',
              score: number(item.score, 'lineEvidence.score'),
              contributions: Array.isArray(item.contributions)
                ? item.contributions.map(value => explanationItem(value, 'lineEvidence.contributions'))
                : [],
            }
          }),
        },
      }
    }),
    methodDirectory: format === 'jit-commit-analysis-v2'
      ? list(value.methodDirectory).map(methodDeclaration)
      : [],
    candidates: list(value.candidates).map(item => {
      const candidate = item as Record<string, unknown>
      const suggestion = candidate.suggestion as Record<string, unknown> | null | undefined
      return {
        side: text(candidate.side, 'candidate.side'),
        path: safeRelativePath(candidate.path),
        line: number(candidate.line, 'candidate.line'),
        ruleId: text(candidate.ruleId, 'candidate.ruleId'),
        ruleVersion: typeof candidate.ruleVersion === 'string' ? candidate.ruleVersion : '',
        message: typeof candidate.message === 'string' ? candidate.message : '',
        evidence: typeof candidate.evidence === 'string' ? candidate.evidence : '',
        evidenceKind: candidate.evidenceKind === 'model-line' || candidate.evidenceKind === 'rule'
          ? candidate.evidenceKind : undefined,
        lineEvidenceStatus: typeof candidate.lineEvidenceStatus === 'string'
          ? candidate.lineEvidenceStatus : undefined,
        researchScore: candidate.researchScore == null
          ? null : number(candidate.researchScore, 'candidate.researchScore'),
        suggestion: suggestion ? {
          title: text(suggestion.title, 'suggestion.title'),
          rationale: text(suggestion.rationale, 'suggestion.rationale'),
          manualChecks: Array.isArray(suggestion.manualChecks) ? suggestion.manualChecks.filter((check): check is string => typeof check === 'string') : [],
        } : null,
      }
    }),
    limitations: Array.isArray(value.limitations) ? value.limitations.filter((item): item is string => typeof item === 'string') : [],
  }
}

const prExplanations: Record<string, string> = {
  'lime-token-contribution': 'LIME 词元贡献',
  'cls-attention': '最后一层 CLS 注意力',
  'line-classifier-score': 'HAN 行分类分',
  'commit-message': '提交说明',
}

function parseLineRanking(value: unknown, snapshotId: string, baseSha: string, headSha: string,
                          syncId: string, modelId: string, modelSha256: string): AnalysisLineRanking {
  const raw = object(value, 'lineRanking')
  const model = object(raw.model, 'lineRanking.model')
  const population = object(raw.population, 'lineRanking.population')
  const rule = object(raw.rule, 'lineRanking.rule')
  if (raw.schema !== 'pr-line-ranking-v1' || raw.snapshotId !== snapshotId
      || raw.baseSha !== baseSha || raw.headSha !== headSha || raw.syncId !== syncId
      || model.modelId !== modelId || model.sha256 !== modelSha256) {
    fail('行级排序与快照、分析或模型身份不一致')
  }
  const scored = integer(population.scoredLines, 'lineRanking.population.scoredLines')
  const top = integer(population.top, 'lineRanking.population.top')
  const elevated = integer(population.elevated, 'lineRanking.population.elevated')
  const baseline = integer(population.baseline, 'lineRanking.population.baseline')
  if (top + elevated + baseline !== scored) fail('行级排序档位计数与母数不一致')
  const topPercent = integer(rule.topPercent, 'lineRanking.rule.topPercent', 1)
  const elevatedPercent = integer(rule.elevatedPercent, 'lineRanking.rule.elevatedPercent', 1)
  if (topPercent >= elevatedPercent) fail('行级排序档位比例无效')
  const lines = list(raw.lines).map(item => {
    const row = object(item, 'lineRanking.lines')
    const tier = row.tier
    if (tier !== 'top' && tier !== 'elevated' && tier !== 'baseline') fail('行级排序档位无效')
    return {
      path: safeRelativePath(row.path),
      line: integer(row.line, 'lineRanking.line', 1),
      score: number(row.score, 'lineRanking.score'),
      rank: integer(row.rank, 'lineRanking.rank', 1),
      tier: tier as AnalysisLineTier,
      tieGroupSize: integer(row.tieGroupSize, 'lineRanking.tieGroupSize', 1),
      commitId: text(row.commitId, 'lineRanking.commitId'),
      text: typeof row.text === 'string' ? row.text : '',
    }
  })
  if (lines.length !== scored) fail('行级排序母数与行列表不一致')
  const seen = new Set<string>()
  for (const line of lines) {
    const key = `${line.path}:${line.line}`
    if (seen.has(key)) fail('行级排序包含重复目标行')
    seen.add(key)
    if (line.rank > scored || line.tieGroupSize > scored) fail('行级排序名次超出母数')
  }
  const counts = { top: 0, elevated: 0, baseline: 0 }
  for (const line of lines) counts[line.tier] += 1
  if (counts.top !== top || counts.elevated !== elevated || counts.baseline !== baseline) {
    fail('行级排序档位计数与行列表不一致')
  }
  const files = list(raw.files).map(item => {
    const file = object(item, 'lineRanking.files')
    return {
      path: safeRelativePath(file.path),
      status: text(file.status, 'lineRanking.file.status'),
      reasonCodes: Array.isArray(file.reasonCodes)
        ? file.reasonCodes.filter((entry): entry is string => typeof entry === 'string') : [],
      scoredLines: integer(file.scoredLines, 'lineRanking.file.scoredLines'),
      unscoredLines: integer(file.unscoredLines, 'lineRanking.file.unscoredLines'),
      unmappedLines: integer(file.unmappedLines, 'lineRanking.file.unmappedLines'),
      patchComplete: file.patchComplete === true,
    }
  })
  return {
    snapshotId, baseSha, headSha, syncId,
    model: {
      modelId: text(model.modelId, 'lineRanking.model.modelId'),
      name: text(model.name, 'lineRanking.model.name'),
      method: text(model.method, 'lineRanking.model.method'),
      sha256: text(model.sha256, 'lineRanking.model.sha256'),
    },
    rule: { topPercent, elevatedPercent },
    population: { scoredLines: scored, top, elevated, baseline, allTied: population.allTied === true },
    lines,
    files,
  }
}

function parseSavedPR(report: Record<string, unknown>): CommitAnalysisReport {
  const analysis = object(report.analysis, 'analysis')
  const topModel = object(report.model, 'model')
  const repository = object(report.repository, 'repository')
  const coverage = object(report.coverage, 'coverage')
  const baseSha = text(report.baseSha, 'baseSha')
  const headSha = text(report.headSha, 'headSha')
  const syncId = text(analysis.syncId, 'syncId')
  const modelId = text(analysis.modelId, 'modelId')
  const runId = text(analysis.runId, 'runId')
  if (topModel.modelId !== modelId || topModel.runId !== runId
      || (analysis.status !== undefined && analysis.status !== 'completed')
      || ![baseSha, headSha].every(sha => /^[a-f0-9]{40}$/.test(sha))) {
    fail('PR 报告的 Git 版本、运行或模型身份不一致')
  }
  const scored = list(report.commits).map(item => object(item, 'commits'))
  const commits = new Set(scored.map(item => text(item.commitId, 'commitId')))
  const total = number(coverage.commitsTotal, 'coverage.commitsTotal')
  const count = number(coverage.commitsScored, 'coverage.commitsScored')
  if (count !== scored.length || count !== commits.size || !Number.isSafeInteger(total) || total < count
      || [...commits].some(sha => !/^[a-f0-9]{40}$/.test(sha))) {
    fail('PR 报告的提交覆盖与评分列表不一致')
  }
  const saved = report.modelEvidence == null ? null : parsePRLines(report, commits, modelId, syncId, baseSha, headSha)
  if (report.lineRanking != null && !saved) fail('行级排序缺少模型证据')
  const lineRanking = saved && report.lineRanking != null
    ? parseLineRanking(report.lineRanking, saved.snapshotId, baseSha, headSha, syncId, modelId, saved.sha256)
    : null
  const candidates = saved?.candidates ?? []
  const contentSha256 = report.contentSha256 == null && !saved ? null : text(report.contentSha256, 'contentSha256')
  if (contentSha256 && !/^[a-f0-9]{64}$/.test(contentSha256)) fail('PR 报告摘要格式无效')
  return {
    format: 'jit-pr-check-v1', analysisId: syncId, contentSha256,
    repository: { path: `${text(repository.owner, 'repository.owner')}/${text(repository.name, 'repository.name')}`, baseSha, headSha, commitsInRange: total },
    model: { modelId, runId, name: saved?.name ?? modelId, method: saved?.method ?? null,
      featureSchema: saved?.schema ?? (typeof topModel.featureSchema === 'string' ? topModel.featureSchema : null) },
    coverage: { commitsTotal: total, commitsScored: count, candidateFiles: new Set(candidates.map(item => item.path)).size },
    commits: scored.map(item => {
      const entry = explanation(item.explanation, String(item.commitId)) ?? (saved ? {
        status: 'not-supported' as const, method: saved.kind,
        unit: null, items: [],
        summary: saved.kind === 'commit-message' ? '此模型读取提交说明，提供提交分。' : `此报告保存 ${prExplanations[saved.kind]} 的行级证据。`,
        contributionTotal: null, baselineSource: null, stability: null, limitations: [],
      } : null)
      return {
        commitId: text(item.commitId, 'commitId'), risk: number(item.risk, 'risk'),
        subject: typeof item.subject === 'string' ? item.subject : '', authorName: typeof item.authorName === 'string' ? item.authorName : '',
        time: typeof item.epoch === 'number' ? new Date(item.epoch * 1000).toISOString() : '',
        addedLines: number(item.addedLines, 'addedLines'), deletedLines: number(item.deletedLines, 'deletedLines'), files: number(item.files, 'files'),
        filePaths: [...(saved?.pathsByCommit.get(String(item.commitId)) ?? [])],
        explanation: entry,
        explanations: entry ? [entry] : [],
        lineEvidence: {
          status: 'not-available', reason: null, researchScore: null,
          researchScoreLabel: '研究排序分，不是缺陷概率', language: null, supportedLanguages: [],
          locationSource: null, model: null, attribution: null, caveats: [], contributions: [], lines: [],
        },
      }
    }),
    methodDirectory: [],
    candidates,
    lineRanking,
    limitations: Array.isArray(report.limitations) ? report.limitations.filter((item): item is string => typeof item === 'string') : [],
  }
}

function parsePRLines(report: Record<string, unknown>, commits: Set<string>, modelId: string, syncId: string,
                      baseSha: string, headSha: string) {
  const evidence = object(report.modelEvidence, 'modelEvidence')
  const model = object(evidence.model, 'modelEvidence.model')
  const weight = text(model.sha256, 'modelEvidence.model.sha256')
  if (evidence.schema !== 'pr-model-evidence-v1' || evidence.baseSha !== baseSha || evidence.headSha !== headSha
      || evidence.syncId !== syncId || model.modelId !== modelId || !/^[a-f0-9]{64}$/.test(weight)
      || (report.snapshotId != null && evidence.snapshotId !== report.snapshotId)) {
    fail('PR 报告的行证据与快照或模型身份不一致')
  }
  const kind = text(object(evidence.explanation, 'modelEvidence.explanation').kind, 'explanation.kind')
  if (!Object.prototype.hasOwnProperty.call(prExplanations, kind)) fail('PR 报告的解释类型不受支持')
  const pathsByCommit = new Map<string, Set<string>>()
  const candidates: AnalysisCandidate[] = []
  for (const entry of list(evidence.commits)) {
    const group = object(entry, 'modelEvidence.commits')
    const commit = text(group.commitId, 'commitId')
    if (!/^[a-f0-9]{40}$/.test(commit) || !commits.has(commit)) fail('模型行证据未绑定提交评分')
    const paths = pathsByCommit.get(commit) ?? new Set<string>()
    pathsByCommit.set(commit, paths)
    for (const item of list(group.lines)) {
      const raw = object(item, 'modelEvidence.lines')
      if (raw.headLine == null || raw.score == null || raw.side !== 'head') continue
      if (raw.revision !== commit) fail('模型行证据版本不一致')
      const mapped = safeRelativePath(raw.headPath ?? raw.path)
      const line = number(raw.headLine, 'headLine')
      if (!Number.isSafeInteger(line) || line < 1 || typeof raw.text !== 'string') fail('模型行位置无效')
      const score = number(raw.score, 'score')
      paths.add(mapped)
      candidates.push({ side: 'head', path: mapped, line, ruleId: modelId, ruleVersion: weight,
        message: `${prExplanations[kind]} · ${score.toFixed(5)}`, evidence: raw.text, codeText: raw.text, evidenceKind: 'model-line' })
    }
  }
  return { candidates, pathsByCommit, kind, name: text(model.name, 'model.name'),
    method: text(model.method, 'model.method'), schema: text(evidence.inputSchema, 'inputSchema'),
    sha256: weight, snapshotId: evidence.snapshotId == null ? ''
      : text(evidence.snapshotId, 'modelEvidence.snapshotId') }
}

/** 比较报告目标提交与当前检出；只知道其中一方时标为未核对，不在错误版本上标注。 */
export function identity(report: CommitAnalysisReport, currentHead: string | null,
                         dirty: boolean | null = false): IdentityResult {
  if (!currentHead) {
    return { state: 'unknown', message: '无法读取当前工作区的 Git HEAD，报告只读展示，不定位到代码行。' }
  }
  if (report.repository.headSha !== currentHead) {
    return {
      state: 'stale',
      message: `报告对应提交 ${report.repository.headSha.slice(0, 12)}，当前 HEAD 为 ${currentHead.slice(0, 12)}；只读展示，不在当前代码上标注。`,
    }
  }
  if (dirty === null) {
    return {
      state: 'unknown',
      message: '无法读取工作树状态；只读展示，不定位到代码行。',
    }
  }
  if (dirty) {
    return {
      state: 'dirty',
      message: '报告提交与当前 HEAD 一致，但工作区有未提交改动；定位前按文件核对，改动文件不跳到报告行号。',
    }
  }
  return { state: 'match', message: '报告提交与当前 HEAD 一致。' }
}

/** 行号必须在文档范围内才允许跳转。 */
export function validLine(documentText: string, line: number): boolean {
  if (!Number.isSafeInteger(line) || line < 1) return false
  return line <= documentText.split(/\r\n|\r|\n/).length
}
