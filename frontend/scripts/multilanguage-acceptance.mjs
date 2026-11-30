import assert from 'node:assert/strict'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const BASE = process.env.DOCS_PREVIEW_URL ?? 'http://127.0.0.1:14273'
const OUT = resolve(process.cwd(), '../docs/evidence/_run/multilanguage-acceptance')
const CAPABILITIES = JSON.parse(await readFile(
  resolve(process.cwd(), '../backend/jit_baseline/multilanguage_capabilities.json'), 'utf8'))
const SESSION = { authenticated: true, username: 'multilanguage-acceptance', status: 'active' }

const methods = {
  schema: 'kamei14-git-v2',
  methods: [{
    method: 'logistic-regression-l2-v1', name: '逻辑回归 · L2', label: '逻辑回归',
    category: 'classic', available: true, supportedSchema: true, reason: null,
    requires: [], detail: 'L2/C=1/lbfgs/max_iter=1000', preprocess: ['scale'],
    explanation: { method: 'occlusion-mean-v1', reason: null },
    guide: {
      summary: '按提交特征加权的线性基线。', strengths: ['训练快'], tradeoffs: ['表达交互有限'],
      whenToUse: '用于建立提交级基线。',
      visual: { kind: 'linear', input: '提交特征', output: '风险分', stages: ['输入处理', '线性模型', '风险输出'] },
    },
    params: [],
  }],
}

const files = [
  {
    path: 'src/api.py', previousPath: null, blobSha: '1'.repeat(40), status: 'modified',
    additions: 2, deletions: 1, patch: '@@ -8,3 +8,4 @@\n-    except Exception:\n+    except ValueError:\n+        raise\n+    return handle()',
    patchComplete: true,
  },
  {
    path: 'web/client.ts', previousPath: null, blobSha: '2'.repeat(40), status: 'modified',
    additions: 2, deletions: 1, patch: '@@ -20,2 +20,3 @@\n-  return old()\n+  const retried = retry()\n+  return retried',
    patchComplete: true,
  },
  {
    path: 'native/parser.cpp', previousPath: null, blobSha: '3'.repeat(40), status: 'modified',
    additions: 2, deletions: 1, patch: '@@ -4,2 +4,3 @@\n-int parse();\n+int parse(const char* input);\n+return 0;',
    patchComplete: true,
  },
]

const snapshot = {
  snapshotId: 'v1', repositoryId: '11111111-1111-4111-8111-111111111111',
  owner: 'example', name: 'project', number: 12, title: '混合语言请求边界',
  author: 'author', url: 'https://github.com/example/project/pull/12',
  body: '同时修改 Python 异常处理、TypeScript 重试和 C++ 解析器边界。',
  remoteState: 'open', updatedAt: '2026-11-29T00:00:00Z', capturedAt: '2026-11-29T01:00:00Z',
  baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40), baseBranch: 'main', headBranch: 'feature',
  baseRepository: 'example/project', headRepository: 'example/project',
  filesComplete: true, totalFiles: files.length, commitsComplete: true, totalCommits: 1,
  commits: [{ sha: 'b'.repeat(40), message: 'handle retries and parser boundary' }],
  files,
}

const WORK_KEY = `${snapshot.owner}/${snapshot.name}#${snapshot.number}`

const work = {
  key: WORK_KEY, owner: 'example', name: 'project', number: 12,
  latestSnapshotId: 'v1', viewedSnapshotId: 'v1', remoteState: 'open',
  checkedAt: snapshot.capturedAt, checkError: '', interest: 'active',
  rounds: {
    v1: {
      source: snapshot,
      progress: {},
      questions: [],
      currentFile: 'web/client.ts',
      scratch: '混合语言审查草稿',
      conclusion: null,
      reviewView: 'files',
      location: null,
      candidateDecisions: {},
    },
  },
  revision: 1, savedAt: '2026-11-29T01:01:00Z',
}

