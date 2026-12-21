/** 审阅文案与行级证据匹配；纯函数，不依赖 vscode。 */
import type {
  AnalysisCandidate, AnalysisCommit, AnalysisLineEvidence, CommitAnalysisReport,
} from './report'
import { featureLabel } from './explanation'

export const SEMANTIC_MODEL_NOTE =
  '本地提交检查支持表格模型与已接入的语义模型；JITLine/JIT-Fine/JIT-Smart 等语义模型按模型列表实际可选项使用；需要固定 PR 快照的模型只能在 Web 的固定 PR 分析中使用。'

export interface LineEvidenceTarget {
  line: number
  text: string
  score: number
  markerText: string
  hoverText: string
}

export function lineEvidenceMarkerText(score: number): string {
  return ` 研究排序分 ${score.toFixed(6)}（非缺陷概率）`
}

export function lineEvidenceHoverText(
  evidence: AnalysisLineEvidence,
  line: AnalysisLineEvidence['lines'][number],
): string {
  const modelName = evidence.model?.name ?? evidence.model?.id ?? '行级研究模型'
  const modelVersion = evidence.model?.version ? ` ${evidence.model.version}` : ''
  const attribution = evidence.attribution
    ? `${evidence.attribution.label ?? evidence.attribution.kind ?? '归因口径未声明'}${evidence.attribution.unit ? `（${evidence.attribution.unit}）` : ''}${evidence.attribution.available ? '' : '（不可用）'}`
    : '报告未声明归因口径'
  const items = line.contributions.length ? line.contributions : evidence.contributions
  const contributions = items.length
    ? items.slice(0, 5).map(item =>
      `${featureLabel(item.feature)} ${item.delta > 0 ? '+' : ''}${item.delta.toFixed(6)}（${item.direction === 'increases' ? '推高' : '拉低'}）`).join('；')
    : '报告未提供行内贡献项'
  const caveats = evidence.caveats.length ? evidence.caveats.join('；') : '报告未记录额外限制'
  return [
    `${modelName}${modelVersion} · 研究排序分 ${line.score.toFixed(6)}（不是缺陷概率）`,
    `第 ${line.line} 行：${line.text}`,
    `归因口径：${attribution}`,
    `行内贡献：${contributions}`,
    `限制：${caveats}`,
    '研究排序只反映本次固定提交新增行的相对排序，不与提交级分数或特征贡献相加。',
  ].join('\n')
}

/** 只返回路径、行号范围与当前文档逐行文本都一致的行级证据。 */
export function lineEvidenceTargets(
  evidence: AnalysisLineEvidence,
  relativePath: string,
  documentLines: string[],
): LineEvidenceTarget[] {
  if (evidence.status !== 'available') return []
  const targets: LineEvidenceTarget[] = []
  for (const item of evidence.lines) {
    if (item.path !== relativePath) continue
    if (!Number.isSafeInteger(item.line) || item.line < 1 || item.line > documentLines.length) continue
    if (documentLines[item.line - 1] !== item.text) continue
    targets.push({
      line: item.line,
      text: item.text,
      score: item.score,
      markerText: lineEvidenceMarkerText(item.score),
      hoverText: lineEvidenceHoverText(evidence, item),
    })
  }
  return targets
}

const SKIPPED_REASONS: Record<string, string> = {
  'unsupported-language': '文件类型不在静态规则覆盖范围（当前仅支持 Python、Java 源码）',
  'content-unavailable': '无法读取文件内容',
  'limit-exceeded': '超出单次分析文件数上限',
}

export function describeSkippedReason(reason: string): string {
  return SKIPPED_REASONS[reason] ?? reason
}

const LINE_EVIDENCE_REASONS: Record<string, string> = {
  'unsupported-language': '文件类型不在行级研究模型覆盖范围（当前本地行级模型覆盖 JavaScript、TypeScript、Java 源码）',
  'patch-candidate-limit': '本次新增行数超过单次行级证据上限',
  'non-finite-contribution': '行级模型输出包含非有限数值',
  'content-unavailable': '固定提交补丁不完整或无法读取',
  'source-unavailable': '无法读取固定提交补丁',
  'unsupported-repository-source': '仓库来源不是本地目录或 GitHub，无法读取固定提交补丁',
  'commit-not-found': '固定提交不存在',
  'commit-identity-mismatch': '固定提交身份不一致',
  'file-not-in-fixed-commit': '目标文件不在固定提交中',
  'model-unavailable': '本机缺少对应语言的行级研究模型产物',
  'not-available': '报告未运行或未保存行级研究模型结果',
  'not-supported': '行级研究模型不支持该提交',
}

