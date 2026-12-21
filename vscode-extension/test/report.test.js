const { test } = require('node:test')
const assert = require('node:assert/strict')
const { parseReport, identity, validLine } = require('../out/report.js')

function report(overrides = {}) {
  return {
    format: 'jit-commit-analysis-v1',
    analysisId: 'abc', contentSha256: 'def',
    repository: { path: 'D:/repo', baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40), commitsInRange: 1 },
    model: { modelId: 'm', name: '模型', runId: 'r', method: 'logistic-regression-l2-v1', featureSchema: 'kamei14-git-v2' },
    coverage: { commitsTotal: 1, commitsScored: 1, candidateFiles: 1, candidates: [], candidatesSkipped: [] },
    commits: [{ commitId: 'b'.repeat(40), risk: 0.42, subject: 'fix', authorName: 'a', time: 't',
      addedLines: 2, deletedLines: 1, files: 1, filePaths: ['src/app.py'] }],
    candidates: [{ side: 'head', path: 'src/app.py', line: 3, ruleId: 'py-bare-except', ruleVersion: '1',
      message: '裸 except', evidence: 'except:', suggestion: { title: '指明异常', rationale: '理由', manualChecks: ['确认'] } }],
    limitations: ['不是缺陷概率'],
    ...overrides,
  }
}

test('parses a supported report and keeps suggestion text as data', () => {
  const parsed = parseReport(report())
  assert.equal(parsed.commits.length, 1)
  assert.equal(parsed.commits[0].filePaths[0], 'src/app.py')
  assert.equal(parsed.candidates[0].suggestion.title, '指明异常')
})

test('keeps rule-coverage skipped files only when provided and safe', () => {
  const withSkipped = report({
    coverage: { commitsTotal: 1, commitsScored: 1, candidateFiles: 1,
      candidatesSkipped: [{ path: 'hello.txt', reason: 'unsupported-language' }] },
  })
  assert.deepEqual(parseReport(withSkipped).coverage.candidatesSkipped,
    [{ path: 'hello.txt', reason: 'unsupported-language' }])
  assert.equal('candidatesSkipped' in parseReport(report()).coverage, false)
  const unsafe = report({
    coverage: { commitsTotal: 1, commitsScored: 1, candidateFiles: 1,
      candidatesSkipped: [{ path: '/abs/path.py', reason: 'unsupported-language' }] },
  })
  assert.equal(parseReport(unsafe).coverage.candidatesSkipped, undefined)
})

test('rejects wrong format and missing identity', () => {
  assert.throws(() => parseReport({ format: 'other' }), /受支持/)
  assert.throws(() => parseReport(report({ repository: {} })), /repository/)
})

test('rejects absolute or traversing candidate paths', () => {
  const base = report()
  for (const path of ['/etc/passwd', 'C:/Windows/system32', '../outside.py']) {
    const candidate = { ...base.candidates[0], path }
    assert.throws(() => parseReport(report({ candidates: [candidate] })), /路径/)
  }
})

test('identity distinguishes match, stale and unknown', () => {
  const parsed = parseReport(report())
  assert.equal(identity(parsed, 'b'.repeat(40)).state, 'match')
  assert.equal(identity(parsed, 'c'.repeat(40)).state, 'stale')
  assert.match(identity(parsed, 'c'.repeat(40)).message, /不在当前代码上标注/)
  assert.equal(identity(parsed, null).state, 'unknown')
  assert.equal(identity(parsed, 'b'.repeat(40), true).state, 'dirty')
  assert.equal(identity(parsed, 'b'.repeat(40), null).state, 'unknown')
  assert.match(identity(parsed, 'b'.repeat(40), null).message, /无法读取工作树状态/)
  assert.match(identity(parsed, 'b'.repeat(40), true).message, /未提交改动/)
})

test('line numbers must stay inside the document', () => {
  assert.equal(validLine('a\nb\nc', 3), true)
  assert.equal(validLine('a\nb\nc', 4), false)
  assert.equal(validLine('a', 0), false)
})

test('parses a saved commit explanation and keeps unsupported status honest', () => {
  const base = report()
  base.commits[0].explanation = {
    status: 'supported', method: 'occlusion-mean-v1',
    items: [{ feature: 'la', value: 4, baseline: 2, delta: 0.1, direction: 'increases' }],
    summary: '摘要',
  }
  const parsed = parseReport(base)
  assert.equal(parsed.commits[0].explanation.status, 'supported')
  assert.equal(parsed.commits[0].explanation.items[0].feature, 'la')

  base.commits[0].explanation = {
    status: 'not-supported', method: null, items: [], summary: '归因不可用',
  }
  assert.equal(parseReport(base).commits[0].explanation.status, 'not-supported')
  assert.equal(parseReport(report()).commits[0].explanation, null)
})

test('rejects malformed explanation contributions', () => {
  const base = report()
  base.commits[0].explanation = {
    status: 'supported', method: 'occlusion-mean-v1',
    items: [{ feature: 'la', value: 4, baseline: 2, delta: Number.NaN, direction: 'increases' }],
    summary: '摘要',
  }
  assert.throws(() => parseReport(base), /delta.*不是数值/)
  base.commits[0].explanation = {
    status: 'not-supported', method: 'x',
    items: [{ feature: 'la', value: 4, baseline: 2, delta: 0.1, direction: 'increases' }],
    summary: '摘要',
  }
  assert.throws(() => parseReport(base), /不应包含贡献项/)
})

