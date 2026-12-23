// 本文件是报告层的核心：定义分析报告的数据结构、严格解析 JSON（parseReport）、
// 以及比较“报告针对的提交”和“当前工作区 HEAD/工作树状态”的身份核对（identity）。
// 它不依赖 vscode，因此可以用纯 Node 单元测试。
// 数据流：后端 pr-check-analyze / Web 导出的 JSON -> parseReport() 校验成 CommitAnalysisReport
//   -> extension.ts 存入 tree.report -> 工作台(workbench.ts)、编辑器诊断/装饰/CodeLens、
//      提交解释(explanation.ts)、AI 提示词(ai.ts) 等只把它当“数据”使用。
// 安全边界：所有字符串只作为数据；路径拒绝绝对路径、盘符和 `..` 穿越；格式或关键字段不合法直接抛错。
/** 报告解析与身份核对；不依赖 vscode，便于用 node 测试。 */

// AnalysisCommit 是报告里的一个提交条目：分数 risk、标题 subject、作者/时间、增删行数和文件列表；
// explanations 保存多种方法的解释（v2），explanation 保留旧版单解释兼容字段；
// lineEvidence 是该提交的行级研究证据（可能是 not-available 并带原因）。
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

// AnalysisCandidate 是一条“可疑代码行”候选：可以来自静态规则（ruleId/evidence/suggestion），
// 也可以来自模型行级证据（evidenceKind='model-line'，并带 researchScore 研究排序分）。
// path 是相对仓库的路径，line 是 1 起始的行号，codeText 用于与当前文件逐行文本比对。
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

// AnalysisExplanationItem 是某个特征对预测的贡献：value 为本次值，baseline 为基线，
// delta 为带符号贡献，direction 表示推高(increases)或拉低(decreases)。
export interface AnalysisExplanationItem {
  feature: string
  value: number
  baseline: number
  delta: number
  direction: 'increases' | 'decreases'
}

// 不同解释方法的单位不可相加或统一排名：probability 概率变化、logit 对数几率、
// local-weight 局部代理权重、gradient 梯度贡献。
export type AnalysisExplanationUnit = 'probability' | 'logit' | 'local-weight' | 'gradient'

// AnalysisExplanation 是一种方法的提交级解释结果：status='not-supported' 时通常 items 为空，
// summary 为中文摘要，stability 为稳定性，limitations 为该方法限制说明。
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

// AnalysisMethod 是方法目录中的一条声明：方法的名称、单位、基线、成本、是否确定性、限制。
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

// AnalysisLineEvidence 是提交内的“行级研究证据”：
// status 为 available 时包含 researchScore（研究排序分，不是缺陷概率）、行级模型身份/版本/产物哈希、
// 归因口径 attribution、限制 caveats、整体贡献 contributions 以及逐行 lines（路径、行号、文本、分数）。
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

// PR 行级排序的档位：top（前 topPercent%）、elevated（topPercent~elevatedPercent%）、baseline（其余已评分行）。
export type AnalysisLineTier = 'top' | 'elevated' | 'baseline'

// AnalysisLineRankingLine 是 PR 行级排序中的一行：rank/tieGroupSize 反映并列名次，commitId 绑定所属提交。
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

// AnalysisLineRankingFile 是 PR 行级排序中每个文件的状态与统计（已评分/未评分/未映射行数）。
export interface AnalysisLineRankingFile {
  path: string
  status: string
  reasonCodes: string[]
  scoredLines: number
  unscoredLines: number
  unmappedLines: number
  patchComplete: boolean
}

// AnalysisLineRanking 是 PR 级别的行级排序结果：绑定快照 snapshotId、baseSha/headSha、syncId、
// 行级模型身份与 sha256、分档比例 rule、总体计数 population、行列表 lines 和文件列表 files。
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

// CommitAnalysisReport 是解析后的统一报告模型：
// format 区分 v1/v2 提交报告与 jit-pr-check-v1 的 PR 报告；repository 记录目标提交范围；
// model 记录生成分数的模型身份；coverage 说明评分覆盖与跳过文件；commits 是提交列表；
// candidates 是可疑行列表；lineRanking 为可选的 PR 行级排序。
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

// IdentityResult 表示报告与当前工作区的匹配状态：
// match（HEAD 一致且工作树干净）、dirty（HEAD 一致但有未提交改动）、
// stale（报告对应旧提交）、unknown（读不到 HEAD 或工作树状态，拒绝定位）。
export interface IdentityResult {
  state: 'match' | 'dirty' | 'stale' | 'unknown'
  message: string
}

// fail 抛出带中文说明的 Error；parseReport 的调用方（load/importReport）会捕获并提示导入失败。
function fail(message: string): never {
  throw new Error(message)
}

