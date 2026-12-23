import { render, screen, within, TEST_REVIEW_ACCOUNT, waitFor } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { PullRequestPreview } from '@/features/reviews/components/PullRequestPreview'
import { accountWorkKey } from '@/features/reviews/prReview'

import { snapshot } from '@/features/reviews/prReview.fixture'
import { modelChoices, PROJECT, response } from '@/features/projects/projectActivity.fixture'
const SYNC = '33333333-3333-4333-8333-333333333333'
const SHA_A = 'b'.repeat(40), SHA_B = 'e'.repeat(40)
function job() { return { syncId: SYNC, repositoryId: PROJECT, repositoryUrl: 'https://github.com/example/project', branch: 'main', since: null, until: null, commitLimit: 500, requestedStrategy: 'generic-model', status: 'completed', stage: 'completed', datasetVersion: 'data-1', runId: null, modelId: 'model-original', requestedModelId: 'model-original', modelStrategy: 'generic-model', degradeReason: null, trainRecords: null, trainPositives: null, createdAt: '2026-10-29T00:00:00Z', updatedAt: '2026-10-29T00:00:00Z', requestId: null, error: null, sourceKind: 'pr', sourceSnapshotId: 'v1', origin: 'automatic' } }
const source = { ...snapshot(), repositoryId: PROJECT, totalCommits: 2, body: '## Human Note\n\n- sidebar follows order\n- tray follows order\n\nKeep `appOrder` unchanged.', commits: [{ sha: SHA_A, message: 'handle expiry' }, { sha: SHA_B, message: 'docs note' }] }
function analyses() {
  return { snapshotId: 'v1', analyses: [{ sync: job(), contextValid: true, bindingKind: 'snapshot-model-v1', bindingLimitations: [], scores: [
    { commitId: SHA_A, risk: 0.8, files: ['src/token.py'], addedLines: 1, deletedLines: 1, fileCount: 1,
      labelEvidence: [{ fixCommit: SHA_B, path: 'src/token.py', fixTime: '2026-11-01T00:00:00Z',
        ruleVersion: 'szz-full-v1', diffAnchor: `diff-${'a'.repeat(32)}`, lineRanges: [[3, 4]], parentRanges: [[9, 10]] }] },
    { commitId: SHA_B, risk: 0.3, files: ['tests/token.py'], addedLines: 1, deletedLines: 0, fileCount: 1 },
  ], fileRisks: [{ path: 'src/token.py', risk: 0.8 }, { path: 'tests/token.py', risk: 0.3 }] }] }
}
function explanation(commitId: string, risk: number) {
  return { repositoryId: PROJECT, viewSyncId: SYNC, commitId, risk, modelId: 'model-original', runId: null, datasetVersion: 'data-1',
    explanationStatus: 'not-generated', explanation: [], explanationReason: null, explanationMethod: null, explanationSummary: null,
    baselineSource: null, baselineDatasetVersion: null, missingBaselineFeatures: [], featureSchemaVersion: null, generatedAt: null, limitations: [] }
}
function explanationMethods(commitId: string) {
  return { repositoryId: PROJECT, viewSyncId: SYNC, commitId, modelId: 'model-original', runId: null, datasetVersion: 'data-1',
    defaultMethod: 'occlusion-mean-v1', modelAvailable: true, reasonCode: null, modelSha256: null,
    methods: [{ method: 'occlusion-mean-v1', name: '遮挡均值基线', applicableModels: ['logistic-regression'], unit: 'probability',
      baseline: 'training-partition-mean', cost: 'x', deterministic: true, limitations: ['不是缺陷结论'] }],
    savedMethods: [] }
}
function explanationList(commitId: string) {
  return { repositoryId: PROJECT, viewSyncId: SYNC, commitId, modelId: 'model-original', runId: null, datasetVersion: 'data-1', explanations: [] }
}
afterEach(() => vi.restoreAllMocks())
it('根目录文件只显示完整文件名，不把截掉末字母的文件名当作目录', async () => {
  const root = { ...source, files: [{ ...source.files[0], path: 'README.md' }], totalFiles: 1 }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => response({ snapshotId: 'v1', analyses: [] }))
  render(<PullRequestPreview source={root} repositoryId={PROJECT} navigate={vi.fn()} onStart={vi.fn()}/>)
  await userEvent.setup().click(await screen.findByText('handle expiry'))
  const file = await screen.findByRole('option', { name: /README\.md/ })
  expect(within(file).getByText('README.md')).toBeVisible()
  expect(within(file).queryByText('README.m')).toBeNull()
})
it('searches commits and explains one commit without leaving the read-only detail', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const path = String(input)
    if (path.endsWith('/repository-models')) return response({ models: modelChoices })
    if (path.includes('/explanation-methods?')) {
      const commitId = path.includes(SHA_B) ? SHA_B : SHA_A
      return response(explanationMethods(commitId))
    }
    if (path.includes('/explanations?')) {
      const commitId = path.includes(SHA_B) ? SHA_B : SHA_A
      return response(explanationList(commitId))
    }
    if (path.includes('/explanation?')) {
      const commitId = path.includes(SHA_B) ? SHA_B : SHA_A
      return response(explanation(commitId, commitId === SHA_B ? 0.3 : 0.8))
    }
    return response(analyses())
  })
  render(<PullRequestPreview source={source} repositoryId={PROJECT} navigate={vi.fn()} onStart={vi.fn()}/>)
  const user = userEvent.setup()
  expect(await screen.findByText(/最高 0\.800/)).toBeVisible()
  expect(screen.queryByRole('button', { name: '打开分析' })).not.toBeInTheDocument()

  await user.type(screen.getByLabelText('搜索 PR 提交'), 'docs')
  expect(screen.queryByText('handle expiry')).not.toBeInTheDocument()
  expect(screen.getByText('docs note')).toBeVisible()
  await user.clear(screen.getByLabelText('搜索 PR 提交'))
  await user.type(screen.getByLabelText('搜索 PR 提交'), 'no-such-commit')
  expect(screen.getByText(/没有匹配的提交/)).toBeVisible()
  await user.clear(screen.getByLabelText('搜索 PR 提交'))

  await user.click(screen.getByText('handle expiry'))
  await user.click(screen.getByText(/后续修复证据/))
  expect(await screen.findByRole('heading', { name: 'PR 内后续修正' })).toBeVisible()
  expect(screen.getByText('当前 PR')).toBeVisible()
  expect(screen.getByText('这些修复提交也在当前 PR 中，只说明 PR 内后续改过相关行；不代表合并后修复或已确认缺陷。')).toBeVisible()
  expect(screen.getByText('修复 diff 行 9–10')).toBeVisible()
  expect(screen.getByRole('link', { name: SHA_B.slice(0, 12) })).toHaveAttribute(
    'href', `https://github.com/example/project/commit/${SHA_B}#diff-${'a'.repeat(32)}L9`,
  )
  await user.click(screen.getByRole('button', { name: '查看模型解释' }))
  expect(await screen.findByRole('dialog')).toBeVisible()
  expect(await screen.findByText(/尚未生成该方法的模型解释/)).toBeVisible()
  expect(fetch.mock.calls.some(([path]) => String(path).includes(`/commits/${SHA_A}/explanation-methods?viewSyncId=${SYNC}`))).toBe(true)

  await user.click(screen.getByRole('button', { name: '关闭' }))
  await user.click(screen.getByRole('button', { name: '提交列表' }))
  await user.click(screen.getByText('docs note'))
  expect(screen.queryByText(/尚未生成该方法的模型解释/)).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: '查看模型解释' })).toBeVisible()

  await user.click(screen.getByText('作者说明'))
  expect(screen.getByRole('heading', { name: 'Human Note' })).toBeVisible()
  expect(screen.getByText('sidebar follows order')).toBeVisible()
  expect(screen.getByText('appOrder')).toBeVisible()
})

