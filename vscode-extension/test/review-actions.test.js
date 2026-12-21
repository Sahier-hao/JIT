const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { parseReport } = require('../out/report.js')
const { renderWorkbench, EMPTY_AI_STATE } = require('../out/workbench.js')
const { suggestionClipboardText } = require('../out/review.js')
const {
  JIT_DIAGNOSTIC_SOURCES, buildCodeLensDescriptors, codeLensLabel,
  findCandidateForLocation, findSuggestionCandidate, isJitDiagnosticSource,
  normalizeRuleCode, planReviewCodeActions,
} = require('../out/reviewActions.js')

function fixtureRaw() {
  return JSON.parse(JSON.stringify(JSON.parse(fs.readFileSync(
    path.join(__dirname, '..', 'scripts', 'fixtures', 'sample-report-v2.json'), 'utf8',
  ))))
}

test('recognizes only JIT diagnostic sources and normalizes rule codes', () => {
  assert.deepEqual([...JIT_DIAGNOSTIC_SOURCES], ['JIT 可疑代码行', 'JIT 模型行级证据'])
  assert.equal(isJitDiagnosticSource('JIT 可疑代码行'), true)
  assert.equal(isJitDiagnosticSource('JIT 模型行级证据'), true)
  assert.equal(isJitDiagnosticSource('python'), false)
  assert.equal(isJitDiagnosticSource(undefined), false)
  assert.equal(normalizeRuleCode(' py-bare-except '), 'py-bare-except')
  assert.equal(normalizeRuleCode(7), '7')
  assert.equal(normalizeRuleCode({ value: 'py-eval-exec', target: {} }), 'py-eval-exec')
  assert.equal(normalizeRuleCode(''), undefined)
  assert.equal(normalizeRuleCode(null), undefined)
  assert.equal(normalizeRuleCode({}), undefined)
})

test('builds at most one CodeLens per line with evidence priority and text matching', () => {
  const report = parseReport(fixtureRaw())
  const lines = ['def handler():', 'try:', 'except:', '    pass']
  const lenses = buildCodeLensDescriptors(report, 'src/app.py', lines)
  assert.deepEqual(lenses.map(item => item.line), [2, 3])
  assert.deepEqual(lenses.map(item => item.kind), ['line-evidence', 'line-evidence'])
  assert.equal(lenses[0].label, 'JIT 行级分 0.2841 · AI 修复建议')
  assert.equal(lenses[1].label, 'JIT 行级分 0.7312 · AI 修复建议')
  assert.equal(lenses[1].score, 0.7312)
  assert.equal(new Set(lenses.map(item => item.line)).size, lenses.length)
  assert.equal(codeLensLabel('line-evidence', { score: 0.0123 }), 'JIT 行级分 0.0123 · AI 修复建议')

  const changedLines = ['def handler():', 'try:', 'except Exception:', '    pass']
  const changed = buildCodeLensDescriptors(report, 'src/app.py', changedLines)
  assert.deepEqual(changed.map(item => [item.line, item.kind]), [
    [2, 'line-evidence'],
    [3, 'rule'],
  ])
  assert.equal(changed[1].label, 'JIT 规则 py-bare-except · AI 修复建议')
  assert.equal(changed[1].ruleId, 'py-bare-except')

  const noEvidence = fixtureRaw()
  noEvidence.commits[0].lineEvidence.lines = []
  const ruleOnly = parseReport(noEvidence)
  const ruleLenses = buildCodeLensDescriptors(ruleOnly, 'src/app.py', lines)
  assert.equal(ruleLenses.length, 1)
  assert.equal(ruleLenses[0].line, 3)
  assert.equal(ruleLenses[0].kind, 'rule')
  assert.equal(ruleLenses[0].label, 'JIT 规则 py-bare-except · AI 修复建议')

  assert.deepEqual(buildCodeLensDescriptors(ruleOnly, 'src/app.py', ['def handler():']), [])
  assert.deepEqual(buildCodeLensDescriptors(report, 'src/other.py', lines), [])
  const txt = fixtureRaw()
  txt.commits[0].lineEvidence.lines = []
  txt.candidates[0].path = 'notes.txt'
  assert.deepEqual(
    buildCodeLensDescriptors(parseReport(txt), 'notes.txt', ['', '', 'except:']),
    [],
  )
})

