import { writeFileSync } from 'node:fs'
import { ensureDir, runNetworkDir } from '../../evidence.ts'
import type { Page, Request, Response } from '@playwright/test'

type NetworkEntry = {
  startedDateTime: string
  time: number
  request: Record<string, unknown>
  response: Record<string, unknown>
  cache: Record<string, never>
  timings: Record<string, number>
}

function headersToHar(headers: Record<string, string>) {
  return Object.entries(headers).map(([name, value]) => ({ name, value }))
}

function requestBody(request: Request) {
  const text = request.postData()
  return text ? { mimeType: 'application/json', text } : undefined
}

async function responseBody(response: Response) {
  try {
    const text = await response.text()
    return { mimeType: 'application/json', text, encoding: 'utf8', size: Buffer.byteLength(text) }
  } catch {
    return { mimeType: 'application/octet-stream', text: '', encoding: 'utf8', size: 0 }
  }
}

export function captureNetworkEvidence(page: Page, name: string) {
  const entries: NetworkEntry[] = []
  const pending = new Set<Promise<void>>()
  page.on('response', response => {
    if (!response.url().includes('/api/')) return
    const started = new Date()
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
    task.finally(() => pending.delete(task))
  })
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
