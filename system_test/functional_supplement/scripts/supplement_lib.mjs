/**
 * 功能测试补充套件的公共运行时。
 *
 * 只使用独立临时目录、独立端口和一次性测试账户；结果与截图写入
 * system_test/functional_supplement/，运行日志与临时库留在 _run/ 工作区。
 * [AI生成] 本文件与配套脚本由 AI 生成，核心业务断言尚待人工逐条复核。
 *
 * 一、本文件定位（给第一次接触本套件的同学）
 * - 这是「系统功能测试—补充套件（FS）」共用的工具库，本身不包含测试用例；
 *   用例定义在 run_core.mjs（FS-01~08，隔离后端+前端）与 run_preview.mjs（FS-09~13，持续审查预览服务）。
 * - 负责：临时目录清理、一次性账户注册、管理员初始化/登录、HTTP 请求封装、浏览器（Playwright + 本机 msedge）启动、
 *   子进程（后端/前端）托管与超时诊断、单条用例执行与结果 JSON 落盘。
 * - 该套件坚持「只读不碰正式数据」：所有后端数据库、模型产物、数据集副本都放在 _run/ 下的临时目录与独立端口。
 *
 * 二、依赖与运行方式（以下命令均在仓库根目录执行）
 * - 依赖：Node.js（原生 fetch、child_process）、frontend/node_modules 中的 Playwright 1.64.0（启动通道 msedge，无头模式）。
 * - 核心段：node system_test/functional_supplement/scripts/run_core.mjs   （端口 19120 / 19121）
 * - 预览段：node system_test/functional_supplement/scripts/run_preview.mjs （端口 19130 / 19131）
 * - 可通过环境变量 SUPPLEMENT_ONLY=FS-01,FS-02 只跑指定编号用例；JIT_PYTHON 可覆盖 Python 解释器路径。
 */
import { spawn, spawnSync } from 'node:child_process'
import { createWriteStream, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { randomBytes } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { request as pwRequest, chromium } from '../../../frontend/node_modules/playwright/index.mjs'

// ---- 路径常量：一律相对当前脚本定位仓库根目录，避免硬编码本机绝对路径 ----
const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url))
export const SUPPLEMENT_DIR = resolve(SCRIPT_DIR, '..') // system_test/functional_supplement
export const ROOT = resolve(SUPPLEMENT_DIR, '..', '..') // 仓库根目录
export const BACKEND = join(ROOT, 'backend')
export const FRONTEND = join(ROOT, 'frontend')
export const RUN_DIR = join(SUPPLEMENT_DIR, '_run') // 隔离运行工作区（临时库、日志、下载/篡改样本等）
export const RESULTS_DIR = join(SUPPLEMENT_DIR, 'results') // 机器可读结果与 Markdown 结果
export const EVIDENCE_DIR = join(SUPPLEMENT_DIR, 'evidence') // 证据目录
export const SHOTS_DIR = join(EVIDENCE_DIR, 'screenshots') // 截图证据目录
// Python 解释器：优先使用环境变量 JIT_PYTHON，否则用后端虚拟环境里的 python
export const PYTHON = process.env.JIT_PYTHON || join(BACKEND, '.venv', 'Scripts', 'python.exe')
// 本次运行的时间戳（36 进制），用于给一次性用户名、数据集名、仓库名去重
export const STAMP = Date.now().toString(36)
// 一次性测试账户统一口令（仅用于隔离服务，不是真实凭据）
export const PASSWORD = ['Fsupp', 'User', 'Pass', '2026'].join('')
// 本地 MockTransport 使用的固定假 DeepSeek 密钥（仅用于假密钥链路与脱敏断言，不是真实凭据）
export const FAKE_DEEPSEEK_KEY = ['sk', 'supplement', 'e2e', 'test', 'only'].join('-') + '-4321'

let userSeq = 0 // 单次运行内注册账户自增序号，保证用户名唯一

// ---- 目录工具 ----
// 确保目录存在（递归创建），并返回该路径便于链式使用
export function ensureDir(path) {
  mkdirSync(path, { recursive: true })
  return path
}

// 清空并重建目录：隔离运行开始时清除上次残留的临时库与日志
export function resetDir(path) {
  rmSync(path, { recursive: true, force: true })
  mkdirSync(path, { recursive: true })
  return path
}

// 生成唯一用户名：fsupp + 标签 + 时间戳 + 自增序号，整体小写以符合注册规则
export function uniqueUser(tag) {
  userSeq += 1
  return `fsupp${tag}${STAMP}${userSeq}`.toLowerCase()
}

// 生成 32 字节随机十六进制串，用作后端会话签名密钥（每次运行都不同）
export function randomSecret() {
  return randomBytes(32).toString('hex')
}

// 等待若干毫秒（Promise 写法，配合 async/await 使用）
export const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms))

// 最小断言函数：条件不成立就抛出带中文说明的 Error，由 runCase 捕获并记为 Failed
export function check(condition, message) {
  if (!condition) throw new Error(message)
}

// 轮询等待条件成立：每隔 interval 毫秒调用一次 fn，直到返回真值或超时；
// 超时会带上最后捕获到的错误，便于定位用例卡在哪个状态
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

// 截断过长文本，避免日志/结果里的错误信息无限膨胀
export function snippet(value, max = 240) {
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return text.length > max ? text.slice(0, max) + '…' : text
}

