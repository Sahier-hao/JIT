// 本文件是“JIT 审查工作台”的 HTML 渲染层（纯函数，不依赖 vscode 运行时）：
// extension.ts 的 WorkbenchProvider 每次状态变化时调用 renderWorkbench()，把解析后的报告、
// 身份核对结果、本地只读 PR 状态和 AI 面板状态拼成一段完整 Webview HTML。
// 安全设计：
//  - 所有来自报告/本机服务/AI 的文本都经过 escape() 或 renderSafeMarkdown() 处理，只当数据展示；
//  - HTML 带随机 nonce 的 CSP（default-src 'none'；style/script 仅同 nonce；img 仅 data:），
//    页面内脚本只调用 acquireVsCodeApi().postMessage，不直接访问网络或 Node；
//  - Webview 发出的消息由 extension.ts 的 WorkbenchProvider.receive() 校验后再处理。
// 页面结构：无报告时显示空状态与入口按钮；有报告时依次显示标题/身份提示、预测说明卡片、
// 行级排序摘要、AI 辅助面板、本机只读 PR 模式、方法目录、各提交分层（文件/解释/行级证据/规则）、限制说明。
// 显式启用本机模式后，空报告页也会显示同一份本机只读 PR 入口。
// 注意：大量 HTML 在模板字符串（反引号）内生成，本文件的注释只放在模板字符串之外，避免被当成页面文本输出。
import type {
  AnalysisCandidate, AnalysisExplanation, AnalysisExplanationItem, AnalysisLineEvidence,
  AnalysisLineRanking, AnalysisLineRankingLine, AnalysisMethod, CommitAnalysisReport, IdentityResult,
} from './report'
import { featureLabel, localizeExplanationSummary } from './explanation'
import { candidateEmptyExplanation, describeLineEvidenceUnavailable, renderSafeMarkdown, SEMANTIC_MODEL_NOTE } from './review'
import { aiResultLabel, DEEPSEEK_DEFAULT_MODEL } from './ai'

// lineRankingHoverText 生成编辑器行级排序装饰的悬停文本：
// 包含行级模型名、档位区间（前 topPercent% / topPercent–elevatedPercent% / 其余已评分）、
// PR 内名次与已评分总行数，并强调只反映固定 PR 内的相对位置。
export function lineRankingHoverText(ranking: AnalysisLineRanking, line: AnalysisLineRankingLine): string {
  const tiers = {
    top: `前 ${ranking.rule.topPercent}%`,
    elevated: `${ranking.rule.topPercent}–${ranking.rule.elevatedPercent}%`,
    baseline: '其余已评分',
  }
  return `${ranking.model.name} · ${tiers[line.tier]} · PR 第 ${line.rank} / ${ranking.population.scoredLines} 位。研究排序仅反映本次固定 PR 的行级相对位置。`
}

// WorkbenchCandidateAction：点击工作台里的候选/行号链接时，Webview 发回 extension 的消息，
// 由 openAt(path, line) 在编辑器中定位（仅在报告身份允许时生效）。
export interface WorkbenchCandidateAction {
  type: 'openCandidate'
  path: string
  line: number
}

// WorkbenchMessage 是 Webview -> 扩展 的消息联合类型（与页面脚本中 postMessage 的类型一一对应）：
// 无参命令：选模型/导入/检查/刷新/加载 PR/AI 说明/复制 AI 结果/设置或清除密钥；
// 带参消息：选择 PR 快照、复制候选建议、打开某提交文件 diff、对指定或当前行生成 AI 修复建议。
// extension.ts 的 receive() 会逐字段校验消息参数，不合法的消息直接忽略。
export type WorkbenchMessage = WorkbenchCandidateAction | {
  type: 'selectModel' | 'importReport' | 'checkHead' | 'refresh' | 'loadPullRequests'
    | 'aiExplain' | 'copyAiResult' | 'setDeepSeekKey' | 'clearDeepSeekKey'
} | {
  type: 'selectPullRequest'
  snapshotId: string
} | {
  type: 'copySuggestion'
  path: string
  line: number
  ruleId: string
} | {
  type: 'openFileDiff'
  path: string
  commitId: string
} | {
  type: 'aiFix'
  path?: string
  line?: number
}

// WorkbenchAiState 是 AI 辅助面板的状态机快照：
// kind 区分缺陷说明(explain)/修复建议(fix)；status 为 idle/loading/ready/error/unconfigured；
// title/target/model/content/error/updatedAt 描述当前展示内容；keyConfigured 表示密钥是否已保存（null=未检查）。
export interface WorkbenchAiState {
  kind: 'explain' | 'fix' | null
  status: 'idle' | 'loading' | 'ready' | 'error' | 'unconfigured'
  title: string
  target: string
  model: string
  content: string
  error: string
  updatedAt: string
  keyConfigured: boolean | null
}

// EMPTY_AI_STATE 是 AI 面板初始/清空状态，extension.ts 在切换报告或清除时以它重置。
export const EMPTY_AI_STATE: WorkbenchAiState = {
  kind: null,
  status: 'idle',
  title: '',
  target: '',
  model: '',
  content: '',
  error: '',
  updatedAt: '',
  keyConfigured: null,
}

// WorkbenchLocalState 是“本机只读 PR 模式”面板状态：
// enabled 表示用户显式启用；status 为 off/ready/loading/error；
// pullRequests 是列表项；selected 是当前选中快照的文件/分析/截断后 diff 摘要（最多每文件 4000 字符）。
export interface WorkbenchLocalState {
  enabled: boolean
  status: 'off' | 'ready' | 'loading' | 'error'
  message: string
  pullRequests: {
    snapshotId: string
    owner: string
    name: string
    number: number
    title: string
    headSha: string
    remoteState: string
  }[]
  selected: {
    snapshotId: string
    title: string
    files: string[]
    analyses: string[]
    diffs: string[]
  } | null
}

