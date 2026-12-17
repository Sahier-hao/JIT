import { render, screen, waitFor } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { ReviewCode } from '@/features/reviews/components/ReviewCode'
import type { SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import type { PRFile, PRSnapshot } from '@/features/reviews/prReviewClient'
import type { PRCandidateChecks } from '@/features/reviews/usePRCandidateChecks'
import { response } from '@/features/projects/projectActivity.fixture'

const HEAD = 'b'.repeat(40)
const fileA: PRFile = {
  path: 'src/a.ts', previousPath: null, blobSha: 'c'.repeat(40), status: 'modified',
  additions: 3, deletions: 0, patch: '@@ -0,0 +1,3 @@\n+one\n+two\n+three\n', patchComplete: true,
}
const fileB: PRFile = {
  path: 'src/b.ts', previousPath: null, blobSha: 'd'.repeat(40), status: 'modified',
  additions: 2, deletions: 0, patch: '@@ -0,0 +1,2 @@\n+four\n+five\n', patchComplete: true,
}
const snapshot: PRSnapshot = {
  snapshotId: 'v1', repositoryId: 'repo', owner: 'example', name: 'project', number: 12,
  title: 'Line ranking', author: 'author', url: 'https://github.com/example/project/pull/12',
  body: '', remoteState: 'open', updatedAt: '2026-12-12T00:00:00Z', capturedAt: '2026-12-12T01:00:00Z',
  baseSha: 'a'.repeat(40), headSha: HEAD, baseBranch: 'main', headBranch: 'feature',
  baseRepository: 'example/project', headRepository: 'example/project',
  filesComplete: true, totalFiles: 2, commitsComplete: true, totalCommits: 1,
  commits: [{ sha: HEAD, message: 'change' }], files: [fileA, fileB],
}
const RUN = {
  sync: { syncId: 'run-1', createdAt: '2026-12-12T00:00:00Z' },
  contextValid: true, hasModelEvidence: true, scores: [], fileRisks: [], bindingLimitations: [],
} as unknown as SnapshotAnalysis
const checks = {
  fileResult: () => ({ candidates: [], label: '', ruleSet: null }),
  error: () => undefined,
  run: vi.fn(),
  canCheck: true,
} as unknown as PRCandidateChecks

function ranking() {
  return {
    schema: 'pr-line-ranking-v1', snapshotId: 'v1', baseSha: snapshot.baseSha, headSha: HEAD,
    syncId: 'run-1',
    model: { modelId: 'model-1', method: 'm', name: 'JIT-Fine · 跨语言试用', sha256: 'e'.repeat(64), releaseState: 'trial' },
    explanation: { kind: 'cls-attention' },
    rule: { id: 'pr-line-tier-v1', topPercent: 10, elevatedPercent: 30 },
    population: { scoredLines: 3, top: 1, elevated: 1, baseline: 1, allTied: false },
    lines: [
      { path: 'src/a.ts', line: 2, score: 0.9, rank: 1, tier: 'top', tieGroupSize: 1, commitId: HEAD, text: 'two' },
      { path: 'src/b.ts', line: 1, score: 0.5, rank: 2, tier: 'elevated', tieGroupSize: 1, commitId: HEAD, text: 'four' },
      { path: 'src/a.ts', line: 3, score: 0.1, rank: 3, tier: 'baseline', tieGroupSize: 1, commitId: HEAD, text: 'three' },
    ],
    files: [
      { path: 'src/a.ts', status: 'scored', reasonCodes: [], scoredLines: 2, unscoredLines: 0, unmappedLines: 0, patchComplete: true },
      { path: 'src/b.ts', status: 'scored', reasonCodes: [], scoredLines: 1, unscoredLines: 1, unmappedLines: 0, patchComplete: true },
    ],
  }
}

function evidence(path: string) {
  return {
    schema: 'pr-model-evidence-v1', snapshotId: 'v1', baseSha: snapshot.baseSha, headSha: HEAD,
    path, syncId: 'run-1',
    model: { modelId: 'model-1', name: 'JIT-Fine · 跨语言试用', sha256: 'e'.repeat(64) },
    explanation: { kind: 'cls-attention' }, headerHint: null, headerHintState: null,
    commits: [{
      commitId: HEAD, skippedFiles: [],
      lines: [
        { path, side: 'head', line: 2, text: 'two', revision: HEAD, headLine: 2, score: 0.9, tokens: [] },
        { path, side: 'head', line: 3, text: 'three', revision: HEAD, headLine: 3, score: 0.1, tokens: [] },
      ],
    }],
  }
}

function mockFetch() {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/line-ranking?')) return response(ranking())
    if (url.includes('/line-evidence?')) {
      const path = new URL(url, 'http://x').searchParams.get('path') ?? 'src/a.ts'
      return response(evidence(path))
    }
    if (url.includes('/context?')) return response({
      snapshotId: 'v1', path: 'src/a.ts', side: 'head', ref: HEAD, content: 'one\ntwo\nthree\n',
      complete: true, absent: false, totalLines: 3,
    })
    return response({})
  })
}

