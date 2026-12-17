import { CancelledError } from '@/lib/apiContract'

/**
 * 首屏入口 HTML 在解析阶段发起的只读 GET 预取。
 *
 * 预取只允许在“同一次首屏导航、同一身份、有效期内”被消费一次：
 * - 入口脚本只把请求交给 `adoptBootPrefetch()`，应用接管后立即清除全局引用；
 * - 私有数据预取必须在会话身份确认且仍为同一账户时才可使用；
 * - 路由变化、登录/登出、换号或会话复核时立即取消并丢弃全部预取；
 * - 超过 TTL 仍未被消费的预取自动取消；
 * - 非 2xx、网络失败、过期或被取消的预取返回 null，调用方回退到常规 fetch 路径，
 *   仍由服务端鉴权与接口契约决定最终结果。
 */
export const BOOT_PREFETCH_TTL_MS = 10_000

export type BootPrefetchScope = 'session' | 'private'

export interface BootPrefetchEntrySeed {
  scope: BootPrefetchScope
  path: string
  startedAt?: number
  promise: Promise<unknown>
  abort?: (() => void) | null
}

export interface BootPrefetchSeed {
  routeHash?: string
  startedAt?: number
  entries: readonly BootPrefetchEntrySeed[]
}

declare global {
  interface Window {
    /** 入口 HTML 首屏预取的临时交接对象；应用启动时接管并删除。 */
    __jitBootPrefetch?: BootPrefetchSeed
  }
}

interface BootPrefetchEntry {
  scope: BootPrefetchScope
  path: string
  startedAt: number
  promise: Promise<Response | null>
  abort: () => void
}

interface ActiveBootPrefetch {
  routeHash: string
  startedAt: number
  expiresAt: number
  identityConfirmed: boolean
  identity: string | null
  entries: Map<string, BootPrefetchEntry>
  expiryTimer: ReturnType<typeof setTimeout> | null
}

let active: ActiveBootPrefetch | null = null

function currentRouteHash(): string {
  return typeof window === 'undefined' ? '' : window.location.hash || ''
}

function asResponse(value: unknown): Response | null {
  if (!value || typeof value !== 'object') return null
  const response = value as Response
  return typeof response.status === 'number' && typeof response.ok === 'boolean' ? response : null
}

function abortEntry(entry: BootPrefetchEntry): void {
  try {
    entry.abort()
  } catch {
    // 取消本身失败不影响丢弃预取与回退常规请求。
  }
}

function releaseResponse(response: Response | null): void {
  if (!response) return
  try {
    const body = response.body
    if (body && !body.locked && typeof body.cancel === 'function') void body.cancel().catch(() => {})
  } catch {
    // 已消费或不可取消的正文直接忽略。
  }
}

function discardActive(): void {
  const state = active
  if (!state) return
  active = null
  if (state.expiryTimer !== null) clearTimeout(state.expiryTimer)
  for (const entry of state.entries.values()) abortEntry(entry)
  state.entries.clear()
}

function isFresh(state: ActiveBootPrefetch): boolean {
  return Date.now() < state.expiresAt && currentRouteHash() === state.routeHash
}

/**
 * 接管入口脚本留下的临时预取对象。重复调用会先丢弃旧状态。
 * 没有入口预取时也会清空全局引用并保持空状态。
 */
