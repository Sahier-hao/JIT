const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { parseReport } = require('../out/report.js')
const { lineRankingHoverText, renderWorkbench } = require('../out/workbench.js')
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
      lineEvidence: { status: 'available', reason: null, researchScore: 0.73,
        researchScoreLabel: '研究排序分，不是缺陷概率',
        language: 'python', supportedLanguages: ['python', 'java'], locationSource: 'fixed-commit-patch',
        model: { id: 'line-model', name: '行级研究模型', version: 'line-v1', artifactSha256: 'd'.repeat(64) },
        attribution: { kind: 'log-odds', label: '行内特征 log-odds 贡献', unit: 'logit', available: true },
        caveats: ['不是缺陷概率'],
        contributions: [{ feature: 'text_length', value: 8, baseline: 4, delta: 0.5, direction: 'increases' }],
        lines: [{ path: 'src/app.py', line: 3, text: 'except:', score: 0.73, contributions: [] }] },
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
  assert.equal(parsed.commits[0].lineEvidence.status, 'available')
  assert.equal(parsed.commits[0].lineEvidence.language, 'python')
  assert.deepEqual(parsed.commits[0].lineEvidence.supportedLanguages, ['python', 'java'])
  assert.equal(parsed.commits[0].lineEvidence.model.version, 'line-v1')
  assert.equal(parsed.commits[0].lineEvidence.locationSource, 'fixed-commit-patch')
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
  badLine.commits[0].lineEvidence.researchScore = null
  assert.throws(() => parseReport(badLine), /行级研究证据/)
  const badLanguages = reportV2()
  badLanguages.commits[0].lineEvidence.supportedLanguages = 'python'
  assert.throws(() => parseReport(badLanguages), /supportedLanguages/)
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
  assert.match(html, /支持语言/)
  assert.match(html, /python、java/)
  assert.match(html, /模型版本/)
  assert.match(html, /固定提交补丁新增行|固定提交补丁的新增行/)
  assert.match(html, /不是缺陷概率/)
  assert.match(html, /当前没有独立的修复结果预测模型/)
})

test('workbench adds prediction explanation, semantic note and actionable suggestion buttons', () => {
  const html = renderWorkbench(parseReport(reportV2()), null, 'explain-nonce', {
    enabled: false, status: 'off', message: '关闭', pullRequests: [], selected: null,
  })
  assert.match(html, /预测说明/)
  assert.match(html, /未校准，不是缺陷概率/)
  assert.match(html, /模型分数/)
  assert.match(html, /遮挡/)
  assert.match(html, /Top 贡献/)
  assert.match(html, /新增行数/)
  assert.match(html, /查看完整特征解释/)
  assert.match(html, /JITLine\/JIT-Fine\/JIT-Smart/)
  assert.match(html, /复制修复建议/)
  assert.match(html, /data-copy-suggestion="true"/)
  assert.match(html, /在编辑器定位/)
  assert.match(html, /copySuggestion/)
})

test('workbench explains empty rule candidates and unavailable line evidence with next actions', () => {
  const raw = reportV2()
  raw.coverage = {
    commitsTotal: 1, commitsScored: 1, candidateFiles: 1,
    candidatesSkipped: [{ path: 'hello.txt', reason: 'unsupported-language' }],
  }
  raw.commits[0] = {
    ...raw.commits[0],
    filePaths: ['hello.txt'],
    lineEvidence: {
      status: 'not-available', reason: 'unsupported-language', researchScore: null,
      researchScoreLabel: '研究排序分，不是缺陷概率', contributions: [], lines: [],
    },
  }
  raw.candidates = []
  const html = renderWorkbench(parseReport(raw), null, 'empty-nonce', {
    enabled: false, status: 'off', message: '关闭', pullRequests: [], selected: null,
  })
  assert.match(html, /预测说明/)
  assert.match(html, /本次提交未命中静态规则/)
  assert.match(html, /hello\.txt/)
  assert.match(html, /行级证据不可用原因/)
  assert.match(html, /行级研究模型覆盖范围/)
  assert.match(html, /查看预测说明/)
  assert.match(html, /data-command="selectModel"/)
  assert.match(html, /模型分数/)
  assert.doesNotMatch(html, /<img src=x/)
})

function countMatches(html, pattern) {
  return (html.match(pattern) || []).length
}

