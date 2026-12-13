import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError } from '@/lib/apiContract'
import { apiRequest, apiRequestWithStatus } from '@/lib/apiClient'
import { parseWork, readWorks, replaceLocalWork, type PRWork } from '@/features/reviews/prReview'

const OUTBOX_PREFIX = 'jit:pr-review:outbox:v1:'
const REVISION_PREFIX = 'jit:pr-review:server-revision:v1:'
const CONFLICT_PREFIX = 'jit:pr-review:conflict:v1:'
const MAX_OUTBOX = 100

export interface ReviewWorkEnvelope {
  key: string
  revision: number
  savedAt: string
  work: PRWork
}
export interface ReviewSyncConflict {
  key: string
  local: PRWork
  server: ReviewWorkEnvelope
}
export type ReviewSyncStatus = 'idle' | 'syncing' | 'pending' | 'offline' | 'conflict' | 'error'
export interface ReviewSyncState {
  status: ReviewSyncStatus
  pending: number
  conflicts: ReviewSyncConflict[]
  error: string
}

const emptyState: ReviewSyncState = { status: 'idle', pending: 0, conflicts: [], error: '' }
const message = (error: unknown) => error instanceof Error ? error.message : '同步失败，请重试'

function readMap<T>(key: string): Record<string, T> {
  try {
    const raw = JSON.parse(localStorage.getItem(key) ?? '{}')
    return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw as Record<string, T> : {}
  } catch { return {} }
}
function writeMap<T>(key: string, value: Record<string, T>): void {
  if (Object.keys(value).length) localStorage.setItem(key, JSON.stringify(value))
  else localStorage.removeItem(key)
}
const outboxKey = (account: string) => `${OUTBOX_PREFIX}${encodeURIComponent(account.trim())}`
const revisionKey = (account: string) => `${REVISION_PREFIX}${encodeURIComponent(account.trim())}`
const conflictKey = (account: string) => `${CONFLICT_PREFIX}${encodeURIComponent(account.trim())}`

export interface ReviewOutboxEntry { work: PRWork; baseRevision: number; queuedAt: string }

export function reviewServerRevisions(account: string): Record<string, number> {
  return readMap<number>(revisionKey(account))
}
export function pendingReviewWorks(account: string): ReviewOutboxEntry[] {
  return Object.values(readMap<ReviewOutboxEntry>(outboxKey(account)))
}
export function reviewSyncConflicts(account: string): ReviewSyncConflict[] {
  return Object.values(readMap<ReviewSyncConflict>(conflictKey(account))).map(value => ({
    ...value,
    local: parseWork(value.local),
    server: { ...value.server, work: parseWork(value.server.work) },
  }))
}
export function enqueueReviewWork(account: string, work: PRWork): void {
  if (!account.trim()) return
  const entries = readMap<ReviewOutboxEntry>(outboxKey(account))
  if (!entries[work.key] && Object.keys(entries).length >= MAX_OUTBOX) throw new Error('待同步工作单过多，请先导出草稿')
  // 已在队列中的条目保留最早的基线修订号；在途推送完成后由 flush 更新为服务端新修订号。
  const baseRevision = entries[work.key]?.baseRevision ?? reviewServerRevisions(account)[work.key] ?? 0
  entries[work.key] = { work, baseRevision, queuedAt: new Date().toISOString() }
  writeMap(outboxKey(account), entries)
}

function rememberRevision(account: string, key: string, revision: number): void {
  const values = reviewServerRevisions(account)
  values[key] = revision
  writeMap(revisionKey(account), values)
}
function clearOutbox(account: string, key: string): void {
  const entries = readMap<ReviewOutboxEntry>(outboxKey(account))
  delete entries[key]
  writeMap(outboxKey(account), entries)
}
function addConflict(account: string, conflict: ReviewSyncConflict): void {
  const values = readMap<ReviewSyncConflict>(conflictKey(account))
  values[conflict.key] = conflict
  writeMap(conflictKey(account), values)
}
function clearConflict(account: string, key: string): void {
  const values = readMap<ReviewSyncConflict>(conflictKey(account))
  delete values[key]
  writeMap(conflictKey(account), values)
}

