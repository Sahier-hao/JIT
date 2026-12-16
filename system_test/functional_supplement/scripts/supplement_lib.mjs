/**
 * 功能测试补充套件的公共运行时。
 *
 * 只使用独立临时目录、独立端口和一次性测试账户；结果与截图写入
 * system_test/functional_supplement/，运行日志与临时库留在 _run/ 工作区。
 * [AI生成] 本文件与配套脚本由 AI 生成，核心业务断言尚待人工逐条复核。
 */
import { spawn, spawnSync } from 'node:child_process'
import { createWriteStream, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { randomBytes } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { request as pwRequest, chromium } from '../../../frontend/node_modules/playwright/index.mjs'

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url))
export const SUPPLEMENT_DIR = resolve(SCRIPT_DIR, '..')
export const ROOT = resolve(SUPPLEMENT_DIR, '..', '..')
export const BACKEND = join(ROOT, 'backend')
export const FRONTEND = join(ROOT, 'frontend')
export const RUN_DIR = join(SUPPLEMENT_DIR, '_run')
export const RESULTS_DIR = join(SUPPLEMENT_DIR, 'results')
export const EVIDENCE_DIR = join(SUPPLEMENT_DIR, 'evidence')
export const SHOTS_DIR = join(EVIDENCE_DIR, 'screenshots')
export const PYTHON = process.env.JIT_PYTHON || join(BACKEND, '.venv', 'Scripts', 'python.exe')
export const STAMP = Date.now().toString(36)
export const PASSWORD = ['Fsupp', 'User', 'Pass', '2026'].join('')
export const FAKE_DEEPSEEK_KEY = ['sk', 'supplement', 'e2e', 'test', 'only'].join('-') + '-4321'

let userSeq = 0

export function ensureDir(path) {
  mkdirSync(path, { recursive: true })
  return path
}

export function resetDir(path) {
  rmSync(path, { recursive: true, force: true })
  mkdirSync(path, { recursive: true })
  return path
}

export function uniqueUser(tag) {
  userSeq += 1
  return `fsupp${tag}${STAMP}${userSeq}`.toLowerCase()
}

export function randomSecret() {
  return randomBytes(32).toString('hex')
}

export const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms))

export function check(condition, message) {
  if (!condition) throw new Error(message)
}

export async function until(fn, { timeout = 30000, interval = 250, label = '条件' } = {}) {
  const start = Date.now()
  let last
  while (Date.now() - start < timeout) {
    try {
      const value = await fn()
      if (value) return value
      last = new Error('条件不满足')
    } catch (error) {
      last = error
    }
    await sleep(interval)
  }
  throw new Error(`等待超时（${label}）：${last?.message ?? '条件不满足'}`)
}

export function snippet(value, max = 240) {
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return text.length > max ? text.slice(0, max) + '…' : text
}

export function errorText(body) {
  if (body && typeof body === 'object' && body.error) {
    return `${body.error.code}：${body.error.message ?? ''}`.trim()
  }
  return snippet(body)
}

export function spawnTracked(children, { command, args = [], cwd, env, logFile, shell = false }) {
  ensureDir(dirname(logFile))
  const stream = createWriteStream(logFile)
  let text = ''
  const child = spawn(command, args, {
    cwd,
    env,
    shell,
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  })
  child.stdout.on('data', chunk => {
    const value = chunk.toString('utf8')
    text += value
    stream.write(value)
  })
  child.stderr.on('data', chunk => {
    const value = chunk.toString('utf8')
    text += value
    stream.write(value)
  })
  child.on('exit', () => stream.end())
  children.push(child)
  return { child, logText: () => text, logFile }
}

export function killTree(pid) {
  if (!pid) return
  try {
    spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { stdio: 'ignore' })
  } catch {
    // 进程可能已经退出。
  }
}

export function stopChildren(children) {
  for (const child of children.splice(0)) killTree(child.pid)
}

export async function waitForHttp(url, timeoutMs, label, logFile) {
  const start = Date.now()
  let lastError = '未响应'
  while (Date.now() - start < timeoutMs) {
    try {
      const response = await fetch(url)
      if (response.ok) return
      lastError = `HTTP ${response.status}`
    } catch (error) {
      lastError = error.message
    }
    await sleep(300)
  }
  let tail = ''
  if (logFile && existsSync(logFile)) {
    tail = readFileSync(logFile, 'utf8').slice(-1500)
  }
  throw new Error(`等待 ${label} 启动超时（${lastError}）：${url}${tail ? `\n${tail}` : ''}`)
}

export async function makeApi(baseURL) {
  return pwRequest.newContext({ baseURL, timeout: 180000 })
}

