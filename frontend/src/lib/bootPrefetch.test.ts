import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { apiRequest } from '@/lib/apiClient'
import { CancelledError } from '@/lib/apiContract'
import {
  BOOT_PREFETCH_TTL_MS, adoptBootPrefetch, confirmBootIdentity,
  invalidateBootPrefetch, takeBootPrefetch, type BootPrefetchEntrySeed,
} from '@/lib/bootPrefetch'
import { userLogin, userLogout, userSession } from '@/features/account/sessionClient'

const DATASETS_PATH = '/api/v1/user/datasets?scope=usable'
const SESSION_PATH = '/api/user/session'

function seed(entries: BootPrefetchEntrySeed[], routeHash = window.location.hash || '#/my-data') {
  window.__jitBootPrefetch = { routeHash, startedAt: Date.now(), entries }
  adoptBootPrefetch()
}

function entry(scope: 'session' | 'private', path: string, promise: Promise<unknown>, abort = vi.fn()): BootPrefetchEntrySeed {
  return { scope, path, promise, abort }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function json(body: unknown, status = 200): Response {
  return Response.json(body, { status })
}

function fallbackResponse() {
  return vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ source: 'fetch' }))
}

beforeEach(() => {
  window.history.replaceState(null, '', '/#/my-data')
  window.__jitBootPrefetch = undefined
})

afterEach(() => {
  invalidateBootPrefetch()
  window.__jitBootPrefetch = undefined
  vi.useRealTimers()
  vi.restoreAllMocks()
})

it('consumes the session and private prefetches once for the confirmed first-screen identity', async () => {
  const sessionAbort = vi.fn()
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' })), sessionAbort),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }], limit: 10 })), datasetAbort),
  ])
  const fetch = fallbackResponse()

  expect(await userSession()).toEqual({ authenticated: true, username: 'alice', status: 'authenticated' })
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ datasets: [{ dataset: 'alice-data' }], limit: 10 })
  expect(fetch).not.toHaveBeenCalled()

  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(datasetAbort).not.toHaveBeenCalled()
  expect(sessionAbort).not.toHaveBeenCalled()
})

it('discards private prefetch when switching accounts before it is consumed', async () => {
  const datasetDeferred = deferred<Response>()
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, datasetDeferred.promise, datasetAbort),
  ])
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input) === '/api/user/login') return json({ authenticated: true, username: 'bob' })
    return json({ datasets: [{ dataset: 'bob-data' }] })
  })
  await userSession()
  expect(await userLogin('bob', 'pw-123456')).toEqual({ authenticated: true, username: 'bob', status: 'authenticated' })
  expect(datasetAbort).toHaveBeenCalledOnce()

  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ datasets: [{ dataset: 'bob-data' }] })
  expect(fetch.mock.calls.some(([url]) => String(url) === DATASETS_PATH)).toBe(true)
  datasetDeferred.resolve(json({ datasets: [{ dataset: 'alice-data' }] }))
  await Promise.resolve()
})

it('invalidates private prefetch on logout and never exposes it after re-login', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }] })), datasetAbort),
  ])
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => json({}))
  await userSession()
  await userLogout()
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({})
  expect(fetch.mock.calls.some(([url]) => String(url) === DATASETS_PATH)).toBe(true)
})

it('discards an anonymous session and its private prefetch without consuming stale data', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: false, username: null }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }] })), datasetAbort),
  ])
  fallbackResponse()
  expect(await userSession()).toEqual({ authenticated: false, username: null, status: 'anonymous' })
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
})

