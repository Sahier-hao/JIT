// ============================================================================
// 文件导读：E2E 网络抓包辅助模块（support 工具，不属于测试用例本身）
// ----------------------------------------------------------------------------
// 作用：在 Playwright 测试运行期间监听页面的 `/api/` 响应，把每次交互记录成
// 标准 HAR 1.2 的 entry，测试结束时写出 `<name>.har` 到本次运行的网络证据目录，
// 供 scripts/sanitize-network-evidence.mjs 脱敏后作为可评审证据提交。
// 依赖：node:fs、Playwright 的 Page/Request/Response 类型与 evidence.ts 路径工具。
// 用法：const stop = captureNetworkEvidence(page, 'predictions');
//       ...测试步骤...；const count = await stop(); // 写出 HAR 并返回条目数。
// ============================================================================
import { writeFileSync } from 'node:fs'
import { ensureDir, runNetworkDir } from '../../evidence.ts'
import type { Page, Request, Response } from '@playwright/test'

// HAR 1.2 中一条交互记录（entry）的结构，字段与后续脱敏脚本的读取保持一致。
type NetworkEntry = {
  startedDateTime: string
  time: number
  request: Record<string, unknown>
  response: Record<string, unknown>
  cache: Record<string, never>
  timings: Record<string, number>
}

// 把 Playwright 的「头名 -> 值」对象转换为 HAR 要求的 [{ name, value }] 数组。
function headersToHar(headers: Record<string, string>) {
  return Object.entries(headers).map(([name, value]) => ({ name, value }))
}

// 读取请求体文本；若存在则包装成 HAR 的 postData 结构，否则返回 undefined。
function requestBody(request: Request) {
  const text = request.postData()
  return text ? { mimeType: 'application/json', text } : undefined
}

// 读取响应正文并包装成 HAR 的 content 结构；正文已被消费或读取失败时
// 返回空二进制占位，保证抓包过程不会让测试因读取失败而中断。
async function responseBody(response: Response) {
  try {
    const text = await response.text()
    return { mimeType: 'application/json', text, encoding: 'utf8', size: Buffer.byteLength(text) }
  } catch {
    return { mimeType: 'application/octet-stream', text: '', encoding: 'utf8', size: 0 }
  }
}

// 开始抓包：返回一个异步 stop() 函数，调用它会把已收集的条目写入 HAR 并返回条目总数。
export function captureNetworkEvidence(page: Page, name: string) {
  // 已收集的 HAR 条目。
  const entries: NetworkEntry[] = []
  // 正在异步读取响应正文的任务集合，stop() 时需等待它们全部完成。
  const pending = new Set<Promise<void>>()
  page.on('response', response => {
    // 只记录业务接口（URL 含 /api/），静态资源等忽略。
    if (!response.url().includes('/api/')) return
    const started = new Date()
    // 每个响应异步读取请求头、响应头和正文，拼装成一条 HAR entry。
    const task = (async () => {
      const request = response.request()
      const content = await responseBody(response)
      const body = requestBody(request)
      entries.push({
        startedDateTime: started.toISOString(),
        time: 0,
        request: {
          method: request.method(),
          url: request.url(),
          httpVersion: 'HTTP/1.1',
          headers: headersToHar(await request.allHeaders()),
          queryString: [...new URL(request.url()).searchParams].map(([key, value]) => ({ name: key, value })),
          cookies: [],
          headersSize: -1,
          bodySize: body?.text ? Buffer.byteLength(body.text) : 0,
          ...(body ? { postData: body } : {}),
        },
        response: {
          status: response.status(),
          statusText: response.statusText(),
          httpVersion: 'HTTP/1.1',
          headers: headersToHar(await response.allHeaders()),
          cookies: [],
          content,
          redirectURL: response.headers().location ?? '',
          headersSize: -1,
          bodySize: content.size,
        },
        cache: {},
        timings: { send: 0, wait: 0, receive: 0 },
      })
    })()
    pending.add(task)
    // 任务完成（无论成功失败）后从 pending 中移除，避免重复等待。
    task.finally(() => pending.delete(task))
  })
  // 返回的停止函数：等待所有在途读取完成，写出 <name>.har，最后返回条目数。
  // 注意：此处写出的是未脱敏的原始 HAR（含请求头与正文），
  // 提交前必须经 sanitize-network-evidence.mjs 脱敏。
  return async () => {
    await Promise.all(pending)
    writeFileSync(`${ensureDir(runNetworkDir)}/${name}.har`, `${JSON.stringify({
      log: {
        version: '1.2',
        creator: { name: 'jit-playwright-network-capture', version: '1' },
        pages: [],
        entries,
      },
    }, null, 2)}\n`, 'utf-8')
    return entries.length
  }
}