export async function pullReviewWorks(account: string, signal?: AbortSignal): Promise<void> {
  const result = await apiRequest({ path: '/api/v1/user/review-works', method: 'GET', signal })
  const envelope = (result as { works?: unknown } | null)?.works
  if (!Array.isArray(envelope)) throw new Error('服务端工作单响应无效')
  const remote = new Map<string, ReviewWorkEnvelope>()
  for (const item of envelope) {
    if (!item || typeof item !== 'object') continue
    const value = item as Record<string, unknown>
    if (typeof value.key !== 'string' || typeof value.revision !== 'number') continue
    const work = parseWork(value.work)
    remote.set(value.key, { key: value.key, revision: value.revision, savedAt: String(value.savedAt ?? ''), work })
    rememberRevision(account, value.key, value.revision)
  }
  const outbox = readMap<ReviewOutboxEntry>(outboxKey(account))
  for (const [key, server] of remote) {
    const pending = outbox[key]
    if (pending) {
      if (server.revision > pending.baseRevision) addConflict(account, { key, local: pending.work, server })
      continue
    }
    replaceLocalWork(account, server.work)
  }
  // 本账户已有的本地工作单首次登录时上传；显式旧数据仍走独立导入入口。
  for (const work of readWorks(account)) {
    if (!remote.has(work.key) && !outbox[work.key]) enqueueReviewWork(account, work)
  }
}

const flushChains = new Map<string, Promise<void>>()

export function flushReviewOutbox(account: string, signal?: AbortSignal): Promise<void> {
  // 同一账户的推送串行执行；并发触发会先等待前一次完成，避免同一基线修订号重复提交。
  const chained = (flushChains.get(account) ?? Promise.resolve())
    .catch(() => undefined)
    .then(() => flushReviewOutboxNow(account, signal))
  const settled = chained.finally(() => {
    if (flushChains.get(account) === settled) flushChains.delete(account)
  })
  flushChains.set(account, settled)
  return settled
}

async function flushReviewOutboxNow(account: string, signal?: AbortSignal): Promise<void> {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) throw new Error('当前网络不可用，草稿已保留在本机')
  const entries = readMap<ReviewOutboxEntry>(outboxKey(account))
  for (const [key, entry] of Object.entries(entries)) {
    try {
      const { body } = await apiRequestWithStatus({
        path: '/api/v1/user/review-works', method: 'PUT', signal,
        body: { key, expectedRevision: entry.baseRevision, work: entry.work },
      })
      const value = body as { revision?: unknown; savedAt?: unknown; work?: unknown }
      if (typeof value?.revision !== 'number') throw new Error('服务端未返回修订号')
      rememberRevision(account, key, value.revision)
      const latestEntries = readMap<ReviewOutboxEntry>(outboxKey(account))
      const latest = latestEntries[key]
      if (latest && latest.work.revision === entry.work.revision) clearOutbox(account, key)
      else if (latest) {
        latest.baseRevision = value.revision
        writeMap(outboxKey(account), latestEntries)
      }
      if (value.work) {
        const saved = parseWork(value.work)
        const current = readWorks(account).find(work => work.key === key)
        if (!current || current.revision <= entry.work.revision) replaceLocalWork(account, saved)
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        await pullReviewWorks(account, signal)
        if (!reviewSyncConflicts(account).some(item => item.key === key)) {
          const latest = await apiRequest({ path: '/api/v1/user/review-works', method: 'GET', signal })
          const list = (latest as { works?: ReviewWorkEnvelope[] } | null)?.works ?? []
          const found = list.find(item => item.key === key)
          if (found) addConflict(account, { key, local: entry.work, server: { ...found, work: parseWork(found.work) } })
        }
        throw error
      }
      throw error
    }
  }
}

export async function resolveReviewSyncConflict(account: string, key: string, choice: 'local' | 'server'): Promise<void> {
  const conflict = reviewSyncConflicts(account).find(item => item.key === key)
  if (!conflict) return
  if (choice === 'server') {
    rememberRevision(account, key, conflict.server.revision)
    replaceLocalWork(account, conflict.server.work)
    clearOutbox(account, key)
    clearConflict(account, key)
    return
  }
  const { body } = await apiRequestWithStatus({
    path: '/api/v1/user/review-works', method: 'PUT',
    body: { key, expectedRevision: conflict.server.revision, work: conflict.local, force: true },
  })
  const value = body as { revision?: unknown; work?: unknown }
  if (typeof value?.revision !== 'number') throw new Error('服务端未返回修订号')
  rememberRevision(account, key, value.revision)
  if (value.work) replaceLocalWork(account, parseWork(value.work))
  clearOutbox(account, key)
  clearConflict(account, key)
}