// text 要求字段为非空字符串，否则抛出“报告字段 <field> 无效”。
function text(value: unknown, field: string): string {
  if (typeof value !== 'string' || value.length === 0) fail(`报告字段 ${field} 无效`)
  return value
}

// number 要求字段为有限数值（排除 NaN/Infinity/字符串）。
function number(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) fail(`报告字段 ${field} 不是数值`)
  return value
}

// integer 在 number 基础上要求安全整数且不小于 minimum（默认 0），用于行号、计数、比例等。
function integer(value: unknown, field: string, minimum = 0): number {
  const parsed = number(value, field)
  if (!Number.isSafeInteger(parsed) || parsed < minimum) fail(`报告字段 ${field} 不是有效整数`)
  return parsed
}

// list 要求字段必须是数组。
function list(value: unknown): unknown[] {
  if (!Array.isArray(value)) fail('报告列表字段无效')
  return value
}

// object 要求字段是非 null、非数组的对象。
function object(value: unknown, field: string): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) fail(`报告字段 ${field} 无效`)
  return value as Record<string, unknown>
}

// safeRelativePath 校验报告中的文件路径必须是仓库内相对路径：
// 拒绝空值、以 / 或 \ 开头的绝对路径、Windows 盘符（如 C:）以及任何 `..` 穿越；
// 最后统一把反斜杠归一成 `/`，供后续与 Git/VS Code 相对路径比较。
function safeRelativePath(value: unknown): string {
  if (typeof value !== 'string' || !value || value.startsWith('/') || value.startsWith('\\')
    || /^[A-Za-z]:/.test(value)) {
    fail(`候选路径无效：${String(value)}`)
  }
  const parts = value.split(/[\\/]+/)
  if (parts.some(part => part === '..')) fail(`候选路径不能越过工作区：${value}`)
  return parts.join('/')
}

// explanationUnit 解析解释单位：允许 null/undefined，只接受四种已声明单位，否则拒绝。
function explanationUnit(value: unknown): AnalysisExplanationUnit | null {
  if (value == null) return null
  if (value !== 'probability' && value !== 'logit' && value !== 'local-weight' && value !== 'gradient') {
    fail('解释单位无效')
  }
  return value
}

// explanationItem 校验单个特征贡献项：feature 非空、value/baseline/delta 为有限数、
// direction 只能是 increases 或 decreases。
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

// optionalString 允许字段缺失或为 null，否则要求非空字符串。
function optionalString(value: unknown, field: string): string | null {
  if (value == null) return null
  return text(value, field)
}

// stringList 把可选数组解析成字符串数组：缺失时返回空数组，元素必须是非空字符串。
function stringList(value: unknown, field: string): string[] {
  if (value == null) return []
  if (!Array.isArray(value)) fail(`${field} 必须是字符串列表`)
  return value.map((item, index) => text(item, `${field}[${index}]`))
}

// lineModel 解析行级证据的模型身份；artifactSha256 若非空必须是 64 位小写十六进制。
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

// lineAttribution 解析行级归因口径：kind/label/unit 可为空，available 只接受布尔值（默认 false）。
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

// methodDeclaration 解析方法目录中的一条声明：必须带合法 unit 和 costClass(low/medium/high)，
// deterministic 必须是布尔值；limitations 只保留字符串元素。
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

// explanation 解析单个方法的解释对象，并强制一致性：
// - status 只能是 supported / not-supported；
// - items 最多 5 条（界面与提示词预算只展示 Top 5）；
// - supported 必须带非空 method，not-supported 不应包含贡献项；
// - stability 兼容字符串或 { status } 对象两种写法，但值只能是 stable/unstable/null。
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

// skippedCandidates 解析 coverage.candidatesSkipped 中“被跳过未扫描的文件及原因”；
// 格式不对的条目直接忽略，路径仍必须通过 safeRelativePath，reason 缺失时记为 unknown。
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

