import { render, screen, within, TEST_REVIEW_ACCOUNT } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { EVENT_READ_KEY, NotificationEntry, ProjectEvents, eventRoute } from '@/features/projects/components/ProjectActivity'
import { accountWorkKey, createWork, readWorks, saveWork } from '@/features/reviews/prReview'

const READ_KEY = `${EVENT_READ_KEY}:${encodeURIComponent(TEST_REVIEW_ACCOUNT)}`

import { snapshot } from '@/features/reviews/prReview.fixture'
import { event, PROJECT, response } from '@/features/projects/projectActivity.fixture'
afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })
it('marks notifications read locally and syncs read state without touching review work', async () => {
  const work = createWork(snapshot()); work.rounds.v1.scratch = '私人笔记'; saveWork(TEST_REVIEW_ACCOUNT, work)
  const before = localStorage.getItem(accountWorkKey(TEST_REVIEW_ACCOUNT)), navigate = vi.fn()
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => response({ events: [event()], total: 1, limit: 20, offset: 0 }))
  render(<ProjectEvents navigate={navigate}/>); const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: '查看固定来源' }))
  expect(navigate).toHaveBeenCalledWith({ name: 'pr-work', repositoryId: PROJECT, owner: 'example', repositoryName: 'project', number: 12, snapshotId: 'v2' })
  expect(JSON.parse(localStorage.getItem(READ_KEY)!)).toEqual(['event-1'])
  expect(localStorage.getItem(accountWorkKey(TEST_REVIEW_ACCOUNT))).toBe(before)
  expect(fetch.mock.calls.every(([url, init]) => !String(url).includes('/review-works') && init?.body === undefined || String(url).includes('/reminder-reads'))).toBe(true)
})
it('does not create a work sheet for server facts and falls back to fixed analysis identity', async () => {
  const fact = event({ owner: null, name: null })
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => response({ events: [fact], total: 1, limit: 20, offset: 0 }))
  render(<ProjectEvents navigate={vi.fn()}/>)
  await screen.findByText('新版本分析就绪')
  expect(readWorks(TEST_REVIEW_ACCOUNT)).toEqual([])
  expect(eventRoute(fact)).toEqual({ name: 'analysis', repositoryId: PROJECT, viewSyncId: 's2', view: 'commits' })
})
it('keeps malformed local read storage untouched and surfaces recovery instead of clearing it', async () => {
  localStorage.setItem(READ_KEY, 'malformed')
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => response({ events: [event()], total: 1, limit: 20, offset: 0 }))
  render(<ProjectEvents navigate={vi.fn()}/>); const user = userEvent.setup()
  await screen.findByText('新版本分析就绪')
  expect(screen.queryByRole('button', { name: '标为已读' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: '查看固定来源' }))
  expect(localStorage.getItem(READ_KEY)).toBe('malformed')
  expect(screen.getAllByRole('alert').length).toBeGreaterThan(0)
})

it('previews recent notifications without leaving the current page', async () => {
  const navigate = vi.fn()
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
    response({ events: [event()], total: 1, limit: 20, offset: 0 }))
  render(<NotificationEntry navigate={navigate}/>)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '站内提醒' }))
  const panel = await screen.findByRole('dialog', { name: '最近提醒' })
  expect(await within(panel).findByText('新版本分析就绪')).toBeVisible()
  expect(navigate).not.toHaveBeenCalled()
  await user.click(within(panel).getByRole('button', { name: /新版本分析就绪/ }))
  expect(navigate).toHaveBeenCalledWith({ name: 'pr-work', repositoryId: PROJECT, owner: 'example', repositoryName: 'project', number: 12, snapshotId: 'v2' })
  expect(JSON.parse(localStorage.getItem(READ_KEY)!)).toEqual(['event-1'])
})
