// 本文件把解析后的报告转换成两类“便于界面消费”的小结构：
// 1) summarize：取本次分析范围内最高提交分数，供状态栏和提醒弹窗显示；
// 2) candidateEntries：把可疑代码行整理成 Problems 诊断条目，并生成带证据/建议的中文消息。
// 它不依赖 vscode，也不修改报告；由 extension.ts 在刷新诊断/显示摘要时调用。
import type { AnalysisCandidate, AnalysisCommit, CommitAnalysisReport } from './report'

// CheckSummary 是状态栏使用的摘要：risk 是最高提交分（无提交时为 null），
// commitId/subject 指向得分最高的提交，commits/candidates 是范围内提交数与候选项数。
export interface CheckSummary {
  risk: number | null
  commitId: string | null
  subject: string
  commits: number
  candidates: number
}

// summarize 遍历报告里的提交，用 reduce 记住 risk 最大的那一个；
// 没有提交时可评分结果为 null，界面显示“未评分”而不是伪造 0 分。
/** 取本次范围内最高的提交分；没有可评分提交时返回 null。 */
export function summarize(report: CommitAnalysisReport): CheckSummary {
  const scored = report.commits.reduce<AnalysisCommit | null>(
    (best, commit) => (best === null || commit.risk > best.risk ? commit : best), null)
  return {
    risk: scored?.risk ?? null,
    commitId: scored?.commitId ?? null,
    subject: scored?.subject ?? '',
    commits: report.commits.length,
    candidates: report.candidates.length,
  }
}

// CandidateEntry 是写入 VS Code Problems 所需的字段：路径、1 起始行号、规则 ID、
// 展示消息，以及模型行级证据（model-line）可选的原始代码文本用于逐行比对。
export interface CandidateEntry {
  path: string
  line: number
  ruleId: string
  message: string
  codeText?: string
  evidenceKind?: 'model-line'
}

// candidateEntries 先过滤掉行号不是正整数（不安全整数或 <1）的候选，
// 再映射成 CandidateEntry；只有 model-line 模型证据才附加 evidenceKind 与 codeText，
// 供 refreshDiagnostics 与当前文件逐行文本比对，防止旧行号标到新内容上。
/** 只保留能落到有效行号的候选，供编辑器诊断使用。 */
export function candidateEntries(report: CommitAnalysisReport): CandidateEntry[] {
  return report.candidates
    .filter(candidate => Number.isSafeInteger(candidate.line) && candidate.line >= 1)
    .map(candidate => ({
      path: candidate.path,
      line: candidate.line,
      ruleId: candidate.ruleId,
      message: messageFor(candidate),
      ...(candidate.evidenceKind === 'model-line' ? { evidenceKind: candidate.evidenceKind, codeText: candidate.codeText } : {}),
    }))
}

// messageFor 生成 Problems 里的诊断文案：
// - 模型行级证据加前缀“模型行级证据 · ”，避免与静态规则混淆；
// - 静态规则先用“规则ID：描述”，再附加命中证据和修复建议标题（若有）。
function messageFor(candidate: AnalysisCandidate): string {
  if (candidate.evidenceKind === 'model-line') return `模型行级证据 · ${candidate.message}`
  const description = candidate.message || '静态规则命中'
  const evidence = candidate.evidence ? `；命中证据：${candidate.evidence}` : ''
  const suggestion = candidate.suggestion?.title
  const hint = suggestion ? `；建议：${suggestion}` : ''
  return `${candidate.ruleId}：${description}${evidence}${hint}`
}

// formatRisk 把分数格式化为两位小数用于状态栏/弹窗；null 表示本次没有可评分提交。
export function formatRisk(risk: number | null): string {
  return risk === null ? '未评分' : risk.toFixed(2)
}
