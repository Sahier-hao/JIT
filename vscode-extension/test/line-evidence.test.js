const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { parseReport } = require('../out/report.js')
const {
  candidateEmptyExplanation, describeLineEvidenceUnavailable, describeSkippedReason,
  lineEvidenceHoverText, lineEvidenceTargets, SEMANTIC_MODEL_NOTE, suggestionClipboardText,
} = require('../out/review.js')

function fixtureRaw() {
  return JSON.parse(fs.readFileSync(
    path.join(__dirname, '..', 'scripts', 'fixtures', 'sample-report-v2.json'), 'utf8',
  ))
}

function clone(value) {
  return JSON.parse(JSON.stringify(value))
}

test('line evidence targets match only identical path, line number and text', () => {
  const report = parseReport(fixtureRaw())
  const evidence = report.commits[0].lineEvidence
  const documentLines = ['def handler():', 'try:', 'except:', '    pass']
  const targets = lineEvidenceTargets(evidence, 'src/app.py', documentLines)
  assert.deepEqual(targets.map(item => item.line).sort((a, b) => a - b), [2, 3])
  const top = targets.find(item => item.line === 3)
  assert.match(top.markerText, /研究排序分 0\.731200/)
  assert.match(top.markerText, /非缺陷概率/)
  assert.match(top.hoverText, /不是缺陷概率/)
  assert.match(top.hoverText, /Python 行级研究模型/)
  assert.match(top.hoverText, /行内特征 log-odds 贡献/)
  assert.match(top.hoverText, /新增行数|text_length/)
  assert.match(top.hoverText, /限制/)

  assert.equal(lineEvidenceTargets(evidence, 'src/other.py', documentLines).length, 0)
  const changedLine = ['def handler():', 'changed()', 'except:', '    pass']
  const stillMatches = lineEvidenceTargets(evidence, 'src/app.py', changedLine)
  assert.deepEqual(stillMatches.map(item => item.line), [3])
  assert.equal(lineEvidenceTargets(evidence, 'src/app.py', ['def handler():']).length, 0)
})

test('zero research score and missing contributions are reported honestly', () => {
  const raw = clone(fixtureRaw())
  raw.commits[0].lineEvidence.contributions = []
  raw.commits[0].lineEvidence.lines = [
    { path: 'src/app.py', line: 3, text: 'except:', score: 0, contributions: [] },
  ]
  const report = parseReport(raw)
  const [target] = lineEvidenceTargets(report.commits[0].lineEvidence, 'src/app.py', ['', '', 'except:'])
  assert.ok(target)
  assert.match(target.markerText, /0\.000000/)
  assert.match(target.hoverText, /研究排序分 0\.000000/)
  assert.match(target.hoverText, /不是缺陷概率/)
  assert.match(target.hoverText, /报告未提供行内贡献项/)
  const hover = lineEvidenceHoverText(report.commits[0].lineEvidence, report.commits[0].lineEvidence.lines[0])
  assert.match(hover, /限制/)
})

test('unavailable line evidence maps technical reasons to concrete Chinese text', () => {
  assert.match(describeLineEvidenceUnavailable('unsupported-language'), /行级研究模型覆盖范围/)
  assert.match(describeLineEvidenceUnavailable('unsupported-language'), /JavaScript、TypeScript、Java/)
  assert.equal(describeLineEvidenceUnavailable('单提交多文件时不自动选择行级模型证据'),
    '单提交多文件时不自动选择行级模型证据')
  assert.match(describeLineEvidenceUnavailable('patch-candidate-limit'), /新增行数超过/)
  assert.match(describeLineEvidenceUnavailable(null), /未提供/)
  assert.match(describeSkippedReason('unsupported-language'), /静态规则覆盖范围/)
})

test('empty candidates explain unsupported files instead of pretending nothing happened', () => {
  const raw = clone(fixtureRaw())
  raw.coverage = {
    ...raw.coverage, commitsTotal: 1, commitsScored: 1, candidateFiles: 1,
    candidates: [], candidatesSkipped: [{ path: 'hello.txt', reason: 'unsupported-language' }],
  }
  raw.commits[0].filePaths = ['hello.txt']
  raw.commits[0].lineEvidence = {
    status: 'not-available', reason: 'unsupported-language', researchScore: null,
    researchScoreLabel: '研究排序分，不是缺陷概率', contributions: [], lines: [],
  }
  raw.candidates = []
  const report = parseReport(raw)
  const text = candidateEmptyExplanation(report, report.commits[0])
  assert.match(text, /本次提交未命中静态规则/)
  assert.match(text, /hello\.txt/)
  assert.match(text, /静态规则覆盖范围/)

  const scanned = clone(fixtureRaw())
  scanned.candidates = []
  scanned.coverage = { ...scanned.coverage, candidates: [], candidatesSkipped: [] }
  const scannedReport = parseReport(scanned)
  assert.match(candidateEmptyExplanation(scannedReport, scannedReport.commits[0]), /已检查 1 个文件/)

  const commitOnly = parseReport({
    format: 'jit-commit-analysis-v1', analysisId: 'a', contentSha256: 'b',
    repository: { path: 'r', baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40), commitsInRange: 1 },
    model: { modelId: 'm', name: '模型', runId: 'r', method: 'm', featureSchema: 'kamei14-git-v2' },
    coverage: { commitsTotal: 1, commitsScored: 1, candidateFiles: 0 },
    commits: [], candidates: [], limitations: [],
  })
  assert.match(candidateEmptyExplanation(commitOnly), /没有保存静态规则扫描记录/)
})

test('copies only stored suggestion text with an explicit no-auto-edit boundary', () => {
  const report = parseReport(fixtureRaw())
  const candidate = report.candidates.find(item => item.suggestion)
  const text = suggestionClipboardText(candidate)
  assert.match(text, /src\/app\.py:3/)
  assert.match(text, /指明异常类型/)
  assert.match(text, /便于保持处理边界清晰/)
  assert.match(text, /人工核对/)
  assert.match(text, /不会自动修改代码/)
  assert.equal(suggestionClipboardText({ ...candidate, suggestion: null }), null)
})

test('semantic model note tells users where semantic models actually run', () => {
  assert.match(SEMANTIC_MODEL_NOTE, /JITLine\/JIT-Fine\/JIT-Smart/)
  assert.match(SEMANTIC_MODEL_NOTE, /固定 PR 分析/)
})
