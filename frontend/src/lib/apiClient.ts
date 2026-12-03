import { ApiError, type ApiErrorDetail, CancelledError, CONTRACT_MESSAGE, ContractError, NetworkError, record, text } from '@/lib/apiContract'
import { parseSync, parseSyncPage, parseSyncCommitPage, syncBody, type SyncCommitPage, type SyncPage, type SyncView, type SyncStrategy } from '@/features/projects/repositoryContract'

export interface ApiRequest {
  path: string
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  /** 原始字节请求体（CSV 导入等）；设置后不会再 JSON 序列化 body。 */
  rawBody?: BodyInit
  contentType?: string
  signal?: AbortSignal
  /** 只用于有明确最长等待时间的读取请求；超时按网络失败处理。 */
  timeoutMs?: number
  /** 成功响应没有正文（例如 DELETE 的 204）：不要按 JSON 解析。 */
  expectEmpty?: boolean
}

function detailsOf(value: unknown): ApiErrorDetail[] {
  if (!Array.isArray(value)) return []
  const details: ApiErrorDetail[] = []
  for (const item of value) {
    if (typeof item !== 'object' || item === null) continue
    const raw = item as Record<string, unknown>
    if (typeof raw.field === 'string' && typeof raw.reason === 'string') {
      const conflict = typeof raw.commitId === 'string' && Array.isArray(raw.sourceSyncIds) && raw.sourceSyncIds.every(v => typeof v === 'string') && Array.isArray(raw.conflictingFields) && raw.conflictingFields.every(v => typeof v === 'string')
        ? { commitId: raw.commitId, sourceSyncIds: raw.sourceSyncIds as string[], conflictingFields: raw.conflictingFields as string[] } : {}
      details.push({ field: raw.field, reason: raw.reason, ...conflict })
    }
  }
  return details
}

async function failure(response: Response): Promise<ApiError> {
  const fallbackId = response.headers.get('X-Request-Id') ?? ''
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    payload = null
  }
  try {
    const envelope = record(record(payload).error)
    return new ApiError({
      status: response.status,
      code: text(envelope.code),
      message: text(envelope.message),
      requestId: typeof envelope.requestId === 'string' ? envelope.requestId : fallbackId,
      details: detailsOf(envelope.details),
    })
  } catch {
    return new ApiError({
      status: response.status,
      code: `HTTP_${response.status}`,
      message: '服务返回了无法识别的错误响应，请稍后重试',
      requestId: fallbackId,
    })
  }
}

async function send(request: ApiRequest): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  let init: RequestInit = { method: request.method, headers, signal: request.signal ?? null }
  if (request.rawBody !== undefined) {
    headers['Content-Type'] = request.contentType ?? 'application/octet-stream'
    init = { ...init, body: request.rawBody }
  } else if (request.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init = { ...init, body: JSON.stringify(request.body) }
  }
  let response: Response
  try {
    response = await fetch(request.path, init)
  } catch (error) {
    if (request.signal?.aborted) throw new CancelledError()
    if (error instanceof ApiError) throw error
    throw new NetworkError()
  }
  if (!response.ok) throw await failure(response)
  return response
}

async function bodyOf(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined
  try {
    return await response.json()
  } catch {
    // 成功状态但正文不可解析：创建预测时必须按「未能确认保存结果」处理，而不是猜一个结果。
    throw new ContractError(CONTRACT_MESSAGE)
  }
}

export async function apiRequest(request: ApiRequest): Promise<unknown> {
  if (!request.timeoutMs) {
    const response = await send(request)
    if (request.expectEmpty) return undefined
    return bodyOf(response)
  }

  const controller = new AbortController()
  let timedOut = false
  const forwardAbort = () => controller.abort()
  if (request.signal?.aborted) controller.abort()
  else request.signal?.addEventListener('abort', forwardAbort, { once: true })
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, request.timeoutMs)
  try {
    const response = await send({ ...request, signal: controller.signal })
    if (request.expectEmpty) return undefined
    return await bodyOf(response)
  } catch (error) {
    if (timedOut) throw new NetworkError('请求超时，请确认管理员服务正常后重试', true)
    throw error
  } finally {
    clearTimeout(timer)
    request.signal?.removeEventListener('abort', forwardAbort)
  }
}

/** 需要区分 201（新建）与 200（复用）时使用；成功语义仍由调用方按契约判断。 */
export async function apiRequestWithStatus(request: ApiRequest): Promise<{ body: unknown; status: number }> {
  const response = await send(request)
  return { body: await bodyOf(response), status: response.status }
}

function downloadName(response: Response): string {
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded) } catch { /* Fall through to filename. */ }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] ?? 'download'
}

export async function apiDownload(path: string, signal?: AbortSignal): Promise<{ blob: Blob; filename: string }> {
  const response = await send({ path, method: 'GET', signal })
  return { blob: await response.blob(), filename: downloadName(response) }
}

export async function saveDownload(path: string, signal?: AbortSignal): Promise<void> {
  const { blob, filename } = await apiDownload(path, signal)
  if (signal?.aborted) return
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export interface SyncForm {
  modelId?: string
  algorithm?: string
  repositoryUrl: string
  branch: string
  /** 留空表示全部历史；服务端不再按固定 90 天截断。 */
  since?: string
  until?: string
  commitLimit?: string
  strategy: SyncStrategy
  splitPreset?: string
  maturityPolicy?: 'mature-only' | 'include-immature'
}

export function createRepositorySync(
  form: SyncForm,
  signal?: AbortSignal,
): Promise<SyncView> {
  return apiRequest({ path: '/api/v1/repository-syncs', method: 'POST', signal, body: syncBody(form) })
    .then(parseSync)
}

export function fetchRepositorySyncs(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<SyncPage> {
  return apiRequest({
    path: `/api/v1/repository-syncs?limit=${limit}&offset=${offset}`,
    method: 'GET',
    signal,
  }).then(parseSyncPage)
}

export function fetchRepositorySync(syncId: string, signal?: AbortSignal): Promise<SyncView> {
  return apiRequest({
    path: `/api/v1/repository-syncs/${encodeURIComponent(syncId)}`,
    method: 'GET',
    signal,
  }).then(parseSync)
}

/** 一页最多 200 条；工作台首屏只取一页，并在界面上如实给出"已显示/共多少"。 */
export function fetchRepositorySyncCommits(
  syncId: string,
  limit = 200,
  offset = 0,
  signal?: AbortSignal,
): Promise<SyncCommitPage> {
  return apiRequest({
    path: `/api/v1/repository-syncs/${encodeURIComponent(syncId)}/commits?limit=${limit}&offset=${offset}`,
    method: 'GET',
    signal,
  }).then(parseSyncCommitPage)
}
