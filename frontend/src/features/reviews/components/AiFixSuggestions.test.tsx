import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'

import { AiFixSuggestions } from '@/features/reviews/components/AiFixSuggestions'
import { ReviewAccountProvider } from '@/features/reviews/reviewAccount'
import type { PRFile, PRSnapshot } from '@/features/reviews/prReviewClient'
import { aiRequest } from '@/features/reviews/aiSuggestions.fixture'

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
const FILE: PRFile = {
  path: 'src/main/java/demo/ReviewHandler.java', previousPath: null,
  blobSha: 'c'.repeat(40), status: 'modified', additions: 5, deletions: 1,
  patch: '@@ -1 +1 @@', patchComplete: true,
}

function settings(eligible: boolean, reasonCode: string | null = null) {
  const key = {
    configured: eligible, needsReentry: false, maskedKey: eligible ? 'sk-…abcd' : null,
    model: eligible ? 'deepseek-chat' : null, baseUrl: 'https://api.deepseek.com',
    models: ['deepseek-chat', 'deepseek-reasoner'],
    lastVerifiedAt: null, lastVerifiedStatus: null,
  }
  return {
    ...key,
    availability: {
      snapshotId: 'snap-1',
      repository: {
        state: reasonCode === 'AI_PUBLIC_REPOSITORY_REQUIRED' ? 'private' : 'public',
        owner: 'example', name: 'project', checkedAt: '2026-12-13T00:00:00Z',
        reason: reasonCode ? '该仓库是私有仓库' : null,
      },
      key,
      eligible,
      reasonCode,
      reason: reasonCode === 'AI_PUBLIC_REPOSITORY_REQUIRED'
        ? '该仓库是私有仓库，不能发送给 DeepSeek'
        : reasonCode === 'DEEPSEEK_KEY_REQUIRED'
          ? '请先在个人中心接入自己的 DeepSeek API Key'
          : null,
      notice: '将把以上公开代码片段发送到 DeepSeek',
    },
  }
}

function wrap(account: string, generation: number, children: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={client}>
    <ReviewAccountProvider value={{ status: 'authenticated', account, generation }}>
      {children}
    </ReviewAccountProvider>
  </QueryClientProvider>
}

let listValue: ReturnType<typeof aiRequest>[] = []
let settingsValue = settings(true)

beforeEach(() => {
  listValue = []
  settingsValue = settings(true)
  vi.restoreAllMocks()
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (path, init) => {
    const url = String(path)
    if (url.includes('/api/v1/user/deepseek?')) return Response.json(settingsValue)
    if (url.includes('/api/v1/user/ai-review-requests') && init?.method === 'POST') {
      return Response.json({
        request: { ...aiRequest(), status: 'running', suggestions: [], completedAt: null },
        reused: false, notice: '将把以上公开代码片段发送到 DeepSeek',
      })
    }
    if (url.includes('/api/v1/user/ai-review-requests')) {
      return Response.json({ snapshotId: 'snap-1', requests: listValue, notice: '将把以上公开代码片段发送到 DeepSeek' })
    }
    return new Response('not found', { status: 404 })
  })
})

