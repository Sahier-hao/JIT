// 本文件是编辑器内“审核动作”的纯逻辑层（不依赖 vscode，便于单元测试）：
// 1) 识别哪些 Problems 诊断来自 JIT（JIT_DIAGNOSTIC_SOURCES），并规范化诊断 code；
// 2) 根据报告候选与当前行文本，为编辑器生成 CodeLens 描述（行级证据分 / 规则 ID + AI 修复入口）；
// 3) 规划 Problems 灯泡快速修复动作：AI 生成修复建议、复制静态模板建议、查看预测说明。
// 重要边界：只有当前存在报告、身份为 match/dirty、文件是受支持语言时才会生成动作；
// 行级证据必须当前文档逐行文本匹配，规则候选必须行号有效且 codeText 匹配（若有），每行最多 1 个。
/** Problems 快速修复与编辑器 CodeLens 的纯逻辑；不依赖 vscode，便于 node 测试。 */
import { languageForPath } from './ai'
import type { AnalysisCandidate, CommitAnalysisReport } from './report'
import { lineEvidenceTargets } from './review'

// JIT 写入 Problems 时使用的两个 Diagnostic.source 值：
// 静态规则候选 -> "JIT 可疑代码行"；模型行级证据 -> "JIT 模型行级证据"。
// 只有来源匹配这两个值之一的诊断，才会被提供快速修复动作。
export const JIT_DIAGNOSTIC_SOURCES = ['JIT 可疑代码行', 'JIT 模型行级证据'] as const

// isJitDiagnosticSource 判断诊断来源是否属于 JIT 的两种来源之一。
export function isJitDiagnosticSource(source: string | undefined): boolean {
  return source === JIT_DIAGNOSTIC_SOURCES[0] || source === JIT_DIAGNOSTIC_SOURCES[1]
}

// normalizeRuleCode 把 VS Code Diagnostic.code 统一成字符串规则 ID：
// 它可能是 string、有限 number、或带 value 的对象（如 MarkdownString/复杂 code 结构），
// 其它类型返回 undefined，避免类型不匹配导致后续查找失败。
export function normalizeRuleCode(code: unknown): string | undefined {
  if (typeof code === 'string') return code.trim() || undefined
  if (typeof code === 'number' && Number.isFinite(code)) return String(code)
  if (code !== null && typeof code === 'object' && 'value' in code) {
    return normalizeRuleCode((code as { value?: unknown }).value)
  }
  return undefined
}

// normalizePath 把 Windows 反斜杠统一成正斜杠，便于与报告中的相对路径比较。
function normalizePath(value: string): string {
  return value.replace(/\\/g, '/')
}

// findCandidateForLocation 在报告候选中按 路径 + 行号 (+ 可选规则 ID) 查找第一条候选。
// ruleId 缺省时只按路径和行号匹配（用于“定位”）；找不到返回 null。
export function findCandidateForLocation(
  report: CommitAnalysisReport,
  relativePath: string,
  line: number,
  ruleId?: string,
): AnalysisCandidate | null {
  const normalized = normalizePath(relativePath)
  const wanted = ruleId && ruleId.trim() ? ruleId.trim() : undefined
  return report.candidates.find(item => item.path === normalized
    && item.line === line
    && (wanted === undefined || item.ruleId === wanted)) ?? null
}

// findSuggestionCandidate 与 findCandidateForLocation 类似，但要求候选必须带 suggestion；
// 用于“复制修复建议”，确保不会为没有模板建议的候选生成复制动作。
export function findSuggestionCandidate(
  report: CommitAnalysisReport,
  relativePath: string,
  line: number,
  ruleId?: string,
): AnalysisCandidate | null {
  const normalized = normalizePath(relativePath)
  const wanted = ruleId && ruleId.trim() ? ruleId.trim() : undefined
  return report.candidates.find(item => item.path === normalized
    && item.line === line
    && (wanted === undefined || item.ruleId === wanted)
    && Boolean(item.suggestion)) ?? null
}

