// 本文件提供审阅相关的纯函数（不依赖 vscode），供工作台、编辑器装饰、CodeLens 与 AI 提示词共用：
// 1) 行级研究证据的匹配：只有路径、行号、行文本都与当前文档逐行一致时才生成高亮目标；
// 2) 行级证据的悬停文案（研究排序分、模型、归因口径、限制）；
// 3) 不可用/跳过原因的中文翻译，空候选说明（不把“没运行/不支持”说成“没问题”）；
// 4) 修复建议复制文本生成（只复制文本，不改代码）；
// 5) renderSafeMarkdown：对 AI 返回的 Markdown 做“先转义 HTML、再有限渲染”的安全输出。
// 数据边界：所有报告字段和 AI 文本都视为不可信数据，不执行其中 HTML/脚本/命令。
/** 审阅文案与行级证据匹配；纯函数，不依赖 vscode。 */
import type {
  AnalysisCandidate, AnalysisCommit, AnalysisLineEvidence, CommitAnalysisReport,
} from './report'
import { featureLabel } from './explanation'

// 工作台与模型选择器展示的说明：本地提交检查只支持表格模型与部分语义模型，
// 需要固定 PR 快照的模型只能在 Web 的固定 PR 分析中使用。
export const SEMANTIC_MODEL_NOTE =
  '本地提交检查支持表格模型与已接入的语义模型；JITLine/JIT-Fine/JIT-Smart 等语义模型按模型列表实际可选项使用；需要固定 PR 快照的模型只能在 Web 的固定 PR 分析中使用。'

// LineEvidenceTarget 是一行可在编辑器中高亮/悬停的行级证据目标：
// line 为 1 起始行号，text 为报告中保存的行文本，score 为研究排序分（不是缺陷概率），
// markerText 是行尾显示文本，hoverText 是悬停详细说明。
export interface LineEvidenceTarget {
  line: number
  text: string
  score: number
  markerText: string
  hoverText: string
}

// lineEvidenceMarkerText 生成编辑器行尾追加的简短标记，强调“研究排序分非缺陷概率”。
export function lineEvidenceMarkerText(score: number): string {
  return ` 研究排序分 ${score.toFixed(6)}（非缺陷概率）`
}

