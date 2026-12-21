import { render, screen, waitFor } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import { ReviewCode } from '@/features/reviews/components/ReviewCode'
import type { PRFile, PRSnapshot } from '@/features/reviews/prReviewClient'
import type { PRCandidateChecks } from '@/features/reviews/usePRCandidateChecks'
import { aiRequest } from '@/features/reviews/aiSuggestions.fixture'

const FILE_PATH = 'src/main/java/demo/ReviewHandler.java'
const SNAPSHOT: PRSnapshot = {
  snapshotId: 'snap-1', repositoryId: 'repo-1', owner: 'example', name: 'project',
  number: 12, title: 'Fix handler', author: 'author',
  url: 'https://github.com/example/project/pull/12',
  updatedAt: '2026-12-13T00:00:00Z', remoteState: 'open',
  body: '', baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40),
  baseBranch: 'main', headBranch: 'feature', baseRepository: 'example/project',
  headRepository: 'example/project', capturedAt: '2026-12-13T00:00:00Z',
  files: [], totalFiles: 1, filesComplete: true,
  commits: [{ sha: 'b'.repeat(40), message: 'handle review' }],
  totalCommits: 1, commitsComplete: true,
}
const CHECKS = {
  fileResult: () => ({ candidates: [], label: '', ruleSet: null }),
  error: () => undefined,
  run: vi.fn(),
  canCheck: true,
} as unknown as PRCandidateChecks

function file(patch: string): PRFile {
  return { path: FILE_PATH, previousPath: null, blobSha: 'c'.repeat(40), status: 'modified',
    additions: 3, deletions: 0, patch, patchComplete: true }
}
function settings() {
  const key = {
    configured: true, needsReentry: false, maskedKey: 'sk-…abcd', model: 'deepseek-chat',
    baseUrl: 'https://api.deepseek.com', models: ['deepseek-chat', 'deepseek-reasoner'],
    lastVerifiedAt: null, lastVerifiedStatus: null,
  }
  return {
    ...key,
    availability: {
      snapshotId: 'snap-1',
      repository: { state: 'public', owner: 'example', name: 'project', checkedAt: '2026-12-13T00:00:00Z', reason: null },
      key, eligible: true, reasonCode: null, reason: null,
      notice: '将把以上公开代码片段发送到 DeepSeek',
    },
  }
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.includes('/api/v1/user/deepseek?')) return Response.json(settings())
    if (url.includes('/api/v1/user/ai-review-requests') && init?.method === 'POST') {
      return Response.json({
        request: { ...aiRequest(), status: 'running', suggestions: [], completedAt: null, startLine: 10, endLine: 12 },
        reused: false, notice: '将把以上公开代码片段发送到 DeepSeek',
      })
    }
    if (url.includes('/api/v1/user/ai-review-requests')) {
      return Response.json({ snapshotId: 'snap-1', requests: [], notice: '将把以上公开代码片段发送到 DeepSeek' })
    }
    return new Response('not found', { status: 404 })
  })
})

it('sends one AI review request for the whole changed range of the current file', async () => {
  const user = userEvent.setup()
  render(<ReviewCode source={SNAPSHOT} file={file('@@ -0,0 +10,3 @@\n+a\n+b\n+c\n')} checks={CHECKS}
    view="unified" onViewChange={vi.fn()} onAdd={vi.fn()} onAddAi={vi.fn()}/>)
  await user.click(screen.getByRole('button', { name: 'AI 审查此文件改动' }))
  expect(await screen.findByRole('region', { name: 'AI 修复建议' })).toBeVisible()
  await waitFor(() => {
    const posts = vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === 'POST')
    expect(posts).toHaveLength(1)
    expect(JSON.parse(String(posts[0][1]?.body))).toMatchObject({
      snapshotId: 'snap-1', path: FILE_PATH, side: 'head', startLine: 10, endLine: 12,
    })
  })
})

it('refuses to auto-send when the changed range exceeds the 500-line limit', async () => {
  const user = userEvent.setup()
  render(<ReviewCode source={SNAPSHOT} file={file('@@ -0,0 +1,1 @@\n+one\n@@ -500,0 +501,1 @@\n+two\n')} checks={CHECKS}
    view="unified" onViewChange={vi.fn()} onAdd={vi.fn()} onAddAi={vi.fn()}/>)
  await user.click(screen.getByRole('button', { name: 'AI 审查此文件改动' }))
  expect(await screen.findByText(/当前文件改动跨 501 行，超过单次 500 行上限；已把范围设为第 1–500 行/)).toBeVisible()
  expect(screen.getByLabelText('AI 建议起始行')).toHaveValue(1)
  expect(screen.getByLabelText('AI 建议结束行')).toHaveValue(500)
  expect(vi.mocked(fetch).mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
})

it('refuses to auto-send when the patch has no target-side added lines', async () => {
  const user = userEvent.setup()
  render(<ReviewCode source={SNAPSHOT} file={file('@@ -1 +1,0 @@\n-old\n')} checks={CHECKS}
    view="unified" onViewChange={vi.fn()} onAdd={vi.fn()} onAddAi={vi.fn()}/>)
  await user.click(screen.getByRole('button', { name: 'AI 审查此文件改动' }))
  expect(await screen.findByText('固定 patch 中没有目标侧新增行，无法审查文件改动')).toBeVisible()
  expect(vi.mocked(fetch).mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
})
