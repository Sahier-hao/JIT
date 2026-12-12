import type {
  AnalysisCandidate, AnalysisExplanation, AnalysisExplanationItem, AnalysisLineEvidence,
  AnalysisLineRanking, AnalysisLineRankingLine, AnalysisMethod, CommitAnalysisReport, IdentityResult,
} from './report'

export function lineRankingHoverText(ranking: AnalysisLineRanking, line: AnalysisLineRankingLine): string {
  const tiers = {
    top: `前 ${ranking.rule.topPercent}%`,
    elevated: `${ranking.rule.topPercent}–${ranking.rule.elevatedPercent}%`,
    baseline: '其余已评分',
  }
  return `${ranking.model.name} · ${tiers[line.tier]} · PR 第 ${line.rank} / ${ranking.population.scoredLines} 位。研究排序仅反映本次固定 PR 的行级相对位置。`
}

export interface WorkbenchCandidateAction {
  type: 'openCandidate'
  path: string
  line: number
}

export type WorkbenchMessage = WorkbenchCandidateAction | {
  type: 'selectModel' | 'importReport' | 'checkHead' | 'refresh' | 'loadPullRequests'
} | {
  type: 'selectPullRequest'
  snapshotId: string
}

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

function escape(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function unitLabel(unit: string | null): string {
  if (unit === 'probability') return '概率变化'
  if (unit === 'logit') return 'log-odds'
  if (unit === 'local-weight') return '局部代理权重'
  if (unit === 'gradient') return '梯度贡献'
  return '单位未提供'
}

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

function candidateBlock(candidate: AnalysisCandidate): string {
  return `<li class="candidate">
    <button type="button" class="link candidate-open" data-path="${escape(candidate.path)}" data-line="${candidate.line}">
      ${escape(candidate.path)}:${candidate.line}
    </button>
    <span class="badge">${escape(candidate.ruleId)}</span>
    <p>${escape(candidate.message || candidate.evidence || '静态规则命中')}</p>
    <p class="source">定位来源：静态规则 ${escape(candidate.ruleVersion || candidate.ruleId)} 命中；不是行级模型分数。</p>
    ${candidate.suggestion ? `<div class="suggestion">
      <strong>${escape(candidate.suggestion.title)}</strong>
      <p>${escape(candidate.suggestion.rationale)}</p>
      <p>人工核对：${candidate.suggestion.manualChecks.map(escape).join('、')}</p>
      <p class="boundary">建议不会自动写入；不表示已修复或已通过测试。</p>
    </div>` : ''}
  </li>`
}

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

function commitBlock(
  commit: CommitAnalysisReport['commits'][number],
  index: number,
  report: CommitAnalysisReport,
): string {
  const supported = commit.explanations.filter(item => item.status === 'supported')
  const methodOptions = supported.map(item => `<option value="${escape(item.method ?? 'unknown')}">
    ${escape(report.methodDirectory.find(decl => decl.method === item.method)?.name ?? item.method)}
  </option>`).join('')
  const line = commit.lineEvidence
  return `<article class="commit" id="commit-${escape(commit.commitId)}">
    <header>
      <div><strong>${escape(commit.subject || '(no subject)')}</strong>
        <code>${escape(commit.commitId.slice(0, 12))}</code></div>
      <span class="risk">提交级预测分数 ${commit.risk.toFixed(6)}</span>
    </header>
    <p class="muted">${escape(commit.authorName)} · ${escape(commit.time)} · 不是已确认缺陷</p>
    <nav aria-label="提交分层导航"><a href="#explanation-${index}">解释</a><a href="#lines-${index}">行级证据</a><a href="#rules-${index}">规则</a></nav>
    <section id="explanation-${index}" class="layer">
      <h3>提交级特征解释</h3>
      ${supported.length > 1 ? `<label>解释方法 <select class="method-select" data-commit="${escape(commit.commitId)}">${methodOptions}</select></label>` : ''}
      ${supported.length
        ? supported.map(item => explanationBlock(item, report.methodDirectory)).join('')
        : '<p class="unavailable">该提交没有受支持的已保存解释；原风险不变。</p>'}
    </section>
    <section id="lines-${index}" class="layer">
      <h3>行级研究证据</h3>
      <p class="boundary">研究排序分（若提供）不是缺陷概率，也不与提交级或特征贡献相加。</p>
      ${line.status === 'available'
        ? `${lineMeta(line)}
          ${bars(line.contributions, 'logit')}
          <ol class="line-research">${line.lines.map(item => `<li>
            <button type="button" class="link candidate-open" data-path="${escape(item.path)}" data-line="${item.line}">
              ${escape(item.path)}:${item.line}
            </button>
            <code>${item.score.toFixed(6)}</code>
            <p>${escape(item.text)}</p>
          </li>`).join('')}</ol>
          ${line.caveats.length ? `<ul class="caveats">${line.caveats.map(item => `<li>${escape(item)}</li>`).join('')}</ul>` : ''}`
        : `<p class="unavailable">${escape(line.reason ?? '行级研究证据不可用。')}</p>`}
    </section>
    <section id="rules-${index}" class="layer">
      <h3>规则候选与人工核对</h3>
      <p class="boundary">规则建议来自静态模板；当前没有独立的修复结果预测模型，建议不表示修复会成功。</p>
      ${report.candidates.length
        ? `<ul>${report.candidates.filter(candidate => commit.filePaths.includes(candidate.path)).map(candidateBlock).join('') || '<li class="muted">该提交路径没有静态候选。</li>'}</ul>`
        : '<p class="unavailable">报告没有规则运行记录。</p>'}
    </section>
  </article>`
}

/** Render data-only HTML. All report fields are escaped before insertion. */
export function renderWorkbench(
  report: CommitAnalysisReport | null,
  identity: IdentityResult | null,
  nonce: string,
  local?: WorkbenchLocalState,
): string {
  const body = !report ? `<main class="empty" id="main">
    <h1>JIT 审查工作台</h1>
    <p role="status">尚未导入报告。选择报告后会在这里显示真实模型、提交风险、解释和候选证据。</p>
    <button type="button" data-command="importReport">导入提交分析报告</button>
  </main>` : `<main id="main">
    <header class="hero">
      <div><p class="eyebrow">${escape(report.format)}</p><h1>JIT 审查工作台</h1>
        <p>${escape(report.repository.headSha.slice(0, 12))} · ${report.coverage.commitsScored}/${report.coverage.commitsTotal} 个提交已评分</p></div>
      <button type="button" data-command="refresh">重新核对报告</button>
    </header>
    <p class="status ${escape(identity?.state ?? 'unknown')}" role="status">${escape(identity?.message ?? '尚未核对身份')}</p>
    <section class="grid">
      <article class="card model-card">
        <p class="eyebrow">当前真实模型</p>
        <h2>${escape(report.model.name ?? report.model.modelId ?? '模型未提供')}</h2>
        <code>${escape(report.model.modelId ?? '')}</code>
        <p>运行 <code>${escape(report.model.runId)}</code></p>
        <p>schema <code>${escape(report.model.featureSchema ?? '未提供')}</code></p>
        <p class="muted">模型选择只改变后续检查与解释；不会替换已保存报告中的原模型。</p>
        <button type="button" data-command="selectModel">选择模型</button>
      </article>
      <article class="card"><p class="eyebrow">证据概览</p>
        <dl><dt>提交</dt><dd>${report.commits.length}</dd><dt>规则候选</dt><dd>${report.candidates.length}</dd>
        <dt>解释状态</dt><dd>${escape(report.explanationsStatus ?? report.commits.some(item => item.explanations.length) ? 'supported' : 'not-supported')}</dd>
        ${report.lineRanking ? `<dt>行级排序</dt><dd>${report.lineRanking.population.scoredLines} 行 · 前 10% ${report.lineRanking.population.top} · 10–30% ${report.lineRanking.population.elevated} · 其余 ${report.lineRanking.population.baseline}（研究排序）</dd>` : ''}
        </dl>
      </article>
    </section>
    <section class="card local-mode">
      <div class="hero"><div><p class="eyebrow">本地只读 PR 模式</p>
        <h2>${local?.enabled ? '显式启用' : '默认关闭'}</h2></div>
        ${local?.enabled ? '<button type="button" id="load-prs">读取本机 PR</button>' : ''}</div>
      <p class="boundary">${escape(local?.message ?? '本机服务模式未启用；不会发起网络请求。')}</p>
      ${local?.status === 'error' ? `<p class="unavailable" role="alert">${escape(local.message)}</p>` : ''}
      ${local?.pullRequests.length ? `<ul class="pr-list">${local.pullRequests.map(pr => `<li>
        <button type="button" class="link pr-open" data-snapshot="${escape(pr.snapshotId)}">#${pr.number} ${escape(pr.title)}</button>
        <span class="badge">${escape(pr.remoteState)}</span>
        <code>${escape(pr.headSha.slice(0, 12))}</code>
      </li>`).join('')}</ul>` : ''}
      ${local?.selected ? `<details open><summary>${escape(local.selected.title)} 文件与摘要</summary>
        <p>文件：${local.selected.files.map(escape).join('、') || '没有保存文件列表'}</p>
        <p>分析：${local.selected.analyses.map(escape).join('、') || '没有可用分析'}</p>
        ${local.selected.diffs.length ? `<details><summary>Diff 摘要</summary><pre>${local.selected.diffs.map(escape).join('\n\n')}</pre></details>` : ''}
        <p class="boundary">首版只读；不提供草稿、评论、同步、改码或合并操作。</p>
      </details>` : ''}
    </section>
    <section class="methods card">
      <h2>方法目录</h2>
      <p class="boundary">不同单位和基线分别展示；系统不自动选取“最佳解释”。</p>
      <ul>${report.methodDirectory.map(item => `<li><strong>${escape(item.name)}</strong>
        <span class="badge">${escape(unitLabel(item.unit))}</span> <span>${escape(item.cost)}</span>
        <p>${escape(item.limitations.join('；'))}</p></li>`).join('') || '<li class="muted">报告没有保存方法目录。</li>'}</ul>
    </section>
    <section class="commits">${report.commits.map((item, index) => commitBlock(item, index, report)).join('')}</section>
    <section class="card"><h2>限制</h2><ul>${report.limitations.map(item => `<li>${escape(item)}</li>`).join('')}</ul></section>
  </main>`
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
      .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); margin: 12px 0; }
      .card, .commit { min-width: 0; border: 1px solid var(--vscode-widget-border); border-radius: 6px; padding: 11px; margin: 10px 0; background: var(--vscode-editorWidget-background); }
      .eyebrow, .muted { color: var(--vscode-descriptionForeground); } .eyebrow { text-transform: uppercase; letter-spacing: .08em; font-size: .72rem; }
      .status { border-left: 3px solid var(--vscode-notificationsInfoIcon-foreground); padding: 7px 10px; background: var(--vscode-notifications-background); }
      .status.dirty, .status.stale { border-color: var(--vscode-notificationsWarningIcon-foreground); }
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
        const target = event.target.closest('[data-command], [data-path][data-line]');
        if (!target) return;
        if (target.dataset.command) {
          const allowed = ['importReport', 'refresh', 'selectModel', 'checkHead', 'loadPullRequests'];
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
