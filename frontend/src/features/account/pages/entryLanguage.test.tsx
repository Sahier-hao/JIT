import { render, screen } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { LandingPage } from '@/features/account/pages/LandingPage'
import { LoginPage } from '@/features/account/pages/LoginPage'

// 入口页语言切换：默认中文保持既有口径；切换后写入 localStorage 并跨页共享。
beforeEach(() => window.localStorage.removeItem('jit-entry-language'))
afterEach(() => {
  window.localStorage.removeItem('jit-entry-language')
  vi.restoreAllMocks()
})

it('defaults to Chinese and switches the landing page to English', async () => {
  render(<LandingPage navigate={vi.fn()} session={null}/>)
  expect(screen.getByRole('heading', { name: /把提交数据变成/ })).toBeVisible()
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Switch to English' }))
  expect(screen.getByRole('heading', { name: /Turn commit data into review cues/ })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Sign in / Register' })).toBeVisible()
  expect(window.localStorage.getItem('jit-entry-language')).toBe('en')
})

it('keeps the English choice on the login page and switches back to Chinese', async () => {
  window.localStorage.setItem('jit-entry-language', 'en')
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json({ authenticated: false, username: null }))
  render(<LoginPage route={{ name: 'login', role: 'user' }} session={null} navigate={vi.fn()} onUser={vi.fn()}/>)
  expect(screen.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()
  expect(screen.getByLabelText('User username')).toBeVisible()
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '切换到中文' }))
  expect(screen.getByRole('heading', { name: '登录工作区' })).toBeVisible()
  expect(screen.getByLabelText('用户账户名')).toBeVisible()
  expect(window.localStorage.getItem('jit-entry-language')).toBe('zh')
})

it('keeps the Chinese login flow intact without any stored choice', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input).endsWith('/api/user/login')) {
      return Response.json({ authenticated: true, username: 'reader' })
    }
    return Response.json({ authenticated: false, username: null })
  })
  const onUser = vi.fn()
  render(<LoginPage route={{ name: 'login', role: 'user' }} session={null} navigate={vi.fn()} onUser={onUser}/>)
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('用户账户名'), 'reader')
  await user.type(screen.getByLabelText('用户密码'), 'reader-pass-1')
  await user.click(screen.getByRole('button', { name: '登录' }))
  expect(onUser).toHaveBeenCalledWith({ authenticated: true, username: 'reader', status: 'authenticated' })
})