// CodeLens 的两种类型：'line-evidence' 行级研究证据（显示分数），'rule' 静态规则候选（显示规则 ID）。
export type ReviewCodeLensKind = 'line-evidence' | 'rule'

// ReviewCodeLensDescriptor 描述一个 CodeLens：1 起始行号、类型、标题、相对路径，
// 以及可选的分数或规则 ID（点击后由 extension.ts 转成 jitReport.aiFix 参数）。
export interface ReviewCodeLensDescriptor {
  /** 1-based 行号。 */
  line: number
  kind: ReviewCodeLensKind
  label: string
  path: string
  score?: number
  ruleId?: string
}

// codeLensLabel 生成 CodeLens 标题文字：行级证据显示 4 位小数分数，规则显示规则 ID，
// 两者都以“AI 修复建议”作为动作入口提示。
export function codeLensLabel(
  kind: ReviewCodeLensKind,
  value: { score?: number; ruleId?: string },
): string {
  if (kind === 'line-evidence') {
    return `JIT 行级分 ${(value.score ?? 0).toFixed(4)} · AI 修复建议`
  }
  return `JIT 规则 ${value.ruleId ?? ''} · AI 修复建议`
}

// buildCodeLensDescriptors 为当前文档生成 CodeLens 列表：
// - 文件扩展名必须是 languageForPath 支持的类型（如 .ts/.py/.java），.txt 等不支持类型直接返回空；
// - 行级证据：遍历每个提交的 lineEvidence，经 lineEvidenceTargets 做路径/范围/逐行文本匹配，
//   同一行只取一次（seenEvidence 去重），且该行已有行级证据时规则不再覆盖；
// - 规则候选：跳过 model-line 证据（已在上面按行级处理），校验行号在文档范围内，
//   若有 codeText 则要求当前行文本完全一致，每行最多 1 个 CodeLens；
// - 最终按行号升序返回。
// 身份匹配与 dirty 文件过滤由调用方 ReviewCodeLensProvider 负责。
/**
 * 为单个当前文档生成 CodeLens 描述：行级证据需逐行文本匹配，规则候选需行号有效；
 * 每行最多 1 个；未支持扩展名（如 .txt）不生成。身份与文件改动由调用方筛选。
 */
export function buildCodeLensDescriptors(
  report: CommitAnalysisReport,
  relativePath: string,
  documentLines: string[],
): ReviewCodeLensDescriptor[] {
  const normalized = normalizePath(relativePath)
  if (!languageForPath(normalized)) return []
  // byLine 以行号为键保存最终描述，保证每行最多 1 个 CodeLens。
  const byLine = new Map<number, ReviewCodeLensDescriptor>()
  const seenEvidence = new Set<number>()
  for (const commit of report.commits) {
    for (const target of lineEvidenceTargets(commit.lineEvidence, normalized, documentLines)) {
      if (seenEvidence.has(target.line)) continue
      seenEvidence.add(target.line)
      if (byLine.has(target.line)) continue
      byLine.set(target.line, {
        line: target.line,
        kind: 'line-evidence',
        label: codeLensLabel('line-evidence', { score: target.score }),
        path: normalized,
        score: target.score,
      })
    }
  }
  for (const candidate of report.candidates) {
    if (candidate.path !== normalized) continue
    if (candidate.evidenceKind === 'model-line') continue
    const line = candidate.line
    if (!Number.isSafeInteger(line) || line < 1 || line > documentLines.length) continue
    if (candidate.codeText !== undefined && documentLines[line - 1] !== candidate.codeText) continue
    if (byLine.has(line)) continue
    byLine.set(line, {
      line,
      kind: 'rule',
      label: codeLensLabel('rule', { ruleId: candidate.ruleId }),
      path: normalized,
      ruleId: candidate.ruleId,
    })
  }
  return [...byLine.values()].sort((left, right) => left.line - right.line)
}