// 把接口返回体格式化为「错误码：消息」便于断言失败时阅读
export function errorText(body) {
  if (body && typeof body === 'object' && body.error) {
    return `${body.error.code}：${body.error.message ?? ''}`.trim()
  }
  return snippet(body)
}

// 启动被托管的子进程（隔离后端、前端开发服务等）：
// - 把 stdout/stderr 同时写入日志文件和内存缓冲（logText() 可随时读取日志）；
// - 登记到 children 数组，用例结束或异常时统一由 stopChildren 结束进程树。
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

// 在 Windows 上结束整个进程树（npm run dev 会再派生 node/vite 子进程）
export function killTree(pid) {
  if (!pid) return
  try {
    spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { stdio: 'ignore' })
  } catch {
    // 进程可能已经退出。
  }
}

// 停止并清空记录的所有子进程
export function stopChildren(children) {
  for (const child of children.splice(0)) killTree(child.pid)
}

// 轮询 HTTP 地址直到返回 2xx；超时则附带日志尾部（最近 1500 字符）抛错，方便排查启动失败原因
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

// 创建 API 请求上下文（基于 Playwright request，可自动保存和复用会话 Cookie）
export async function makeApi(baseURL) {
  return pwRequest.newContext({ baseURL, timeout: 180000 })
}

// 统一 HTTP 请求封装：返回状态码、是否成功、解析后的 body、原始文本与二进制缓冲
// （JSON 解析失败时 body 保留为文本，便于检查 ZIP 等非 JSON 响应）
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

// 常用 HTTP 动词快捷封装
export const GET = (api, path) => http(api, 'GET', path)
export const POST = (api, path, data, headers) => http(api, 'POST', path, { data, headers })
export const PUT = (api, path, data) => http(api, 'PUT', path, { data })
export const PATCH = (api, path, data) => http(api, 'PATCH', path, { data })
export const DELETE = (api, path) => http(api, 'DELETE', path)

// 注册一个一次性普通用户（期望 201），返回用户名与统一口令
export async function registerUser(api, tag = 'u') {
  const username = uniqueUser(tag)
  const response = await POST(api, '/api/user/register', { username, password: PASSWORD })
  check(response.status === 201, `注册测试账户失败：HTTP ${response.status} ${errorText(response.body)}`)
  return { username, password: PASSWORD }
}

// 确保隔离环境存在管理员：首次调用 /api/admin/setup 初始化；若已初始化（409）则改为登录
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

// 截屏并返回相对结果目录的证据路径（Markdown 报告直接引用）
export async function screenshot(page, name, { fullPage = true } = {}) {
  ensureDir(SHOTS_DIR)
  await page.screenshot({ path: join(SHOTS_DIR, name), fullPage })
  return `evidence/screenshots/${name}`
}

// 启动无头 Microsoft Edge（通过 Playwright 的 msedge 通道）
export async function launchBrowser() {
  return chromium.launch({ channel: 'msedge', headless: process.env.HEADED !== '1', slowMo: process.env.HEADED === '1' ? 300 : 0 })
}

// 新建浏览器上下文与页面，默认桌面视口 1440×900
export async function newPage(browser, baseURL, viewport = { width: 1440, height: 900 }) {
  const context = await browser.newContext({ baseURL, viewport })
  const page = await context.newPage()
  return { context, page }
}

// 把一条用例的「定义元数据」与「本次运行结果」合并为落盘条目：
// definition 提供编号/需求/类型/性质/反向标记/重点标记/步骤/预期等静态说明；
// outcome 提供 status、actual（实际输出）和 evidence（证据文件相对路径）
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

// 执行单条用例定义，返回可直接写入 JSON 的结果条目（对外入口）
export function runCase(definition, ctx) {
  return runDefinition(definition, ctx)
}

// 执行用例主体：正常返回视为 Passed；抛出异常则捕获为 Failed（错误消息作为 actual），
// 并打印一行形如 [Passed] FS-01 … 的终端进度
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

// 把某一段（core / preview）的结果写成 results/<name>.json：{ meta, cases }
export function writeResults(name, entries, meta) {
  ensureDir(RESULTS_DIR)
  const target = join(RESULTS_DIR, `${name}.json`)
  writeFileSync(target, JSON.stringify({ meta, cases: entries }, null, 2) + '\n', 'utf8')
  return target
}

// 支持用环境变量 SUPPLEMENT_ONLY（逗号分隔用例编号）只执行指定用例；
// 未设置则执行全部，设置的编号一个都匹配不到时直接抛错避免「静默跳过」
export function selectDefinitions(definitions) {
  const only = (process.env.SUPPLEMENT_ONLY || '').split(',').map(item => item.trim()).filter(Boolean)
  if (!only.length) return definitions
  const selected = definitions.filter(item => only.includes(item.id))
  if (!selected.length) throw new Error(`SUPPLEMENT_ONLY 未匹配任何用例：${only.join(', ')}`)
  return selected
}

// 读取当前仓库 HEAD 短哈希记录到结果 meta，便于追溯结果对应的代码版本
export function gitBaseline() {
  try {
    const head = spawnSync('git', ['-C', ROOT, 'rev-parse', '--short', 'HEAD'], { encoding: 'utf8' })
    return head.status === 0 ? head.stdout.trim() : 'unknown'
  } catch {
    return 'unknown'
  }
}

// 生成结果文件的公共 meta 字段：套件名、版本、分段（core/preview）、产品基线、当前 HEAD 与生成时间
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