// parseReport 是导入报告的入口：把未知 JSON 校验成固定结构 CommitAnalysisReport。
// 分派规则：
//   - format='jit-pr-check-v1' 交给 parseSavedPR()（Web/PR 只读报告结构不同）；
//   - format='jit-commit-analysis-v1' 或 'jit-commit-analysis-v2' 走提交报告解析；
//   - 其它 format 直接拒绝。
// 所有字段都会做类型和范围校验；任何不合法都会抛中文 Error，导入流程显示失败原因。
/** 把报告解析为固定结构；格式或关键字段不合法时直接拒绝。内容一律视为数据。 */
export function parseReport(raw: unknown): CommitAnalysisReport {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) fail('报告不是 JSON 对象')
  const value = raw as Record<string, unknown>
  if (value.format === 'jit-pr-check-v1') return parseSavedPR(value)
  if (value.format !== 'jit-commit-analysis-v1' && value.format !== 'jit-commit-analysis-v2') {
    fail('不是受支持的 JIT 提交分析报告')
  }
  const format = value.format
  // repository/model/coverage 是报告必备的三大块，缺失直接拒绝。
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
    // 逐提交解析：v2 读取 explanations 数组并过滤 null；v1 只读取单个 explanation 字段。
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
          // 逐行证据同样校验相对路径、行号和分数，贡献项可选。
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
    // 只有 v2 报告包含方法目录；v1 没有多方法声明，给空数组保证结构统一。
    methodDirectory: format === 'jit-commit-analysis-v2'
      ? list(value.methodDirectory).map(methodDeclaration)
      : [],
    // 可疑代码行候选：每条都要校验路径、行号、规则 ID，并保留可选的修复建议和模型行证据字段。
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

// PR 报告允许的解释类型白名单：把后端的 kind 标识翻译成中文展示名；
// 白名单外的 kind 会被 parsePRLines 拒绝，避免未知/恶意类型进入界面。
const prExplanations: Record<string, string> = {
  'lime-token-contribution': 'LIME 词元贡献',
  'cls-attention': '最后一层 CLS 注意力',
  'line-classifier-score': 'HAN 行分类分',
  'commit-message': '提交说明',
}

// parseLineRanking 解析并严格校验 PR 行级排序：
// - schema 必须是 'pr-line-ranking-v1'，且 snapshotId/baseSha/headSha/syncId/modelId/sha256
//   必须与报告主体（快照、分析、模型证据）完全一致，防止把旧排序套到新快照上；
// - 三个档位计数之和必须等于 scoredLines；
// - topPercent 必须为正整数且小于 elevatedPercent；
// - lines 数量必须等于 scoredLines，不能有重复 path:line，rank/tieGroupSize 不能超过母数；
// - 逐行统计的档位数量必须与 population 一致；files 的路径/计数也要合法。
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
  // 解析总体计数并检查三档之和守恒。
  const scored = integer(population.scoredLines, 'lineRanking.population.scoredLines')
  const top = integer(population.top, 'lineRanking.population.top')
  const elevated = integer(population.elevated, 'lineRanking.population.elevated')
  const baseline = integer(population.baseline, 'lineRanking.population.baseline')
  if (top + elevated + baseline !== scored) fail('行级排序档位计数与母数不一致')
  // 分档比例必须是 >=1 的整数，且 topPercent 严格小于 elevatedPercent。
  const topPercent = integer(rule.topPercent, 'lineRanking.rule.topPercent', 1)
  const elevatedPercent = integer(rule.elevatedPercent, 'lineRanking.rule.elevatedPercent', 1)
  if (topPercent >= elevatedPercent) fail('行级排序档位比例无效')
  // 解析每一行排序记录：路径安全化、行号/名次 >=1、档位枚举受限。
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
  // 逐行唯一性与名次范围检查。
  const seen = new Set<string>()
  for (const line of lines) {
    const key = `${line.path}:${line.line}`
    if (seen.has(key)) fail('行级排序包含重复目标行')
    seen.add(key)
    if (line.rank > scored || line.tieGroupSize > scored) fail('行级排序名次超出母数')
  }
  // 重新统计三档数量，必须与 population 声明一致，防止前端展示与数据矛盾。
  const counts = { top: 0, elevated: 0, baseline: 0 }
  for (const line of lines) counts[line.tier] += 1
  if (counts.top !== top || counts.elevated !== elevated || counts.baseline !== baseline) {
    fail('行级排序档位计数与行列表不一致')
  }
  // 每个文件的排序状态与统计：路径同样拒绝越界。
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