test('finds suggestion candidates by path, line and rule code without inventing suggestions', () => {
  const report = parseReport(fixtureRaw())
  const candidate = findCandidateForLocation(report, 'src\\app.py', 3, 'py-bare-except')
  assert.ok(candidate)
  assert.equal(findCandidateForLocation(report, 'src/app.py', 3, 'other-rule'), null)
  assert.equal(findCandidateForLocation(report, 'src/app.py', 4), null)
  const suggestion = findSuggestionCandidate(report, 'src/app.py', 3, 'py-bare-except')
  assert.ok(suggestion)
  assert.match(suggestionClipboardText(suggestion), /src\/app\.py:3/)

  const raw = fixtureRaw()
  raw.candidates[0].suggestion = null
  const noSuggestion = parseReport(raw)
  assert.ok(findCandidateForLocation(noSuggestion, 'src/app.py', 3, 'py-bare-except'))
  assert.equal(findSuggestionCandidate(noSuggestion, 'src/app.py', 3, 'py-bare-except'), null)
})

test('plans quick fixes only for matching reports and valid JIT diagnostics', () => {
  const report = parseReport(fixtureRaw())
  const diagnostic = { source: 'JIT 可疑代码行', code: 'py-bare-except', line: 3 }
  for (const state of ['match', 'dirty']) {
    const plans = planReviewCodeActions(report, state, 'src/app.py', [diagnostic])
    assert.deepEqual(plans.map(item => item.kind), ['aiFix', 'copySuggestion', 'showExplanation'])
    assert.deepEqual(plans.map(item => item.title), [
      'JIT: 用 AI 生成修复建议',
      'JIT: 复制修复建议',
      'JIT: 查看预测说明',
    ])
    assert.deepEqual(plans[0], {
      kind: 'aiFix', title: 'JIT: 用 AI 生成修复建议', path: 'src/app.py', line: 3,
    })
    assert.deepEqual(plans[1], {
      kind: 'copySuggestion', title: 'JIT: 复制修复建议', path: 'src/app.py', line: 3,
      ruleId: 'py-bare-except',
    })
  }
  for (const state of ['stale', 'unknown', null, undefined]) {
    assert.deepEqual(planReviewCodeActions(report, state, 'src/app.py', [diagnostic]), [])
  }
  assert.deepEqual(planReviewCodeActions(null, 'match', 'src/app.py', [diagnostic]), [])
  assert.deepEqual(planReviewCodeActions(report, 'match', 'src/app.py', [
    { source: 'python', code: 'py-bare-except', line: 3 },
    { source: undefined, line: 3 },
  ]), [])
  assert.deepEqual(
    planReviewCodeActions(report, 'match', 'notes.txt', [diagnostic]),
    [],
  )

  assert.deepEqual(
    planReviewCodeActions(report, 'match', 'src/app.py', [
      { source: 'JIT 可疑代码行', code: 'other-rule', line: 3 },
    ]).map(item => item.kind),
    ['aiFix', 'showExplanation'],
  )
  assert.deepEqual(
    planReviewCodeActions(report, 'match', 'src/app.py', [
      { source: 'JIT 模型行级证据', code: { value: 'model-id' }, line: 3 },
    ]).map(item => item.kind),
    ['aiFix', 'showExplanation'],
  )
  assert.equal(planReviewCodeActions(report, 'match', 'src/app.py', [
    { source: 'JIT 可疑代码行', code: { value: 'py-bare-except' }, line: 3 },
  ]).some(item => item.kind === 'copySuggestion'), true)

  const deduped = planReviewCodeActions(report, 'match', 'src/app.py', [
    { source: 'JIT 可疑代码行', code: 'py-bare-except', line: 3 },
    { source: 'JIT 模型行级证据', code: { value: 'py-bare-except' }, line: 3 },
  ])
  assert.deepEqual(deduped.map(item => item.kind), ['aiFix', 'copySuggestion', 'showExplanation'])

  const raw = fixtureRaw()
  raw.candidates[0].suggestion = null
  assert.deepEqual(
    planReviewCodeActions(parseReport(raw), 'match', 'src/app.py', [diagnostic])
      .map(item => item.kind),
    ['aiFix', 'showExplanation'],
  )
})