it.each(['deepjit-message-java-v1', 'deepjit-message-multilanguage-v1'])(
  '只有提交说明模型 %s 时不请求行级接口',
  async featureSchemaVersion => {
    const fetch = mockFetch()
    const run = { ...RUN, sync: { ...RUN.sync, featureSchemaVersion } }
    render(<ReviewCode source={snapshot} file={fileA} checks={checks} view="unified"
      onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[run]}/>)
    await userEvent.click(screen.getByRole('button', { name: '行级排序' }))
    expect(await screen.findByText('所选模型只保存提交级模型证据，不提供行级排序。')).toBeVisible()
    expect(fetch.mock.calls.filter(([url]) => /\/line-(ranking|evidence)\?/.test(String(url)))).toHaveLength(0)
  },
)

it('提交说明分析排在前面时，行级排序仍绑定有逐行结果的那次分析', async () => {
  const fetch = mockFetch()
  const message = { ...RUN, sync: { ...RUN.sync, syncId: 'message-only', featureSchemaVersion: 'deepjit-message-java-v1' } }
  render(<ReviewCode source={snapshot} file={fileA} checks={checks} view="unified"
    onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[message, RUN]}/>)
  expect(await screen.findByText('JIT-Fine · 跨语言试用 · 研究排序')).toBeVisible()
  const runs = fetch.mock.calls.filter(([url]) => String(url).includes('/line-ranking?'))
    .map(([url]) => new URL(String(url), 'http://example.test').searchParams.get('syncId'))
  expect(runs).toEqual(['run-1'])
})

it('shows PR-wide tiers, default toggle and panel focus from a diff marker', async () => {
  mockFetch()
  render(<ReviewCode source={snapshot} file={fileA} checks={checks} view="unified"
    onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[RUN]}/>)

  expect(await screen.findByText('JIT-Fine · 跨语言试用 · 研究排序')).toBeVisible()
  const top = await screen.findByRole('button', { name: '目标第 2 行，行级研究排序 前 10%' })
  expect(top).toBeVisible()
  expect(screen.getByRole('button', { name: '目标第 3 行，行级研究排序 其余已评分' })).toBeVisible()
  expect(screen.getByRole('switch', { name: '行级排序高亮' })).toBeChecked()

  await userEvent.click(top)
  await waitFor(() => expect(document.querySelector('[data-ranking-line="head:2"]')).toHaveAttribute('data-focused', 'true'))

  await userEvent.click(screen.getByRole('switch', { name: '行级排序高亮' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: /行级研究排序 前 10%/ })).not.toBeInTheDocument())
})

it('uses the PR total denominator instead of the current file', async () => {
  mockFetch()
  render(<ReviewCode source={snapshot} file={fileB} checks={checks} view="unified"
    onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[RUN]}/>)

  expect(await screen.findByText('JIT-Fine · 跨语言试用 · 研究排序')).toBeVisible()
  expect(await screen.findByRole('button', { name: '目标第 1 行，行级研究排序 10–30%' })).toBeVisible()
  expect(screen.queryByRole('button', { name: /行级研究排序 前 10%/ })).not.toBeInTheDocument()
  expect(screen.getByText(/当前文件 1 行已排名/)).toBeVisible()
})