describe('AiFixSuggestions', () => {
  it('guides an account without a key to the profile and does not generate', async () => {
    settingsValue = settings(false, 'DEEPSEEK_KEY_REQUIRED')
    const onProfile = vi.fn()
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={onProfile}/>))
    expect(await screen.findByText('请先在个人中心接入自己的 DeepSeek API Key')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: '去个人中心接入' }))
    expect(onProfile).toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: '生成建议' })).not.toBeInTheDocument()
  })

  it('renders completed suggestions as text and adds a draft with AI source', async () => {
    listValue = [aiRequest()]
    const onAdd = vi.fn()
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={onAdd} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByText('将把以上公开代码片段发送到 DeepSeek')).toBeVisible()
    expect(screen.getByText('AI 生成 · DeepSeek · deepseek-chat · 未验证')).toBeVisible()
    expect(screen.getByText('空 catch 忽略异常')).toBeVisible()
    expect(screen.getByText('丢弃 1 条未通过校验的建议')).toBeVisible()
    expect(screen.getByText('目标行 4')).toBeVisible()
    expect(screen.getByText('输入行 1–6')).toBeVisible()
    expect(screen.queryByText('输入截断，仅基于该片段')).not.toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: '加入问题草稿' }))
    const question = onAdd.mock.calls[0][0]
    expect(question.ai.requestId).toBe('request-1')
    expect(question.ai.evidenceUrl).toBe('https://github.com/example/project/blob/' + 'b'.repeat(40)
      + '/src/main/java/demo/ReviewHandler.java#L4')
    expect(question.body).toContain('AI 生成 · DeepSeek · deepseek-chat · 未验证')
  })

  it('shows the actual truncated input range on the request card', async () => {
    const base = aiRequest()
    listValue = [aiRequest({
      input: { ...base.input, snippet: { startLine: 2, endLine: 40, lineCount: 39, charCount: 12000, truncated: true } },
    })]
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByText('输入行 2–40')).toBeVisible()
    expect(screen.getByText('输入截断，仅基于该片段')).toBeVisible()
  })

  it('replaces the empty state with a retry when the suggestion list fails', async () => {
    let failList = true
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (path, init) => {
      const url = String(path)
      if (url.includes('/api/v1/user/deepseek?')) return Response.json(settingsValue)
      if (url.includes('/api/v1/user/ai-review-requests') && init?.method !== 'POST') {
        if (failList) {
          return new Response(JSON.stringify({ error: { code: 'INTERNAL', message: '建议列表读取失败', requestId: 'r-1' } }),
            { status: 500, headers: { 'Content-Type': 'application/json' } })
        }
        return Response.json({ snapshotId: 'snap-1', requests: [], notice: '将把以上公开代码片段发送到 DeepSeek' })
      }
      return new Response('not found', { status: 404 })
    })
    const user = userEvent.setup()
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByText('建议列表读取失败')).toBeVisible()
    expect(screen.queryByText('尚无已保存建议。')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '生成建议' })).toBeDisabled()
    failList = false
    await user.click(screen.getByRole('button', { name: '重试读取建议' }))
    await waitFor(() => expect(screen.getByRole('button', { name: '生成建议' })).toBeEnabled())
    expect(screen.getByText('尚无已保存建议。')).toBeVisible()
  })

  it('accepts a 500-line selection and rejects 501 lines', async () => {
    const view = render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={1} endLine={500} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByRole('button', { name: '生成建议' })).toBeEnabled()
    expect(screen.queryByText('一次最多选择 500 行')).not.toBeInTheDocument()
    view.rerender(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={1} endLine={501} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByText('一次最多选择 500 行')).toBeVisible()
    expect(screen.getByRole('button', { name: '生成建议' })).toBeDisabled()
  })

  it('generates a new request and keeps the selected range', async () => {
    const user = userEvent.setup()
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    await user.click(await screen.findByRole('button', { name: '生成建议' }))
    await waitFor(() => {
      const post = vi.mocked(fetch).mock.calls.find(([, init]) => init?.method === 'POST')
      expect(post).toBeTruthy()
      expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
        snapshotId: 'snap-1', path: FILE.path, side: 'head', startLine: 4, endLine: 4,
      })
    })
  })

  it('rejects a private repository server-side and hides generation', async () => {
    settingsValue = settings(false, 'AI_PUBLIC_REPOSITORY_REQUIRED')
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByText('该仓库是私有仓库，不能发送给 DeepSeek')).toBeVisible()
    expect(screen.queryByRole('button', { name: '生成建议' })).not.toBeInTheDocument()
  })

  it('withdraws the previous account suggestions when the account changes', async () => {
    listValue = [aiRequest()]
    const view = render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    expect(await screen.findByText('空 catch 忽略异常')).toBeVisible()
    listValue = []
    view.rerender(wrap('bob', 2, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={4} endLine={4} onAdd={vi.fn()} onOpenProfile={vi.fn()}/>))
    await waitFor(() => expect(screen.queryByText('空 catch 忽略异常')).not.toBeInTheDocument())
  })

  it('sends one explicit file-change request when an auto request token arrives', async () => {
    const handled = vi.fn()
    const view = render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={10} endLine={12} onAdd={vi.fn()} onOpenProfile={vi.fn()}
      autoRequest={{ token: 1, startLine: 10, endLine: 12 }} onAutoRequestHandled={handled}/>))
    await waitFor(() => {
      const posts = vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === 'POST')
      expect(posts).toHaveLength(1)
      expect(JSON.parse(String(posts[0][1]?.body))).toMatchObject({
        snapshotId: 'snap-1', path: FILE.path, side: 'head', startLine: 10, endLine: 12,
      })
    })
    expect(handled).toHaveBeenCalledTimes(1)
    view.rerender(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={10} endLine={12} onAdd={vi.fn()} onOpenProfile={vi.fn()}
      autoRequest={{ token: 1, startLine: 10, endLine: 12 }} onAutoRequestHandled={handled}/>))
    expect(vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
  })

  it('does not auto-generate without an eligible DeepSeek key and keeps profile guidance', async () => {
    settingsValue = settings(false, 'DEEPSEEK_KEY_REQUIRED')
    const handled = vi.fn()
    render(wrap('alice', 1, <AiFixSuggestions source={SNAPSHOT} file={FILE} side="head"
      startLine={10} endLine={12} onAdd={vi.fn()} onOpenProfile={vi.fn()}
      autoRequest={{ token: 1, startLine: 10, endLine: 12 }} onAutoRequestHandled={handled}/>))
    expect(await screen.findByText('请先在个人中心接入自己的 DeepSeek API Key')).toBeVisible()
    expect(vi.mocked(fetch).mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
    expect(handled).not.toHaveBeenCalled()
  })
})
