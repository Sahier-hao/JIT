// 本文件是“网页/本机只读服务联动”的客户端：当用户显式开启 localServiceEnabled 并配置地址后，
// 扩展通过 HTTP GET 读取本机 JIT 服务（FastAPI 等）已保存的 PR 快照、文件、diff 和候选列表。
// 核心安全约束：
//  - 只允许 http://127.0.0.1:<port>（回环地址 + 显式端口），拒绝凭据/查询/片段/路径，绝不回退公网；
//  - 只发 GET，路径必须以 /api/v1/ 开头且不包含 .. 或 ://；
//  - 会话令牌通过回调从 VS Code SecretStorage 读取，只放在 Authorization: Bearer 头里，不写入日志或 Webview；
//  - 每个请求组合外部 AbortSignal 与超时（AbortController），错误统一归类为 LocalServiceError 错误码；
//  - 响应逐个字段校验，结构不合法时抛 LOCAL_SERVICE_RESPONSE_INVALID，不把未知数据直接展示。
/** Loopback-only, read-only client for explicitly enabled local JIT mode. */

// LocalPullRequest 是本机服务返回的 PR 列表项：snapshotId 用于后续读取详情，owner/name/number 标识 PR，
// headSha 为提交 SHA，updatedAt 可为空，remoteState 是 PR 远端状态。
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

// LocalServiceSnapshot 是 PR 详情接口返回的四个块：快照、PR 信息、文件列表、分析列表。
export interface LocalServiceSnapshot {
  snapshot: Record<string, unknown>
  pullRequest: Record<string, unknown>
  files: unknown[]
  analyses: unknown[]
}

// LocalServiceErrorCode 枚举错误类型：未启用、地址非法、需要认证、超时/取消、不可用、响应结构无效。
// 界面依赖这些 code 区分“去启用/去登录/重试”等操作，不会静默回退到公网地址。
export type LocalServiceErrorCode =
  | 'LOCAL_SERVICE_DISABLED'
  | 'LOCAL_SERVICE_URL_INVALID'
  | 'LOCAL_SERVICE_AUTH_REQUIRED'
  | 'LOCAL_SERVICE_TIMEOUT'
  | 'LOCAL_SERVICE_UNAVAILABLE'
  | 'LOCAL_SERVICE_RESPONSE_INVALID'

// LocalServiceError 携带 code 和中文 message，便于上层（extension.ts 的 loadPullRequests）显示。
export class LocalServiceError extends Error {
  constructor(readonly code: LocalServiceErrorCode, message: string) {
    super(message)
    this.name = 'LocalServiceError'
  }
}

// parseLocalServiceUrl 严格校验本机服务地址：
// 必须是可用 URL 构造、协议为 http:、主机名恰好为 127.0.0.1、显式端口存在、
// 不能带用户名/密码、查询参数和片段，路径只能是空或根路径 '/'。
// 任何不满足都抛 LOCAL_SERVICE_URL_INVALID，错误信息指出允许的格式。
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

// object 校验响应字段是普通对象，否则抛 LOCAL_SERVICE_RESPONSE_INVALID。
function object(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', '本机服务返回结构无效')
  }
  return value as Record<string, unknown>
}

// text 校验响应字段是非空字符串，否则抛 LOCAL_SERVICE_RESPONSE_INVALID。
function text(value: unknown): string {
  if (typeof value !== 'string' || !value) {
    throw new LocalServiceError('LOCAL_SERVICE_RESPONSE_INVALID', '本机服务返回文本字段无效')
  }
  return value
}

// LocalServiceClient 是本机只读 HTTP 客户端：
// - baseUrl 在构造时立即校验，非法地址直接抛错；
// - token 是异步回调（从 VS Code SecretStorage 读取），每次请求前调用，可为空；
// - timeoutMs 默认 5000 毫秒，由 extension.ts 从设置传入（夹紧 500~30000）；
// - fetchImpl 默认全局 fetch，测试时可注入假实现。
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

  // request 是所有只读请求的核心异步方法：
  // 1) 路径白名单：必须以 /api/v1/ 开头，且不含 `..` 或 `://`；
  // 2) 异步读取 token（SecretStorage），放入 Bearer 头；Accept 固定 application/json；
  // 3) 建立 AbortController，接入外部 signal（若调用方取消）和超时定时器；
  // 4) 发起 GET fetch；401/403 -> LOCAL_SERVICE_AUTH_REQUIRED（不会回退到公网）；
  //    非 ok -> LOCAL_SERVICE_UNAVAILABLE 并带 HTTP 状态码；
  // 5) 响应体必须能解析为 JSON，否则 LOCAL_SERVICE_RESPONSE_INVALID；
  // 6) catch 中保留 LocalServiceError 原样抛出；若已 abort -> LOCAL_SERVICE_TIMEOUT（超时或取消）；
  //    其它网络异常 -> LOCAL_SERVICE_UNAVAILABLE；
  // 7) finally 清理定时器和外部 abort 监听，避免泄漏。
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

  // listPullRequests 异步读取本机已保存的 PR 快照列表：
  // 请求 GET /api/v1/user/pr-snapshots；校验 pullRequests 是数组；
  // 每项校验 snapshotId/owner/name/title/headSha/remoteState 为非空字符串，
  // number 为 >=1 的安全整数，updatedAt 可为字符串或 null；任一不合法抛响应无效错误。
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

  // pullRequest 异步读取一个固定 PR 快照的详情：
  // 请求 GET /api/v1/pr-snapshots/<encodeURIComponent(snapshotId)>（编码防止路径注入）；
  // 返回 snapshot/pullRequest 对象（pullRequest 缺失时回退到 snapshot），
  // files/analyses 不是数组时给空数组兜底。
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

  // candidates 异步读取某个快照的候选列表（GET .../candidates）；返回未知 JSON 供调用方决定如何解释。
  async candidates(snapshotId: string, signal?: AbortSignal): Promise<unknown> {
    return this.request(`/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/candidates`, signal)
  }
}