it('reads back why a file has no tiers', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/line-ranking?')) {
      const base = ranking()
      return response({
        ...base,
        population: { scoredLines: 0, top: 0, elevated: 0, baseline: 0, allTied: false },
        lines: [],
        files: [
          { path: 'src/a.ts', status: 'unsupported-language', reasonCodes: ['unsupported-language'], scoredLines: 0, unscoredLines: 0, unmappedLines: 0, patchComplete: true },
          base.files[1],
        ],
      })
    }
    if (url.includes('/line-evidence?')) return response(evidence('src/a.ts'))
    return response({})
  })
  render(<ReviewCode source={snapshot} file={fileA} checks={checks} view="unified"
    onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[RUN]}/>)
  expect(await screen.findByText(/模型未声明此语言/)).toBeVisible()
  expect(screen.queryByRole('button', { name: /行级研究排序/ })).not.toBeInTheDocument()
})


it('focuses the ranked commit when a different commit is selected in the workbench', async () => {
  const other = 'f'.repeat(40)
  const source = { ...snapshot, totalCommits: 2, commits: [
    { sha: other, message: 'Earlier change' }, ...snapshot.commits,
  ] }
  const queriedEvidence: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = new URL(String(input), 'http://example.test')
    if (url.pathname.endsWith('/line-ranking')) return response(ranking())
    if (url.pathname.endsWith('/line-evidence')) {
      const commit = url.searchParams.get('commitId') ?? ''
      queriedEvidence.push(commit)
      const payload = evidence('src/a.ts')
      return response({ ...payload, commits: commit === HEAD ? payload.commits : [] })
    }
    return response({})
  })
  render(<ReviewCode source={source} file={fileA} checks={checks} view="unified"
    onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[RUN]} selectedCommit={other}/>)

  await userEvent.click(await screen.findByRole('button', { name: '目标第 2 行，行级研究排序 前 10%' }))
  await waitFor(() => expect(queriedEvidence).toContain(HEAD))
  await waitFor(() => {
    const focusedRow = document.querySelector('[data-ranking-line="head:2"]')
    expect(focusedRow).toHaveAttribute('data-focused', 'true')
    expect(focusedRow).toHaveFocus()
  })
})


it('clears the current tiers while switching to a different saved analysis', async () => {
  const next = { ...RUN, sync: { ...RUN.sync, syncId: 'run-2' } }
  let resolveNext: (value: Response) => void = () => {}
  const pending = new Promise<Response>(resolve => { resolveNext = resolve })
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = new URL(String(input), 'http://example.test')
    if (url.pathname.endsWith('/line-ranking')) {
      return url.searchParams.get('syncId') === 'run-2' ? pending : response(ranking())
    }
    if (url.pathname.endsWith('/line-evidence')) {
      return response({ ...evidence('src/a.ts'), syncId: url.searchParams.get('syncId') })
    }
    return response({})
  })
  render(<ReviewCode source={snapshot} file={fileA} checks={checks} view="unified"
    onViewChange={vi.fn()} onAdd={vi.fn()} analyses={[RUN, next]}/>)

  await userEvent.click(await screen.findByRole('button', { name: '目标第 2 行，行级研究排序 前 10%' }))
  expect(await screen.findByText(/PR 第 1 位/)).toBeVisible()
  await userEvent.selectOptions(screen.getByLabelText('行级分析记录'), 'run-2')
  expect(screen.queryByRole('button', { name: /行级研究排序 前 10%/ })).not.toBeInTheDocument()
  const value = ranking()
  resolveNext(response({ ...value, syncId: 'run-2', model: { ...value.model, name: '第二个行级模型' } }))
  expect(await screen.findByText('第二个行级模型 · 研究排序')).toBeVisible()
  expect(await screen.findByRole('button', { name: '目标第 2 行，行级研究排序 前 10%' })).toBeVisible()
})