it('行级证据模型不展示不可用的提交解释入口', async () => {
  const runs = analyses()
  const fixed = { ...runs.analyses[0], hasModelEvidence: true }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input).endsWith('/repository-models')) return response({ models: modelChoices })
    return response({ ...runs, analyses: [fixed] })
  })
  render(<PullRequestPreview source={source} repositoryId={PROJECT} navigate={vi.fn()} onStart={vi.fn()}/>)
  await screen.findByText(/最高 0\.800/)
  await userEvent.setup().click(screen.getByText('handle expiry'))
  expect(screen.queryByRole('button', { name: '查看模型解释' })).not.toBeInTheDocument()
})

it('opens the fixed semantic explanation when the analysis also has model evidence', async () => {
  const runs = analyses()
  const fixed = { ...runs.analyses[0], hasModelEvidence: true,
    sync: { ...job(), datasetVersion: null, featureSchemaVersion: 'codebert-semantic-pr-v1' } }
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const path = String(input)
    if (path.endsWith('/repository-models')) return response({ models: modelChoices })
    if (path.includes('/explanation-methods?')) return response({ ...explanationMethods(SHA_A), datasetVersion: null })
    if (path.includes('/explanations?')) return response({ ...explanationList(SHA_A), datasetVersion: null })
    if (path.includes('/explanation?')) return response({ ...explanation(SHA_A, 0.8), datasetVersion: null })
    return response({ ...runs, analyses: [fixed] })
  })
  render(<PullRequestPreview source={source} repositoryId={PROJECT} navigate={vi.fn()} onStart={vi.fn()}/>)
  const user = userEvent.setup()
  await screen.findByText(/最高 0\.800/)
  await user.click(screen.getByText('handle expiry'))
  await user.click(screen.getByRole('button', { name: '查看模型解释' }))
  expect(await screen.findByText(/尚未生成该方法的模型解释/)).toBeVisible()
  expect(fetch.mock.calls.some(([path]) => String(path).includes(`/commits/${SHA_A}/explanation-methods?viewSyncId=${SYNC}`))).toBe(true)
  expect(fetch.mock.calls.some(([path]) => String(path).includes('/line-ranking'))).toBe(false)
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  await user.click(screen.getByRole('button', { name: '行级排序' }))
  expect(await screen.findByText('所选模型只保存提交级模型证据，不提供行级排序。')).toBeVisible()
  expect(fetch.mock.calls.some(([path]) => String(path).includes('/line-evidence'))).toBe(false)
})