// parseSavedPR 解析 Web/PR 只读导出的 jit-pr-check-v1 报告：
// - analysis 块里的 syncId/modelId/runId 必须与顶层 model 和 repository 的 40 位 SHA 一致；
// - commits 数量、去重后的 commitId 数与 coverage.commitsScored 必须一致；
// - 可选 modelEvidence（行级模型证据）交给 parsePRLines()，它产出候选行和每条提交的路径映射；
// - 可选 lineRanking 必须绑定同一快照/模型哈希；有行级排序却没有模型证据时拒绝；
// - contentSha256 如果存在必须是 64 位十六进制。
// 最后把 PR 报告转换成统一的 CommitAnalysisReport 结构，方便工作台/诊断复用。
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
  // 校验提交列表数量/唯一性与 coverage 统计一致，commitId 必须是 40 位小写 SHA。
  const scored = list(report.commits).map(item => object(item, 'commits'))
  const commits = new Set(scored.map(item => text(item.commitId, 'commitId')))
  const total = number(coverage.commitsTotal, 'coverage.commitsTotal')
  const count = number(coverage.commitsScored, 'coverage.commitsScored')
  if (count !== scored.length || count !== commits.size || !Number.isSafeInteger(total) || total < count
      || [...commits].some(sha => !/^[a-f0-9]{40}$/.test(sha))) {
    fail('PR 报告的提交覆盖与评分列表不一致')
  }
  // modelEvidence 可选；存在时解析行证据并得到候选与路径映射。
  const saved = report.modelEvidence == null ? null : parsePRLines(report, commits, modelId, syncId, baseSha, headSha)
  if (report.lineRanking != null && !saved) fail('行级排序缺少模型证据')
  const lineRanking = saved && report.lineRanking != null
    ? parseLineRanking(report.lineRanking, saved.snapshotId, baseSha, headSha, syncId, modelId, saved.sha256)
    : null
  const candidates = saved?.candidates ?? []
  // 没有行证据时 contentSha256 可为空；一旦存在就必须是 64 位十六进制摘要。
  const contentSha256 = report.contentSha256 == null && !saved ? null : text(report.contentSha256, 'contentSha256')
  if (contentSha256 && !/^[a-f0-9]{64}$/.test(contentSha256)) fail('PR 报告摘要格式无效')
  return {
    format: 'jit-pr-check-v1', analysisId: syncId, contentSha256,
    repository: { path: `${text(repository.owner, 'repository.owner')}/${text(repository.name, 'repository.name')}`, baseSha, headSha, commitsInRange: total },
    model: { modelId, runId, name: saved?.name ?? modelId, method: saved?.method ?? null,
      featureSchema: saved?.schema ?? (typeof topModel.featureSchema === 'string' ? topModel.featureSchema : null) },
    coverage: { commitsTotal: total, commitsScored: count, candidateFiles: new Set(candidates.map(item => item.path)).size },
    // 把每个提交映射成统一结构：时间戳 epoch 秒转 ISO；PR 证据行级字段固定为 not-available，
    // 行级证据由 modelEvidence 转换到 candidates 和 lineRanking 中展示。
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

// parsePRLines 解析 modelEvidence（PR 行级模型证据）：
// - 校验 schema='pr-model-evidence-v1'、baseSha/headSha/syncId/modelId/sha256、可选 snapshotId 一致；
// - explanation.kind 必须在 prExplanations 白名单内；
// - 每条证据必须绑定到已评分提交（commitId 在 commits 集合中且是 40 位 SHA）；
// - 只保留指向 head 侧的行（side='head'），校验 revision 一致、headPath/path 安全、headLine>=1、text 为字符串；
// - 返回候选列表（evidenceKind='model-line'，ruleId 设为 modelId，ruleVersion 为模型哈希）、
//   每条提交涉及的路径映射 pathsByCommit，以及模型名/方法/输入 schema/sha 快照等元信息。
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
  // explanation.kind 必须是我们认识的解释类型，防止未知类型进入渲染。
  const kind = text(object(evidence.explanation, 'modelEvidence.explanation').kind, 'explanation.kind')
  if (!Object.prototype.hasOwnProperty.call(prExplanations, kind)) fail('PR 报告的解释类型不受支持')
  // pathsByCommit 收集每个提交涉及的相对路径，后续用于 UI 展示改动文件列表。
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
      // 只处理有 headLine/score 且 side 为 head 的行；其它侧（如 old/base）直接跳过。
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

// identity 比较报告目标提交与当前工作区状态，返回四种结果：
// - unknown：读不到当前 HEAD（或工作树状态），只读展示且不在代码上定位；
// - stale：报告对应提交与当前 HEAD 不同，只读展示，不在当前代码上标注；
// - dirty：HEAD 一致但工作区有未提交改动，界面按文件核对，改动文件不跳到报告行号；
// - match：HEAD 一致且工作树干净，可安全定位/标注。
// 只在双方信息都确定时才判 match，宁可拒绝标注也不在错误版本代码上误导用户。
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

// validLine 检查报告行号（1 起始）是否落在当前文档实际行数内，防止越界跳转。
// 文档换行兼容 \r\n、\r、\n 三种格式。
/** 行号必须在文档范围内才允许跳转。 */
export function validLine(documentText: string, line: number): boolean {
  if (!Number.isSafeInteger(line) || line < 1) return false
  return line <= documentText.split(/\r\n|\r|\n/).length
}