export async function importReviewWorks(account: string, works: PRWork[]): Promise<{ created: string[]; skipped: string[] }> {
  const result = await apiRequest({
    path: '/api/v1/user/review-works/import', method: 'POST',
    body: { works: works.map(work => ({ key: work.key, work })) },
  })
  const value = result as { created?: { key?: unknown; revision?: unknown }[]; skipped?: { key?: unknown }[] } | null
  const created: string[] = []
  const skipped: string[] = []
  for (const item of value?.created ?? []) {
    if (typeof item.key !== 'string') continue
    created.push(item.key)
    if (typeof item.revision === 'number') rememberRevision(account, item.key, item.revision)
  }
  for (const item of value?.skipped ?? []) if (typeof item.key === 'string') skipped.push(item.key)
  return { created, skipped }
}

export function useReviewSync(account: string | null) {
  const [state, setState] = useState<ReviewSyncState>(emptyState)
  const accountRef = useRef(account)
  const timer = useRef<number | null>(null)
  accountRef.current = account

  const publish = useCallback(() => {
    if (!accountRef.current) return
    const pending = pendingReviewWorks(accountRef.current).length
    const conflicts = reviewSyncConflicts(accountRef.current)
    setState(value => ({ ...value, pending, conflicts, status: conflicts.length ? 'conflict' : value.status }))
  }, [])

  const refresh = useCallback(async () => {
    const captured = account
    if (!captured) { setState(emptyState); return }
    setState(value => ({ ...value, status: 'syncing', error: '' }))
    try {
      await pullReviewWorks(captured)
      if (accountRef.current !== captured) return
      await flushReviewOutbox(captured)
      if (accountRef.current !== captured) return
      const pending = pendingReviewWorks(captured).length
      const conflicts = reviewSyncConflicts(captured)
      setState({ status: conflicts.length ? 'conflict' : pending ? 'pending' : 'idle', pending, conflicts, error: '' })
    } catch (error) {
      if (accountRef.current !== captured) return
      const offline = typeof navigator !== 'undefined' && navigator.onLine === false
      setState(value => ({ ...value, status: offline ? 'offline' : 'error', error: message(error), pending: pendingReviewWorks(captured).length, conflicts: reviewSyncConflicts(captured) }))
    }
  }, [account])

  const scheduleFlush = useCallback(() => {
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      const captured = accountRef.current
      if (!captured) return
      flushReviewOutbox(captured).then(() => {
        if (accountRef.current === captured) publish()
      }).catch(error => {
        if (accountRef.current !== captured) return
        const offline = typeof navigator !== 'undefined' && navigator.onLine === false
        const conflicts = reviewSyncConflicts(captured)
        setState(value => ({
          ...value, status: conflicts.length ? 'conflict' : offline ? 'offline' : 'error',
          error: message(error), pending: pendingReviewWorks(captured).length, conflicts,
        }))
      })
    }, 250)
  }, [publish])

  useEffect(() => {
    if (!account) { setState(emptyState); return }
    void refresh()
    const online = () => { void refresh() }
    const changed = (event: Event) => {
      const detail = (event as CustomEvent<{ account?: string; workKey?: string; source?: string }>).detail
      if (!detail || detail.account !== accountRef.current || detail.source === 'server' || !detail.workKey) return
      const work = readWorks(accountRef.current).find(item => item.key === detail.workKey)
      if (!work) return
      try { enqueueReviewWork(accountRef.current, work); setState(value => ({ ...value, status: 'pending', pending: pendingReviewWorks(accountRef.current!).length })); scheduleFlush() } catch (error) { setState(value => ({ ...value, status: 'error', error: message(error) })) }
    }
    window.addEventListener('online', online)
    window.addEventListener('jit:pr-work-changed', changed)
    return () => {
      window.removeEventListener('online', online)
      window.removeEventListener('jit:pr-work-changed', changed)
      if (timer.current !== null) window.clearTimeout(timer.current)
    }
  }, [account, publish, refresh, scheduleFlush])

  const resolve = useCallback(async (key: string, choice: 'local' | 'server') => {
    if (!account) return
    try {
      await resolveReviewSyncConflict(account, key, choice)
      await refresh()
    } catch (error) {
      setState(value => ({ ...value, status: 'error', error: message(error) }))
    }
  }, [account, refresh])

  return { state, refresh, resolve }
}

export async function readServerReminderReads(): Promise<string[]> {
  const result = await apiRequest({ path: '/api/v1/user/reminder-reads', method: 'GET' })
  const value = result as { eventIds?: unknown } | null
  return Array.isArray(value?.eventIds) ? value.eventIds.filter((item): item is string => typeof item === 'string') : []
}
export async function markServerReminderReads(eventIds: string[]): Promise<void> {
  if (!eventIds.length) return
  await apiRequest({ path: '/api/v1/user/reminder-reads', method: 'PUT', body: { eventIds } })
}
