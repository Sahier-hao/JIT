import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'

import { ProfileDialog } from '@/features/account/components/ProfileDialog'

function profileResponse(username: string) {
  return Response.json({
    username, displayName: username, createdAt: 1700000000,
    datasetCount: 0, modelCount: 0, experimentCount: 0,
    github: { connected: false, login: null },
  })
}

function deepseekResponse(maskedKey: string) {
  return Response.json({
    configured: true, needsReentry: false, maskedKey,
    model: 'deepseek-chat', baseUrl: 'https://api.deepseek.com',
    models: ['deepseek-chat', 'deepseek-reasoner'],
    lastVerifiedAt: null, lastVerifiedStatus: null,
  })
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(done => { resolve = done })
  return { promise, resolve }
}

function renderDialog(account: string) {
  return <ProfileDialog open onOpenChange={vi.fn()} onLoginRequired={vi.fn()} navigate={vi.fn()} account={account}/>
}

afterEach(() => vi.restoreAllMocks())

it('shows a retry instead of loading forever when DeepSeek status fails', async () => {
  let deepseekCalls = 0
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/api/v1/user/profile')) return profileResponse('alice')
    if (url.includes('/api/v1/user/training-experiments')) return Response.json({ experiments: [] })
    if (url.includes('/api/v1/user/models')) return Response.json({ models: [] })
    if (url.includes('/api/v1/user/deepseek')) {
      deepseekCalls += 1
      if (deepseekCalls === 1) {
        return new Response(JSON.stringify({ error: { code: 'INTERNAL', message: '接入状态读取失败', requestId: 'r-1' } }),
          { status: 500, headers: { 'Content-Type': 'application/json' } })
      }
      return deepseekResponse('sk-…abcd')
    }
    return new Response('not found', { status: 404 })
  })
  const user = userEvent.setup()
  render(renderDialog('alice'))
  await user.click(await screen.findByRole('tab', { name: 'DeepSeek' }))
  expect(await screen.findByText('接入状态读取失败')).toBeVisible()
  expect(screen.queryByText('正在读取 DeepSeek 接入状态')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: '重试读取接入状态' }))
  expect(await screen.findByText('已接入 · sk-…abcd · deepseek-chat')).toBeVisible()
})

it('ignores a previous account response that resolves after switching accounts', async () => {
  const aliceProfile = deferred<Response>()
  const aliceDeepseek = deferred<Response>()
  let profileCalls = 0
  let deepseekCalls = 0
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/api/v1/user/profile')) {
      profileCalls += 1
      return profileCalls === 1 ? aliceProfile.promise : profileResponse('bob')
    }
    if (url.includes('/api/v1/user/training-experiments')) return Response.json({ experiments: [] })
    if (url.includes('/api/v1/user/models')) return Response.json({ models: [] })
    if (url.includes('/api/v1/user/deepseek')) {
      deepseekCalls += 1
      return deepseekCalls === 1 ? aliceDeepseek.promise : deepseekResponse('sk-…bobb')
    }
    return new Response('not found', { status: 404 })
  })
  const view = render(renderDialog('alice'))
  await waitFor(() => {
    expect(profileCalls).toBe(1)
    expect(deepseekCalls).toBe(1)
  })
  view.rerender(renderDialog('bob'))
  expect(await screen.findByText('bob · @bob')).toBeVisible()
  const user = userEvent.setup()
  await user.click(screen.getByRole('tab', { name: 'DeepSeek' }))
  expect(await screen.findByText('已接入 · sk-…bobb · deepseek-chat')).toBeVisible()
  await act(async () => {
    aliceProfile.resolve(profileResponse('alice'))
    aliceDeepseek.resolve(deepseekResponse('sk-…alice'))
    await Promise.resolve()
  })
  expect(screen.queryByText('alice · @alice')).not.toBeInTheDocument()
  expect(screen.queryByText('已接入 · sk-…alice · deepseek-chat')).not.toBeInTheDocument()
  expect(screen.getByText('bob · @bob')).toBeVisible()
})