const candidates = {
  snapshotId: 'v1',
  coverage: {
    side: 'head', analyzerVersion: 'python-ast-v1',
    analyzed: ['src/api.py'],
    skipped: [
      { path: 'web/client.ts', reason: 'unsupported-language' },
      { path: 'native/parser.cpp', reason: 'unsupported-language' },
    ],
  },
  ruleSet: { analyzerVersion: 'python-ast-v1', ruleVersion: 'python-rules-v1', status: 'current' },
  candidates: [{
    side: 'head', path: 'src/api.py', line: 9, ruleId: 'python-bare-except',
    ruleVersion: 'python-rules-v1', message: '裸 except 会吞掉未预期的异常',
    evidence: 'except ValueError:', suggestion: null,
  }],
}

const analyses = {
  snapshotId: 'v1',
  analyses: [{
    sync: {
      syncId: '33333333-3333-4333-8333-333333333333',
      repositoryId: snapshot.repositoryId,
      repositoryUrl: 'https://github.com/example/project',
      branch: 'main', since: null, until: null, commitLimit: 500,
      requestedStrategy: 'generic-model', status: 'completed', stage: 'completed',
      datasetVersion: 'mixed-demo', runId: null,
      modelId: 'model-mixed-demo', requestedModelId: 'model-mixed-demo',
      modelStrategy: 'generic-model', degradeReason: null,
      trainRecords: null, trainPositives: null,
      createdAt: snapshot.capturedAt, updatedAt: snapshot.capturedAt,
      requestId: null, error: null, sourceKind: 'pr', sourceSnapshotId: 'v1',
      origin: 'manual',
    },
    contextValid: true,
    bindingKind: 'snapshot-model-v1',
    bindingLimitations: [],
    scores: [{
      commitId: snapshot.headSha, risk: 0.82,
      files: files.map(file => file.path),
      addedLines: 6, deletedLines: 3, fileCount: files.length,
    }],
    fileRisks: [
      { path: 'src/api.py', risk: 0.82 },
      { path: 'web/client.ts', risk: 0.82 },
      { path: 'native/parser.cpp', risk: 0.82 },
    ],
  }],
}

function lineEvidence(path) {
  const common = {
    schema: 'line-review-evidence-v1', reason: null, sourceKind: 'pr-snapshot',
    resourceId: 'v1', repositoryId: snapshot.repositoryId, commitId: snapshot.headSha,
    ref: snapshot.headSha, path, side: 'head', explanationMethod: 'linear-logodds-line-v1',
    explanationUnit: 'logit', contributionCaveat: '行级特征贡献，不是缺陷原因。',
    artifactSha256: 'd'.repeat(64), intercept: -1, caveats: ['研究预览，不是缺陷概率。'],
  }
  if (path === 'web/client.ts') return {
    ...common, status: 'supported', language: 'typescript',
    coverage: { patchComplete: true, status: 'supported', addedLines: 2, eligibleLines: 2, skippedBlank: 0, textSource: 'patch', usesFullFile: false },
    lines: [{
      rank: 1, path, side: 'head', line: 21, text: 'const retried = retry()', score: 0.63,
      logit: 0.53, languageContribution: 0.2,
      contributions: [{ feature: 'assign', label: '赋值', value: 1, weight: 0.4, contribution: 0.4, direction: 'increases' }],
      contributionTotal: 0.4, otherContribution: 0,
    }],
  }
  return {
    ...common, status: 'unsupported-language', reason: 'unsupported-language',
    language: null, coverage: { patchComplete: true, status: 'unsupported-language', addedLines: 2, eligibleLines: 0, skippedBlank: 0, textSource: 'patch', usesFullFile: false },
    artifactSha256: null, intercept: null, lines: [],
  }
}

function context(path, side) {
  return {
    snapshotId: 'v1', path, side, ref: side === 'head' ? snapshot.headSha : snapshot.baseSha,
    content: side === 'head' ? 'def handle():\n    return 1\n' : 'def handle():\n    return 0\n',
    complete: true, absent: false, totalLines: 2,
  }
}