// ReviewActionKind 是快速修复菜单中的三种动作类型。
export type ReviewActionKind = 'aiFix' | 'copySuggestion' | 'showExplanation'

// 动作类型到菜单标题的映射；调用方统一从这里取文案。
export const REVIEW_ACTION_TITLES: Record<ReviewActionKind, string> = {
  aiFix: 'JIT: 用 AI 生成修复建议',
  copySuggestion: 'JIT: 复制修复建议',
  showExplanation: 'JIT: 查看预测说明',
}

// ReviewDiagnosticInput 是从 vscode.Diagnostic 提取出的最小信息：来源、code（规则 ID）、1 起始行号。
export interface ReviewDiagnosticInput {
  source?: string
  code?: unknown
  /** 1-based 行号。 */
  line: number
}

// ReviewActionPlan 描述一个待执行的快速修复动作，由 extension.ts 转成 vscode.CodeAction。
export interface ReviewActionPlan {
  kind: ReviewActionKind
  title: string
  path: string
  line: number
  ruleId?: string
}

// planReviewCodeActions 根据当前文档的诊断生成快速修复动作列表：
// - 前置条件：存在报告、身份为 match/dirty（stale/unknown 不提供）、文件扩展名受支持；
// - 只处理来源为 JIT 且行号有效的诊断；
// - 每个涉及行只生成一次 aiFix（优先动作）；若该行候选带 suggestion 则追加 copySuggestion
//   （按 line:ruleId 去重）；最后追加一个 showExplanation 指向第一条诊断所在行；
// - 若没有 JIT 诊断，返回空数组。
/** 仅当前报告存在、身份为 match/dirty 且文件受支持时为 JIT 诊断生成快速修复动作。 */
export function planReviewCodeActions(
  report: CommitAnalysisReport | null,
  identityState: string | null | undefined,
  relativePath: string,
  diagnostics: ReviewDiagnosticInput[],
): ReviewActionPlan[] {
  if (!report) return []
  if (identityState !== 'match' && identityState !== 'dirty') return []
  const normalized = normalizePath(relativePath)
  if (!languageForPath(normalized)) return []
  const jitDiagnostics = diagnostics.filter(item => isJitDiagnosticSource(item.source)
    && Number.isSafeInteger(item.line) && item.line >= 1)
  if (!jitDiagnostics.length) return []
  const plans: ReviewActionPlan[] = []
  // seenLines 控制 aiFix 每行只出现一次；seenCopies 控制同行的同一规则建议不重复复制。
  const seenLines = new Set<number>()
  const seenCopies = new Set<string>()
  for (const diagnostic of jitDiagnostics) {
    if (seenLines.has(diagnostic.line)) continue
    seenLines.add(diagnostic.line)
    plans.push({
      kind: 'aiFix',
      title: REVIEW_ACTION_TITLES.aiFix,
      path: normalized,
      line: diagnostic.line,
    })
    // 为该行所有 JIT 诊断查找带模板建议的候选，生成复制动作。
    for (const item of jitDiagnostics.filter(entry => entry.line === diagnostic.line)) {
      const ruleId = normalizeRuleCode(item.code)
      const candidate = findSuggestionCandidate(report, normalized, item.line, ruleId)
      if (!candidate) continue
      const key = `${candidate.line}:${candidate.ruleId}`
      if (seenCopies.has(key)) continue
      seenCopies.add(key)
      plans.push({
        kind: 'copySuggestion',
        title: REVIEW_ACTION_TITLES.copySuggestion,
        path: normalized,
        line: candidate.line,
        ruleId: candidate.ruleId,
      })
    }
  }
  // 无论有多少行诊断，只追加一个“查看预测说明”动作。
  plans.push({
    kind: 'showExplanation',
    title: REVIEW_ACTION_TITLES.showExplanation,
    path: normalized,
    line: jitDiagnostics[0].line,
  })
  return plans
}