test('uses only a saved model line mapped to the matching PR head', () => {
  const base = report()
  const { baseSha, headSha } = base.repository
  const line = {
    path: 'src/original.py', headPath: 'src/renamed.py', side: 'head',
    revision: headSha, headLine: 4, score: 0.12, text: 'return value',
  }
  const saved = {
    format: 'jit-pr-check-v1', baseSha, headSha, contentSha256: 'c'.repeat(64),
    repository: { owner: 'sample', name: 'repo' }, coverage: base.coverage, model: base.model,
    analysis: { syncId: 'sync', modelId: 'm', runId: 'r' }, commits: base.commits,
    modelEvidence: {
      schema: 'pr-model-evidence-v1', baseSha, headSha, syncId: 'sync', inputSchema: 'fixed-git',
      model: { ...base.model, sha256: 'd'.repeat(64) }, explanation: { kind: 'lime-token-contribution' },
      commits: [{ commitId: headSha, lines: [line, { ...line, headLine: null }] }],
    },
  }
  const parsed = parseReport(saved)
  assert.equal(parsed.candidates.length, 1)
  assert.equal(parsed.candidates[0].path, 'src/renamed.py')
  assert.equal(parsed.candidates[0].line, 4)
  assert.equal(parsed.candidates[0].evidenceKind, 'model-line')
  assert.equal(identity(parsed, baseSha).state, 'stale')
  line.revision = baseSha
  assert.throws(() => parseReport(saved), /版本不一致/)
  assert.throws(() => parseReport({ ...saved, headSha: baseSha }), /身份不一致/)
})

test('imports a saved commit-only PR with partial coverage and original runtime', () => {
  const base = report()
  const { baseSha, headSha } = base.repository
  const saved = {
    format: 'jit-pr-check-v1', baseSha, headSha,
    repository: { owner: 'sample', name: 'repo' },
    coverage: { commitsTotal: 2, commitsScored: 1 },
    analysis: { syncId: 'sync', modelId: 'm', runId: 'r', status: 'completed' },
    model: { modelId: 'm', runId: 'r', featureSchema: 'kamei14-git-v2' },
    commits: base.commits, limitations: ['有一个提交未评分'],
  }
  const parsed = parseReport(saved)
  assert.equal(parsed.model.runId, 'r')
  assert.equal(parsed.commits[0].risk, 0.42)
  assert.equal(parsed.commits[0].explanation, null)
  assert.deepEqual(parsed.coverage, { commitsTotal: 2, commitsScored: 1, candidateFiles: 0 })
  assert.deepEqual(parsed.candidates, [])
  assert.deepEqual(parsed.limitations, saved.limitations)
  assert.throws(() => parseReport({ ...saved, model: { ...saved.model, runId: 'another-run' } }), /身份不一致/)
  assert.throws(() => parseReport({ ...saved, coverage: { commitsTotal: 2, commitsScored: 2 } }), /覆盖/)
})

test('parses optional PR-wide line ranking and keeps old reports readable', () => {
  const base = report()
  const { baseSha, headSha } = base.repository
  const saved = {
    format: 'jit-pr-check-v1', baseSha, headSha, snapshotId: 'snap', contentSha256: 'c'.repeat(64),
    repository: { owner: 'sample', name: 'repo' }, coverage: base.coverage, model: base.model,
    analysis: { syncId: 'sync', modelId: 'm', runId: 'r' }, commits: base.commits,
    modelEvidence: {
      schema: 'pr-model-evidence-v1', snapshotId: 'snap', baseSha, headSha, syncId: 'sync',
      inputSchema: 'fixed-git', model: { ...base.model, sha256: 'd'.repeat(64) },
      explanation: { kind: 'lime-token-contribution' },
      commits: [{ commitId: headSha, lines: [
        { path: 'src/app.py', side: 'head', revision: headSha, headLine: 3, score: 0.8, text: 'except:' },
      ] }],
    },
  }
  assert.equal(parseReport(saved).lineRanking, null)
  saved.lineRanking = {
    schema: 'pr-line-ranking-v1', snapshotId: 'snap', baseSha, headSha, syncId: 'sync',
    model: { modelId: 'm', method: 'm', name: '模型', sha256: 'd'.repeat(64) },
    rule: { topPercent: 10, elevatedPercent: 30 },
    population: { scoredLines: 1, top: 1, elevated: 0, baseline: 0, allTied: false },
    lines: [{ path: 'src/app.py', line: 3, score: 0.8, rank: 1, tier: 'top', tieGroupSize: 1,
      commitId: headSha, text: 'except:' }],
    files: [{ path: 'src/app.py', status: 'scored', reasonCodes: [], scoredLines: 1,
      unscoredLines: 0, unmappedLines: 0, patchComplete: true }],
  }
  const parsed = parseReport(saved)
  assert.equal(parsed.lineRanking.population.top, 1)
  assert.equal(parsed.lineRanking.lines[0].text, 'except:')
  assert.throws(() => parseReport({ ...saved, lineRanking: { ...saved.lineRanking, syncId: 'other' } }),
    /身份不一致/)
  saved.lineRanking.population.top = 0
  assert.throws(() => parseReport(saved), /计数/)
})