// lineEvidenceHoverText 生成某一行级证据的悬停说明文本（多行纯文本，由调用方转 Markdown）：
// 包含行级模型名/版本、研究排序分、行号与行文本、归因口径、最多 5 条行内贡献（特征中文名/贡献/方向）、
// 报告限制 caveats，以及“研究排序不与提交级分数或特征贡献相加”的边界声明。
// 缺失字段（模型、归因、贡献、限制）都给出明确的“未提供/未声明”兜底文案。
export function lineEvidenceHoverText(
  evidence: AnalysisLineEvidence,
  line: AnalysisLineEvidence['lines'][number],
): string {
  const modelName = evidence.model?.name ?? evidence.model?.id ?? '行级研究模型'
  const modelVersion = evidence.model?.version ? ` ${evidence.model.version}` : ''
  const attribution = evidence.attribution
    ? `${evidence.attribution.label ?? evidence.attribution.kind ?? '归因口径未声明'}${evidence.attribution.unit ? `（${evidence.attribution.unit}）` : ''}${evidence.attribution.available ? '' : '（不可用）'}`
    : '报告未声明归因口径'
  // 优先展示该行自己的 contributions；没有时回退到整条证据的 contributions。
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

// lineEvidenceTargets 返回当前文档（relativePath + 逐行文本 documentLines）中可安全标注的行：
// - 证据状态必须是 available；
// - 只匹配同一相对路径；
// - 行号是有效安全整数、>=1 且不超出文档当前行数；
// - 文档第 line-1 行（0 起始下标）必须与报告保存的 item.text 完全一致。
// 任何一项不满足都跳过，避免把旧报告行号标到已改动的代码上。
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

// 静态规则扫描跳过文件的原因码 -> 中文解释；未列出的原因原样展示。
const SKIPPED_REASONS: Record<string, string> = {
  'unsupported-language': '文件类型不在静态规则覆盖范围（当前仅支持 Python、Java 源码）',
  'content-unavailable': '无法读取文件内容',
  'limit-exceeded': '超出单次分析文件数上限',
}

// describeSkippedReason 翻译跳过原因；未知原因码直接返回原文，不编造解释。
export function describeSkippedReason(reason: string): string {
  return SKIPPED_REASONS[reason] ?? reason
}

// 行级研究证据不可用的原因码 -> 中文说明；覆盖语言不支持、补丁不完整、超限、
// 模型产物缺失、提交不存在/身份不一致、报告未运行等常见情况。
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

// describeLineEvidenceUnavailable 把行级证据原因转为中文：
// 空值给出“报告未提供原因”；已登记原因码查表翻译；本身就是中文的文本原样保留；
// 其它未知原因包装成“行级研究证据不可用（原因）”。
export function describeLineEvidenceUnavailable(reason: string | null): string {
  if (!reason || !reason.trim()) return '报告未提供行级研究证据原因'
  const normalized = reason.trim()
  if (Object.prototype.hasOwnProperty.call(LINE_EVIDENCE_REASONS, normalized)) {
    return LINE_EVIDENCE_REASONS[normalized]
  }
  if (/[\u4e00-\u9fff]/.test(normalized)) return normalized
  return `行级研究证据不可用（${normalized}）`
}

// candidateEmptyExplanation 生成“规则候选为空”时的具体说明，区分：
// - 当前提交路径下确实没有候选（但报告其它路径有命中）；
// - 报告记录了被跳过的文件（列出前 3 个及原因，其余显示总数）；
// - 检查了 candidateFiles 个文件但没有命中；
// - v2 报告没有可检查的源码文件；
// - 旧报告没有保存扫描记录。
// 绝不把“未运行/不支持”说成“没有问题”。
/** 规则候选为空时的具体原因；不把“未运行/不支持”说成“没有问题”。 */
export function candidateEmptyExplanation(report: CommitAnalysisReport, commit?: AnalysisCommit): string {
  if (commit) {
    // 当前提交涉及路径下存在候选时不需要额外说明，直接返回空字符串。
    const scoped = report.candidates.filter(candidate => commit.filePaths.includes(candidate.path))
    if (scoped.length > 0) return ''
  }
  if (report.candidates.length > 0) {
    return `该提交路径没有静态规则候选；报告其它路径共命中 ${report.candidates.length} 条规则。`
  }
  // 检查 coverage.candidatesSkipped，展示最多 3 个被跳过文件及原因。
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

// suggestionClipboardText 把报告里已保存的静态规则修复建议拼成可复制文本：
// 位置、规则、问题、修复建议标题、理由、人工核对项，并附声明“不会自动修改代码/未验证”。
// 候选没有 suggestion 时返回 null，由调用方提示“当前报告没有这条候选的修复建议文本”。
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

// markdownEscape 转义 HTML 特殊字符，确保任何文本（包括 AI 输出）先变成安全文本再拼接。
function markdownEscape(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

// markdownInline 在已转义文本上只支持行内代码 `code` 和粗体 **text** 两种语法。
// 因为先执行了 markdownEscape，这里生成的 <code>/<strong> 标签是唯一被允许的 HTML。
function markdownInline(value: string): string {
  return markdownEscape(value)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
}

// renderSafeMarkdown 把 AI 文本渲染成受限 HTML 字符串：
// - 先统一换行并逐行解析；支持围栏代码块（```）、1~4 级标题（映射到 h2~h4）、
//   无序列表(-/*)、有序列表(1.)、空行分段、段落内换行（用 <br> 连接）；
// - 所有内容先经过 markdownEscape，不执行脚本、不信任 HTML、不生成链接；
// - 未闭合的代码围栏在结尾兜底输出，避免内容丢失。
/** 仅渲染 AI 文本中的标题、列表、粗体、行内代码和代码块；先转义 HTML，不执行/不信任输入。 */
export function renderSafeMarkdown(source: string): string {
  const lines = String(source ?? '').replace(/\r\n?/g, '\n').split('\n')
  const html: string[] = []
  let list: 'ul' | 'ol' | null = null
  let paragraph: string[] = []
  let fence: string[] | null = null
  // 结束当前列表（若正处于列表内）。
  const closeList = () => { if (list) { html.push(`</${list}>`); list = null } }
  // 把当前积累的段落行输出为 <p>，行间用 <br> 连接。
  const flushParagraph = () => {
    if (!paragraph.length) return
    closeList()
    html.push(`<p>${paragraph.map(markdownInline).join('<br>')}</p>`)
    paragraph = []
  }
  // 打开指定类型的列表；类型切换时先关闭旧列表。
  const openList = (kind: 'ul' | 'ol') => {
    flushParagraph()
    if (list !== kind) { closeList(); html.push(`<${kind}>`); list = kind }
  }
  for (const line of lines) {
    // 代码围栏开关：遇到 ``` 开始或结束 <pre><code> 块，块内内容只转义不解析 Markdown。
    if (/^\s*```/.test(line)) {
      if (fence !== null) {
        html.push(`<pre><code>${markdownEscape(fence.join('\n'))}</code></pre>`)
        fence = null
      } else {
        flushParagraph(); closeList(); fence = []
      }
      continue
    }
    // 代码块内部直接收集原始行，直到下一个 ```。
    if (fence !== null) { fence.push(line); continue }
    // 空行结束当前段落和列表。
    if (!line.trim()) { flushParagraph(); closeList(); continue }
    // 标题语法 # ~ ####，级别限制在 2~4，避免生成 h1 破坏页面结构。
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    if (heading) {
      flushParagraph(); closeList()
      const level = Math.min(4, Math.max(2, heading[1].length))
      html.push(`<h${level}>${markdownInline(heading[2].trim())}</h${level}>`)
      continue
    }
    // 无序列表项（- 或 *）。
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line)
    if (bullet) { openList('ul'); html.push(`<li>${markdownInline(bullet[1])}</li>`); continue }
    // 有序列表项（1. 或 1)）。
    const ordered = /^\s*\d+[.)]\s+(.*)$/.exec(line)
    if (ordered) { openList('ol'); html.push(`<li>${markdownInline(ordered[1])}</li>`); continue }
    // 其它行作为普通段落内容收集。
    paragraph.push(line.trim())
  }
  // 处理文档结束时仍未闭合的代码块、段落和列表。
  if (fence !== null) html.push(`<pre><code>${markdownEscape(fence.join('\n'))}</code></pre>`)
  flushParagraph(); closeList()
  return html.join('')
}
