import { render, screen } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'

import { CheckPublicationPanel } from '@/features/reviews/components/CheckPublicationPanel'
import { PROJECT, response } from '@/features/projects/projectActivity.fixture'

afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

const publication = (changes = {}) => ({
  repositoryId: PROJECT,
  enabled: false,
  canManage: true,
  reason: null,
  githubLogin: 'octocat',
  installation: { installationId: '7', accountLogin: 'octocat', accountType: 'User' },
  lastPublication: null,
  checkName: 'JIT 风险估计（未校准）',
  ...changes,
})

it('requires the public confirmation before enabling', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_path, init) =>
    response(init?.method === 'PUT'
      ? publication({ enabled: true })
      : publication()))
  render(<CheckPublicationPanel repositoryId={PROJECT}/>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: '开启 Check 发布' }))
  expect(screen.getByText('模型名称和分数将公开显示在 GitHub')).toBeVisible()
  await user.click(screen.getByRole('button', { name: '确认开启' }))
  expect(await screen.findByText('已开启')).toBeVisible()
  const put = fetch.mock.calls.find(([, init]) => init?.method === 'PUT')
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({ enabled: true, confirmPublic: true })
})

it('disables an enabled project and keeps the last state', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_path, init) =>
    response(init?.method === 'PUT'
      ? publication({ enabled: false, lastPublication: {
        status: 'completed', errorCode: null, errorMessage: null, attempts: 1,
        updatedAt: '2026-12-10T00:00:00Z',
      } })
      : publication({ enabled: true, lastPublication: {
        status: 'completed', errorCode: null, errorMessage: null, attempts: 1,
        updatedAt: '2026-12-10T00:00:00Z',
      } })))
  render(<CheckPublicationPanel repositoryId={PROJECT}/>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: '关闭 Check 发布' }))
  expect(await screen.findByText('未开启')).toBeVisible()
  expect(screen.getByText(/最近发布成功/)).toBeVisible()
})

it('shows the server rejection reason and no toggle without ownership', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(publication({
    canManage: false, reason: '只有项目所有者可以管理 GitHub Check 发布',
  })))
  render(<CheckPublicationPanel repositoryId={PROJECT}/>)
  expect(await screen.findByText('只有项目所有者可以管理 GitHub Check 发布')).toBeVisible()
  expect(screen.queryByRole('button', { name: /开启 Check 发布|关闭 Check 发布/ })).not.toBeInTheDocument()
})

it('surfaces a rejected enable and keeps the panel disabled', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_path, init) =>
    init?.method === 'PUT'
      ? response({ error: { code: 'CHECK_PUBLICATION_FORBIDDEN', message: '没有仓库写权限', requestId: 'r' } }, 403)
      : response(publication()))
  render(<CheckPublicationPanel repositoryId={PROJECT}/>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: '开启 Check 发布' }))
  await user.click(screen.getByRole('button', { name: '确认开启' }))
  expect(await screen.findByText('没有仓库写权限')).toBeVisible()
  expect(screen.getByText('未开启')).toBeVisible()
})