test('package contributes editor context AI fix, CodeLens setting and 0.8.4 version', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'package.json'), 'utf8'))
  assert.equal(pkg.version, '0.8.4')
  assert.ok(pkg.activationEvents.includes('onCommand:jitReport.aiFix'))
  const command = pkg.contributes.commands.find(item => item.command === 'jitReport.aiFix')
  assert.ok(command)
  assert.equal(command.title, 'JIT: AI 生成修复建议')
  const menu = pkg.contributes.menus['editor/context'].find(item => item.command === 'jitReport.aiFix')
  assert.ok(menu)
  assert.match(menu.when, /editorHasSelection/)
  assert.ok(['navigation', '1_modification'].includes(menu.group))
  const setting = pkg.contributes.configuration.properties['jitCommitAnalysis.showCodeLens']
  assert.equal(setting.type, 'boolean')
  assert.equal(setting.default, true)
})

test('workbench shows prior AI result or failure even without a report, without inventing one', () => {
  assert.doesNotMatch(renderWorkbench(null, null, 'n1', undefined, EMPTY_AI_STATE), /id="ai-panel"/)

  const ready = {
    ...EMPTY_AI_STATE, kind: 'fix', status: 'ready', title: 'AI 修复建议',
    target: 'src/app.py:3', model: 'deepseek-chat', content: '建议内容', keyConfigured: true,
  }
  const emptyReady = renderWorkbench(null, null, 'n2', undefined, ready)
  assert.match(emptyReady, /id="ai-panel"/)
  assert.match(emptyReady, /建议内容/)
  assert.match(emptyReady, /复制建议/)
  assert.match(emptyReady, /data-command="aiExplain"/)

  const failed = {
    ...EMPTY_AI_STATE, kind: 'explain', status: 'error', title: 'AI 缺陷说明',
    target: '提交 abc', model: 'deepseek-chat', error: 'AI 调用失败', keyConfigured: true,
  }
  const emptyFailed = renderWorkbench(null, null, 'n3', undefined, failed)
  assert.match(emptyFailed, /id="ai-panel"/)
  assert.match(emptyFailed, /AI 调用失败/)
  assert.match(emptyFailed, /data-command="aiExplain"/)

  const withReport = renderWorkbench(parseReport(fixtureRaw()), null, 'n4', undefined, ready)
  assert.match(withReport, /id="ai-panel"/)
  assert.match(withReport, /建议内容/)
  assert.match(withReport, /复制建议/)
})

test('renders AI markdown safely without executing html', () => {
  const { renderSafeMarkdown } = require('../out/review.js')
  const html = renderSafeMarkdown('## 缺陷风险说明\n\n- **未校准**分数\n- 行级 `score`\n\n```js\n<script>alert(1)</script>\n```')
  assert.match(html, /<h2>缺陷风险说明<\/h2>/)
  assert.match(html, /<strong>未校准<\/strong>/)
  assert.match(html, /<code>score<\/code>/)
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)
  assert.ok(!html.includes('<script>'))
})

test('workbench lists changed files with diff action and renders AI markdown', () => {
  const report = parseReport(fixtureRaw())
  const html = renderWorkbench(report, { state: 'match', message: 'ok' }, 'n',
    { enabled: false, status: 'off', message: '关闭', pullRequests: [], selected: null },
    { ...EMPTY_AI_STATE, kind: 'explain', status: 'ready', title: 'AI 缺陷说明', model: 'deepseek-chat',
      content: '## 缺陷风险说明\n\n- **不是缺陷概率**', keyConfigured: true })
  assert.match(html, /改动文件/)
  assert.match(html, /data-open-file="true"/)
  assert.match(html, /data-path="src\/app\.py"/)
  assert.match(html, /data-commit-id="/)
  assert.match(html, /<h2>缺陷风险说明<\/h2>/)
  assert.match(html, /<strong>不是缺陷概率<\/strong>/)
  assert.ok(!html.includes('## 缺陷风险说明'))
})