function lineRanking() {
  return {
    schema: 'pr-line-ranking-v1', snapshotId: 'v1', baseSha: source.baseSha, headSha: source.headSha, syncId: SYNC,
    model: { modelId: 'model-jitline', method: 'jitline-git-multilanguage-v1', name: 'JITLine · 我的训练', sha256: '9'.repeat(64), releaseState: 'trial' },
    explanation: { kind: 'lime-token-contribution' },
    rule: { id: 'pr-line-tier-v1', topPercent: 10, elevatedPercent: 30 },
    population: { scoredLines: 1, top: 1, elevated: 0, baseline: 0, allTied: false },
    lines: [{ path: 'src/token.py', line: 1, score: .42, rank: 1, tier: 'top', tieGroupSize: 1, commitId: SHA_A, text: 'new' }],
    files: [
      { path: 'src/token.py', status: 'scored', reasonCodes: [], scoredLines: 1, unscoredLines: 0, unmappedLines: 0, patchComplete: true },
      { path: 'tests/token.py', status: 'not-in-analysis', reasonCodes: [], scoredLines: 0, unscoredLines: 0, unmappedLines: 0, patchComplete: true },
    ],
  }
}
function lineEvidence(path: string) {
  return {
    schema: 'pr-model-evidence-v1', snapshotId: 'v1', baseSha: source.baseSha, headSha: source.headSha, path, syncId: SYNC,
    model: { modelId: 'model-jitline', name: 'JITLine · 我的训练', sha256: '9'.repeat(64) },
    explanation: { kind: 'lime-token-contribution' }, headerHint: null, headerHintState: null,
    commits: [{
      commitId: SHA_A, coverage: { covered: 2, candidates: 4, lineTruncations: 0 }, skippedFiles: [],
      lines: [{ path, side: 'head', line: 1, headLine: 1, text: 'new', revision: SHA_A, score: .42,
        tokens: [{ token: 'new', weight: .42 }, { token: 'reset', weight: -.1 }] }],
    }],
  }
}

