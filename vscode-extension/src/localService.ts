/** Loopback-only, read-only client for explicitly enabled local JIT mode. */

export interface LocalPullRequest {
  snapshotId: string
  owner: string
  name: string
  number: number
  title: string
  headSha: string
  updatedAt: string | null
  remoteState: string
}

export interface LocalServiceSnapshot {
  snapshot: Record<string, unknown>
  pullRequest: Record<string, unknown>
  files: unknown[]
  analyses: unknown[]
}

export type LocalServiceErrorCode =
  | 'LOCAL_SERVICE_DISABLED'
  | 'LOCAL_SERVICE_URL_INVALID'
  | 'LOCAL_SERVICE_AUTH_REQUIRED'
  | 'LOCAL_SERVICE_TIMEOUT'
  | 'LOCAL_SERVICE_UNAVAILABLE'
  | 'LOCAL_SERVICE_RESPONSE_INVALID'

export class LocalServiceError extends Error {
  constructor(readonly code: LocalServiceErrorCode, message: string) {
    super(message)
    this.name = 'LocalServiceError'
  }
}

export function parseLocalServiceUrl(value: string): URL {
  let url: URL
  try {
    url = new URL(value)
  } catch {
    throw new LocalServiceError('LOCAL_SERVICE_URL_INVALID', '本机服务地址无效')
  }
  if (
    url.protocol !== 'http:' ||
    url.hostname !== '127.0.0.1' ||
    !url.port ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    (url.pathname !== '/' && url.pathname !== '')
  ) {
    throw new LocalServiceError(
      'LOCAL_SERVICE_URL_INVALID',
      '只允许 http://127.0.0.1:<port> 且不能包含凭据、查询、片段或路径',
    )
  }
  return url
}

function object(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', '本机服务返回结构无效')
  }
  return value as Record<string, unknown>
}

function text(value: unknown): string {
  if (typeof value !== 'string' || !value) {
    throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', '本机服务返回文本字段无效')
  }
  return value
}

export class LocalServiceClient {
  private readonly baseUrl: URL

  constructor(
    baseUrl: string,
    private readonly token: () => Promise<string | undefined>,
    private readonly timeoutMs = 5000,
    private readonly fetchImpl: typeof fetch = fetch,
  ) {
    this.baseUrl = parseLocalServiceUrl(baseUrl)
  }

  private async request(path: string, signal?: AbortSignal): Promise<unknown> {
    if (!path.startsWith('/api/v1/') || path.includes('..') || path.includes('://')) {
      throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', '本机服务路径不在只读白名单')
    }
    const token = await this.token()
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (token) headers.Authorization = `Bearer ${token}`
    const controller = new AbortController()
    const abort = () => controller.abort()
    signal?.addEventListener('abort', abort, { once: true })
    const timeout = setTimeout(abort, this.timeoutMs)
    try {
      const response = await this.fetchImpl(new URL(path, this.baseUrl), {
        method: 'GET',
        headers,
        signal: controller.signal,
      })
      if (response.status === 401 || response.status === 403) {
        throw new LocalServiceError(
          'LOCAL_SERVICE_AUTH_REQUIRED',
          '本机服务认证失败；请重新登录，不会回退到公网地址。',
        )
      }
      if (!response.ok) {
        throw new LocalServiceError(
          'LOCAL_SERVICE_UNAVAILABLE',
          `本机服务返回 ${response.status}`,
        )
      }
      try {
        return await response.json()
      } catch {
        throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', '本机服务没有返回 JSON')
      }
    } catch (error) {
      if (error instanceof LocalServiceError) throw error
      if (controller.signal.aborted) {
        throw new LocalServiceError('LOCAL_SERVICE_TIMEOUT', '本机服务请求超时或已取消')
      }
      throw new LocalServiceError('LOCAL_SERVICE_UNAVAILABLE', '本机服务不可达')
    } finally {
      clearTimeout(timeout)
      signal?.removeEventListener('abort', abort)
    }
  }

  async listPullRequests(signal?: AbortSignal): Promise<LocalPullRequest[]> {
    const payload = object(await this.request('/api/v1/user/pr-snapshots', signal))
    if (!Array.isArray(payload.pullRequests)) {
      throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', 'PR 列表结构无效')
    }
    return payload.pullRequests.map(item => {
      const value = object(item)
      const number = value.number
      if (!Number.isSafeInteger(number) || Number(number) < 1) {
        throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', 'PR 编号无效')
      }
      return {
        snapshotId: text(value.snapshotId),
        owner: text(value.owner),
        name: text(value.name),
        number: Number(number),
        title: text(value.title),
        headSha: text(value.headSha),
        updatedAt: typeof value.updatedAt === 'string' ? value.updatedAt : null,
        remoteState: text(value.remoteState),
      }
    })
  }

  async pullRequest(snapshotId: string, signal?: AbortSignal): Promise<LocalServiceSnapshot> {
    const value = object(await this.request(
      `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}`,
      signal,
    ))
    return {
      snapshot: object(value.snapshot),
      pullRequest: object(value.pullRequest ?? value.snapshot),
      files: Array.isArray(value.files) ? value.files : [],
      analyses: Array.isArray(value.analyses) ? value.analyses : [],
    }
  }

  async candidates(snapshotId: string, signal?: AbortSignal): Promise<unknown> {
    return this.request(`/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/candidates`, signal)
  }
}