// escape 对插入 HTML 文本/属性中的值做实体转义（& < > " '），
// 任何报告字段、路径、AI 错误消息在拼进模板字符串前都必须经过它，防止 HTML/脚本注入。
function escape(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

// unitLabel 把解释单位枚举翻译为界面展示文字；未知/空值显示“单位未提供”。
function unitLabel(unit: string | null): string {
  if (unit === 'probability') return '概率变化'
  if (unit === 'logit') return 'log-odds'
  if (unit === 'local-weight') return '局部代理权重'
  if (unit === 'gradient') return '梯度贡献'
  return '单位未提供'
}

// bars 渲染贡献条形图：以最大 |delta| 归一化，根条长度 = max(2, round(|delta|/max*50))%，
// 正贡献向右（红）、负贡献向左（蓝），并显示带符号的 6 位小数数值；
// 所有值都为 0 时显示“没有达到显示精度的非零贡献”。内部为 HTML 模板字符串。
function bars(items: AnalysisExplanationItem[], unit: string | null): string {
  const max = Math.max(...items.map(item => Math.abs(item.delta)), 0)
  if (!max) return '<p class="muted">没有达到显示精度的非零贡献。</p>'
  return `<ol class="bars" aria-label="${escape(unitLabel(unit))}贡献图">${items.map(item => {
    const half = Math.max(2, Math.round(Math.abs(item.delta) / max * 50))
    return `<li>
      <span title="${escape(item.feature)}">${escape(item.feature)}</span>
      <span class="track" aria-hidden="true"><i class="axis"></i><i class="${item.delta > 0 ? 'positive' : 'negative'}"
        style="left:${item.delta > 0 ? 50 : 50 - half}%;width:${half}%"></i></span>
      <code>${item.delta > 0 ? '+' : ''}${item.delta.toFixed(6)}</code>
    </li>`
  }).join('')}</ol>`
}

// explanationBlock 渲染单个方法的解释面板：
// - status 不是 supported 时只显示方法名与 summary（标明不可用）；
// - supported 时显示单位徽章、摘要、贡献条形图，以及可折叠的“技术口径与等价表格”
//   （等价表格、基线来源、稳定性、贡献合计、方法成本、限制列表）；
// - 面板带 data-method-panel=方法标识，供页面脚本切换多方法显示；声明不同方法不可相加/统一排名。
function explanationBlock(explanation: AnalysisExplanation, methods: AnalysisMethod[]): string {
  const declaration = methods.find(item => item.method === explanation.method)
  const identity = escape(explanation.method ?? 'unknown')
  if (explanation.status !== 'supported') {
    return `<section class="evidence unavailable" data-method-panel="${identity}">
      <h4>${escape(declaration?.name ?? explanation.method ?? '解释不可用')}</h4>
      <p>${escape(explanation.summary)}</p>
    </section>`
  }
  return `<section class="evidence" data-method-panel="${identity}">
    <h4>${escape(declaration?.name ?? explanation.method)} <span class="badge">${escape(unitLabel(explanation.unit))}</span></h4>
    <p>${escape(explanation.summary)}</p>
    ${bars(explanation.items, explanation.unit)}
    <details>
      <summary>技术口径与等价表格</summary>
      <table>
        <caption>${escape(explanation.method)} 的图表等价贡献</caption>
        <thead><tr><th>特征</th><th>本次值</th><th>基线</th><th>带符号贡献</th><th>方向</th></tr></thead>
        <tbody>${explanation.items.map(item => `<tr>
          <th scope="row">${escape(item.feature)}</th><td>${item.value.toFixed(4)}</td>
          <td>${item.baseline.toFixed(4)}</td><td>${item.delta > 0 ? '+' : ''}${item.delta.toFixed(6)}</td>
          <td>${item.direction === 'increases' ? '推高' : '拉低'}</td>
        </tr>`).join('')}</tbody>
      </table>
      <dl>
        <dt>基线</dt><dd>${escape(explanation.baselineSource ?? '未提供')}</dd>
        <dt>稳定性</dt><dd>${escape(explanation.stability ?? '未记录')}</dd>
        <dt>贡献合计</dt><dd>${explanation.contributionTotal == null ? '不适用' : explanation.contributionTotal.toFixed(6)}</dd>
        <dt>方法成本</dt><dd>${escape(declaration?.cost ?? '未记录')}</dd>
      </dl>
      <ul>${explanation.limitations.map(item => `<li>${escape(item)}</li>`).join('')}</ul>
      <p class="boundary">仅展示当前方法单位，不与其它方法相加、统一排名或自动选取“最佳解释”。</p>
    </details>
  </section>`
}

// topContributionText 生成“预测说明”卡片里的 Top 贡献摘要：
// 按 |delta| 取前 max（默认 3）条，用“特征中文名 ±数值”分号连接；没有贡献项时显示明确占位文案。
function topContributionText(explanation: AnalysisExplanation, max = 3): string {
  if (!explanation.items.length) return '<span class="muted">报告未提供特征贡献项</span>'
  const top = [...explanation.items]
    .sort((left, right) => Math.abs(right.delta) - Math.abs(left.delta))
    .slice(0, max)
  return top.map(item =>
    `${escape(featureLabel(item.feature))} ${item.delta > 0 ? '+' : ''}${item.delta.toFixed(6)}`).join('；')
}

// noExplanationNote 在模型不提供表格特征解释时给出原因说明：
// DeepJIT / codebert-semantic 这类模型只输出提交分，不提供行级证据；
// 其它模型若行级证据可用则提示查看下方改动内容（注明不是缺陷概率），否则说明没有可用行级证据。
function noExplanationNote(report: CommitAnalysisReport, commit: CommitAnalysisReport['commits'][number]): string {
  const method = `${report.model.method ?? ''} ${report.model.featureSchema ?? ''}`.toLowerCase()
  if (method.includes('deepjit')) return '该模型读取提交说明，只输出提交分，不提供行级证据。'
  if (method.includes('codebert-semantic')) return '该模型使用代码语义 + 专家特征，只输出提交分，不提供行级证据。'
  if (commit.lineEvidence.status === 'available' && commit.lineEvidence.lines.length) {
    return `该模型不提供表格特征解释；行级证据见下方改动内容（${commit.lineEvidence.lines.length} 行，非缺陷概率）。`
  }
  return '该模型不提供表格特征解释；本次改动没有可用的行级证据。'
}

// predictionSummaryCard 渲染工作台顶部的“预测说明”卡片：
// 取风险分数最高的提交（没有提交时显示无法给出预测说明的空态）；
// 显示模型分数（未校准、不是缺陷概率）、模型名与方法、解释方式列表及每种方法的摘要与 Top 贡献；
// 没有 supported 解释时用 noExplanationNote 说明原因；底部可折叠块展示模型 ID、runId、schema 和语义模型说明。
function predictionSummaryCard(report: CommitAnalysisReport): string {
  const top = [...report.commits].sort((left, right) => right.risk - left.risk)[0] ?? null
  if (!top) {
    return `<section class="card prediction-card" id="prediction-summary">
      <h2>预测说明</h2>
      <p class="unavailable">本次报告没有可评分的提交，无法给出预测说明。</p>
    </section>`
  }
  const supported = top.explanations.filter(item => item.status === 'supported')
  const methodName = (method: string | null): string =>
    report.methodDirectory.find(decl => decl.method === method)?.name ?? method ?? '未命名方法'
  const itemsHtml = supported.length
    ? supported.map(item => `<div class="prediction-method">
        <p><strong>${escape(methodName(item.method))}</strong> <span class="badge">${escape(unitLabel(item.unit))}</span></p>
        <p>${escape(localizeExplanationSummary(item.summary))}</p>
        <p class="top-items">Top 贡献：${topContributionText(item)}</p>
      </div>`).join('')
    : `<p class="muted">${escape(noExplanationNote(report, top))}</p>`
  const commitIndex = report.commits.indexOf(top)
  return `<section class="card prediction-card" id="prediction-summary">
    <h2>预测说明</h2>
    <dl class="prediction-meta">
      <dt>模型分数</dt><dd><strong>${top.risk.toFixed(6)}</strong>（未校准，不是缺陷概率）${report.commits.length > 1 ? ` · 最高分提交 ${escape(top.commitId.slice(0, 10))}` : ''}</dd>
      <dt>模型</dt><dd>${escape(report.model.name ?? report.model.modelId ?? '模型未提供')} · ${escape(report.model.method ?? '方法未提供')}</dd>
      ${supported.length ? `<dt>解释方式</dt><dd>${escape(supported.map(item => methodName(item.method)).join('、'))}</dd>` : ''}
    </dl>
    ${itemsHtml}
    ${supported.length ? `<p><a href="#explanation-${commitIndex}">查看完整特征解释 ↓</a></p>` : ''}
    <details><summary>模型 ID、运行与 schema</summary>
      <dl><dt>模型 ID</dt><dd><code>${escape(report.model.modelId ?? '')}</code></dd>
      <dt>运行</dt><dd><code>${escape(report.model.runId)}</code></dd>
      <dt>schema</dt><dd><code>${escape(report.model.featureSchema ?? '未提供')}</code></dd></dl>
      <p class="muted">${escape(SEMANTIC_MODEL_NOTE)}</p>
    </details>
  </section>`
}

// candidateAiButton 生成候选行上的“AI 修复建议”按钮，携带 data-ai-path/data-ai-line，
// 点击后页面脚本发送 { type:'aiFix', path, line } 消息给扩展。
function candidateAiButton(candidate: AnalysisCandidate): string {
  return `<button type="button" class="candidate-ai" data-ai-fix="true" data-ai-path="${escape(candidate.path)}" data-ai-line="${candidate.line}">AI 修复建议</button>`
}

// candidateBlock 渲染一条可疑行候选卡片：可点击的 path:line 定位按钮、规则 ID 徽章、
// 说明/证据、来源声明；如果有静态模板修复建议，再显示建议标题、理由、人工核对项、
// 定位/复制/复制（AI 修复）按钮，并声明“不会自动写入、不表示已修复或已通过测试”。
function candidateBlock(candidate: AnalysisCandidate): string {
  const aiButton = candidateAiButton(candidate)
  return `<li class="candidate">
    <button type="button" class="link candidate-open" data-path="${escape(candidate.path)}" data-line="${candidate.line}">
      ${escape(candidate.path)}:${candidate.line}
    </button>
    <span class="badge">${escape(candidate.ruleId)}</span>
    <p>${escape(candidate.message || candidate.evidence || '静态规则命中')}</p>
    <p class="source">定位来源：静态规则 ${escape(candidate.ruleVersion || candidate.ruleId)} 命中；不是行级模型分数。</p>
    ${candidate.suggestion ? `<div class="suggestion">
      <strong>修复建议：${escape(candidate.suggestion.title)}</strong>
      <p>${escape(candidate.suggestion.rationale)}</p>
      <p>人工核对：${candidate.suggestion.manualChecks.map(escape).join('、')}</p>
      <div class="actions">
        <button type="button" class="candidate-locate" data-path="${escape(candidate.path)}" data-line="${candidate.line}">在编辑器定位</button>
        <button type="button" class="candidate-copy" data-copy-suggestion="true" data-path="${escape(candidate.path)}" data-line="${candidate.line}" data-rule-id="${escape(candidate.ruleId)}">复制修复建议</button>
        ${aiButton}
      </div>
      <p class="boundary">建议不会自动写入；不表示已修复或已通过测试。</p>
    </div>` : `<div class="actions"><button type="button" class="candidate-locate" data-path="${escape(candidate.path)}" data-line="${candidate.line}">在编辑器定位</button>${aiButton}</div>`}
  </li>`
}

// lineMeta 渲染行级证据的元信息列表：研究排序分（强调不是缺陷概率）、支持语言、当前语言、
// 行级模型名/版本/产物哈希前缀（12 位）、定位来源（固定提交补丁新增行等）、贡献口径。
function lineMeta(line: AnalysisLineEvidence): string {
  const model = line.model
  const modelName = model ? (model.name ?? model.id ?? '未命名行级模型') : '未提供'
  const version = model?.version ?? '版本未声明'
  const artifact = model?.artifactSha256 ? model.artifactSha256.slice(0, 12) : '未提供'
  const supported = line.supportedLanguages.length ? line.supportedLanguages.join('、') : '未声明'
  const language = line.language ?? '未识别'
  const source = line.locationSource === 'fixed-commit-patch'
    ? '固定提交补丁的新增行' : (line.locationSource ?? '未声明')
  const attribution = line.attribution
    ? `${line.attribution.label ?? line.attribution.kind ?? '未声明'}${line.attribution.unit ? `（${line.attribution.unit}）` : ''}`
    : '未声明'
  return `<dl class="line-meta">
    <dt>研究排序分</dt><dd>${line.researchScore?.toFixed(6) ?? '—'}（不是缺陷概率）</dd>
    <dt>支持语言</dt><dd>${escape(supported)}</dd>
    <dt>当前语言</dt><dd>${escape(language)}</dd>
    <dt>模型版本</dt><dd>${escape(modelName)} · ${escape(version)} · <code>${escape(artifact)}</code></dd>
    <dt>定位来源</dt><dd>${escape(source)}</dd>
    <dt>贡献口径</dt><dd>${escape(attribution)}</dd>
  </dl>`
}

// commitBlock 渲染单个提交的完整分层卡片（HTML 模板字符串，内部不插注释）：
// - 顶部：提交标题、短 SHA、提交级模型分数（未校准、不是缺陷概率）、作者/时间与非确认缺陷提示；
// - 改动文件层（files-layer）：逐个文件链接可打开该提交的文件 diff，并标注行级证据行数和规则数；
// - 提交分层导航：跳到文件/解释/行级证据/规则各层；
// - 提交级特征解释层：仅当存在 supported 解释时渲染；多个方法时提供下拉框切换（页面脚本控制 hidden）；
// - 行级证据层：available 时渲染 lineMeta、贡献条形图、逐行研究证据（可点击定位、可点 AI 修复）
//   以及 caveats 限制；不可用时显示中文原因；
// - 规则候选层：列出与当前提交路径相关的候选卡片；没有候选时显示“未命中静态规则”说明、
//   行级证据不可用原因、未覆盖文件折叠说明，并提供“查看预测说明/选择模型”入口。
// 参数 index 用于生成各层锚点 id，report 用于查方法名/规则候选，commit 是当前提交。
function commitBlock(
  commit: CommitAnalysisReport['commits'][number],
  index: number,
  report: CommitAnalysisReport,
): string {
  // supported：有实际特征贡献的解释；methodOptions 用于多方法切换下拉框的选项。
  const supported = commit.explanations.filter(item => item.status === 'supported')
  const methodOptions = supported.map(item => `<option value="${escape(item.method ?? 'unknown')}">
    ${escape(report.methodDirectory.find(decl => decl.method === item.method)?.name ?? item.method)}
  </option>`).join('')
  const line = commit.lineEvidence
  // commitCandidates：只保留路径属于当前提交改动文件列表的规则候选。
  const commitCandidates = report.candidates.filter(candidate => commit.filePaths.includes(candidate.path))
  const noRuleText = (candidateEmptyExplanation(report, commit) || '该提交路径没有静态规则候选').replace(/。$/, '')
  const emptyText = `${noRuleText}${line.status !== 'available'
    ? `；行级证据不可用原因：${describeLineEvidenceUnavailable(line.reason)}` : ''}。`
  // 从这里开始是 HTML 模板字符串，所有内容都会写入 Webview 页面。
  return `<article class="commit" id="commit-${escape(commit.commitId)}">
    <header>
      <div><strong>${escape(commit.subject || '(no subject)')}</strong>
        <code>${escape(commit.commitId.slice(0, 12))}</code></div>
      <span class="risk">提交级模型分数 ${commit.risk.toFixed(6)}（未校准，不是缺陷概率）</span>
    </header>
    <p class="muted">${escape(commit.authorName)} · ${escape(commit.time)} · 不是已确认缺陷</p>
    <section class="layer files-layer" id="files-${index}">
      <h3>改动文件（${commit.filePaths.length}）</h3>
      ${commit.filePaths.length ? `<ul class="commit-files">${commit.filePaths.map(file => {
        const candidates = commitCandidates.filter(item => item.path === file).length
        const evidence = line.status === 'available'
          ? line.lines.filter(item => item.path === file).length : 0
        return `<li>
          <button type="button" class="link file-open" data-open-file="true" data-path="${escape(file)}" data-commit-id="${escape(commit.commitId)}">${escape(file)}</button>
          <span class="file-meta">${evidence ? `<span class="badge">行级证据 ${evidence} 行</span>` : ''}${candidates ? `<span class="badge">规则 ${candidates}</span>` : ''}<span class="muted">查看 diff</span></span>
        </li>`
      }).join('')}</ul>` : '<p class="muted">报告没有保存改动文件路径。</p>'}
    </section>
    <nav aria-label="提交分层导航"><a href="#files-${index}">文件</a>${supported.length ? `<a href="#explanation-${index}">解释</a>` : ''}<a href="#lines-${index}">行级证据</a>${commitCandidates.length ? `<a href="#rules-${index}">规则</a>` : ''}</nav>
    ${supported.length ? `<section id="explanation-${index}" class="layer">
      <h3>提交级特征解释</h3>
      ${supported.length > 1 ? `<label>解释方法 <select class="method-select" data-commit="${escape(commit.commitId)}">${methodOptions}</select></label>` : ''}
      ${supported.map(item => explanationBlock(item, report.methodDirectory)).join('')}
    </section>` : ''}
    <section id="lines-${index}" class="layer">
      <h3>行级证据</h3>
      ${line.status === 'available'
        ? `${lineMeta(line)}
          ${bars(line.contributions, 'logit')}
          <ol class="line-research">${line.lines.map(item => `<li>
            <button type="button" class="link candidate-open" data-path="${escape(item.path)}" data-line="${item.line}">
              ${escape(item.path)}:${item.line}
            </button>
            <code>${item.score.toFixed(6)}</code>
            <p>${escape(item.text)}</p>
            <div class="actions"><button type="button" class="candidate-ai" data-ai-fix="true" data-ai-path="${escape(item.path)}" data-ai-line="${item.line}">AI 修复建议</button></div>
          </li>`).join('')}</ol>
          ${line.caveats.length ? `<ul class="caveats">${line.caveats.map(item => `<li>${escape(item)}</li>`).join('')}</ul>` : ''}`
        : `<p class="muted">行级证据不可用：${escape(describeLineEvidenceUnavailable(line.reason))}</p>`}
    </section>
    <section id="rules-${index}" class="layer">
      <h3>规则候选</h3>
      ${commitCandidates.length
        ? `<p class="boundary">规则建议来自静态模板；当前没有独立的修复结果预测模型，建议不表示修复会成功。</p>
           <ul>${commitCandidates.map(candidateBlock).join('')}</ul>`
        : `<div class="empty-note">
             <p>本次提交未命中静态规则。</p>
             ${line.status !== 'available' ? `<p class="muted">行级证据不可用原因：${escape(describeLineEvidenceUnavailable(line.reason))}</p>` : ''}
             <details><summary>未命中说明与未覆盖文件</summary>
               <p class="muted">${escape(emptyText)}</p>
               <p class="muted">${escape(candidateEmptyExplanation(report, commit))}</p>
             </details>
             <div class="actions">
               <a href="#prediction-summary">查看预测说明</a>
               <button type="button" data-command="selectModel">选择模型</button>
             </div>
           </div>`}
    </section>
  </article>`
}

// aiPanel 渲染“AI 辅助”卡片（HTML 模板字符串，内部不插注释）：
// - 顶部：密钥状态徽章（已保存/未配置/未检查）、设置/更换/清除密钥按钮、
//   “AI 缺陷说明”按钮和“AI 修复建议”按钮（data-command / data-ai-fix-current 由页面脚本转成消息）；
// - body 按状态显示：loading 显示调用中与目标；ready 显示来源标签、安全渲染的 Markdown、
//   边界声明和复制按钮；error 显示错误信息与目标；unconfigured 提示先配置密钥；idle 不显示内容。
// 参数 ai 未提供时使用 EMPTY_AI_STATE 默认值。
function aiPanel(ai?: WorkbenchAiState): string {
  const state = ai ?? EMPTY_AI_STATE
  const model = state.model || DEEPSEEK_DEFAULT_MODEL
  const label = aiResultLabel(model)
  const configured = state.keyConfigured === true
  const keyBadge = state.keyConfigured === null
    ? '<span class="badge">密钥：未检查</span>'
    : configured ? '<span class="badge">密钥：已保存</span>' : '<span class="badge warn">密钥：未配置</span>'
  let body = ''
  // 根据 AI 状态选择要展示的状态区文本。
  if (state.status === 'loading') {
    body = `<p class="ai-loading" role="status">正在调用 DeepSeek 生成${escape(state.title || ' AI 内容')}…</p>`
      + `${state.target ? `<p class="source">目标：${escape(state.target)}</p>` : ''}`
  } else if (state.status === 'ready') {
    const fix = state.kind === 'fix'
    const boundary = fix
      ? 'AI 建议未验证，不表示已修复或已通过测试；不会自动修改文件。'
      : 'AI 内容未验证，不替代模型分数与人工判断；不会修改源码、分数或草稿。'
    body = `<div class="ai-result">
      <p class="ai-label"><strong>${escape(label)}</strong>${state.target ? ` · ${escape(state.target)}` : ''}</p>
      <div class="ai-markdown" tabindex="0">${renderSafeMarkdown(state.content)}</div>
      <p class="boundary">${escape(boundary)}</p>
      <div class="actions"><button type="button" class="ai-copy" data-copy-ai="true">${fix ? '复制建议' : '复制内容'}</button></div>
    </div>`
  } else if (state.status === 'error') {
    body = `<p class="unavailable" role="alert">${escape(state.error || 'AI 调用失败，未生成内容。')}</p>`
      + `${state.target ? `<p class="source">目标：${escape(state.target)}</p>` : ''}`
  } else if (state.status === 'unconfigured') {
    body = '<p class="unavailable" role="alert">填写 DeepSeek API Key 后可生成 AI 缺陷说明与修复建议。</p>'
  }
  // 根据密钥是否已保存决定显示“设置密钥”还是“更换/清除密钥”按钮。
  const keyButtons = configured
    ? '<button type="button" class="ai-key-change" data-command="setDeepSeekKey">更换密钥</button>'
      + '<button type="button" class="ai-key-clear" data-command="clearDeepSeekKey">清除密钥</button>'
    : '<button type="button" class="ai-key-set" data-command="setDeepSeekKey">设置 DeepSeek 密钥</button>'
  return `<section class="card ai-panel" id="ai-panel" aria-label="AI 辅助">
    <div class="ai-head">
      <div class="ai-title"><h2>AI 辅助</h2>${keyBadge}</div>
      <div class="actions">
        ${keyButtons}
        <button type="button" class="ai-explain" data-command="aiExplain">AI 缺陷说明</button>
        <button type="button" class="candidate-ai" data-ai-fix-current="true">AI 修复建议</button>
      </div>
    </div>
    ${body}
  </section>`
}

// localModeSection 渲染“本机只读 PR 模式”卡片，仅用户显式启用（local.enabled）时输出：
// “读取本机 PR”按钮带 data-command="loadPullRequests"，由页面脚本转成同名扩展消息；
// 状态说明只渲染一次（error 时用 role="alert"），并列出已保存 PR 与当前选中快照的文件/分析/diff 摘要。
function localModeSection(local?: WorkbenchLocalState): string {
  if (!local?.enabled) return ''
  const message = local.message ?? ''
  const statusLine = local.status === 'error'
    ? `<p class="unavailable" role="alert">${escape(message)}</p>`
    : message ? `<p class="boundary">${escape(message)}</p>` : ''
  return `<section class="card local-mode">
    <div class="hero"><div><p class="eyebrow">本地只读 PR 模式</p><h2>显式启用</h2></div>
      <button type="button" id="load-prs" data-command="loadPullRequests">读取本机 PR</button></div>
    ${statusLine}
    ${local.pullRequests.length ? `<ul class="pr-list">${local.pullRequests.map(pr => `<li>
      <button type="button" class="link pr-open" data-snapshot="${escape(pr.snapshotId)}">#${pr.number} ${escape(pr.title)}</button>
      <span class="badge">${escape(pr.remoteState)}</span>
      <code>${escape(pr.headSha.slice(0, 12))}</code>
    </li>`).join('')}</ul>` : ''}
    ${local.selected ? `<details open><summary>${escape(local.selected.title)} 文件与摘要</summary>
      <p>文件：${local.selected.files.map(escape).join('、') || '没有保存文件列表'}</p>
      <p>分析：${local.selected.analyses.map(escape).join('、') || '没有可用分析'}</p>
      ${local.selected.diffs.length ? `<details><summary>Diff 摘要</summary><pre>${local.selected.diffs.map(escape).join('\n\n')}</pre></details>` : ''}
    </details>` : ''}
  </section>`
}

// renderWorkbench 是整个工作台的渲染入口，返回完整 HTML 文档字符串（含内联 CSS 与页面脚本）：
// 参数：
//   report   - 已解析的报告或 null（无报告时渲染空状态与导入/检查/选模型/设密钥入口）；
//   identity - 报告身份核对结果（match/dirty/stale/unknown），非 match 时显示状态提示；
//   nonce    - 本次渲染随机生成的 CSP nonce（extension.ts 用 randomBytes(18) 生成），
//              内联 <style>/<script> 必须带相同 nonce 才能在严格 CSP 下执行；
//   local    - 本机只读 PR 模式状态（可空），enabled 时显示 PR 列表与已选快照详情；
//   ai       - AI 面板状态（可空），non-idle 时在空状态页也展示之前的结果或错误。
// 结构：空状态页 or 报告页（hero 标题、身份提示、预测说明卡片、行级排序摘要、AI 面板、
// 本机只读区、方法目录折叠区、提交列表、限制折叠区）；页面脚本只负责把用户点击转成
// postMessage 消息（含命令白名单校验）以及多方法切换，不直接修改数据。
/** 渲染仅含数据的 HTML；所有报告字段在插入前都会转义。 */
export function renderWorkbench(
  report: CommitAnalysisReport | null,
  identity: IdentityResult | null,
  nonce: string,
  local?: WorkbenchLocalState,
  ai?: WorkbenchAiState,
): string {
  // 空状态页也保留上一次 AI 结果/错误（只要不是 idle），方便用户回看。
  const emptyAi = ai && ai.status !== 'idle' ? aiPanel(ai) : ''
  // 本机只读入口在空报告页与报告页共用同一份渲染结果，每页只出现一次。
  const localMode = localModeSection(local)
  // 顶部“设置/更换密钥”按钮根据密钥是否已确认配置显示不同文案。
  const aiConfigured = ai?.keyConfigured === true
  const keyButton = aiConfigured
    ? '<button type="button" data-command="setDeepSeekKey">更换密钥</button>'
    : '<button type="button" data-command="setDeepSeekKey">设置 DeepSeek 密钥</button>'
  // 身份不是 match 时显示的提示：dirty 说明工作区有未提交改动，其它状态直接展示 identity 文案。
  const identityNotice = identity && identity.state !== 'match'
    ? (identity.state === 'dirty'
      ? '工作区有未提交改动；改动文件不跳到报告行号。'
      : identity.message)
    : ''
  // body 是页面主体 HTML：无报告时是空状态入口，有报告时是完整审查工作台。
  const body = !report ? `<main class="empty" id="main">
    <h1>JIT 审查工作台</h1>
    <p role="status">尚未导入报告。提交代码后会自动分析最近一次提交。</p>
    <div class="actions">
      <button type="button" data-command="checkHead">检查最近一次提交</button>
      <button type="button" data-command="importReport">导入提交分析报告</button>
      <button type="button" data-command="selectModel">选择模型</button>
      ${keyButton}
    </div>
    <details class="card help-details"><summary>使用说明</summary>
      <p>本地提交检查当前支持表格模型与 JITLine 语义模型；其他语义模型以模型列表里实际可选项为准。</p>
      <p>${escape(SEMANTIC_MODEL_NOTE)}</p>
    </details>
    ${emptyAi}
    ${localMode}
  </main>` : `<main id="main">
    <header class="hero">
      <div><h1>JIT 审查工作台</h1>
        <p>${escape(report.repository.headSha.slice(0, 12))} · ${report.coverage.commitsScored}/${report.coverage.commitsTotal} 个提交已评分</p></div>
      <div class="actions">
        <button type="button" data-command="checkHead">重新检查</button>
        <button type="button" data-command="selectModel">选择模型</button>
        <button type="button" data-command="importReport">导入报告</button>
        <button type="button" data-command="refresh">重新核对</button>
      </div>
    </header>
    ${identityNotice ? `<p class="status ${escape(identity?.state ?? 'unknown')}" role="status">${escape(identityNotice)}</p>` : ''}
    ${predictionSummaryCard(report)}
    ${report.lineRanking ? `<section class="card" id="line-ranking"><h2>行级排序</h2><p class="muted">${escape(report.lineRanking.model.name)} · 研究排序：${report.lineRanking.population.scoredLines} 行 · 前 10% ${report.lineRanking.population.top} · 10–30% ${report.lineRanking.population.elevated} · 其余已评分 ${report.lineRanking.population.baseline}</p></section>` : ''}
    ${aiPanel(ai)}
    ${localMode}
    <details class="card method-details"><summary>方法目录（${report.methodDirectory.length}）</summary>
      <p class="boundary">不同单位和基线分别展示；系统不自动选取“最佳解释”。</p>
      <ul>${report.methodDirectory.map(item => `<li><strong>${escape(item.name)}</strong>
        <span class="badge">${escape(unitLabel(item.unit))}</span> <span>${escape(item.cost)}</span>
        <p>${escape(item.limitations.join('；'))}</p></li>`).join('') || '<li class="muted">报告没有保存方法目录。</li>'}</ul>
    </details>
    <section class="commits">${report.commits.map((item, index) => commitBlock(item, index, report)).join('')}</section>
    <details class="card"><summary>限制（${report.limitations.length}）</summary><ul>${report.limitations.map(item => `<li>${escape(item)}</li>`).join('')}</ul></details>
  </main>`
  // 下面输出完整 HTML 文档：CSP 只允许带 nonce 的内联样式/脚本和 data: 图片；
  // 页面脚本只通过 vscode.postMessage 发送白名单命令，多方法下拉框只切换面板 hidden 状态。
  return `<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; img-src data:;">
    <style nonce="${nonce}">
      :root { color-scheme: light dark; }
      * { box-sizing: border-box; }
      html, body { max-width: 100%; overflow-x: hidden; }
      body { margin: 0; padding: 14px; color: var(--vscode-foreground); background: var(--vscode-sideBar-background); font: 13px/1.55 var(--vscode-font-family); }
      h1 { font-size: 1.35rem; margin: .2rem 0; } h2 { font-size: 1rem; } h3 { font-size: .9rem; }
      p, li, dd { overflow-wrap: anywhere; } code { font-family: var(--vscode-editor-font-family); word-break: break-all; }
      pre { white-space: pre-wrap; overflow-wrap: anywhere; max-width: 100%; }
      button, select { font: inherit; color: var(--vscode-button-foreground); background: var(--vscode-button-background); border: 1px solid transparent; border-radius: 3px; padding: 5px 9px; }
      button:hover { background: var(--vscode-button-hoverBackground); } button:focus-visible, select:focus-visible, a:focus-visible { outline: 2px solid var(--vscode-focusBorder); outline-offset: 2px; }
      select { color: var(--vscode-dropdown-foreground); background: var(--vscode-dropdown-background); border-color: var(--vscode-dropdown-border); }
      .hero, .commit > header, .grid { display: flex; gap: 12px; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; }
      .actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0; }
      .prediction-card { border-left: 3px solid var(--vscode-textLink-foreground); }
      .ai-panel { border-left: 3px solid var(--vscode-charts-purple, var(--vscode-textLink-foreground)); }
      .ai-head { display: flex; gap: 8px; justify-content: space-between; align-items: center; flex-wrap: wrap; }
      .ai-title { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
      .ai-head .actions { margin: 0; }
      .badge.warn { border-color: var(--vscode-notificationsWarningIcon-foreground); color: var(--vscode-notificationsWarningIcon-foreground); }
      details.card > summary { cursor: pointer; font-weight: 600; }
      details.card[open] > summary { margin-bottom: 8px; }
      .ai-key, .ai-loading { color: var(--vscode-descriptionForeground); }
      .ai-label { margin: 6px 0; }
      .ai-output { white-space: pre-wrap; overflow-wrap: anywhere; max-width: 100%; max-height: 480px; overflow: auto; margin: 6px 0; padding: 8px; background: var(--vscode-textBlockQuote-background); border-radius: 4px; }
      .ai-markdown { overflow-wrap: anywhere; max-height: 520px; overflow: auto; padding: 8px 10px; background: var(--vscode-textBlockQuote-background); border-radius: 4px; }
      .ai-markdown h2 { margin: 8px 0 4px; font-size: 1rem; } .ai-markdown h3, .ai-markdown h4 { margin: 8px 0 4px; font-size: .92rem; }
      .ai-markdown p { margin: 6px 0; } .ai-markdown ul, .ai-markdown ol { margin: 4px 0; padding-left: 20px; }
      .ai-markdown code { padding: 0 3px; border-radius: 3px; background: var(--vscode-textCodeBlock-background); }
      .ai-markdown pre { margin: 6px 0; padding: 8px; border-radius: 4px; background: var(--vscode-textCodeBlock-background); overflow: auto; }
      .commit-files { list-style: none; padding: 0; margin: 6px 0; display: grid; gap: 4px; }
      .commit-files li { display: flex; gap: 8px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
      .file-open { color: var(--vscode-textLink-foreground); background: none; border: 0; padding: 0; text-align: left; text-decoration: underline; overflow-wrap: anywhere; }
      .file-meta { display: inline-flex; gap: 4px; align-items: center; flex-wrap: wrap; }
      .candidate-ai, .ai-copy { color: var(--vscode-button-secondaryForeground); background: var(--vscode-button-secondaryBackground); }
      .candidate-ai:hover, .ai-copy:hover { background: var(--vscode-button-secondaryHoverBackground); }
      .line-research .actions { margin: 4px 0 0; }
      .prediction-meta { margin: 6px 0; } .prediction-method { padding: 6px 0; border-top: 1px solid var(--vscode-widget-border); }
      .top-items { font-variant-numeric: tabular-nums; }
      .button-link { display: inline-block; color: var(--vscode-button-foreground); background: var(--vscode-button-background); border-radius: 3px; padding: 5px 9px; text-decoration: none; }
      .button-link:hover { background: var(--vscode-button-hoverBackground); }
      .suggestion .actions { margin: 6px 0 0; }
      .suggestion .candidate-copy { color: var(--vscode-button-secondaryForeground); background: var(--vscode-button-secondaryBackground); }
      .suggestion .candidate-copy:hover { background: var(--vscode-button-secondaryHoverBackground); }
      .quick-steps { padding-left: 18px; } .quick-steps li { margin: 6px 0; }
      .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); margin: 12px 0; }
      .card, .commit { min-width: 0; border: 1px solid var(--vscode-widget-border); border-radius: 6px; padding: 11px; margin: 10px 0; background: var(--vscode-editorWidget-background); }
      .eyebrow, .muted { color: var(--vscode-descriptionForeground); } .eyebrow { text-transform: uppercase; letter-spacing: .08em; font-size: .72rem; }
      .status { border-left: 3px solid var(--vscode-notificationsInfoIcon-foreground); padding: 4px 8px; font-size: 11px; background: var(--vscode-notifications-background); }
      .status.dirty, .status.stale { border-color: var(--vscode-notificationsWarningIcon-foreground); }
      .empty-note { display: grid; gap: 4px; color: var(--vscode-descriptionForeground); }
      .empty-note p { margin: 0; }
      .empty-note .actions { margin: 4px 0 0; }
      .badge { font-size: .72rem; border: 1px solid var(--vscode-widget-border); border-radius: 99px; padding: 1px 6px; white-space: normal; }
      .risk { font-weight: 600; font-variant-numeric: tabular-nums; }
      nav a { color: var(--vscode-textLink-foreground); margin-right: 10px; }
      .layer { margin-top: 10px; padding-top: 8px; border-top: 1px solid var(--vscode-widget-border); }
      .bars { list-style: none; padding: 0; display: grid; gap: 5px; }
      .bars li { display: grid; grid-template-columns: minmax(72px, 34%) minmax(80px, 1fr) minmax(78px, auto); gap: 6px; align-items: center; }
      .track { position: relative; height: 8px; background: var(--vscode-progressBar-background); border-radius: 2px; overflow: hidden; }
      .track i { position: absolute; inset-block: 0; } .track .axis { left: 50%; width: 1px; background: var(--vscode-foreground); opacity: .4; }
      .track .positive { background: var(--vscode-charts-red); } .track .negative { background: var(--vscode-charts-blue); }
      table { width: 100%; border-collapse: collapse; } th, td { text-align: left; padding: 4px; border-bottom: 1px solid var(--vscode-widget-border); vertical-align: top; }
      dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 3px 8px; } dt { color: var(--vscode-descriptionForeground); } dd { margin: 0; }
      .line-meta { margin: 8px 0; padding: 8px; border: 1px solid var(--vscode-widget-border); border-radius: 4px; }
      .source, .caveats { color: var(--vscode-descriptionForeground); font-size: .86rem; }
      .caveats { padding-left: 18px; }
      .boundary, .unavailable { border-left: 3px solid var(--vscode-notificationsWarningIcon-foreground); padding-left: 8px; color: var(--vscode-descriptionForeground); }
      .candidate-open { color: var(--vscode-textLink-foreground); background: none; border: 0; padding: 0; text-align: left; text-decoration: underline; }
      .suggestion { margin-top: 6px; padding: 7px; background: var(--vscode-textBlockQuote-background); }
      .evidence[hidden] { display: none !important; }
      @media (max-width: 420px) { body { padding: 8px; } .bars li { grid-template-columns: minmax(60px, 38%) minmax(60px, 1fr); } .bars code { grid-column: 2; } }
      @media (prefers-reduced-motion: reduce) { *, *::before, *::after { scroll-behavior: auto !important; transition: none !important; animation: none !important; } }
    </style></head><body>${body}
    <script nonce="${nonce}">
      const vscode = acquireVsCodeApi();
      document.addEventListener('click', event => {
        const fileOpen = event.target.closest('[data-open-file]');
        if (fileOpen) {
          if (fileOpen.dataset.path && fileOpen.dataset.commitId) {
            vscode.postMessage({ type: 'openFileDiff', path: fileOpen.dataset.path, commitId: fileOpen.dataset.commitId });
          }
          return;
        }
        const copy = event.target.closest('[data-copy-suggestion]');
        if (copy) {
          const line = Number(copy.dataset.line);
          if (Number.isSafeInteger(line) && line > 0) {
            vscode.postMessage({ type: 'copySuggestion', path: copy.dataset.path, line, ruleId: copy.dataset.ruleId });
          }
          return;
        }
        const copyAi = event.target.closest('[data-copy-ai]');
        if (copyAi) {
          vscode.postMessage({ type: 'copyAiResult' });
          return;
        }
        const aiFix = event.target.closest('[data-ai-fix]');
        if (aiFix) {
          const line = Number(aiFix.dataset.aiLine);
          if (Number.isSafeInteger(line) && line > 0 && aiFix.dataset.aiPath) {
            vscode.postMessage({ type: 'aiFix', path: aiFix.dataset.aiPath, line });
          }
          return;
        }
        const aiFixCurrent = event.target.closest('[data-ai-fix-current]');
        if (aiFixCurrent) {
          vscode.postMessage({ type: 'aiFix' });
          return;
        }
        const target = event.target.closest('[data-command], [data-path][data-line]');
        if (!target) return;
        if (target.dataset.command) {
          const allowed = ['importReport', 'refresh', 'selectModel', 'checkHead', 'loadPullRequests', 'aiExplain', 'setDeepSeekKey', 'clearDeepSeekKey'];
          if (allowed.includes(target.dataset.command)) vscode.postMessage({ type: target.dataset.command });
          return;
        }
        const line = Number(target.dataset.line);
        if (Number.isSafeInteger(line) && line > 0) {
          vscode.postMessage({ type: 'openCandidate', path: target.dataset.path, line });
        }
      });
      document.querySelectorAll('.pr-open').forEach(button => button.addEventListener('click', () => {
        vscode.postMessage({ type: 'selectPullRequest', snapshotId: button.dataset.snapshot });
      }));
      document.querySelectorAll('.method-select').forEach(select => {
        const update = () => {
          const commit = select.closest('.commit');
          commit.querySelectorAll('[data-method-panel]').forEach(panel => {
            panel.hidden = panel.dataset.methodPanel !== select.value;
          });
        };
        select.addEventListener('change', update); update();
      });
    </script></body></html>`
}