export function describeLineEvidenceUnavailable(reason: string | null): string {
  if (!reason || !reason.trim()) return '报告未提供行级研究证据原因'
  const normalized = reason.trim()
  if (Object.prototype.hasOwnProperty.call(LINE_EVIDENCE_REASONS, normalized)) {
    return LINE_EVIDENCE_REASONS[normalized]
  }
  if (/[\u4e00-\u9fff]/.test(normalized)) return normalized
  return `行级研究证据不可用（${normalized}）`
}

/** 规则候选为空时的具体原因；不把“未运行/不支持”说成“没有问题”。 */
export function candidateEmptyExplanation(report: CommitAnalysisReport, commit?: AnalysisCommit): string {
  if (commit) {
    const scoped = report.candidates.filter(candidate => commit.filePaths.includes(candidate.path))
    if (scoped.length > 0) return ''
  }
  if (report.candidates.length > 0) {
    return `该提交路径没有静态规则候选；报告其它路径共命中 ${report.candidates.length} 条规则。`
  }
  const skipped = report.coverage.candidatesSkipped ?? []
  if (skipped.length) {
    const shown = skipped.slice(0, 3)
      .map(item => `${item.path}：${describeSkippedReason(item.reason)}`)
      .join('、')
    const rest = skipped.length > 3 ? ` 等 ${skipped.length} 个文件` : ''
    return `本次提交未命中静态规则：${shown}${rest}。`
  }
  if (report.coverage.candidateFiles > 0) {
    return `本次提交未命中静态规则：已检查 ${report.coverage.candidateFiles} 个文件，没有命中规则。`
  }
  if (report.format === 'jit-commit-analysis-v2') {
    return '本次提交未命中静态规则：本次提交没有可检查的源码文件。'
  }
  return '本次提交未命中静态规则：该报告没有保存静态规则扫描记录。'
}

/** 只编译候选里已保存的修复建议文本，供复制使用；不修改源码。 */
export function suggestionClipboardText(candidate: AnalysisCandidate): string | null {
  if (!candidate.suggestion) return null
  const lines = [
    `位置：${candidate.path}:${candidate.line}`,
    `规则：${candidate.ruleId}`,
  ]
  if (candidate.message) lines.push(`问题：${candidate.message}`)
  lines.push(
    `修复建议：${candidate.suggestion.title}`,
    `理由：${candidate.suggestion.rationale}`,
  )
  if (candidate.suggestion.manualChecks.length) {
    lines.push(`人工核对：${candidate.suggestion.manualChecks.join('；')}`)
  }
  lines.push('说明：来自静态规则模板，不会自动修改代码；不表示已修复或已通过测试。')
  return lines.join('\n')
}

function markdownEscape(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function markdownInline(value: string): string {
  return markdownEscape(value)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
}

/** 仅渲染 AI 文本中的标题、列表、粗体、行内代码和代码块；先转义 HTML，不执行/不信任输入。 */
export function renderSafeMarkdown(source: string): string {
  const lines = String(source ?? '').replace(/\r\n?/g, '\n').split('\n')
  const html: string[] = []
  let list: 'ul' | 'ol' | null = null
  let paragraph: string[] = []
  let fence: string[] | null = null
  const closeList = () => { if (list) { html.push(`</${list}>`); list = null } }
  const flushParagraph = () => {
    if (!paragraph.length) return
    closeList()
    html.push(`<p>${paragraph.map(markdownInline).join('<br>')}</p>`)
    paragraph = []
  }
  const openList = (kind: 'ul' | 'ol') => {
    flushParagraph()
    if (list !== kind) { closeList(); html.push(`<${kind}>`); list = kind }
  }
  for (const line of lines) {
    if (/^\s*```/.test(line)) {
      if (fence !== null) {
        html.push(`<pre><code>${markdownEscape(fence.join('\n'))}</code></pre>`)
        fence = null
      } else {
        flushParagraph(); closeList(); fence = []
      }
      continue
    }
    if (fence !== null) { fence.push(line); continue }
    if (!line.trim()) { flushParagraph(); closeList(); continue }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    if (heading) {
      flushParagraph(); closeList()
      const level = Math.min(4, Math.max(2, heading[1].length))
      html.push(`<h${level}>${markdownInline(heading[2].trim())}</h${level}>`)
      continue
    }
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line)
    if (bullet) { openList('ul'); html.push(`<li>${markdownInline(bullet[1])}</li>`); continue }
    const ordered = /^\s*\d+[.)]\s+(.*)$/.exec(line)
    if (ordered) { openList('ol'); html.push(`<li>${markdownInline(ordered[1])}</li>`); continue }
    paragraph.push(line.trim())
  }
  if (fence !== null) html.push(`<pre><code>${markdownEscape(fence.join('\n'))}</code></pre>`)
  flushParagraph(); closeList()
  return html.join('')
}