export async function http(api, method, path, options = {}) {
  const init = { method }
  if (options.data !== undefined) init.data = options.data
  if (options.headers) init.headers = options.headers
  if (options.timeout) init.timeout = options.timeout
  const response = await api.fetch(path, init)
  const buffer = await response.body()
  const text = buffer.toString('utf8')
  let body
  try {
    body = JSON.parse(text)
  } catch {
    body = text
  }
  return { status: response.status(), ok: response.ok(), body, text, buffer, headers: response.headers() }
}

export const GET = (api, path) => http(api, 'GET', path)
export const POST = (api, path, data, headers) => http(api, 'POST', path, { data, headers })
export const PUT = (api, path, data) => http(api, 'PUT', path, { data })
export const PATCH = (api, path, data) => http(api, 'PATCH', path, { data })
export const DELETE = (api, path) => http(api, 'DELETE', path)

export async function registerUser(api, tag = 'u') {
  const username = uniqueUser(tag)
  const response = await POST(api, '/api/user/register', { username, password: PASSWORD })
  check(response.status === 201, `注册测试账户失败：HTTP ${response.status} ${errorText(response.body)}`)
  return { username, password: PASSWORD }
}

export async function ensureAdmin(api, username = 'supp-admin') {
  const account = { username, password: ['Fsupp', 'Admin', 'Pass', '2026'].join('') }
  const setup = await POST(api, '/api/admin/setup', account)
  if (setup.status === 409) {
    const login = await POST(api, '/api/admin/login', account)
    check(login.status === 200, `管理员登录失败：HTTP ${login.status} ${errorText(login.body)}`)
    return account
  }
  check(setup.status === 201, `管理员初始化失败：HTTP ${setup.status} ${errorText(setup.body)}`)
  return account
}

export async function screenshot(page, name, { fullPage = true } = {}) {
  ensureDir(SHOTS_DIR)
  await page.screenshot({ path: join(SHOTS_DIR, name), fullPage })
  return `evidence/screenshots/${name}`
}

export async function launchBrowser() {
  return chromium.launch({ channel: 'msedge', headless: true })
}

export async function newPage(browser, baseURL, viewport = { width: 1440, height: 900 }) {
  const context = await browser.newContext({ baseURL, viewport })
  const page = await context.newPage()
  return { context, page }
}

export function resultEntry(definition, outcome, durationMs) {
  return {
    id: definition.id,
    reqId: definition.reqId,
    type: definition.type,
    name: definition.name,
    nature: definition.nature,
    reverse: definition.reverse,
    focus: definition.focus,
    source: '[AI生成]',
    priority: definition.priority ?? '',
    automation: definition.automation,
    precondition: definition.precondition,
    input: definition.input,
    steps: definition.steps,
    expected: definition.expected,
    actual: outcome.actual,
    evidence: outcome.evidence ?? [],
    status: outcome.status,
    durationMs,
  }
}

export function runCase(definition, ctx) {
  return runDefinition(definition, ctx)
}

async function runDefinition(definition, ctx) {
  const started = Date.now()
  let outcome
  try {
    const result = await definition.run(ctx)
    outcome = { status: 'Passed', actual: result.actual, evidence: result.evidence ?? [] }
  } catch (error) {
    outcome = {
      status: 'Failed',
      actual: `执行失败：${error instanceof Error ? error.message : String(error)}`,
      evidence: [],
    }
  }
  const entry = resultEntry(definition, outcome, Date.now() - started)
  console.log(`[${entry.status}] ${entry.id} ${entry.name} (${entry.durationMs}ms)`)
  if (entry.status === 'Failed') console.log('   ' + entry.actual)
  return entry
}

export function writeResults(name, entries, meta) {
  ensureDir(RESULTS_DIR)
  const target = join(RESULTS_DIR, `${name}.json`)
  writeFileSync(target, JSON.stringify({ meta, cases: entries }, null, 2) + '\n', 'utf8')
  return target
}

export function selectDefinitions(definitions) {
  const only = (process.env.SUPPLEMENT_ONLY || '').split(',').map(item => item.trim()).filter(Boolean)
  if (!only.length) return definitions
  const selected = definitions.filter(item => only.includes(item.id))
  if (!selected.length) throw new Error(`SUPPLEMENT_ONLY 未匹配任何用例：${only.join(', ')}`)
  return selected
}

export function gitBaseline() {
  try {
    const head = spawnSync('git', ['-C', ROOT, 'rev-parse', '--short', 'HEAD'], { encoding: 'utf8' })
    return head.status === 0 ? head.stdout.trim() : 'unknown'
  } catch {
    return 'unknown'
  }
}

export function publicMeta(kind, extra = {}) {
  return {
    suite: 'functional_supplement',
    testVersion: 'functional-supplement-v1',
    segment: kind,
    productBaseline: 'main 4153caf6（未包含 PR #161 未合入改动）',
    branchHeadAtRun: gitBaseline(),
    generatedAt: new Date().toISOString(),
    ...extra,
  }
}