export function adoptBootPrefetch(): void {
  if (typeof window === 'undefined') return
  const seed = window.__jitBootPrefetch
  try {
    delete window.__jitBootPrefetch
  } catch {
    window.__jitBootPrefetch = undefined
  }
  discardActive()
  if (!seed || !Array.isArray(seed.entries) || seed.entries.length === 0) return

  const startedAt = typeof seed.startedAt === 'number' && Number.isFinite(seed.startedAt)
    ? seed.startedAt
    : Date.now()
  const routeHash = typeof seed.routeHash === 'string' ? seed.routeHash : currentRouteHash()
  const expiresAt = startedAt + BOOT_PREFETCH_TTL_MS
  const entries = new Map<string, BootPrefetchEntry>()
  for (const item of seed.entries) {
    if (!item || (item.scope !== 'session' && item.scope !== 'private')) continue
    if (typeof item.path !== 'string' || !item.path.startsWith('/api/') || entries.has(item.path)) continue
    if (!item.promise || typeof item.promise.then !== 'function') continue
    const abort = typeof item.abort === 'function' ? item.abort : () => {}
    const entry: BootPrefetchEntry = {
      scope: item.scope,
      path: item.path,
      startedAt: typeof item.startedAt === 'number' && Number.isFinite(item.startedAt) ? item.startedAt : startedAt,
      promise: item.promise.then(asResponse, () => null),
      abort,
    }
    entries.set(entry.path, entry)
  }
  if (entries.size === 0) return
  if (Date.now() >= expiresAt) {
    for (const entry of entries.values()) abortEntry(entry)
    return
  }
  active = {
    routeHash,
    startedAt,
    expiresAt,
    identityConfirmed: false,
    identity: null,
    entries,
    expiryTimer: null,
  }
  active.expiryTimer = setTimeout(() => {
    if (active?.expiresAt === expiresAt) discardActive()
  }, Math.max(0, expiresAt - Date.now()))
}

/** 无论由路由变化、会话变化还是过期触发，都会取消未完成请求并丢弃全部预取。 */
export function invalidateBootPrefetch(): void {
  discardActive()
}

/**
 * 首屏会话校验完成后绑定身份。未登录或换号会丢弃剩余私有预取；
 * 同一身份重复确认保持幂等，真正的会话复核由调用方在发起校验前主动失效。
 */
export function confirmBootIdentity(authenticated: boolean, username: string | null): void {
  const state = active
  if (!state) return
  if (!authenticated || !username) {
    discardActive()
    return
  }
  if (state.identityConfirmed && state.identity !== username) {
    discardActive()
    return
  }
  state.identityConfirmed = true
  state.identity = username
}

/**
 * 精确匹配 GET 路径并消费一次预取。返回 null 表示应走常规 fetch：
 * 包括路径不匹配、身份未确认/不匹配、路由已变化、已过期或私有预取被丢弃。
 * 返回的 Promise 在预取失败、非 2xx 或失效时解析为 null，在调用方取消时拒绝 CancelledError。
 */
export function takeBootPrefetch(path: string, signal?: AbortSignal): Promise<Response | null> | null {
  const state = active
  if (!state) return null
  if (!isFresh(state)) {
    discardActive()
    return null
  }
  const entry = state.entries.get(path)
  if (!entry) return null
  if (entry.scope === 'private' && (!state.identityConfirmed || !state.identity)) {
    state.entries.delete(path)
    abortEntry(entry)
    return null
  }
  state.entries.delete(path)
  return consumeEntry(state, entry, signal)
}

function consumeEntry(state: ActiveBootPrefetch, entry: BootPrefetchEntry, signal?: AbortSignal): Promise<Response | null> {
  return new Promise<Response | null>((resolve, reject) => {
    let settled = false
    const finish = (action: () => void) => {
      if (settled) return
      settled = true
      signal?.removeEventListener('abort', onAbort)
      action()
    }
    const onAbort = () => {
      abortEntry(entry)
      finish(() => reject(new CancelledError()))
    }
    if (signal?.aborted) {
      abortEntry(entry)
      finish(() => reject(new CancelledError()))
      return
    }
    signal?.addEventListener('abort', onAbort, { once: true })
    entry.promise.then(
      raw => {
        if (settled) return
        if (active !== state || !isFresh(state)) {
          releaseResponse(raw)
          finish(() => resolve(null))
          return
        }
        if (!raw || !raw.ok) {
          releaseResponse(raw)
          finish(() => resolve(null))
          return
        }
        finish(() => resolve(raw))
      },
      () => finish(() => resolve(null)),
    )
  })
}