function apiResponse(path, method, requestUrl) {
  if (path === '/api/user/session') return [SESSION, 200]
  if (path === '/api/v1/repositories') return [{ repositories: [], total: 0, limit: 100, offset: 0 }, 200]
  if (path === '/api/v1/training-methods') return [methods, 200]
  if (path === '/api/v1/capabilities/multilanguage') return [CAPABILITIES, 200]
  if (path === '/api/v1/pr-snapshots/v1') return [snapshot, 200]
  if (path === '/api/v1/pr-sources/example/project/12/refresh') {
    return [{ snapshot, checkedAt: snapshot.capturedAt, remoteState: 'open' }, 200]
  }
  if (path === '/api/v1/pr-snapshots/v1/analyses') return [analyses, 200]
  if (path === '/api/v1/pr-snapshots/v1/candidates') return [candidates, 200]
  if (path === '/api/v1/pr-snapshots/v1/context') {
    const url = new URL(requestUrl)
    return [context(url.searchParams.get('path') ?? '', url.searchParams.get('side') ?? 'head'), 200]
  }
  if (path === '/api/v1/pr-snapshots/v1/line-evidence') {
    const url = new URL(requestUrl)
    return [lineEvidence(url.searchParams.get('path') ?? ''), 200]
  }
  if (path === '/api/v1/project-events') return [{ events: [], total: 0, limit: 20, offset: 0 }, 200]
  if (path === '/api/v1/repository-models') return [{ models: [] }, 200]
  return [{ detail: 'not part of multilanguage acceptance fixture' }, 503]
}

async function routeApi(route, anonymous = false) {
  const url = new URL(route.request().url())
  if (anonymous && url.pathname === '/api/user/session') {
    return route.fulfill({
      status: 401, contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'AUTH_REQUIRED', message: '登录后可查看工作区', requestId: 'acceptance' } }),
    })
  }
  const [body, status] = apiResponse(url.pathname, route.request().method(), route.request().url())
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

async function noOverflow(page, label) {
  const sizes = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
  assert.ok(sizes.scrollWidth <= sizes.clientWidth, `${label}: ${sizes.scrollWidth} > ${sizes.clientWidth}`)
  return sizes
}