it('shows uncalibrated prediction explanation with saved line evidence for JITLine commits', async () => {
  const runs = analyses()
  const fixed = { ...runs.analyses[0], hasModelEvidence: true,
    sync: { ...job(), modelId: 'model-jitline', featureSchemaVersion: 'jitline-git-multilanguage-v1' } }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const path = String(input)
    if (path.endsWith('/repository-models')) return response({ models: [...modelChoices, {
      ...modelChoices[0], modelId: 'model-jitline', name: 'JITLine · 我的训练', method: 'jitline-user-v1',
    }] })
    if (path.includes('/line-ranking?')) return response(lineRanking())
    if (path.includes('/line-evidence?')) return response(lineEvidence(new URL(path, 'http://x').searchParams.get('path') ?? ''))
    return response({ ...runs, analyses: [fixed] })
  })
  render(<PullRequestPreview source={source} repositoryId={PROJECT} navigate={vi.fn()} onStart={vi.fn()}/>)
  const user = userEvent.setup()
  await screen.findByText(/最高 0\.800/)
  await user.click(screen.getByText('handle expiry'))
  const summary = await screen.findByTestId('commit-prediction-summary')
  expect(within(summary).getByText('模型分数（未校准），不是缺陷概率')).toBeVisible()
  expect(within(summary).getByText('JITLine · 我的训练')).toBeVisible()
  expect(screen.queryByRole('button', { name: '查看模型解释' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: '查看预测说明' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByRole('heading', { name: '预测说明' })).toBeVisible()
  expect(within(dialog).getByText(/300 棵随机森林的正类投票比例/)).toBeVisible()
  expect(within(dialog).getByText(/模型分数（未校准），不是缺陷概率/)).toBeVisible()
  expect(within(dialog).getByText(/2\/4 行有词元贡献并参与排序/)).toBeVisible()
  expect(await within(dialog).findByText(/正向贡献最高行/)).toHaveTextContent('src/token.py:1')
  expect(within(dialog).getByText(/主要正向词元：new \+0\.42/)).toBeVisible()
})

it('links a candidate outside the diff to fixed source and continues directly in its work sheet', async () => {
  let checked = false
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, options) => {
    const path = String(input)
    if (path.endsWith('/repository-models')) return response({ models: modelChoices })
    if (path.includes('/context?')) return response({ snapshotId: 'v1', path: 'src/token.py', side: 'head', ref: source.headSha,
      complete: true, absent: false, totalLines: 4, content: 'try:\n    run()\nexcept:\n    pass\n' })
    if (path.includes('/candidates')) {
      if (options?.method === 'POST') checked = true
      if (!checked) return response({ snapshotId: 'v1', coverage: null, candidates: [], ruleSets: [] })
      return response({
        snapshotId: 'v1',
        coverage: { analyzed: ['src/token.py'], skipped: [], analyzerVersion: 'python-ast-v1', side: 'head', selected: 1, totalFiles: 1 },
        ruleSets: [{ analyzerVersion: 'python-ast-v1', ruleVersion: '1', status: 'legacy', language: 'python' }],
        candidates: [{ side: 'head', path: 'src/token.py', line: 3, ruleId: 'py-bare-except', ruleVersion: '1',
          message: '裸 except 会吞掉所有异常', evidence: 'except:',
          suggestion: { ruleId: 'py-bare-except', ruleVersion: '1', title: '指明需要捕获的异常类型', rationale: '吞掉异常',
            location: { path: 'src/token.py', line: 3, side: 'head' }, manualChecks: ['确认范围'], example: null } }],
      })
    }
    return response(analyses())
  })
  const navigate = vi.fn()
  render(<PullRequestPreview source={source} repositoryId={PROJECT} navigate={navigate} onStart={vi.fn()}/>)
  const user = userEvent.setup()
  await user.click(await screen.findByText('handle expiry'))
  await user.click(screen.getByRole('button', { name: '检查文件' }))
  await user.click(await screen.findByRole('button', { name: '定位目标第 3 行' }))
  const marked = await screen.findByRole('button', { name: '查看目标第 3 行的可疑项' })
  expect(marked.closest('[data-code-line="head:3"]')).not.toBeNull()
  expect(screen.getByText(/裸 except 会吞掉所有异常/)).toBeVisible()
  expect(screen.getByText('指明需要捕获的异常类型')).toBeVisible()
  await user.click(screen.getByRole('button', { name: '加入问题草稿' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'pr-work', repositoryId: PROJECT, owner: 'example', repositoryName: 'project', number: 12 })
  const saved = JSON.parse(localStorage.getItem(accountWorkKey(TEST_REVIEW_ACCOUNT)) ?? '{}')
  expect(Object.values(saved)[0]).toMatchObject({ viewedSnapshotId: 'v1', rounds: { v1: {
    currentFile: 'src/token.py', location: { side: 'head', line: 3 }, questions: expect.arrayContaining([
      expect.objectContaining({ kind: 'suggestion', evidence: [expect.objectContaining({ snapshotId: 'v1', path: 'src/token.py', side: 'head', line: 3 })] }),
    ]),
  } } })
})