// 解析工作台内联脚本并触发指定按钮的数据集点击，返回 postMessage 发送的消息列表。
function postMessageOnButtonClick(html, buttonId) {
  const script = html.match(/<script nonce="[^"]+">([\s\S]*?)<\/script>/)
  assert.ok(script, 'inline nonce script')
  const tag = html.match(new RegExp(`<button\\b[^>]*\\bid="${buttonId}"[^>]*>`))
  assert.ok(tag, `button #${buttonId}`)
  const dataset = {}
  for (const match of tag[0].matchAll(/\bdata-([a-z0-9-]+)="([^"]*)"/g)) {
    const key = match[1].replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())
    dataset[key] = match[2]
  }
  const posted = []
  let clickHandler = null
  const document = {
    addEventListener(type, handler) { if (type === 'click') clickHandler = handler },
    querySelectorAll() { return [] },
  }
  new Function('acquireVsCodeApi', 'document', script[1])(
    () => ({ postMessage: message => posted.push(message) }),
    document,
  )
  assert.equal(typeof clickHandler, 'function')
  clickHandler({
    target: {
      closest(selector) {
        if (selector === '[data-command], [data-path][data-line]'
          && (dataset.command || (dataset.path && dataset.line))) {
          return { dataset }
        }
        return null
      },
    },
  })
  return posted
}

test('workbench binds load-PR button and keeps one local entry in empty and report pages', () => {
  const enabled = {
    enabled: true, status: 'ready', message: '已显式启用，只允许访问 127.0.0.1；所有交互保持只读。',
    pullRequests: [], selected: null,
  }
  const reportHtml = renderWorkbench(parseReport(reportV2()), null, 'local-report', enabled)
  assert.equal(countMatches(reportHtml, /class="card local-mode"/g), 1)
  assert.match(reportHtml, /id="load-prs"[^>]*data-command="loadPullRequests"/)
  assert.deepEqual(postMessageOnButtonClick(reportHtml, 'load-prs'), [{ type: 'loadPullRequests' }])

  const emptyHtml = renderWorkbench(null, null, 'local-empty', enabled)
  assert.equal(countMatches(emptyHtml, /class="card local-mode"/g), 1)
  assert.match(emptyHtml, /本地只读 PR 模式/)
  assert.match(emptyHtml, /id="load-prs"[^>]*data-command="loadPullRequests"/)
  assert.match(emptyHtml, /<main class="empty"[\s\S]*读取本机 PR[\s\S]*<\/main>/)
  assert.deepEqual(postMessageOnButtonClick(emptyHtml, 'load-prs'), [{ type: 'loadPullRequests' }])
})

test('workbench local mode stays hidden when disabled and renders error once when enabled', () => {
  const disabled = {
    enabled: false, status: 'off', message: '本机服务模式默认关闭；只读取本地报告。',
    pullRequests: [], selected: null,
  }
  for (const report of [null, parseReport(reportV2())]) {
    const html = renderWorkbench(report, null, 'local-off', disabled)
    assert.equal(countMatches(html, /class="card local-mode"/g), 0)
    assert.doesNotMatch(html, /读取本机 PR/)
  }
  const failed = {
    enabled: true, status: 'error', message: '本机服务不可用：连接失败', pullRequests: [], selected: null,
  }
  const html = renderWorkbench(null, null, 'local-error', failed)
  assert.equal(countMatches(html, /class="card local-mode"/g), 1)
  assert.equal(countMatches(html, /本机服务不可用：连接失败/g), 1)
  assert.match(html, /role="alert">本机服务不可用：连接失败/)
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

test('PR ranking fixture keeps tiers and shows the shared summary in the workbench', () => {
  const raw = fs.readFileSync(
    path.join(__dirname, '..', 'scripts', 'fixtures', 'sample-pr-ranking-report.json'), 'utf8',
  ).replaceAll('HEAD_SHA_PLACEHOLDER', 'b'.repeat(40))
  const parsed = parseReport(JSON.parse(raw))
  assert.equal(parsed.lineRanking.population.top, 1)
  assert.equal(parsed.lineRanking.population.elevated, 1)
  assert.equal(parsed.lineRanking.population.baseline, 1)
  for (const line of parsed.lineRanking.lines) {
    const hover = lineRankingHoverText(parsed.lineRanking, line)
    assert.ok(hover.includes(parsed.lineRanking.model.name))
    assert.ok(hover.includes(`PR 第 ${line.rank} / 3 位`))
    assert.match(hover, /研究排序.*固定 PR/)
  }
  assert.match(lineRankingHoverText(parsed.lineRanking, parsed.lineRanking.lines[0]), /前 10%/)
  const html = renderWorkbench(parsed, null, 'ranking-nonce', {
    enabled: false, status: 'off', message: '关闭', pullRequests: [], selected: null,
  })
  assert.match(html, /行级排序/)
  assert.match(html, /前 10% 1/)
  assert.match(html, /研究排序/)
})