it('refuses private prefetch before the boot identity is confirmed', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }] })), datasetAbort),
  ])
  const fetch = fallbackResponse()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('drops a non-2xx prefetched response and lets the regular request decide the outcome', async () => {
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ error: { code: 'UNAUTHENTICATED', message: 'stale' } }, 401))),
  ])
  const fetch = fallbackResponse()
  await userSession()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('drops a network-failed prefetched response and falls back to fetch', async () => {
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.reject(new TypeError('offline'))),
  ])
  const fetch = fallbackResponse()
  await userSession()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('expires an unconsumed prefetch after the boot TTL and aborts it', async () => {
  vi.useFakeTimers()
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }] })), datasetAbort),
  ])
  const fetch = fallbackResponse()
  await userSession()
  vi.advanceTimersByTime(BOOT_PREFETCH_TTL_MS + 1)
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(takeBootPrefetch(DATASETS_PATH)).toBeNull()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('cancels the pending prefetch when the consuming request aborts', async () => {
  const datasetDeferred = deferred<Response>()
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, datasetDeferred.promise, datasetAbort),
  ])
  const fetch = fallbackResponse()
  await userSession()
  const controller = new AbortController()
  const pending = apiRequest({ path: DATASETS_PATH, method: 'GET', signal: controller.signal })
  controller.abort()
  await expect(pending).rejects.toBeInstanceOf(CancelledError)
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(fetch).not.toHaveBeenCalled()
})

it('rejects immediately when the request signal is already aborted', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('private', DATASETS_PATH, new Promise<Response>(() => {}), datasetAbort),
  ])
  confirmBootIdentity(true, 'alice')
  const controller = new AbortController()
  controller.abort()
  await expect(apiRequest({ path: DATASETS_PATH, method: 'GET', signal: controller.signal }))
    .rejects.toBeInstanceOf(CancelledError)
  expect(datasetAbort).toHaveBeenCalledOnce()
})

it('invalidates remaining prefetches when the route location changes', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }] })), datasetAbort),
  ])
  const fetch = fallbackResponse()
  await userSession()
  window.history.replaceState(null, '', '/#/projects')
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ source: 'fetch' })
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('invalidates prefetches when a different identity is confirmed', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, new Promise<Response>(() => {}), datasetAbort),
  ])
  await userSession()
  confirmBootIdentity(true, 'bob')
  expect(datasetAbort).toHaveBeenCalledOnce()
  expect(takeBootPrefetch(DATASETS_PATH)).toBeNull()
})

it('only consumes exact GET paths and leaves prefetches alone for other methods', async () => {
  const datasetAbort = vi.fn()
  seed([
    entry('session', SESSION_PATH, Promise.resolve(json({ authenticated: true, username: 'alice' }))),
    entry('private', DATASETS_PATH, Promise.resolve(json({ datasets: [{ dataset: 'alice-data' }] })), datasetAbort),
  ])
  const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ source: 'fetch' }))
  await userSession()
  expect(await apiRequest({ path: DATASETS_PATH, method: 'POST', body: {} })).toEqual({ source: 'fetch' })
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(await apiRequest({ path: DATASETS_PATH, method: 'GET' })).toEqual({ datasets: [{ dataset: 'alice-data' }] })
})

it('entry HTML prefetches the session and full first-page data within the boot route', async () => {
  const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')
  const match = /<script>\s*\/\/ 首屏入口[\s\S]*?<\/script>/.exec(html)
  expect(match).not.toBeNull()
  const script = match![0].replace(/^<script>/, '').replace(/<\/script>$/, '')
  const calls: string[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    calls.push(String(input))
    return json({})
  })
  window.history.replaceState(null, '', '/#/my-predictions/batch-42')
  new Function('window', 'fetch', 'AbortController', 'Date', script)(window, fetchMock, AbortController, Date)
  expect(window.__jitBootPrefetch?.routeHash).toBe('#/my-predictions/batch-42')
  expect(calls).toEqual([
    '/api/user/session',
    '/api/v1/user/prediction-batches/batch-42?limit=50&offset=0&sort=risk',
  ])

  calls.length = 0
  window.__jitBootPrefetch = undefined
  window.history.replaceState(null, '', '/#/my-data?datasetVersion=v1')
  new Function('window', 'fetch', 'AbortController', 'Date', script)(window, fetchMock, AbortController, Date)
  expect(calls).toEqual([
    '/api/user/session',
    '/api/v1/user/datasets?scope=usable',
  ])

  calls.length = 0
  window.__jitBootPrefetch = undefined
  window.history.replaceState(null, '', '/#/projects')
  new Function('window', 'fetch', 'AbortController', 'Date', script)(window, fetchMock, AbortController, Date)
  expect(calls).toEqual(['/api/user/session'])
})
