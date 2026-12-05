const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { parseReport } = require('../out/report.js')
const { renderWorkbench } = require('../out/workbench.js')
const {
  LocalServiceClient, LocalServiceError, parseLocalServiceUrl,
} = require('../out/localService.js')

function reportV2() {
  return {
    format: 'jit-commit-analysis-v2',
    analysisId: 'abc', contentSha256: 'def',
    repository: { path: 'D:/repo', baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40), commitsInRange: 1 },
    model: { modelId: 'm', name: '模型', runId: 'r', method: 'logistic-regression-l2-v1', featureSchema: 'kamei14-git-v2' },
    coverage: { commitsTotal: 1, commitsScored: 1, candidateFiles: 1 },
    methodDirectory: [
      { method: 'occlusion-mean-v1', name: '遮挡', unit: 'probability', baseline: 'training-partition-mean',
        cost: '低', costClass: 'low', deterministic: true, limitations: ['不是根因'] },
      { method: 'linear-logodds-v1', name: '线性', unit: 'logit', baseline: 'training-partition-mean',
        cost: '低', costClass: 'low', deterministic: true, limitations: ['不可相加'] },
    ],
    commits: [{
      commitId: 'b'.repeat(40), risk: 0.42, subject: '<img src=x onerror=alert(1)>',
      authorName: 'a', time: 't', addedLines: 2, deletedLines: 1, files: 1, filePaths: ['src/app.py'],
      explanations: [
        { status: 'supported', method: 'occlusion-mean-v1', unit: 'probability', summary: '遮挡摘要',
          items: [{ feature: 'la', value: 4, baseline: 2, delta: 0.1, direction: 'increases' }],
          contributionTotal: null, baselineSource: 'training-partition-mean', stability: 'stable', limitations: [] },
        { status: 'supported', method: 'linear-logodds-v1', unit: 'logit', summary: '线性摘要',
          items: [{ feature: 'la', value: 4, baseline: 2, delta: 2.3, direction: 'increases' }],
          contributionTotal: 2.3, baselineSource: 'training-partition-mean', stability: 'unstable', limitations: [] },
      ],
      lineEvidence: { status: 'not-available', reason: '没有行模型', researchScore: null,
        researchScoreLabel: '研究排序分，不是缺陷概率', contributions: [] },
    }],
    candidates: [{
      side: 'head', path: 'src/app.py', line: 3, ruleId: 'py-bare-except', ruleVersion: '1',
      message: '裸 except', evidence: 'except:', evidenceKind: 'rule', lineEvidenceStatus: 'rule-only', researchScore: null,
      suggestion: { title: '指明异常', rationale: '理由', manualChecks: ['确认'] },
    }],
    limitations: ['不同单位不求和'],
  }
}

test('report v2 parses multiple methods without requiring the old single explanation', () => {
  const parsed = parseReport(reportV2())
  assert.equal(parsed.format, 'jit-commit-analysis-v2')
  assert.deepEqual(parsed.commits[0].explanations.map(item => item.unit), ['probability', 'logit'])
  assert.equal(parsed.commits[0].lineEvidence.status, 'not-available')
  assert.equal(parsed.methodDirectory.length, 2)
})

test('v1 and v2 report fixtures both import', () => {
  for (const name of ['sample-report.json', 'sample-report-v2.json']) {
    const fixture = JSON.parse(fs.readFileSync(
      path.join(__dirname, '..', 'scripts', 'fixtures', name), 'utf8',
    ))
    const parsed = parseReport(fixture)
    assert.ok(parsed.commits.length)
  }
})

test('report v2 rejects wrong units and incomplete line evidence', () => {
  const badUnit = reportV2()
  badUnit.commits[0].explanations[0].unit = 'probability-total'
  assert.throws(() => parseReport(badUnit), /单位/)
  const badLine = reportV2()
  badLine.commits[0].lineEvidence.status = 'available'
  assert.throws(() => parseReport(badLine), /行级研究证据/)
})

test('workbench escapes report text, adds CSP nonce and keeps methods side by side', () => {
  const html = renderWorkbench(parseReport(reportV2()), null, 'fixed-nonce', {
    enabled: false, status: 'off', message: '关闭', pullRequests: [], selected: null,
  })
  assert.match(html, /Content-Security-Policy/)
  assert.match(html, /nonce-fixed-nonce/)
  assert.doesNotMatch(html, /<img src=x/)
  assert.match(html, /&lt;img src=x/)
  assert.match(html, /概率变化/)
  assert.match(html, /log-odds/)
  assert.match(html, /不自动选取/)
})

test('local service accepts only explicit loopback HTTP ports', () => {
  assert.equal(parseLocalServiceUrl('http://127.0.0.1:8123').port, '8123')
  for (const value of [
    'https://127.0.0.1:8123', 'http://localhost:8123', 'http://192.168.1.2:8123',
    'http://127.0.0.1', 'http://user:pass@127.0.0.1:8123', 'http://127.0.0.1:8123/prefix',
  ]) {
    assert.throws(() => parseLocalServiceUrl(value), LocalServiceError, value)
  }
})

test('local service sends credentials only in headers and never returns them', async () => {
  let authorization = ''
  const fetchImpl = async (_url, init) => {
    authorization = init.headers.Authorization
    return new Response(JSON.stringify({ pullRequests: [] }), {
      status: 200, headers: { 'content-type': 'application/json' },
    })
  }
  const client = new LocalServiceClient('http://127.0.0.1:8123', async () => 'secret-token', 1000, fetchImpl)
  assert.deepEqual(await client.listPullRequests(), [])
  assert.equal(authorization, 'Bearer secret-token')
})

test('local service classifies authentication and timeout without falling back', async () => {
  const auth = new LocalServiceClient('http://127.0.0.1:8123', async () => 'x', 1000,
    async () => new Response('{}', { status: 401 }))
  await assert.rejects(auth.listPullRequests(), error => error.code === 'LOCAL_SERVICE_AUTH_REQUIRED')
  const timeout = new LocalServiceClient('http://127.0.0.1:8123', async () => undefined, 5,
    async (_url, init) => new Promise((_resolve, reject) => {
      init.signal.addEventListener('abort', () => reject(new Error('aborted')))
    }))
  await assert.rejects(timeout.listPullRequests(), error => error.code === 'LOCAL_SERVICE_TIMEOUT')
})
