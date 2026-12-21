/** Problems 快速修复与编辑器 CodeLens 的纯逻辑；不依赖 vscode，便于 node 测试。 */
import { languageForPath } from './ai'
import type { AnalysisCandidate, CommitAnalysisReport } from './report'
import { lineEvidenceTargets } from './review'

export const JIT_DIAGNOSTIC_SOURCES = ['JIT 可疑代码行', 'JIT 模型行级证据'] as const

export function isJitDiagnosticSource(source: string | undefined): boolean {
  return source === JIT_DIAGNOSTIC_SOURCES[0] || source === JIT_DIAGNOSTIC_SOURCES[1]
}

export function normalizeRuleCode(code: unknown): string | undefined {
  if (typeof code === 'string') return code.trim() || undefined
  if (typeof code === 'number' && Number.isFinite(code)) return String(code)
  if (code !== null && typeof code === 'object' && 'value' in code) {
    return normalizeRuleCode((code as { value?: unknown }).value)
  }
  return undefined
}

function normalizePath(value: string): string {
  return value.replace(/\\/g, '/')
}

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

export type ReviewCodeLensKind = 'line-evidence' | 'rule'

export interface ReviewCodeLensDescriptor {
  /** 1-based 行号。 */
  line: number
  kind: ReviewCodeLensKind
  label: string
  path: string
  score?: number
  ruleId?: string
}

export function codeLensLabel(
  kind: ReviewCodeLensKind,
  value: { score?: number; ruleId?: string },
): string {
  if (kind === 'line-evidence') {
    return `JIT 行级分 ${(value.score ?? 0).toFixed(4)} · AI 修复建议`
  }
  return `JIT 规则 ${value.ruleId ?? ''} · AI 修复建议`
}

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

export type ReviewActionKind = 'aiFix' | 'copySuggestion' | 'showExplanation'

export const REVIEW_ACTION_TITLES: Record<ReviewActionKind, string> = {
  aiFix: 'JIT: 用 AI 生成修复建议',
  copySuggestion: 'JIT: 复制修复建议',
  showExplanation: 'JIT: 查看预测说明',
}

export interface ReviewDiagnosticInput {
  source?: string
  code?: unknown
  /** 1-based 行号。 */
  line: number
}

export interface ReviewActionPlan {
  kind: ReviewActionKind
  title: string
  path: string
  line: number
  ruleId?: string
}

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
  plans.push({
    kind: 'showExplanation',
    title: REVIEW_ACTION_TITLES.showExplanation,
    path: normalized,
    line: jitDiagnostics[0].line,
  })
  return plans
}