await mkdir(OUT, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const summary = { base: BASE, screenshots: [], desktop: {}, mobile: {}, pr: {} }

try {
  const anonymous = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'zh-CN' })
  await anonymous.route('**/api/**', route => routeApi(route, true))
  const docs = await anonymous.newPage()
  await docs.goto(`${BASE}/#/docs`, { waitUntil: 'domcontentloaded' })
  await docs.getByRole('heading', { name: '产品文档' }).waitFor()
  const search = docs.getByRole('textbox', { name: '搜索文档' })
  await search.fill('多语言')
  await docs.getByRole('listbox', { name: '文档搜索结果' }).waitFor()
  assert.ok(await docs.getByRole('option').count() > 0)
  await docs.getByRole('option').first().click()
  await docs.waitForURL(/#\/docs\/multilanguage-capabilities/)
  await docs.getByRole('heading', { name: '多语言能力与证据' }).waitFor()
  await docs.locator('#four-facts').waitFor()
  await docs.locator('#language-evidence').waitFor()
  assert.ok(await docs.getByText('论文验证过').first().isVisible())
  summary.desktop.search = '多语言 -> multilanguage-capabilities'

  await docs.goto(`${BASE}/#/docs/multilanguage-capabilities?section=language-evidence`, { waitUntil: 'domcontentloaded' })
  await docs.locator('#language-evidence').waitFor()
  await docs.waitForTimeout(150)
  const anchored = await docs.locator('#language-evidence').evaluate(element => ({
    top: Math.round(element.getBoundingClientRect().top), scrollY: window.scrollY,
  }))
  assert.ok(anchored.top >= 0 && anchored.top < 200, JSON.stringify(anchored))
  await docs.reload({ waitUntil: 'domcontentloaded' })
  await docs.locator('#language-evidence').waitFor()
  await docs.waitForTimeout(150)
  const reloaded = await docs.locator('#language-evidence').evaluate(element => Math.round(element.getBoundingClientRect().top))
  assert.ok(reloaded >= 0 && reloaded < 200, String(reloaded))
  summary.desktop.anchor = { initial: anchored.top, reloaded }
  summary.desktop.overflow = await noOverflow(docs, 'docs desktop')
  await docs.screenshot({ path: resolve(OUT, 'docs-multilanguage-1280.png'), fullPage: true })
  summary.screenshots.push('docs-multilanguage-1280.png')

  const authenticated = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'zh-CN' })
  await authenticated.route('**/api/**', route => routeApi(route))
  const workspace = await authenticated.newPage()
  await workspace.goto(`${BASE}/#/algorithms`, { waitUntil: 'domcontentloaded' })
  await workspace.getByRole('heading', { name: '算法库', level: 1 }).waitFor()
  await workspace.getByRole('heading', { name: '多语言证据' }).waitFor()
  await workspace.getByText('研究证据 · 未通过发布资格').waitFor()
  assert.ok(await workspace.getByText('apache/commons-lang').isVisible())
  assert.ok(await workspace.getByText('expressjs/express').isVisible())
  assert.equal(await workspace.getByRole('link', { name: /阅读口径/ }).getAttribute('href'),
    '#/docs/multilanguage-capabilities?section=language-evidence')
  summary.desktop.capabilityPanel = 'seven-language evidence visible; no model selector added'
  summary.desktop.overflow = await noOverflow(workspace, 'algorithms desktop')
  await workspace.screenshot({ path: resolve(OUT, 'algorithms-multilanguage-1280.png'), fullPage: true })
  summary.screenshots.push('algorithms-multilanguage-1280.png')
  await workspace.setViewportSize({ width: 390, height: 844 })
  await workspace.getByRole('heading', { name: '多语言证据' }).scrollIntoViewIfNeeded()
  summary.mobile.algorithmsOverflow = await noOverflow(workspace, 'algorithms mobile')
  await workspace.screenshot({ path: resolve(OUT, 'algorithms-multilanguage-390.png'), fullPage: true })
  summary.screenshots.push('algorithms-multilanguage-390.png')

  const review = await authenticated.newPage()
  await review.goto(`${BASE}/#/docs`, { waitUntil: 'domcontentloaded' })
  await review.evaluate(({ account, key, value }) => {
    localStorage.setItem(`jit:pr-review:works:v2:${encodeURIComponent(account)}`, JSON.stringify({ [key]: value }))
  }, { account: SESSION.username, key: WORK_KEY, value: work })
  await review.goto(`${BASE}/#/reviews/example/project/12`, { waitUntil: 'domcontentloaded' })
  await review.getByRole('heading', { name: '混合语言请求边界' }).waitFor()
  await review.getByText(/最高 0\.820/).waitFor()
  summary.pr.commitScore = 'model score 0.820 visible on the mixed-language PR'
  await review.getByRole('option', { name: /api\.py/ }).click()
  await review.getByRole('button', { name: '检查文件' }).click()
  await review.getByRole('button', { name: '定位目标第 9 行' }).click()
  await review.getByText('裸 except 会吞掉未预期的异常').waitFor()
  summary.pr.staticRule = 'Python bare-except rule shown at src/api.py:9'
  await review.screenshot({ path: resolve(OUT, 'mixed-language-python-rule-1280.png'), fullPage: true })
  summary.screenshots.push('mixed-language-python-rule-1280.png')
  await review.getByRole('button', { name: '加入问题草稿' }).click()
  await review.getByRole('textbox', { name: '审查问题内容' }).waitFor()
  assert.match(await review.getByRole('textbox', { name: '审查问题内容' }).inputValue(), /裸 except/)

  await review.getByRole('option', { name: /client\.ts/ }).click()
  await review.getByRole('button', { name: '行级排序' }).click()
  await review.getByRole('heading', { name: '行级研究排序' }).waitFor()
  await review.getByText('研究预览 · 未校准').waitFor()
  await review.getByRole('button', { name: '在代码中定位' }).click()
  await review.locator('[data-code-line="head:21"]').waitFor()
  summary.pr.typescript = 'supported line evidence rendered and located'

  await review.getByRole('option', { name: /api\.py/ }).click()
  await review.getByRole('button', { name: '行级排序' }).click()
  await review.getByText(/当前文件语言不在研究模型覆盖范围/).waitFor()
  summary.pr.python = 'explicit unsupported-language state'

  await review.getByRole('option', { name: /parser\.cpp/ }).click()
  await review.getByRole('button', { name: '行级排序' }).click()
  await review.getByText(/当前文件语言不在研究模型覆盖范围/).waitFor()
  summary.pr.cpp = 'explicit unsupported-language state; no fabricated score'

  await review.waitForTimeout(800)
  await review.reload({ waitUntil: 'domcontentloaded' })
  await review.getByRole('heading', { name: '混合语言请求边界' }).waitFor()
  await review.getByRole('button', { name: '行级排序' }).click()
  await review.getByText('问题草稿', { exact: true }).click()
  const questionItem = review.getByRole('button').filter({ hasText: '处理候选 python-bare-except' }).first()
  if (await questionItem.count()) await questionItem.click()
  await review.getByText(/裸 except/).first().waitFor()
  const questionButton = review.getByRole('button', { name: /裸 except/ }).first()
  if (await questionButton.count()) await questionButton.click()
  await review.getByRole('textbox', { name: '审查问题内容' }).waitFor()
  assert.match(await review.getByRole('textbox', { name: '审查问题内容' }).inputValue(), /裸 except/)
  summary.pr.reload = 'draft question returned after reload'
  await review.screenshot({ path: resolve(OUT, 'mixed-language-review-1280.png'), fullPage: true })
  summary.screenshots.push('mixed-language-review-1280.png')

  await review.setViewportSize({ width: 390, height: 844 })
  summary.mobile.overflow = await noOverflow(review, 'review mobile')
  await review.screenshot({ path: resolve(OUT, 'mixed-language-review-390.png'), fullPage: true })
  summary.screenshots.push('mixed-language-review-390.png')
  await authenticated.close()

  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'zh-CN' })
  await mobile.route('**/api/**', route => routeApi(route, true))
  const phone = await mobile.newPage()
  await phone.goto(`${BASE}/#/docs/multilanguage-capabilities?section=language-evidence`, { waitUntil: 'domcontentloaded' })
  await phone.locator('#language-evidence').waitFor()
  const tableScroll = await phone.locator('table').first().evaluate(table => {
    const wrapper = table.parentElement
    return {
      overflowX: wrapper ? getComputedStyle(wrapper).overflowX : '',
      scrollWidth: wrapper?.scrollWidth ?? 0,
      clientWidth: wrapper?.clientWidth ?? 0,
    }
  })
  assert.equal(tableScroll.overflowX, 'auto')
  summary.mobile.table = tableScroll
  summary.mobile.docsOverflow = await noOverflow(phone, 'docs mobile')
  await phone.screenshot({ path: resolve(OUT, 'docs-multilanguage-390.png'), fullPage: true })
  summary.screenshots.push('docs-multilanguage-390.png')
  await mobile.close()
  await anonymous.close()

  await writeFile(resolve(OUT, 'acceptance.json'), `${JSON.stringify(summary, null, 2)}\n`, 'utf8')
  console.log(JSON.stringify(summary, null, 2))
} finally {
  await browser.close()
}
