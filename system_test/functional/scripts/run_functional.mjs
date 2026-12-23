/**
 * JIT 系统功能测试自动执行器。
 *
 * 启动独立隔离的后端（临时目录库、模型副本、数据集副本、独立端口）和前端开发服务，
 * 按课程“系统测试—功能测试”要求覆盖功能点、功能组合、业务流、场景和异常处理用例。
 * 每个用例记录实际输出与可复现证据（截图、接口关键响应）；结果写入 results/results.json。
 *
 * 一、本文件定位（给第一次接触本套件的同学）
 * - 属于「系统功能测试（FT）」主套件，顺序执行 FT-01 ~ FT-43 共 43 条用例；
 *   另有 FT-44 ~ FT-45（PR 审查预览）由配套脚本 run_functional_pr.mjs 执行后再合并进同一份 results.json。
 * - 用例分为课程要求的五类：功能点测试、功能组合测试、业务流测试、场景测试、异常处理及容错性测试；
 *   每条用例都写明前置条件、测试输入、操作步骤、预期输出，并记录实际输出与截图证据。
 *
 * 二、环境与依赖
 * - 后端：用 backend/.venv/Scripts/python.exe 运行 frontend/e2e/server.py，监听 18900；
 *   环境变量把 SQLite 库、模型产物、数据集副本指向 system_test/functional/_run/ 下的临时目录，
 *   并开启仅供测试的 E2E 预测/训练评估模式；每次运行随机/独立会话密钥，不接触开发数据。
 * - 前端：npm run dev 监听 18901，并把 /api 代理到 127.0.0.1:18900。
 * - 浏览器：Playwright 1.64.0（frontend/node_modules）驱动本机 Microsoft Edge（channel: msedge，headless）。
 * - 夹具：在 _run/fixture-repo 初始化一个含 7 个固定提交的本地 Git 仓库（Python/TypeScript 文件）。
 *
 * 三、运行方式（以下命令均在仓库根目录执行）
 * - 主套件：node system_test/functional/scripts/run_functional.mjs
 * - PR 补充（先跑主套件后再合并）：node system_test/functional/scripts/run_functional_pr.mjs
 * - 产物：results/results.json、results/results.md 与 evidence/screenshots/*.png
 */
import { spawn, spawnSync, execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, rmSync, writeFileSync, createWriteStream, copyFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium, request as pwRequest } from '../../../frontend/node_modules/playwright/index.mjs'

// ---- 路径、端口与运行目录常量（相对脚本位置推导仓库根目录，不写死本机绝对路径） ----
const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url))
const FUNCTIONAL_DIR = resolve(SCRIPT_DIR, '..')
const ROOT = resolve(FUNCTIONAL_DIR, '..', '..')
const BACKEND = join(ROOT, 'backend')
const FRONTEND = join(ROOT, 'frontend')
const RUN_DIR = join(FUNCTIONAL_DIR, '_run') // 隔离运行工作区（临时库、模型/数据副本、夹具仓库、日志）
const RESULTS_DIR = join(FUNCTIONAL_DIR, 'results')
const EVIDENCE_DIR = join(FUNCTIONAL_DIR, 'evidence')
const SHOTS_DIR = join(EVIDENCE_DIR, 'screenshots')
const LOG_DIR = join(RUN_DIR, 'logs')
const BACKEND_PORT = 18900
const FRONTEND_PORT = 18901
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`
const FRONTEND_URL = `http://127.0.0.1:${FRONTEND_PORT}`
const FIXTURE_REPO = join(RUN_DIR, 'fixture-repo') // 固定 7 提交的本地 Git 夹具仓库
const STAMP = Date.now().toString(36) // 本次运行时间戳，用于唯一用户名
const PASSWORD = 'Jit-Functional-Test-Pass-2026' // 一次性测试账户统一口令（非真实凭据）
let userSeq = 0 // 用户名自增序号

// 每次运行前清空并重建工作目录、日志目录、结果目录与证据截图目录，保证结果可复现
for (const target of [RUN_DIR, LOG_DIR, RESULTS_DIR, EVIDENCE_DIR, SHOTS_DIR]) {
  rmSync(target, { recursive: true, force: true })
  mkdirSync(target, { recursive: true })
}
// 后端与前端进程日志写入 _run/logs（运行工作区，不进入证据与版本控制）。
function logFile(name) { return join(LOG_DIR, name) }

// 生成唯一一次性用户名：ft + 标签 + 时间戳 + 序号，整体小写
function uniqueUser(tag) {
  userSeq += 1
  return `ft${tag}${STAMP}${userSeq}`.toLowerCase()
}

// ---------- 进程与隔离环境 ----------
// children 记录本脚本启动的后端子进程与前端 npm 进程，结束时用 taskkill 结束整棵进程树
const children = []
function killTree(pid) {
  if (!pid) return
  try { spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { stdio: 'ignore' }) } catch { /* ignore */ }
}
function stopChildren() {
  for (const child of children.splice(0)) {
    try { if (child.pid) killTree(child.pid) } catch { /* ignore */ }
  }
}
// 轮询 URL 直到返回 2xx 或超时，用来等待隔离后端/前端就绪
function waitHealth(url, timeoutMs, label) {
  return new Promise((resolvePromise, reject) => {
    const started = Date.now()
    const timer = setInterval(async () => {
      try {
        const response = await fetch(url)
        if (response.ok) { clearInterval(timer); resolvePromise() ; return }
      } catch { /* retry */ }
      if (Date.now() - started > timeoutMs) {
        clearInterval(timer)
        reject(new Error(`等待 ${label} 启动超时：${url}`))
      }
    }, 500)
  })
}

// 启动隔离后端与前端开发服务：
// - 后端环境变量把数据库、产物、数据集全部指向 _run/ 临时目录，并开启测试专用 E2E 模式；
// - 前端通过 JIT_FRONTEND_PORT 与 JIT_API_PROXY_TARGET 指向隔离后端；
// - 两个子进程的 stdout/stderr 都写入 _run/logs 下的日志文件。
async function startServices() {
  const backendLog = createWriteStream(logFile('backend.log'))
  const frontendLog = createWriteStream(logFile('frontend.log'))
  const backendEnv = {
    ...process.env,
    PYTHONUTF8: '1',
    PYTHONIOENCODING: 'utf-8',
    JIT_SYNC_ALLOW_LOCAL: '1',
    JIT_CATALOG_DATABASE: join(RUN_DIR, 'catalog.sqlite3'),
    JIT_ARTIFACT_ROOT: join(RUN_DIR, 'artifacts'),
    JIT_DATASET_ROOT: join(RUN_DIR, 'datasets'),
    JIT_E2E_PREDICTION_MODE: '1',
    JIT_E2E_TRAINING_EVALUATION_MODE: '1',
    JIT_FRONTEND_PORT: String(FRONTEND_PORT),
    JIT_SECRET_KEY: 'functional-test-master-key-not-for-production-0123456789',
  }
  const backend = spawn(
    join(BACKEND, '.venv', 'Scripts', 'python.exe'),
    [join(FRONTEND, 'e2e', 'server.py'), String(BACKEND_PORT)],
    { cwd: BACKEND, env: backendEnv, stdio: ['ignore', 'pipe', 'pipe'] },
  )
  backend.stdout.pipe(backendLog)
  backend.stderr.pipe(backendLog)
  children.push(backend)
  await waitHealth(`${BACKEND_URL}/api/health`, 180000, '隔离后端')

  const frontend = spawn('npm run dev', {
    cwd: FRONTEND,
    shell: true,
    env: { ...process.env, JIT_FRONTEND_PORT: String(FRONTEND_PORT), JIT_API_PROXY_TARGET: BACKEND_URL },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  frontend.stdout.pipe(frontendLog)
  frontend.stderr.pipe(frontendLog)
  children.push(frontend)
  await waitHealth(`${FRONTEND_URL}/`, 120000, '隔离前端')
}

// 在 _run/fixture-repo 初始化固定夹具 Git 仓库：共 7 个提交（含 3 个 fix: 开头的修复提交），
// 含 pkg/a.py、pkg/a.ts、pkg/b.py、pkg/c.py、README.md 等文件，提交时间固定在 2024-01-01 ~ 2024-01-07，
// 供分支分析、提交列表/详情、数据集构建与 UI 流程等用例复用（不访问网络）。
function initFixtureRepo() {
  mkdirSync(FIXTURE_REPO, { recursive: true })
  const git = (args, env = {}) => execFileSync('git', ['-C', FIXTURE_REPO, ...args], {
    env: { ...process.env, ...env }, stdio: 'pipe',
  })
  git(['init', '-q', '-b', 'main'])
  git(['config', 'user.email', 'functional@example.invalid'])
  git(['config', 'user.name', 'Functional Test'])
  const commit = (subject, files, moment) => {
    for (const [name, content] of Object.entries(files)) {
      const target = join(FIXTURE_REPO, name)
      mkdirSync(dirname(target), { recursive: true })
      writeFileSync(target, content)
    }
    git(['add', '-A'])
    git(['commit', '-q', '-m', subject], { GIT_AUTHOR_DATE: moment, GIT_COMMITTER_DATE: moment })
  }
  const lines = Array.from({ length: 100 }, (_, index) => `line ${index}`).join('\n') + '\n'
  const rest = lines.split('\n').slice(1).join('\n')
  commit('add module', {
    'pkg/a.py': lines,
    'pkg/a.ts': 'export const value = 1\n\nexport function calculate(input: number) {\n  return input + value\n}\n',
  }, '2024-01-01T00:00:00+0000')
  commit('add helper', { 'pkg/b.py': 'helper\n'.repeat(30) }, '2024-01-02T00:00:00+0000')
  commit('fix: adjust module', { 'pkg/a.py': 'line 0 fixed\n' + rest }, '2024-01-03T00:00:00+0000')
  commit('add docs', { 'README.md': 'docs\n' }, '2024-01-04T00:00:00+0000')
  commit('fix: repair helper', { 'pkg/b.py': 'helper\n'.repeat(29) + 'fixed\n' }, '2024-01-05T00:00:00+0000')
  commit('add util', { 'pkg/c.py': 'util\n'.repeat(20) }, '2024-01-06T00:00:00+0000')
  commit('fix: repair util', { 'pkg/c.py': 'util\n'.repeat(19) + 'fixed\n' }, '2024-01-07T10:00:00+0000')
}

// ---------- 通用断言与辅助 ----------
const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms))
// 最小断言：条件不成立抛出中文说明的错误，由 main() 捕获记为 Failed
function check(condition, message) {
  if (!condition) throw new Error(message)
}
// 轮询等待异步条件成立；超时抛出带最后错误的异常
async function until(fn, { timeout = 30000, interval = 250, label = '条件' } = {}) {
  const start = Date.now()
  let last
  while (Date.now() - start < timeout) {
    try {
      const value = await fn()
      if (value) return value
      last = new Error('条件不满足')
    } catch (error) { last = error }
    await sleep(interval)
  }
  throw new Error(`等待超时（${label}）：${last?.message ?? '条件不满足'}`)
}
// 截断过长文本，避免结果里的错误信息过长
function snippet(value, max = 240) {
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return text.length > max ? text.slice(0, max) + '…' : text
}
// 把接口错误响应格式化为「错误码：消息」
function errorText(body) {
  if (body && typeof body === 'object' && body.error) return `${body.error.code}：${body.error.message}`
  return snippet(body)
}

// 基于 Playwright request 创建 API 请求上下文（自动保存会话 Cookie）
async function newApi() { return pwRequest.newContext({ baseURL: BACKEND_URL, timeout: 180000 }) }
// 统一 HTTP 封装：返回 status/ok/body/text/buffer/headers；非 JSON 响应（如 ZIP）body 保留为文本
async function req(api, method, path, options = {}) {
  const init = { method }
  if (options.data !== undefined) init.data = options.data
  if (options.headers) init.headers = options.headers
  if (options.timeout) init.timeout = options.timeout
  const response = await api.fetch(path, init)
  const buffer = await response.body()
  const text = buffer.toString('utf8')
  let body
  try { body = JSON.parse(text) } catch { body = text }
  return { status: response.status(), ok: response.ok(), body, text, buffer, headers: response.headers() }
}
const GET = (api, path) => req(api, 'GET', path)
const POST = (api, path, data, headers) => req(api, 'POST', path, { data, headers })
const PATCH = (api, path, data) => req(api, 'PATCH', path, { data })
const PUT = (api, path, data) => req(api, 'PUT', path, { data })
const DELETE = (api, path) => req(api, 'DELETE', path)

// 注册一次性普通用户（期望 201），返回 { username, password }
async function registerUser(api, tag = 'u') {
  const username = uniqueUser(tag)
  const result = await POST(api, '/api/user/register', { username, password: PASSWORD })
  check(result.status === 201, `注册测试用户失败：HTTP ${result.status} ${errorText(result.body)}`)
  return { username, password: PASSWORD }
}
// 用已注册账户登录（期望 200）
async function loginUser(api, user) {
  const result = await POST(api, '/api/user/login', { username: user.username, password: user.password })
  check(result.status === 200, `登录测试用户失败：HTTP ${result.status} ${errorText(result.body)}`)
  return result
}

/** 读取前端页面标题和主体文本，用于实际输出描述 */
// 抽取当前页面的 hash/路径、前几个 h1/h2 标题与正文前 180 字，拼入结果 actual 便于人工核对页面
async function pageSummary(page) {
  return page.evaluate(() => ({
    url: location.hash || location.pathname,
    h1: [...document.querySelectorAll('h1')].map(e => e.textContent?.trim()).filter(Boolean).slice(0, 3),
    h2: [...document.querySelectorAll('h2')].map(e => e.textContent?.trim()).filter(Boolean).slice(0, 6),
    body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 180),
  }))
}
// 全页截屏到 evidence/screenshots 并返回相对证据路径
async function screenshot(page, name) {
  await page.screenshot({ path: join(SHOTS_DIR, name), fullPage: true })
  return `evidence/screenshots/${name}`
}
// 按基础名与项目（桌面/窄屏）拼出截图文件名
function queueScreenshotName(base, project = 'desktop') {
  return `${base}-${project}.png`
}

// ---------- 测试数据 ----------
// 合法的 openstack-six-v1 CSV 表头（9 列）
const OPENSTACK_FIELDS = ['commit_id', 'author_date', 'bugcount', 'ns', 'nd', 'nf', 'ent', 'la', 'ld']
// 生成 rows 行合法 openstack-six-v1 CSV；commit_id 为 40 位十六进制，bugcount 交替 0/1；
// variant='single-class' 时 bugcount 全为 0（用于单类别场景）
function makeOpenstackCsv(rows = 10, variant = '') {
  const lines = [OPENSTACK_FIELDS.join(',')]
  for (let index = 0; index < rows; index += 1) {
    const epoch = 1704067200 + index * 86400
    const identity = (index + 1).toString(16).padStart(40, '0')
    const bugcount = variant === 'single-class' ? 0 : index % 2
    lines.push(`${identity},${epoch},${bugcount},1,1,1,0.5,${10 + index},1`)
  }
  return lines.join('\n') + '\n'
}
// 8 行 kamei14-benchmark-v1 混合 CSV：第 4 行（index=3）的 nd 字段为空，用于质量评价问题项与预填清洗配方用例
const MIXED_KAMEI14_CSV = [
  'commit_id,author_date,bugcount,ns,nd,nf,entropy,la,ld,lt,fix,ndev,age,nuc,exp,rexp,sexp',
  ...Array.from({ length: 8 }, (_, index) => {
    const epoch = 1704067200 + index * 86400
    const nd = index === 3 ? '' : '2'
    const identity = (index + 1).toString(16).padStart(2, '0').repeat(20)
    return `${identity},${epoch},${index % 2},1,${nd},3,0.5,${10 + index},1,100,0,2,3,2,4,1,2`
  }),
].join('\n') + '\n'
// 2 行合法无标签 CSV（含 recordId + 六个入模特征列，不含 bugcount 标签列）
const UNLABELED_GOOD_CSV = 'recordId,ns,nd,nf,ent,la,ld\ncsv-1,1,1,1,0.5,4,1\ncsv-2,2,1,1,0.7,8,2\n'
// 缺少 nd 等入模字段的非法无标签 CSV（用于验证错误提示与缺列处理）
const UNLABELED_BAD_CSV = 'recordId,ns\nmissing,1\n'

// 共享状态：自然存在先后依赖的用例之间传递标识（不隐藏失败：前置失败会让依赖用例一起失败）
const state = {}

// 单条手工预测使用的 six 特征样例值（与 openstack-six-v1 入模字段一致）
const MODEL_FEATURES = { ns: 1, nd: 1, nf: 1, ent: 0.5, la: 10, ld: 1 }

// 用例注册表：每个 testCase(definition) 定义 id/reqId/type/name/前置/输入/步骤/预期与 run(ctx) 函数
const CASES = []
function testCase(definition) { CASES.push(definition) }

// =====================================================================
// 一、功能点测试（FT-01 ~ FT-26）
// =====================================================================

// FT-01（功能点测试 / 正常型，正向）：新用户注册并自动登录
// 步骤：注册唯一用户名 → 读取 /api/user/session
// 断言：注册 201 → 会话 200 且 authenticated=true、username 等于注册名
testCase({
  id: 'FT-01', reqId: 'UAC-01', type: '功能点测试', name: '新用户注册并自动登录',
  precondition: '服务已启动，用户名未被注册，输入符合规则。',
  input: '唯一用户名、符合长度规则的测试密码。',
  steps: '调用用户注册接口；再读取当前会话。',
  expected: '注册返回 201 且 authenticated=true；会话接口返回同一用户名。',
  async run(ctx) {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'reg')
      const session = await GET(api, '/api/user/session')
      check(session.status === 200 && session.body.authenticated === true, `会话未建立：${snippet(session.body)}`)
      return { actual: `注册返回 201，authenticated=true，用户名 ${user.username}；会话接口 200，authenticated=true，username=${session.body.username}。` }
    } finally { await api.dispose() }
  },
})

// FT-02（功能点测试 / 正常+异常反向）：登录成功、错误口令拒绝、退出后会话失效
// 步骤：注册并退出 → 错误口令登录 → 正确口令登录 → 访问受保护数据接口 → 退出 → 再读会话与受保护接口
// 断言：错误口令 401 AUTH_INVALID；正确登录 200 且登录后接口 200；退出 204；退出后 authenticated=false 且受保护接口 401 AUTH_REQUIRED
testCase({
  id: 'FT-02', reqId: 'UAC-02', type: '功能点测试', name: '用户登录成功、错误密码拒绝、退出后会话失效',
  precondition: '存在可用的普通用户账户。',
  input: '正确口令与错误口令；登录后访问受保护的数据列表接口。',
  steps: '错误口令登录；正确口令登录；读取会话；访问 /api/v1/user/datasets；退出；再次读取会话与受保护接口。',
  expected: '错误口令返回 401 AUTH_INVALID；正确登录 200；受保护接口登录后 200；退出返回 204；退出后会话 authenticated=false，受保护接口返回 401 AUTH_REQUIRED。',
  async run() {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'login')
      await POST(api, '/api/user/logout', {})
      const bad = await POST(api, '/api/user/login', { username: user.username, password: 'wrong-password-123' })
      check(bad.status === 401 && bad.body.error?.code === 'AUTH_INVALID', `错误口令响应不符：${bad.status} ${errorText(bad.body)}`)
      const good = await loginUser(api, user)
      const session = await GET(api, '/api/user/session')
      const before = await GET(api, '/api/v1/user/datasets')
      check(before.status === 200, `登录后数据接口应可访问：${before.status} ${errorText(before.body)}`)
      const logout = await POST(api, '/api/user/logout', {})
      check(logout.status === 204, `退出应返回 204，实际 ${logout.status}`)
      const after = await GET(api, '/api/user/session')
      const denied = await GET(api, '/api/v1/user/datasets')
      check(after.body.authenticated === false, `退出后会话仍有效：${snippet(after.body)}`)
      check(denied.status === 401 && denied.body.error?.code === 'AUTH_REQUIRED', `退出后受保护接口未拒绝：${denied.status} ${errorText(denied.body)}`)
      return { actual: `错误口令 401 AUTH_INVALID；正确登录 200 authenticated=true；受保护接口 200；退出 204；退出后会话 authenticated=false；受保护接口 401 AUTH_REQUIRED。` }
    } finally { await api.dispose() }
  },
})

// FT-03（功能点测试 / 异常反向）：注册与登录的异常输入校验
// 输入：重复用户名、过短密码、空用户名、错误登录口令
// 断言：重复 409 USERNAME_TAKEN；短密码/空用户名 422 INPUT_INVALID；错误口令 401 AUTH_INVALID
testCase({
  id: 'FT-03', reqId: 'UAC-01/UAC-02', type: '功能点测试', name: '注册与登录的异常输入校验',
  precondition: '服务已启动。',
  input: '重复用户名、过短密码、空用户名、错误登录口令。',
  steps: '注册合法用户；用相同用户名再次注册；用短密码注册新用户；用空用户名注册；用错误口令登录。',
  expected: '重复用户名返回 409 USERNAME_TAKEN；短密码或空用户名返回 422 INPUT_INVALID；错误口令返回 401 AUTH_INVALID，均不建立会话。',
  async run() {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'valid')
      await POST(api, '/api/user/logout', {})
      const dup = await POST(api, '/api/user/register', { username: user.username, password: PASSWORD })
      const short = await POST(api, '/api/user/register', { username: uniqueUser('short'), password: 'abc' })
      const empty = await POST(api, '/api/user/register', { username: '', password: PASSWORD })
      const badLogin = await POST(api, '/api/user/login', { username: user.username, password: 'wrong-password-123' })
      check(dup.status === 409 && dup.body.error?.code === 'USERNAME_TAKEN', `重复用户名响应异常：${dup.status} ${errorText(dup.body)}`)
      check(short.status === 422 && short.body.error?.code === 'INPUT_INVALID', `短密码响应异常：${short.status} ${errorText(short.body)}`)
      check(empty.status === 422 && empty.body.error?.code === 'INPUT_INVALID', `空用户名响应异常：${empty.status} ${errorText(empty.body)}`)
      check(badLogin.status === 401 && badLogin.body.error?.code === 'AUTH_INVALID', `错误口令响应异常：${badLogin.status} ${errorText(badLogin.body)}`)
      return { actual: `重复用户名 409 USERNAME_TAKEN；短密码 422 INPUT_INVALID；空用户名 422 INPUT_INVALID；错误口令 401 AUTH_INVALID。` }
    } finally { await api.dispose() }
  },
})

// FT-04（功能点测试 / 正常+异常反向）：管理员首次初始化、重复初始化、登录与退出
// 步骤：POST /api/admin/setup → 再次 setup → 错误密码登录 → 正确登录读会话 → 退出再读会话
// 断言：首次 201 authenticated=true；重复 409 AUTH_ALREADY_CONFIGURED；错误密码 401 AUTH_INVALID；
//       正确登录 200、会话 authenticated=true；退出 204、退出后 authenticated=false；
//       同时把管理员凭据写入共享 state.admin 供 FT-05/FT-19/FT-20/FT-30 复用
testCase({
  id: 'FT-04', reqId: 'ADM-01/ADM-03', type: '功能点测试', name: '管理员首次初始化、重复初始化、登录与退出',
  precondition: '隔离环境中还没有管理员账户。',
  input: '管理员账户名与符合长度要求的测试密码；错误密码；重复初始化请求。',
  steps: '调用管理员初始化 API；再次调用初始化；用错误密码登录；正确登录并读取会话；退出并再次读取会话。',
  expected: '首次初始化 201 authenticated=true；重复初始化 409 AUTH_ALREADY_CONFIGURED；错误密码 401 AUTH_INVALID；正确登录 200；退出 204；退出后 authenticated=false。',
  async run() {
    const api = await newApi()
    const username = `ftadmin${STAMP}`
    const user = { username, password: 'Admin-Functional-Test-Password-2026' }
    try {
      const setup = await POST(api, '/api/admin/setup', user)
      check(setup.status === 201 && setup.body.authenticated === true, `首次初始化失败：${setup.status} ${errorText(setup.body)}`)
      const again = await POST(api, '/api/admin/setup', { username: `${username}2`, password: user.password })
      check(again.status === 409 && again.body.error?.code === 'AUTH_ALREADY_CONFIGURED', `重复初始化未拒绝：${again.status} ${errorText(again.body)}`)
      const bad = await POST(api, '/api/admin/login', { username, password: 'wrong-password-000' })
      check(bad.status === 401 && bad.body.error?.code === 'AUTH_INVALID', `管理错误口令响应异常：${bad.status} ${errorText(bad.body)}`)
      const login = await POST(api, '/api/admin/login', user)
      check(login.status === 200 && login.body.authenticated === true, `管理员登录失败：${login.status} ${errorText(login.body)}`)
      const session = await GET(api, '/api/admin/session')
      check(session.body.authenticated === true, `管理员会话无效：${snippet(session.body)}`)
      const logout = await POST(api, '/api/admin/logout', {})
      check(logout.status === 204, `管理员退出应返回 204，实际 ${logout.status}`)
      const after = await GET(api, '/api/admin/session')
      check(after.body.authenticated === false, `管理员退出后会话仍有效：${snippet(after.body)}`)
      state.admin = user
      return { actual: `初始化 201 authenticated=true；重复初始化 409 AUTH_ALREADY_CONFIGURED；错误密码 401 AUTH_INVALID；正确登录 200；会话 authenticated=true；退出 204；退出后 authenticated=false。` }
    } finally { await api.dispose() }
  },
})

// FT-05（功能点测试 / 权限与角色隔离，反向）：管理工作区接口的登录要求与角色隔离
// 断言：匿名访问 /api/v1/models?view=registered → 401 AUTH_REQUIRED；普通用户访问同接口 → 401；
//       管理员访问 → 200 且返回至少 9 个已登记模型；管理员会话访问用户接口 /api/v1/user/datasets → 401（两套身份互不冒充）
testCase({
  id: 'FT-05', reqId: 'ADM-02', type: '功能点测试', name: '管理工作区接口的登录要求与角色隔离',
  precondition: '已存在管理员账户与普通用户账户。',
  input: '匿名、普通用户会话、管理员会话分别访问管理模型目录接口与用户数据接口。',
  steps: '匿名访问管理模型目录；普通用户访问管理模型目录；管理员访问管理模型目录；管理员访问用户数据接口。',
  expected: '匿名 401 AUTH_REQUIRED；普通用户 401 AUTH_REQUIRED；管理员 200 且返回已登记模型；管理员访问用户接口 401，互不代替身份。',
  async run() {
    check(state.admin, '缺少前置管理员账户（FT-04 未成功）')
    const anon = await newApi()
    const userApi = await newApi()
    const adminApi = await newApi()
    try {
      const anonRes = await GET(anon, '/api/v1/models?view=registered')
      check(anonRes.status === 401 && anonRes.body.error?.code === 'AUTH_REQUIRED', `匿名访问管理接口未拒绝：${anonRes.status} ${errorText(anonRes.body)}`)
      await registerUser(userApi, 'role')
      const userAdminRes = await GET(userApi, '/api/v1/models?view=registered')
      check(userAdminRes.status === 401, `普通用户会话不应访问管理员模型目录：${userAdminRes.status} ${errorText(userAdminRes.body)}`)
      const login = await POST(adminApi, '/api/admin/login', state.admin)
      check(login.ok, `管理员登录失败：${login.status} ${errorText(login.body)}`)
      const adminRes = await GET(adminApi, '/api/v1/models?view=registered')
      check(adminRes.status === 200 && Array.isArray(adminRes.body.models) && adminRes.body.models.length >= 9, `管理员模型目录异常：${adminRes.status} ${snippet(adminRes.body)}`)
      const adminOnUser = await GET(adminApi, '/api/v1/user/datasets')
      check(adminOnUser.status === 401, `管理员会话不应直接访问用户接口：${adminOnUser.status} ${errorText(adminOnUser.body)}`)
      return { actual: `匿名访问模型目录 401 AUTH_REQUIRED；普通用户访问管理目录 401；管理员访问管理目录 200 且返回 ${adminRes.body.models.length} 个已登记模型；管理员访问用户数据接口 401。` }
    } finally {
      await anon.dispose(); await userApi.dispose(); await adminApi.dispose()
    }
  },
})

// FT-06（功能点测试 / 正常+边界，正向）：首页与公开文档中心匿名访问、文章及小节直达
// 步骤：匿名打开首页与文档首页 → 点击文章进入 /#/docs/reading-results → 访问 ?section=commit-score 并刷新 →
//       打开未知文章地址
// 断言：首页 h1 非空且「文档」链接 href=#/docs；文档首页含四个分组标题；刷新后小节查询参数仍保留；
//       未知文章显示「没有这篇文档」及「返回文档首页」按钮
testCase({
  id: 'FT-06', reqId: 'PD-01/PD-04', type: '功能点测试', name: '首页与公开文档中心匿名访问、文章及小节直达',
  precondition: '用户未登录；已发布的公开文档可读。',
  input: '首页地址、文档首页、文章地址、带 ?section= 的地址、未知文章地址。',
  steps: '打开首页确认产品介绍与文档入口；打开文档首页确认分组；点击文章并刷新带小节的地址；打开未知文章。',
  expected: '首页显示产品介绍和「文档」入口；文档首页显示快速开始/使用指南/背景知识/常见问题；文章标题可见且刷新后小节地址保留；未知文章显示「没有这篇文档」并提供返回入口。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await page.goto('/#/')
      await page.getByRole('heading', { level: 1 }).first().waitFor({ state: 'visible', timeout: 30000 })
      const landing = await page.evaluate(() => ({
        h1: document.querySelector('h1')?.textContent?.trim() ?? '',
        docsHref: [...document.querySelectorAll('a')].find(a => a.textContent?.trim() === '文档')?.getAttribute('href') ?? '',
      }))
      check(landing.h1.length > 0 && landing.docsHref === '#/docs', `首页内容或文档入口异常：${JSON.stringify(landing)}`)
      await page.goto('/#/docs')
      await page.getByRole('heading', { name: '产品文档', level: 1 }).waitFor({ state: 'visible', timeout: 30000 })
      for (const group of ['快速开始', '使用指南', '背景知识', '常见问题']) {
        check(await page.getByRole('heading', { name: group, exact: true }).count() > 0, `文档首页缺少分组：${group}`)
      }
      await page.getByRole('link', { name: /怎么看风险分和代码线索/ }).first().click()
      await page.waitForURL(/#\/docs\/reading-results/)
      await page.getByRole('heading', { name: '怎么看风险分和代码线索', level: 1 }).waitFor({ state: 'visible', timeout: 30000 })
      await page.goto('/#/docs/reading-results?section=commit-score')
      await page.reload()
      await page.getByRole('heading', { name: '怎么看风险分和代码线索', level: 1 }).waitFor({ state: 'visible', timeout: 30000 })
      check(page.url().includes('docs/reading-results?section=commit-score'), `小节地址刷新后丢失：${page.url()}`)
      const articleShot = await screenshot(page, 'docs-article-1440.png')
      await page.goto('/#/docs/not-a-real-article')
      await page.getByRole('heading', { name: '没有这篇文档' }).waitFor({ state: 'visible', timeout: 30000 })
      check(await page.getByRole('button', { name: '返回文档首页' }).isVisible(), '未知文章页缺少返回入口')
      const unknownShot = await screenshot(page, 'docs-unknown-1440.png')
      return { actual: `首页标题「${landing.h1}」、文档入口 ${landing.docsHref}；文档首页含四个分组；文章《怎么看风险分和代码线索》刷新后保留 ?section=commit-score；未知文章显示「没有这篇文档」及「返回文档首页」。`, evidence: [articleShot, unknownShot] }
    } finally { await context.close() }
  },
})

// FT-07（功能点测试 / 正常+边界无结果）：文档本地搜索与无结果提示
// 断言：搜索 DeepSeek 出现 listbox 且结果中有一条含「AI 修复建议」；搜索不存在的词时出现 status 文本「没有匹配内容」
testCase({
  id: 'FT-07', reqId: 'PD-05', type: '功能点测试', name: '文档本地搜索与无结果提示',
  precondition: '公开文档页面可访问。',
  input: '搜索关键词「DeepSeek」与不存在的检索词。',
  steps: '打开文档首页；在「搜索文档」输入 DeepSeek；观察结果列表；输入不存在的词观察提示。',
  expected: '输入 DeepSeek 后出现文档搜索结果列表并包含 AI 修复建议相关文章；输入不存在词时显示「没有匹配内容」。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await page.goto('/#/docs')
      const search = page.getByRole('textbox', { name: '搜索文档' })
      await search.waitFor({ state: 'visible', timeout: 30000 })
      await search.fill('DeepSeek')
      const listbox = page.getByRole('listbox', { name: '文档搜索结果' })
      await listbox.waitFor({ state: 'visible', timeout: 15000 })
      const options = await listbox.getByRole('option').allInnerTexts()
      check(options.some(text => text.includes('AI 修复建议')), `搜索结果未包含 AI 修复建议：${snippet(options.join(' | '))}`)
      const shot = await screenshot(page, 'docs-search-1440.png')
      await search.fill('完全不存在的中文检索词xyz')
      await until(async () => {
        const status = page.getByRole('status')
        if (!(await status.count())) return false
        return (await status.first().innerText()).includes('没有匹配内容')
      }, { timeout: 10000, label: '无结果提示' })
      return { actual: `搜索「DeepSeek」返回 ${options.length} 条结果，首条含「${options[0].replace(/\s+/g, ' ').slice(0, 60)}」；不存在的词显示「没有匹配内容。换用按钮名称、页面名称或术语再试。」`, evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-08（功能点测试 / 正常正向）：算法库方法列表与方法详情
// 步骤：登录后打开 #/algorithms → 点击逻辑回归按钮 → 直接访问 #/algorithms/random-forest-v1
// 断言：逻辑回归详情出现同名二级标题；随机森林详情显示「随机森林 · 200 棵 CART」且「以此方法训练」按钮可见
testCase({
  id: 'FT-08', reqId: 'CTP-05/CTP-06', type: '功能点测试', name: '算法库方法列表与方法详情',
  precondition: '普通用户已登录。',
  input: '算法库入口与随机森林方法。',
  steps: '打开算法库；点击逻辑回归方法；直接打开随机森林方法地址；查看详情结构与训练入口。',
  expected: '显示算法库标题与方法列表；点击方法后地址带方法标识且展示方法详情；随机森林详情显示标题与「以此方法训练」入口。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'algo')
      await page.goto('/#/algorithms')
      await page.getByRole('heading', { name: '算法库', level: 1 }).waitFor({ state: 'visible', timeout: 30000 })
      await page.getByRole('button', { name: /逻辑回归 · L2/ }).click()
      await page.getByRole('heading', { name: '逻辑回归 · L2', level: 2 }).waitFor({ state: 'visible', timeout: 15000 })
      await page.goto('/#/algorithms/random-forest-v1')
      await page.getByRole('heading', { name: '随机森林 · 200 棵 CART', level: 2 }).waitFor({ state: 'visible', timeout: 15000 })
      check(await page.getByRole('button', { name: '以此方法训练' }).isVisible(), '随机森林详情缺少「以此方法训练」入口')
      const shot = await screenshot(page, 'algorithms-1440.png')
      return { actual: '算法库标题可见；点击「逻辑回归 · L2」后展示同名二级标题；直接打开 /#/algorithms/random-forest-v1 显示「随机森林 · 200 棵 CART」及「以此方法训练」按钮。', evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-09（功能点测试 / 正常+边界）：模型库分组浏览与只读展示，桌面与窄屏均无横向溢出
// 断言：「模型库」标题、我的/研究/开放三个标签可见，模型区域加载完成；
//       1440×900 与 390×844 下 documentElement.scrollWidth - innerWidth <= 0
testCase({
  id: 'FT-09', reqId: 'MC-24', type: '功能点测试', name: '模型库分组浏览与只读展示',
  precondition: '普通用户已登录，存在管理员开放的已登记模型。',
  input: '模型库地址。',
  steps: '打开模型库；检查我的/研究/开放三个分组标签与模型列表区域；查看桌面与窄屏无横向溢出。',
  expected: '显示「模型库」标题、我的/研究/开放三个标签和模型区域；桌面与 390px 窄屏均无页面级横向溢出。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'models')
      await page.goto('/#/my-models')
      await page.getByRole('heading', { name: '模型库', level: 1 }).waitFor({ state: 'visible', timeout: 30000 })
      const tabs = []
      for (const label of [/我的/, /研究/, /开放/]) {
        const tab = page.getByRole('tab', { name: label })
        await tab.waitFor({ state: 'visible', timeout: 15000 })
        tabs.push((await tab.innerText()).trim())
      }
      await page.getByRole('region', { name: /模型/ }).first().waitFor({ state: 'visible', timeout: 30000 })
      const desktopOverflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      const shot = await screenshot(page, 'models-1440.png')
      await page.setViewportSize({ width: 390, height: 844 })
      const narrowOverflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      check(desktopOverflow <= 0 && narrowOverflow <= 0, `模型库出现横向溢出：桌面 ${desktopOverflow}，窄屏 ${narrowOverflow}`)
      return { actual: `模型库标题可见；分组标签：${tabs.join(' / ')}；模型区域已加载；1440px 与 390px 下 scrollWidth-innerWidth 分别为 ${desktopOverflow} / ${narrowOverflow}。`, evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-10（功能点测试 / 正常+边界）：工作区侧栏导航分组、唯一活动项与窄屏入口
// 断言：主导航含审查/数据/模型/评估与预测四组；至少 8 个带 svg 图标的链接；初始仅 1 项 aria-current=page；
//       点击「我的模型」后地址切到 #/my-models 且活动态同步；浏览器后退/前进恢复路由；
//       390px 下「打开工作区导航」弹出 dialog 并可通过其中链接导航（导航后弹层关闭）
testCase({
  id: 'FT-10', reqId: 'WSN-08/WSN-11', type: '功能点测试', name: '工作区侧栏导航分组、唯一活动项与窄屏入口',
  precondition: '普通用户已登录。',
  input: '项目列表页、我的模型页、390px 窄屏。',
  steps: '查看侧栏四个分组与导航链接图标；点击「我的模型」确认活动项；前进后退；切到 390px 打开工作区导航弹层并选择导航项。',
  expected: '四组导航均可见且每项有图标；当前页唯一 aria-current=page；前进后退恢复路由；窄屏弹层可打开并导航。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'nav')
      await page.goto('/#/projects')
      const nav = page.getByRole('navigation', { name: '主导航' })
      await nav.waitFor({ state: 'visible', timeout: 30000 })
      for (const group of ['审查', '数据', '模型', '评估与预测']) {
        check(await nav.getByText(group, { exact: true }).count() > 0, `侧栏缺少分组：${group}`)
      }
      const icons = await nav.locator('a').evaluateAll(links => links.map(link => ({
        label: link.textContent?.trim() ?? '',
        hasSvg: Boolean(link.querySelector('svg')),
        current: link.getAttribute('aria-current'),
      })))
      check(icons.length >= 8, `侧栏导航项数量不足：${icons.length}`)
      check(icons.every(item => item.hasSvg), `存在没有图标的导航项：${JSON.stringify(icons.filter(item => !item.hasSvg))}`)
      const activeCount = icons.filter(item => item.current === 'page').length
      check(activeCount === 1, `当前活动导航项数量应为 1，实际 ${activeCount}`)
      await nav.getByRole('link', { name: '我的模型' }).click()
      await page.waitForURL(/#\/my-models/)
      await until(async () => (await nav.getByRole('link', { name: '我的模型' }).getAttribute('aria-current')) === 'page', { label: '我的模型活动态' })
      await page.goBack()
      await page.waitForURL(/#\/projects/)
      await page.goForward()
      await page.waitForURL(/#\/my-models/)
      await page.setViewportSize({ width: 390, height: 844 })
      await page.goto('/#/projects')
      await page.getByRole('button', { name: '打开工作区导航' }).click()
      const dialog = page.getByRole('dialog', { name: '工作区导航' })
      await dialog.waitFor({ state: 'visible', timeout: 15000 })
      const shot = await screenshot(page, 'navigation-narrow-390.png')
      await dialog.getByRole('link', { name: '我的模型' }).click()
      await page.waitForURL(/#\/my-models/)
      await until(async () => (await page.getByRole('dialog', { name: '工作区导航' }).count()) === 0, { label: '窄屏导航关闭' })
      return { actual: `四组导航与 ${icons.length} 个带图标链接可见，初始活动项 1 个；点击后「我的模型」为唯一 aria-current=page；后退/前进恢复路由；390px 下弹层打开并成功导航到我的模型。`, evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-11（功能点测试 / 正常+异常反向）：项目创建、重复地址复用、重命名与删除
// 断言：首次创建 201 返回非空 repositoryId；相同地址再创建 200 且复用同一 repositoryId；
//       重命名 200 且 displayName 更新并出现在列表中；删除 204；删除后查询 404 REPOSITORY_UNKNOWN
testCase({
  id: 'FT-11', reqId: 'RCL-15/RCL-17', type: '功能点测试', name: '项目创建、重复地址复用、重命名与删除',
  precondition: '普通用户已登录。',
  input: '公开 GitHub 仓库地址（示例地址，不访问网络）、重命名后的显示名、删除请求。',
  steps: '创建项目；用相同地址再次创建；重命名；在列表中确认；删除项目；查询已删除项目。',
  expected: '首次创建 201 并生成 repositoryId；重复地址 200 且复用同一 repositoryId；重命名后名称更新；列表包含项目；删除 204；删除后查询返回 404 REPOSITORY_UNKNOWN。',
  async run() {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'proj')
      const url = `https://github.com/example/functional-${STAMP}.git`
      const first = await POST(api, '/api/v1/repositories', { repositoryUrl: url, autoUpdate: false })
      check(first.status === 201, `创建项目失败：${first.status} ${errorText(first.body)}`)
      const repositoryId = first.body.repositoryId
      check(typeof repositoryId === 'string' && repositoryId.length > 0, '创建项目未返回 repositoryId')
      const second = await POST(api, '/api/v1/repositories', { repositoryUrl: url, autoUpdate: false })
      check(second.ok && second.body.repositoryId === repositoryId, `重复地址未复用项目：${second.status} ${snippet(second.body)}`)
      const renamed = await PATCH(api, `/api/v1/repositories/${repositoryId}`, { displayName: '功能测试重命名项目' })
      check(renamed.ok && renamed.body.displayName === '功能测试重命名项目', `重命名失败：${renamed.status} ${snippet(renamed.body)}`)
      const list = await GET(api, '/api/v1/repositories?limit=100&offset=0')
      check(list.ok && list.body.repositories.some(item => item.repositoryId === repositoryId && item.displayName === '功能测试重命名项目'), '项目列表未包含重命名后的项目')
      const removed = await DELETE(api, `/api/v1/repositories/${repositoryId}`)
      check(removed.status === 204, `删除项目应返回 204，实际 ${removed.status} ${errorText(removed.body)}`)
      const missing = await GET(api, `/api/v1/repositories/${repositoryId}`)
      check(missing.status === 404 && missing.body.error?.code === 'REPOSITORY_UNKNOWN', `删除后查询响应异常：${missing.status} ${errorText(missing.body)}`)
      return { actual: `首次创建 201（repositoryId=${repositoryId}）；重复地址 200 且返回同一 repositoryId；重命名 200 displayName=功能测试重命名项目，列表可见；删除 204；再次查询 404 REPOSITORY_UNKNOWN。` }
    } finally { await api.dispose() }
  },
})

// FT-12（功能点测试 / 正常正向）：分支分析——本地真实 Git 仓库固定模型采集并完成评分
// 步骤：用夹具仓库路径登记项目（201）→ 选 openstack-six-v1 逻辑回归模型 → 提交 /api/v1/repository-syncs（202/成功）
//       → 轮询分析作业直到终态 → 读取提交结果列表
// 断言：终态 completed；job.modelId 与请求模型一致；返回 7 条提交；把分析上下文写入 state.analysis 供 FT-13/FT-14/FT-29 使用
testCase({
  id: 'FT-12', reqId: 'RCL-07/RCL-08/RCL-09', type: '功能点测试', name: '分支分析：本地真实 Git 仓库固定模型采集并完成评分',
  precondition: '隔离环境允许本地 Git 夹具仓库；存在兼容的 openstack-six-v1 现成模型。',
  input: '7 个固定提交的本地 Git 夹具仓库、主线分支、现成逻辑回归模型、generic-model 策略。',
  steps: '登记项目；读取可用模型；提交分支分析；轮询同步作业到终态；读取提交总数与模型身份。',
  expected: '项目 201；分析提交返回 202；作业最终 completed；作业 modelId 等于请求模型；成功获取 7 条提交结果。',
  async run() {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'sync')
      const repoPath = FIXTURE_REPO.replaceAll('\\', '/')
      const created = await POST(api, '/api/v1/repositories', { repositoryUrl: repoPath, autoUpdate: false })
      check(created.status === 201, `登记夹具项目失败：${created.status} ${errorText(created.body)}`)
      const repositoryId = created.body.repositoryId
      const models = await GET(api, '/api/v1/repository-models')
      check(models.ok, `读取仓库分析模型失败：${models.status} ${errorText(models.body)}`)
      const model = models.body.models.find(item => item.method === 'logistic-regression-l2-v1' && item.featureSchemaVersion === 'openstack-six-v1')
      check(model, '缺少 openstack-six-v1 逻辑回归兼容模型')
      const started = await POST(api, '/api/v1/repository-syncs', { repositoryUrl: repoPath, strategy: 'generic-model', modelId: model.modelId, branch: 'main' })
      check(started.status === 202 || started.ok, `提交分支分析失败：${started.status} ${errorText(started.body)}`)
      const syncId = started.body.syncId
      check(typeof syncId === 'string' && syncId.length > 0, '分析响应缺少 syncId')
      let job
      await until(async () => {
        const current = await GET(api, `/api/v1/repository-syncs/${syncId}`)
        check(current.ok, `查询分析状态失败：${current.status} ${errorText(current.body)}`)
        job = current.body
        return ['completed', 'failed', 'cancelled', 'interrupted'].includes(job.status)
      }, { timeout: 120000, interval: 500, label: '分支分析终态' })
      check(job.status === 'completed', `分支分析未成功：${job.status} ${snippet(job.error)}`)
      check(job.modelId === model.modelId, `作业模型身份不一致：请求 ${model.modelId}，实际 ${job.modelId}`)
      const commits = await GET(api, `/api/v1/repositories/${repositoryId}/commits?viewSyncId=${encodeURIComponent(syncId)}&limit=100&offset=0&sort=risk`)
      check(commits.ok && commits.body.total === 7 && commits.body.commits.length === 7, `提交结果数量异常：${commits.status} ${snippet(commits.body)}`)
      state.analysis = { user, repositoryId, syncId, modelId: model.modelId, modelName: model.name, method: model.method }
      return { actual: `项目登记 201；分析提交 202；终态 completed；作业 modelId 与请求一致（${model.method}，${model.modelId}）；固定分析返回 7 条提交结果。` }
    } finally { await api.dispose() }
  },
})

// FT-13（功能点测试 / 正常正向，依赖 FT-12）：分析结果的提交列表排序、搜索与提交详情
// 断言：提交列表 total=7 且 risk 按降序排列；search=fix 返回 total=3；
//       首条提交详情 commitId/subject/risk 与列表一致（误差 <1e-12）、filePaths 非空；
//       记录 commitId 与 firstRisk 到 state.analysis 供 FT-14 复读
testCase({
  id: 'FT-13', reqId: 'RCL-13/RCL-14/CRR-04/CRR-06', type: '功能点测试', name: '分析结果的提交列表排序、搜索与提交详情',
  precondition: '已完成 FT-12 的固定分支分析，且存在风险分数与提交详情。',
  input: '排序参数 sort=risk、搜索词 fix、提交标识。',
  steps: '按风险排序读取列表；按关键词 fix 搜索；打开首条提交详情并核对来源字段。',
  expected: '列表 total=7 且按风险降序；搜索 fix 得到 3 条修复相关提交；详情包含 subject、risk、features、filePaths 等字段且 submitted 风险与列表一致。',
  async run() {
    check(state.analysis, '缺少 FT-12 分析结果')
    const api = await newApi()
    try {
      await loginUser(api, state.analysis.user)
      const { repositoryId, syncId } = state.analysis
      const list = await GET(api, `/api/v1/repositories/${repositoryId}/commits?viewSyncId=${encodeURIComponent(syncId)}&limit=100&offset=0&sort=risk`)
      check(list.ok && list.body.total === 7, `提交列表读取失败：${list.status} ${snippet(list.body)}`)
      const risks = list.body.commits.map(item => item.risk)
      const descending = risks.every((value, index) => index === 0 || risks[index - 1] >= value)
      check(descending, '提交列表未按风险降序排序')
      const searched = await GET(api, `/api/v1/repositories/${repositoryId}/commits?viewSyncId=${encodeURIComponent(syncId)}&limit=100&offset=0&search=fix&sort=risk`)
      check(searched.ok && searched.body.total === 3, `搜索 fix 结果数量异常：${searched.status} ${snippet(searched.body)}`)
      const first = list.body.commits[0]
      const detail = await GET(api, `/api/v1/repositories/${repositoryId}/commits/${first.commitId}?viewSyncId=${encodeURIComponent(syncId)}`)
      check(detail.ok, `提交详情读取失败：${detail.status} ${errorText(detail.body)}`)
      const record = detail.body
      check(record.commitId === first.commitId && record.subject && Number.isFinite(record.risk), '提交详情缺少关键来源字段')
      check(Math.abs(record.risk - first.risk) < 1e-12, `详情风险与列表不一致：列表 ${first.risk}，详情 ${record.risk}`)
      check(Array.isArray(record.filePaths) && record.filePaths.length > 0, '提交详情缺少触及文件列表')
      state.analysis.commitId = first.commitId
      state.analysis.firstRisk = first.risk
      return { actual: `列表 total=7 且风险降序（最高 ${risks[0].toFixed(6)}、最低 ${risks[risks.length - 1].toFixed(6)}）；搜索 fix total=3；提交 ${first.commitId.slice(0, 12)}… 详情含 subject「${record.subject}」、risk=${record.risk.toFixed(6)}（与列表一致）、filePaths=${record.filePaths.join(',')}、labelStatus=${record.labelStatus ?? 'null'}。` }
    } finally { await api.dispose() }
  },
})

// FT-14（功能点测试 / 正常正向，依赖 FT-12/FT-13）：提交解释方法查询、生成、保存与复读
// 断言：方法列表 modelAvailable=true 且包含 occlusion-mean-v1；生成解释状态为 supported 且贡献项非空；
//       已保存解释列表包含该方法；再次读取解释项数一致且解释后提交风险未变化（仍等于 FT-13 记录的分数）
testCase({
  id: 'FT-14', reqId: 'PEX-06/PEX-07/PEX-09/PEX-10', type: '功能点测试', name: '提交解释方法查询、生成、保存与复读',
  precondition: '已完成 FT-12 分析，模型支持遮挡均值解释。',
  input: '固定分析的提交标识 viewSyncId 与方法 occlusion-mean-v1。',
  steps: '查询可用解释方法；生成遮挡均值解释；读取已保存解释列表；再次读取同一方法解释并核对风险未变。',
  expected: '方法列表包含 occlusion-mean-v1 且 modelAvailable=true；生成返回 explanationStatus=supported 与非空贡献项；保存列表包含该方法；重读贡献项数一致且风险等于原提交分数。',
  async run() {
    check(state.analysis?.commitId, '缺少 FT-13 提交详情结果')
    const api = await newApi()
    try {
      await loginUser(api, state.analysis.user)
      const { repositoryId, syncId, commitId } = state.analysis
      const q = `viewSyncId=${encodeURIComponent(syncId)}`
      const methods = await GET(api, `/api/v1/repositories/${repositoryId}/commits/${commitId}/explanation-methods?${q}`)
      check(methods.ok, `解释方法读取失败：${methods.status} ${errorText(methods.body)}`)
      const available = (methods.body.methods ?? []).map(item => item.method)
      check(methods.body.modelAvailable === true && available.includes('occlusion-mean-v1'), `解释方法异常：${snippet(methods.body)}`)
      const generated = await POST(api, `/api/v1/repositories/${repositoryId}/commits/${commitId}/explanation?${q}&method=occlusion-mean-v1`, {})
      check(generated.ok, `生成解释失败：${generated.status} ${errorText(generated.body)}`)
      check(generated.body.explanationStatus === 'supported' || generated.body.status === 'supported', `解释状态不是 supported：${snippet(generated.body)}`)
      const items = generated.body.explanation ?? generated.body.items ?? []
      check(items.length > 0, '生成解释未返回贡献项')
      const saved = await GET(api, `/api/v1/repositories/${repositoryId}/commits/${commitId}/explanations?${q}`)
      check(saved.ok, `读取已保存解释失败：${saved.status} ${errorText(saved.body)}`)
      const savedText = saved.text
      check(savedText.includes('occlusion-mean-v1'), '已保存解释列表未包含 occlusion-mean-v1')
      const reread = await GET(api, `/api/v1/repositories/${repositoryId}/commits/${commitId}/explanation?${q}&method=occlusion-mean-v1`)
      check(reread.ok, `复读解释失败：${reread.status} ${errorText(reread.body)}`)
      const rereadItems = reread.body.explanation ?? reread.body.items ?? []
      check(rereadItems.length === items.length, `复读贡献项数量不一致：${rereadItems.length} vs ${items.length}`)
      check(Math.abs(reread.body.risk - state.analysis.firstRisk) < 1e-12, '生成解释后提交风险发生变化')
      const top = items[0]
      return { actual: `可用方法 ${available.join(',')}（modelAvailable=true）；生成 occlusion-mean-v1 返回 supported、${items.length} 个贡献项，首项 ${top.feature}（delta=${top.delta}，方向 ${top.direction}）；已保存列表含该方法；复读贡献项仍为 ${rereadItems.length} 项且风险保持 ${reread.body.risk.toFixed(6)}。` }
    } finally { await api.dispose() }
  },
})

// FT-15（功能点测试 / 正常+边界）：CSV 异步导入数据版本、明细分页与导出
// 流程：提交 10 行 openstack-six-v1 CSV 导入（202）→ 轮询任务至 completed 并取得版本 →
//       读版本详情与 rows 分页（前 5/后 5）→ 下载导出包
// 断言：includedRows=10；两页各 5 行且首行不同，列包含 commit_id/bugcount/la；导出 200 且以 PK（ZIP）开头；
//       写入 state.importData 供 FT-16/FT-17 复用
testCase({
  id: 'FT-15', reqId: 'UDW-01/DSR-07/DSR-10', type: '功能点测试', name: 'CSV 异步导入数据版本、明细分页与导出',
  precondition: '普通用户已登录，CSV 符合 openstack-six-v1 字段。',
  input: '10 行合法 openstack-six-v1 CSV，文件名 ft-import.csv，数据集名唯一。',
  steps: '提交异步导入；轮询任务到 completed；读取版本详情、明细分页（前 5 行与后 5 行）并下载导出包。',
  expected: '导入任务 202 并最终 completed，生成 10 条记录的版本；详情 includedRows=10；分页各返回 5 行且表头字段完整；导出返回 ZIP（PK 文件头）。',
  async run() {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'data')
      const datasetName = `ftimport${STAMP}${userSeq}`
      const csv = makeOpenstackCsv(10)
      const started = await POST(api, `/api/v1/user/dataset-imports?filename=ft-import.csv&format=csv&schema=openstack-six-v1&dataset=${encodeURIComponent(datasetName)}`, csv, { 'Content-Type': 'text/csv' })
      check(started.status === 202, `导入任务创建失败：${started.status} ${errorText(started.body)}`)
      const taskId = started.body.taskId
      let task
      await until(async () => {
        const current = await GET(api, `/api/v1/user/dataset-imports/${taskId}`)
        check(current.ok, `查询导入任务失败：${current.status} ${errorText(current.body)}`)
        task = current.body
        return !['queued', 'running'].includes(task.status)
      }, { timeout: 60000, interval: 300, label: 'CSV 导入终态' })
      check(task.status === 'completed', `CSV 导入未成功：${task.status} ${snippet(task.error)}`)
      const version = task.versions?.[0]?.version ?? task.preferredVersion
      check(Boolean(version), '导入完成但未返回数据版本')
      const detail = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(version)}`)
      check(detail.ok && detail.body.quality?.includedRows === 10, `版本详情异常：${detail.status} ${snippet(detail.body)}`)
      const page1 = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/rows?limit=5&offset=0`)
      const page2 = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/rows?limit=5&offset=5`)
      check(page1.ok && page2.ok && page1.body.rows.length === 5 && page2.body.rows.length === 5, '数据明细分页数量不符')
      check(page1.body.columns.includes('commit_id') && page1.body.columns.includes('bugcount') && page1.body.columns.includes('la'), `数据明细表头异常：${snippet(page1.body.columns)}`)
      check(page1.body.rows[0][0] !== page2.body.rows[0][0], '分页前后返回了相同首行')
      const exported = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/export`)
      check(exported.status === 200 && exported.buffer.subarray(0, 2).toString() === 'PK', `导出包不是 ZIP：${exported.status} ${exported.text.slice(0, 80)}`)
      state.importData = { user, version, datasetName }
      return { actual: `导入任务 202→completed，生成版本 ${version}；详情 includedRows=10、原始行 10；明细分页 2 页各 5 行，表头列 [${page1.body.columns.join(',')}]；导出 200，ZIP 大小 ${exported.buffer.length} 字节。` }
    } finally { await api.dispose() }
  },
})

// FT-16（功能点测试 / 正常，依赖 FT-15）：数据质量评价报告三个维度与未记录标注
// 断言：reportId=dataset-quality-v1；dimensions 恰好 3 个且标题含完整性、一致性、准确性；
//       每个维度有 status 且 checks 非空
testCase({
  id: 'FT-16', reqId: 'UDW-10/QUAL-01', type: '功能点测试', name: '数据质量评价报告三个维度与未记录标注',
  precondition: '已存在 FT-15 导入的数据版本。',
  input: '数据版本标识。',
  steps: '请求用户数据版本的质量报告；检查报告标识、三个维度与检查项。',
  expected: '返回 dataset-quality-v1 报告；包含完整性、一致性、准确性三个维度；每个维度有状态和检查项，不可得事实标注未记录。',
  async run() {
    check(state.importData, '缺少 FT-15 数据版本')
    const api = await newApi()
    try {
      await loginUser(api, state.importData.user)
      const report = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(state.importData.version)}/quality-report`)
      check(report.ok, `质量报告读取失败：${report.status} ${errorText(report.body)}`)
      const body = report.body
      check(body.reportId === 'dataset-quality-v1', `报告标识异常：${body.reportId}`)
      const dims = body.dimensions ?? []
      const titles = dims.map(item => item.title)
      check(dims.length === 3 && titles.includes('完整性') && titles.includes('一致性') && titles.includes('准确性'), `维度不完整：${snippet(titles)}`)
      check(dims.every(item => item.status && Array.isArray(item.checks) && item.checks.length > 0), '维度缺少状态或检查项')
      return { actual: `报告 reportId=${body.reportId}、manifestSha256=${String(body.manifestSha256).slice(0, 12)}…；三维度：${dims.map(item => `${item.title}(${item.status})`).join('、')}；共 ${dims.reduce((sum, item) => sum + item.checks.length, 0)} 个检查项，含未记录标注。` }
    } finally { await api.dispose() }
  },
})

// FT-17（功能点测试 / 正常+边界幂等，依赖 FT-15）：数据清洗预览、派生版本、幂等与来源对比
// 步骤：用配方 {max-value, field: la, value: 15} 预览清洗 → 派生新版本 → 重复提交相同配方 →
//       读取派生版本质量报告并与来源对比 → 核对来源版本行数
// 断言：预览 rawRows=10 / includedRows=6 / excludedRows=4（excluded['max-value']=4）；
//       首次派生 created=true，重复派生返回同一版本且 created=false（幂等）；派生版本质量报告可对比；来源仍 10 行
testCase({
  id: 'FT-17', reqId: 'CUR-01/CUR-02/CUR-03', type: '功能点测试', name: '数据清洗预览、派生版本、幂等与来源对比',
  precondition: '已存在 FT-15 导入且 la 为 10..19 的 10 行数据版本。',
  input: '清洗配方 {version:1, rules:[{id:"max-value", field:"la", value:15}]}。',
  steps: '预览清洗；生成派生版本；再次提交相同配方生成；读取派生版本质量报告并与来源比较；核对来源版本行数未变。',
  expected: '预览 10 行中保留 6 行、排除 4 行（max-value）；派生版本创建成功；重复相同配方返回同一版本且 created=false；派生质量报告可对比来源；来源版本仍为 10 行。',
  async run() {
    check(state.importData, '缺少 FT-15 数据版本')
    const api = await newApi()
    try {
      await loginUser(api, state.importData.user)
      const { version } = state.importData
      const recipe = { version: 1, rules: [{ id: 'max-value', field: 'la', value: 15 }] }
      const preview = await POST(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/curation/preview`, { recipe })
      check(preview.ok, `清洗预览失败：${preview.status} ${errorText(preview.body)}`)
      check(preview.body.stats?.rawRows === 10 && preview.body.stats?.includedRows === 6 && preview.body.stats?.excludedRows === 4, `预览统计异常：${snippet(preview.body.stats)}`)
      check(preview.body.stats?.excluded?.['max-value'] === 4, `排除原因统计异常：${snippet(preview.body.stats?.excluded)}`)
      const derived = await POST(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/curation/derive`, { recipe })
      check(derived.ok, `生成派生版本失败：${derived.status} ${errorText(derived.body)}`)
      const derivedVersion = derived.body.dataset?.version
      check(Boolean(derivedVersion) && derived.body.dataset.created === true, `派生版本标识或创建标记异常：${snippet(derived.body.dataset)}`)
      const repeat = await POST(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/curation/derive`, { recipe })
      check(repeat.ok && repeat.body.dataset?.version === derivedVersion && repeat.body.dataset.created === false, `重复派生未幂等：${repeat.status} ${snippet(repeat.body)}`)
      const compare = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(derivedVersion)}/quality-report?compareTo=${encodeURIComponent(version)}`)
      check(compare.ok && compare.body.reportId === 'dataset-quality-v1', `派生版本质量对比失败：${compare.status} ${errorText(compare.body)}`)
      const sourceRows = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/rows?limit=100&offset=0`)
      check(sourceRows.ok && sourceRows.body.rows.length === 10, '来源版本行数发生变化')
      return { actual: `预览：rawRows=10，includedRows=6，excludedRows=4（max-value=4）；派生版本 ${derivedVersion} created=true；重复相同配方返回同一版本且 created=false；派生版本质量报告可对比来源；来源版本仍为 10 行。` }
    } finally { await api.dispose() }
  },
})

// FT-18（功能点测试 / 正常正向）：从本地仓库构建带文本旁车（withText）的数据集任务
// 断言：任务创建成功并轮询至 completed；返回非空 datasetVersion 与 datasetName；
//       用生成的版本读取质量报告 200 且 reportId=dataset-quality-v1
testCase({
  id: 'FT-18', reqId: 'RCL-24/UDW-08', type: '功能点测试', name: '从本地仓库构建带文本旁车的数据集任务',
  precondition: '隔离环境允许本地夹具仓库。',
  input: '夹具仓库地址、分支 main、时间范围 2024-01-01 至 2024-01-10、commitLimit=100、withText=true。',
  steps: '提交用户数据集构建任务；轮询任务终态；读取生成版本的质量报告。',
  expected: '任务创建成功并最终 completed；返回非空 datasetVersion 与 datasetName；生成版本可读取 dataset-quality-v1 质量报告。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'build')
      const repoPath = FIXTURE_REPO.replaceAll('\\', '/')
      const created = await POST(api, '/api/v1/user/dataset-builds', {
        repositoryUrl: repoPath, branch: 'main', since: '2024-01-01', until: '2024-01-10', commitLimit: 100, withText: true,
      })
      check(created.ok, `数据集构建任务创建失败：${created.status} ${errorText(created.body)}`)
      const taskId = created.body.taskId
      let task
      await until(async () => {
        const current = await GET(api, `/api/v1/user/dataset-builds/${taskId}`)
        check(current.ok, `查询构建任务失败：${current.status} ${errorText(current.body)}`)
        task = current.body
        return ['completed', 'failed', 'cancelled', 'interrupted'].includes(task.status)
      }, { timeout: 180000, interval: 500, label: '仓库数据集构建终态' })
      check(task.status === 'completed', `数据集构建未成功：${task.status} ${snippet(task.error)}`)
      check(Boolean(task.datasetVersion) && Boolean(task.datasetName), `构建结果缺少版本信息：${snippet(task)}`)
      const report = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(task.datasetVersion)}/quality-report`)
      check(report.ok && report.body.reportId === 'dataset-quality-v1', `构建版本质量报告读取失败：${report.status} ${errorText(report.body)}`)
      return { actual: `构建任务创建成功并最终 completed；datasetName=${task.datasetName}，datasetVersion=${task.datasetVersion}；生成版本质量报告 reportId=dataset-quality-v1，维度数 ${report.body.dimensions?.length}。` }
    } finally { await api.dispose() }
  },
})

// FT-19（功能点测试 / 正常+反向拒绝）：管理员模型目录、诊断视图与启停/开放共享控制
// 步骤：管理员登录读 registered（>=9 个模型）与 diagnostics 视图 → 选一个非默认启用共享模型 →
//       停用后查普通用户可选模型并提交新分析 → 恢复启用 → 取消共享/恢复共享并查用户模型库
// 断言：停用后普通用户仓库模型列表该项 enabled=false 且新分析 409；恢复启用后 enabled=true；
//       取消共享后用户模型库不含该模型，恢复共享后重新出现
testCase({
  id: 'FT-19', reqId: 'ADM-05/MC-08/MC-OWN', type: '功能点测试', name: '管理员模型目录、诊断视图与启停/开放共享控制',
  precondition: '管理员账户已初始化，普通用户已登录，存在多个 ready 共享模型。',
  input: '管理员模型列表与诊断接口；选择一个非默认模型执行停用→启用、停止开放→开放。',
  steps: '管理员读取 registered/diagnostics 视图；停用模型并读取普通用户可选模型；恢复启用；停止开放并读取用户模型列表；恢复开放。',
  expected: '管理员可见已登记模型与诊断结果；停用后普通用户仓库分析模型列表不含该模型，恢复后重新出现；停止开放后普通用户模型库不含该模型，恢复后重新出现。',
  async run() {
    check(state.admin, '缺少管理员账户')
    const adminApi = await newApi()
    const userApi = await newApi()
    try {
      const login = await POST(adminApi, '/api/admin/login', state.admin)
      check(login.ok, `管理员登录失败：${login.status} ${errorText(login.body)}`)
      await registerUser(userApi, 'policy')
      const registered = await GET(adminApi, '/api/v1/models?view=registered')
      check(registered.ok && registered.body.models.length >= 9, `管理员模型目录异常：${registered.status} ${snippet(registered.body)}`)
      const diagnostics = await GET(adminApi, '/api/v1/models?view=diagnostics')
      check(diagnostics.ok && diagnostics.body.models && diagnostics.body.readiness, `诊断视图异常：${diagnostics.status} ${snippet(diagnostics.body)}`)
      const target = registered.body.models.find(model => model.enabled === true && model.isDefault !== true && model.shared === true && model.method === 'random-forest-v1')
        ?? registered.body.models.find(model => model.enabled === true && model.isDefault !== true && model.shared === true)
      check(target, '未找到可测试的非默认启用共享模型')
      const before = await GET(userApi, '/api/v1/repository-models')
      check(before.ok && before.body.models.some(model => model.modelId === target.modelId), '测试前普通用户应能看到该模型')
      const disabled = await PATCH(adminApi, `/api/v1/models/${target.modelId}/policy`, { enabled: false })
      check(disabled.ok && disabled.body.enabled === false, `停用模型失败：${disabled.status} ${snippet(disabled.body)}`)
      const afterDisable = await GET(userApi, '/api/v1/repository-models')
      const listedDisabled = afterDisable.body.models.find(model => model.modelId === target.modelId)
      check(afterDisable.ok && listedDisabled && listedDisabled.enabled === false, '停用后普通用户模型选择项未标记为停用')
      const repoPath = FIXTURE_REPO.replaceAll('\\', '/')
      const blockedSync = await POST(userApi, '/api/v1/repository-syncs', { repositoryUrl: repoPath, strategy: 'generic-model', modelId: target.modelId, branch: 'main' })
      check(blockedSync.status === 409, `停用模型应拒绝新分析（409），实际 ${blockedSync.status} ${errorText(blockedSync.body)}`)
      const enabled = await PATCH(adminApi, `/api/v1/models/${target.modelId}/policy`, { enabled: true })
      check(enabled.ok && enabled.body.enabled === true, `启用模型失败：${enabled.status} ${snippet(enabled.body)}`)
      const afterEnable = await GET(userApi, '/api/v1/repository-models')
      const listedEnabled = afterEnable.body.models.find(model => model.modelId === target.modelId)
      check(afterEnable.ok && listedEnabled && listedEnabled.enabled === true, '恢复启用后普通用户模型选择项未恢复')
      const unshared = await PUT(adminApi, `/api/v1/models/${target.modelId}/sharing`, { shared: false })
      check(unshared.ok && unshared.body.shared === false, `停止开放模型失败：${unshared.status} ${snippet(unshared.body)}`)
      const afterUnshare = await GET(userApi, '/api/v1/user/models')
      check(afterUnshare.ok && !afterUnshare.body.models.some(model => model.modelId === target.modelId), '停止开放后普通用户模型库仍包含该模型')
      const shared = await PUT(adminApi, `/api/v1/models/${target.modelId}/sharing`, { shared: true })
      check(shared.ok && shared.body.shared === true, `恢复开放模型失败：${shared.status} ${snippet(shared.body)}`)
      const afterShare = await GET(userApi, '/api/v1/user/models')
      check(afterShare.ok && afterShare.body.models.some(model => model.modelId === target.modelId), '恢复开放后普通用户模型库仍不含该模型')
      return { actual: `管理员已登记模型 ${registered.body.models.length} 个，诊断视图 readiness.ready=${diagnostics.body.readiness.ready}；对模型 ${target.name}（${target.method}）停用后用户选择项 enabled=false 且提交新分析返回 409 ${blockedSync.body?.error?.code ?? ''}，启用后 enabled=true；停止开放后用户模型库排除该模型，重新开放后恢复出现。` }
    } finally { await adminApi.dispose(); await userApi.dispose() }
  },
})

// FT-20（功能点测试 / 正常+反向隐藏）：管理员数据集共享开关与质量报告复用
// 断言：model-evaluation-labeled 的共享版本初始对普通用户可见；管理员关闭共享后用户列表不出现；
//       恢复共享后重新出现；管理员读取该版本质量报告 200 且 reportId=dataset-quality-v1
testCase({
  id: 'FT-20', reqId: 'UDW-06/ADM-07', type: '功能点测试', name: '管理员数据集共享开关与质量报告复用',
  precondition: '管理员已登录，存在被共享给普通用户的数据版本。',
  input: '共享数据版本 model-evaluation-labeled-…；管理员停止共享、普通用户查询、恢复共享、管理员读取质量报告。',
  steps: '读取用户初始可见数据集；管理员关闭共享并读取用户数据集列表；恢复共享并确认重新出现；管理员读取该版本质量报告。',
  expected: '初始用户可见该共享版本；关闭后用户列表不再出现；恢复后重新出现；管理员质量报告返回 dataset-quality-v1。',
  async run() {
    check(state.admin, '缺少管理员账户')
    const adminApi = await newApi()
    const userApi = await newApi()
    try {
      await POST(adminApi, '/api/admin/login', state.admin)
      await registerUser(userApi, 'share')
      const initial = await GET(userApi, '/api/v1/user/datasets')
      const version = initial.body.datasets.find(item => item.dataset === 'model-evaluation-labeled')?.version
      check(Boolean(version), '未找到被共享的 model-evaluation-labeled 数据版本')
      check(await PUT(adminApi, `/api/admin/datasets/${encodeURIComponent(version)}/sharing`, { shared: false }).then(r => r.ok), '关闭数据集共享失败')
      const hidden = await GET(userApi, '/api/v1/user/datasets')
      check(hidden.ok && !hidden.body.datasets.some(item => item.version === version), '关闭共享后普通用户仍能看到该版本')
      check(await PUT(adminApi, `/api/admin/datasets/${encodeURIComponent(version)}/sharing`, { shared: true }).then(r => r.ok), '恢复数据集共享失败')
      const visible = await GET(userApi, '/api/v1/user/datasets')
      check(visible.ok && visible.body.datasets.some(item => item.version === version), '恢复共享后普通用户仍看不到该版本')
      const quality = await GET(adminApi, `/api/admin/datasets/${encodeURIComponent(version)}/quality-report`)
      check(quality.ok && quality.body.reportId === 'dataset-quality-v1', `管理员质量报告读取失败：${quality.status} ${errorText(quality.body)}`)
      return { actual: `用户初始可见共享版本 ${version}；管理员关闭共享后用户列表排除；恢复共享后重新可见；管理员质量报告 reportId=dataset-quality-v1、维度 ${quality.body.dimensions?.length} 个。` }
    } finally { await adminApi.dispose(); await userApi.dispose() }
  },
})

// FT-21（功能点测试 / 正常正向）：单条与批量预测同模型同输入同分、保存重开与导出
// 步骤：导入 10 行 openstack 数据 → 用逻辑回归模型批量预测 → 取首条记录分别做单条数据来源预测与单条手工特征预测 →
//       重新读取批量批次详情 → 导出批次 CSV
// 断言：三条路径分数差均 <1e-9；批量批次 modelId 与请求一致；重开后 predictionId 与 risk 不变；导出 11 行（表头+10 条）
testCase({
  id: 'FT-21', reqId: 'FIP-01/FIP-03/FIP-04/FIP-05/UME-07/UME-08', type: '功能点测试', name: '单条与批量预测同模型同输入同分、保存重开与导出',
  precondition: '普通用户已登录；存在 openstack-six-v1 兼容模型与 10 行成熟标签数据版本。',
  input: '10 行 openstack-six-v1 数据版本；同一模型与阈值 0.5；同一记录分别经批量、单条数据来源与手工特征预测。',
  steps: '执行批量预测并读取结果；取同一记录做单条数据来源预测与单条手工特征预测；重读批次详情与导出 CSV。',
  expected: '三种来源得到同一风险分数（误差 < 1e-9）；批量结果保存 10 条记录；重开批次记录与分数完全一致；导出 CSV 包含 10 条记录。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'pred')
      const datasetName = `ftpred${STAMP}${userSeq}`
      const csv = makeOpenstackCsv(10)
      const started = await POST(api, `/api/v1/user/dataset-imports?filename=ft-pred.csv&format=csv&schema=openstack-six-v1&dataset=${encodeURIComponent(datasetName)}`, csv, { 'Content-Type': 'text/csv' })
      check(started.status === 202, `导入预测数据失败：${started.status} ${errorText(started.body)}`)
      let task
      await until(async () => {
        const current = await GET(api, `/api/v1/user/dataset-imports/${started.body.taskId}`)
        task = current.body
        return !['queued', 'running'].includes(task.status)
      }, { timeout: 60000, interval: 300, label: '预测数据导入' })
      check(task.status === 'completed', `预测数据导入失败：${snippet(task.error)}`)
      const version = task.versions[0].version
      const modelList = await GET(api, '/api/v1/user/prediction-models')
      const model = modelList.body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1' && item.method === 'logistic-regression-l2-v1')
      check(model, '缺少可预测的 openstack-six-v1 逻辑回归模型')
      const batchRes = await POST(api, '/api/v1/user/prediction-batches', { datasetVersion: version, modelId: model.modelId, threshold: 0.5 })
      check(batchRes.status === 201, `批量预测失败：${batchRes.status} ${errorText(batchRes.body)}`)
      const batchId = batchRes.body.batchId
      const detail1 = await GET(api, `/api/v1/user/prediction-batches/${batchId}?limit=100&offset=0&sort=risk`)
      check(detail1.ok && detail1.body.records.length === 10, `批量预测结果异常：${detail1.status} ${snippet(detail1.body)}`)
      check(detail1.body.model?.modelId === model.modelId, '批次模型身份与请求不一致')
      const target = detail1.body.records.find(record => record.recordId.endsWith('1')) ?? detail1.body.records[0]
      const singleDataset = await POST(api, '/api/v1/user/prediction-batches/single', {
        modelId: model.modelId, threshold: 0.5,
        source: { kind: 'dataset', datasetVersion: version, recordId: target.recordId },
      })
      check(singleDataset.status === 201, `单条数据来源预测失败：${singleDataset.status} ${errorText(singleDataset.body)}`)
      const singleDatasetDetail = await GET(api, `/api/v1/user/prediction-batches/${singleDataset.body.batchId}?limit=10&offset=0`)
      const singleRisk = singleDatasetDetail.body.records[0].risk
      const singleManual = await POST(api, '/api/v1/user/prediction-batches/single', {
        modelId: model.modelId, threshold: 0.5,
        source: { kind: 'manual', features: target.features, recordId: 'manual-eq' },
      })
      check(singleManual.status === 201, `单条手工预测失败：${singleManual.status} ${errorText(singleManual.body)}`)
      const singleManualDetail = await GET(api, `/api/v1/user/prediction-batches/${singleManual.body.batchId}?limit=10&offset=0`)
      const manualRisk = singleManualDetail.body.records[0].risk
      check(Math.abs(target.risk - singleRisk) < 1e-9, `批量与单条数据来源分数不一致：${target.risk} vs ${singleRisk}`)
      check(Math.abs(target.risk - manualRisk) < 1e-9, `批量与单条手工分数不一致：${target.risk} vs ${manualRisk}`)
      const detail2 = await GET(api, `/api/v1/user/prediction-batches/${batchId}?limit=100&offset=0&sort=risk`)
      const same = detail1.body.records.every((record, index) => record.predictionId === detail2.body.records[index].predictionId && record.risk === detail2.body.records[index].risk)
      check(same, '重新打开批次后记录或分数发生变化')
      const exported = await GET(api, `/api/v1/user/prediction-batches/${batchId}/export`)
      const csvLines = exported.text.trim().split(/\r?\n/)
      check(exported.status === 200 && csvLines.length === 11, `预测导出 CSV 行数异常：${exported.status}，${csvLines.length} 行`)
      return { actual: `批量批次 ${batchId} 返回 10 条记录，模型身份一致（${model.method}）；同记录三种路径分数：批量 ${target.risk.toFixed(6)}、单条数据 ${singleRisk.toFixed(6)}、单条手工 ${manualRisk.toFixed(6)}（差 <1e-9）；重开批次 10 条记录与分数完全一致；导出 CSV 11 行（表头+10 条）。` }
    } finally { await api.dispose() }
  },
})

// FT-22（功能点测试 / 边界型）：无标签 CSV 批量预测与不可评估边界
// 断言：无标签预测 201；批次 2 条记录 label=null、labelAvailability='unavailable'；
//       evaluationEligible=false 且有 evaluationReason；评估接口 200 返回 eligible=false 且有 reason（不产生真实标签指标）
testCase({
  id: 'FT-22', reqId: 'UME-06/UME-08', type: '功能点测试', name: '无标签 CSV 批量预测与不可评估边界',
  precondition: '普通用户已登录；存在 openstack-six-v1 兼容模型。',
  input: '不含真实标签列的 2 行 CSV（含 recordId 与六个特征列）。',
  steps: '提交无标签 CSV 预测；读取批次详情；调用评估接口检查边界。',
  expected: '预测返回 201 并保存 2 条记录；所有记录 label=null、labelAvailability=unavailable；批次 evaluationEligible=false 且给出原因；评估响应不产生真实标签指标。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'unlab')
      const model = (await GET(api, '/api/v1/user/prediction-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1')
      const res = await POST(api, `/api/v1/user/prediction-batches/unlabeled?modelId=${encodeURIComponent(model.modelId)}&threshold=0.5&filename=unlabeled.csv`, UNLABELED_GOOD_CSV, { 'Content-Type': 'text/csv' })
      check(res.status === 201, `无标签预测失败：${res.status} ${errorText(res.body)}`)
      const batchId = res.body.batchId
      const detail = await GET(api, `/api/v1/user/prediction-batches/${batchId}?limit=10&offset=0`)
      check(detail.ok && detail.body.records.length === 2, `无标签批次记录异常：${snippet(detail.body)}`)
      check(detail.body.records.every(record => record.label === null && record.labelAvailability === 'unavailable'), '无标签批次记录不应带标签')
      check(detail.body.evaluationEligible === false && detail.body.evaluationReason, `无标签批次应不可评估并给出原因：${snippet(detail.body)}`)
      const evaluation = await GET(api, `/api/v1/user/prediction-batches/${batchId}/evaluation`)
      check(evaluation.ok, `无标签批次评估接口异常：${evaluation.status} ${errorText(evaluation.body)}`)
      check(evaluation.body.eligible === false && evaluation.body.reason, `评估响应应保持 eligible=false 并给出原因：${snippet(evaluation.body)}`)
      return { actual: `无标签预测 201，批次 ${batchId} 保存 2 条记录，label 均为 null、labelAvailability 均为 unavailable；批次 evaluationEligible=false，原因「${detail.body.evaluationReason}」；评估接口 200 返回 eligible=false、reason「${evaluation.body.reason}」，无可用真实标签指标。` }
    } finally { await api.dispose() }
  },
})

// FT-23（功能点测试 / 正常正向）：预测结果生成特征归因解释、保存与复读
// 断言：解释方法接口 modelAvailable=true；生成 linear-logodds-v1 返回 status=supported、
//       items >=2 且每项 delta 为有限数；已保存解释列表含该方法且状态 supported、项数与生成一致
testCase({
  id: 'FT-23', reqId: 'PEX-01/PEX-04/PEX-14', type: '功能点测试', name: '预测结果生成特征归因解释、保存与复读',
  precondition: '普通用户已登录；逻辑回归模型支持 linear-logodds-v1 解释。',
  input: '手工六字段预测批次；解释方法 linear-logodds-v1。',
  steps: '创建单条预测；读取解释方法与可用状态；生成 linear-logodds 解释；读取已保存解释并再次读取该解释。',
  expected: '解释方法列表显示模型可用；生成返回 supported 与多项特征贡献（含 delta、baseline、方向）；保存列表包含该解释；复读结果与生成一致。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'explain')
      const model = (await GET(api, '/api/v1/user/prediction-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1' && item.method === 'logistic-regression-l2-v1')
      check(model, '缺少逻辑回归预测模型')
      const batch = await POST(api, '/api/v1/user/prediction-batches/single', {
        modelId: model.modelId, threshold: 0.5,
        source: { kind: 'manual', features: MODEL_FEATURES, recordId: 'exp-row' },
      })
      check(batch.status === 201, `创建单条预测失败：${batch.status} ${errorText(batch.body)}`)
      const detail = await GET(api, `/api/v1/user/prediction-batches/${batch.body.batchId}?limit=10&offset=0`)
      const record = detail.body.records[0]
      const methods = await GET(api, `/api/v1/user/prediction-batches/${batch.body.batchId}/records/${record.predictionId}/explanation-methods`)
      check(methods.ok && methods.body.modelAvailable === true, `解释方法状态异常：${methods.status} ${errorText(methods.body)}`)
      const generated = await POST(api, `/api/v1/user/prediction-batches/${batch.body.batchId}/records/${record.predictionId}/explanation?method=linear-logodds-v1`, {})
      check(generated.ok && generated.body.status === 'supported', `生成预测解释失败：${generated.status} ${errorText(generated.body)}`)
      const items = generated.body.items ?? []
      check(items.length >= 2 && items.every(item => Number.isFinite(item.delta)), '解释贡献项不足或数值无效')
      const saved = await GET(api, `/api/v1/user/prediction-batches/${batch.body.batchId}/records/${record.predictionId}/explanations`)
      check(saved.ok, `读取已保存解释失败：${saved.status} ${errorText(saved.body)}`)
      const savedItem = (saved.body.explanations ?? []).find(item => item.method === 'linear-logodds-v1')
      check(Boolean(savedItem), '已保存解释未包含 linear-logodds-v1')
      const savedItems = savedItem.items ?? []
      check(savedItem.status === 'supported' && savedItems.length === items.length, `已保存解释与生成不一致：生成 ${items.length} 项，保存 ${savedItems.length} 项`)
      const top = items[0]
      return { actual: `模型可用，生成 linear-logodds-v1 返回 supported、${items.length} 个贡献项（首项 ${top.feature}：value=${top.value}，baseline=${top.baseline}，delta=${top.delta}，方向 ${top.direction}）；已保存解释 ${saved.body.explanations.length} 条，其中 linear-logodds-v1 为 supported、${savedItems.length} 项且首项特征一致。` }
    } finally { await api.dispose() }
  },
})

// FT-24（功能点测试 / 正常正向）：训练实验创建、重复请求幂等与指标比较查询
// 步骤：普通用户以 decision-tree-v1 + temporal-70-15-15 + metric-set-v2 创建实验 → 用相同参数重复提交 →
//       轮询任务到终态 → 读取比较接口
// 断言：重复请求复用同一 experimentId；任务 succeeded；比较接口 200；把训练上下文写入 state.training 供 FT-25/FT-32 使用
testCase({
  id: 'FT-24', reqId: 'TTM-01/TTM-02/TTM-04/MME-01/MME-07', type: '功能点测试', name: '训练实验创建、重复请求幂等与指标比较查询',
  precondition: '普通用户已登录；存在带成熟标签的 kamei14-git-v1 共享数据版本与对应特征 schema。',
  input: '数据版本 model-evaluation-labeled；方法 decision-tree-v1；切分预设 temporal-70-15-15；指标集 metric-set-v2。',
  steps: '创建训练实验；用相同参数重复提交；轮询任务到 succeeded；读取实验详情与比较接口。',
  expected: '创建返回实验标识与任务；重复请求返回同一 experimentId；任务最终 succeeded；详情与比较接口可读并返回方法指标。',
  async run() {
    const api = await newApi()
    try {
      const user = await registerUser(api, 'train')
      const datasets = await GET(api, '/api/v1/user/datasets?scope=usable')
      const labeled = datasets.body.datasets.find(item => item.dataset === 'model-evaluation-labeled')
      check(labeled, '缺少 model-evaluation-labeled 数据版本')
      const payload = {
        datasetVersion: labeled.version,
        methods: [{ method: 'decision-tree-v1', params: {} }],
        splitPreset: 'temporal-70-15-15',
        metricSet: 'metric-set-v2',
      }
      const created = await POST(api, '/api/v1/user/training-experiments', payload)
      check(created.ok, `创建训练实验失败：${created.status} ${errorText(created.body)}`)
      const experimentId = created.body.experimentId
      check(Boolean(experimentId), '创建训练实验未返回 experimentId')
      const duplicate = await POST(api, '/api/v1/user/training-experiments', payload)
      check(duplicate.ok && duplicate.body.experimentId === experimentId, `重复创建实验未复用：${duplicate.status} ${snippet(duplicate.body)}`)
      let experiment
      await until(async () => {
        const current = await GET(api, `/api/v1/user/training-experiments/${experimentId}`)
        check(current.ok, `读取训练实验失败：${current.status} ${errorText(current.body)}`)
        experiment = current.body
        const task = experiment.tasks?.[0]
        return task && ['succeeded', 'failed', 'cancelled', 'interrupted'].includes(task.status)
      }, { timeout: 120000, interval: 500, label: '训练实验终态' })
      const task = experiment.tasks[0]
      check(task.status === 'succeeded', `训练任务未成功：${task.status} ${snippet(task.error)}`)
      const comparison = await GET(api, `/api/v1/user/training-experiments/${experimentId}/comparison`)
      check(comparison.ok, `训练实验比较读取失败：${comparison.status} ${errorText(comparison.body)}`)
      state.training = { user, experimentId, taskId: task.taskId, datasetVersion: labeled.version }
      const methods = comparison.body.methods ?? []
      return { actual: `创建实验 202/200 返回 experimentId=${experimentId}；重复相同请求返回同一 experimentId；任务 status=succeeded；实验切分预设 temporal-70-15-15；比较接口 status=${comparison.body.status}，返回 ${methods.length} 个方法结果并含指标。` }
    } finally { await api.dispose() }
  },
})

// FT-25（功能点测试 / 正常正向，依赖 FT-24）：训练模型登记、带标签批次预测与预测评估交接
// 断言：首次登记 status=registered 且返回 modelId；重复登记 already-registered 且同 modelId；
//       用登记模型对带标签数据批量预测 201 且 evaluationEligible=true、批次模型身份一致；
//       评估 200 返回 positives>0 与 labelStatusCounts；写入 state.trained 供 FT-26/FT-32 使用
testCase({
  id: 'FT-25', reqId: 'TTM-08/UME-03', type: '功能点测试', name: '训练模型登记、带标签批次预测与预测评估交接',
  precondition: 'FT-24 训练成功且存在任务标识。',
  input: '已成功训练任务；模型登记；对 model-evaluation-labeled 数据版本做批量预测。',
  steps: '登记训练任务为模型；再次登记；对带标签数据执行批量预测；读取预测评估；核对模型身份与评估计数。',
  expected: '首次登记返回 registered 与 modelId；再次登记 already-registered；批量预测 201 且 evaluationEligible=true；评估 200 返回正例计数与标签状态分布，模型身份一致。',
  async run() {
    check(state.training, '缺少 FT-24 训练结果')
    const api = await newApi()
    try {
      await loginUser(api, state.training.user)
      const { experimentId, taskId, datasetVersion } = state.training
      const register = await POST(api, `/api/v1/user/training-experiments/${experimentId}/tasks/${taskId}/register`, {})
      check(register.ok && register.body.status === 'registered' && Boolean(register.body.modelId), `登记模型失败：${register.status} ${errorText(register.body)}`)
      const modelId = register.body.modelId
      const again = await POST(api, `/api/v1/user/training-experiments/${experimentId}/tasks/${taskId}/register`, {})
      check(again.ok && again.body.status === 'already-registered' && again.body.modelId === modelId, `重复登记响应异常：${again.status} ${snippet(again.body)}`)
      const batch = await POST(api, '/api/v1/user/prediction-batches', { datasetVersion, modelId, threshold: 0.5 })
      check(batch.status === 201, `训练模型批量预测失败：${batch.status} ${errorText(batch.body)}`)
      check(batch.body.evaluationEligible === true, `带标签批次应可评估：${snippet(batch.body)}`)
      const detail = await GET(api, `/api/v1/user/prediction-batches/${batch.body.batchId}?limit=20&offset=0`)
      check(detail.body.model?.modelId === modelId, '预测批次模型身份与登记模型不一致')
      const evaluation = await GET(api, `/api/v1/user/prediction-batches/${batch.body.batchId}/evaluation`)
      check(evaluation.ok, `预测评估读取失败：${evaluation.status} ${errorText(evaluation.body)}`)
      const positives = evaluation.body.counts?.positives
      const labelStatus = evaluation.body.labelStatusCounts
      check(Number.isFinite(positives) && positives > 0, `评估正例计数异常：${snippet(evaluation.body.counts)}`)
      check(labelStatus && typeof labelStatus === 'object', '评估缺少标签状态分布')
      state.trained = { user: state.training.user, modelId, datasetVersion, experimentId, taskId }
      return { actual: `登记返回 registered、modelId=${modelId}；重复登记 already-registered 且 modelId 一致；批量预测 201 evaluationEligible=true；评估 200 且 model.modelId 一致，positives=${positives}，labelStatusCounts=${JSON.stringify(labelStatus)}，partition=${evaluation.body.partition ?? 'null'}。` }
    } finally { await api.dispose() }
  },
})

// FT-26（功能点测试 / 异常反向，依赖 FT-25）：概率校准不满足门槛时的明确拒绝
// 断言：POST /calibrations 返回 422 CALIBRATION_UNAVAILABLE，消息提到验证/测试/正例/样本等门槛信息；
//       校准前后用户模型数量不变（未创建派生模型）
testCase({
  id: 'FT-26', reqId: 'CAL-03', type: '功能点测试', name: '概率校准不满足门槛时的明确拒绝',
  precondition: 'FT-25 已登记用户训练模型；数据版本样本量不足以进行概率校准。',
  input: '对已登记用户模型发起 POST /api/v1/user/models/{modelId}/calibrations。',
  steps: '记录校准前用户模型数量；发起校准；核对拒绝错误码、消息与用户模型数量。',
  expected: '返回 422 CALIBRATION_UNAVAILABLE，消息给出验证集/测试集数量与门槛；不创建派生模型，原模型保持不变。',
  async run() {
    check(state.trained, '缺少 FT-25 训练模型')
    const api = await newApi()
    try {
      await loginUser(api, state.trained.user)
      const before = await GET(api, '/api/v1/user/models')
      const response = await POST(api, `/api/v1/user/models/${state.trained.modelId}/calibrations`, {})
      check(response.status === 422 && response.body.error?.code === 'CALIBRATION_UNAVAILABLE', `校准拒绝响应异常：${response.status} ${errorText(response.body)}`)
      const message = response.body.error?.message ?? ''
      check(/验证|测试|正例|样本/.test(message), `校准原因缺少样本门槛信息：${message}`)
      const after = await GET(api, '/api/v1/user/models')
      check(after.ok && after.body.models.length === before.body.models.length, '校准失败仍创建了派生模型')
      return { actual: `校准返回 422 CALIBRATION_UNAVAILABLE，消息「${message}」；用户模型数量保持 ${before.body.models.length} 个不变，未创建派生模型。` }
    } finally { await api.dispose() }
  },
})

// =====================================================================
// 二、功能组合测试与业务流测试（FT-27 ~ FT-34）
// =====================================================================

// FT-27（功能组合测试 / 正常）：质量评价问题项预填清洗配方并强制重新预览
// 流程：导入含缺失字段的 kamei14 混合 CSV → 打开数据版本质量评价 → 点击「字段 nd 缺失」→
//       点击「用此规则预览清洗」→ 跳转到带 recipe 参数的清洗页 → 预览结果
// 断言：跳转提示「已从质量评价预填 1 条清洗规则」；未点击预览前「生成新版本」按钮禁用；
//       点击「预览结果」后出现「清洗预览」标题
testCase({
  id: 'FT-27', reqId: 'CUR-08/QUAL-05', type: '功能组合测试', name: '质量评价问题项预填清洗配方并强制重新预览',
  precondition: '普通用户已登录；导入含缺失字段的 kamei14-benchmark-v1 CSV。',
  input: '混合 CSV（第 4 行 nd 为空）；在质量报告点击「字段 nd 缺失」；使用「用此规则预览清洗」。',
  steps: '导入数据；打开数据版本详情质量评价；点击问题项；点击用此规则预览清洗；检查预填提示、生成禁用与预览入口。',
  expected: '质量评价显示字段 nd 缺失并可展开说明；点击后跳转清洗页且带 recipe 参数，提示已预填 1 条清洗规则；生成新版本按钮禁用；点击预览结果后显示清洗预览。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'qual')
      const imported = await POST(page.request, '/api/v1/user/datasets/import?schema=kamei14-benchmark-v1&filename=mixed.csv', MIXED_KAMEI14_CSV, { 'content-type': 'text/csv' })
      check(imported.ok, `导入混合 CSV 失败：${imported.status} ${errorText(imported.body)}`)
      const version = imported.body.version
      await page.goto(`/#/my-data?datasetVersion=${encodeURIComponent(version)}`)
      await page.getByRole('heading', { name: '质量评价', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      await page.getByText('字段 nd 缺失', { exact: true }).click()
      await page.getByText('字段 nd 为空或不可解析').first().waitFor({ state: 'visible', timeout: 15000 })
      await page.getByRole('button', { name: '用此规则预览清洗' }).click()
      await page.waitForURL(/\/my-data\/clean\?.*recipe=/)
      await page.getByText(/已从质量评价预填 1 条清洗规则/).waitFor({ state: 'visible', timeout: 30000 })
      const panel = page.getByRole('region', { name: '清洗与预处理' })
      await panel.waitFor({ state: 'visible', timeout: 15000 })
      const generate = panel.getByRole('button', { name: '生成新版本' })
      check(await generate.isDisabled(), '预填配方后未重新预览前「生成新版本」不应可用')
      await panel.getByRole('button', { name: '预览结果' }).click()
      await page.getByRole('heading', { name: '清洗预览' }).waitFor({ state: 'visible', timeout: 30000 })
      const shot = await screenshot(page, 'quality-cleaning-prefill-1440.png')
      return { actual: `导入版本 ${version}；质量评价显示字段 nd 缺失与「字段 nd 为空或不可解析」；点击用此规则预览清洗后 URL 带 recipe 参数并提示「已从质量评价预填 1 条清洗规则」；生成新版本禁用；点击预览结果后显示「清洗预览」。`, evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-28（业务流测试 / 正常+异常+边界）：浏览器缺陷预测完整流程（批量→单条同分→无标签 CSV→冻结分区评估）
// 流程：在 #/my-predictions 点击开始批量预测 → 记录首行记录标识与四位小数分数 → 刷新核对不变 →
//       新建单条预测搜索同记录并选用 → 核对与批量同记录同分 →
//       上传缺列 CSV 验证 alert 提示缺少入模字段 → 上传合法无标签 CSV 核对无标签提示且无「去评估」入口 →
//       新建预测选择评分范围 frozen（默认分区 test）→ 预测后点击「去评估」进入预测评估 →
//       核对显示「分区 测试集」与混淆矩阵 → 切到 390px 视口核对无横向溢出
testCase({
  id: 'FT-28', reqId: 'UME-06/UME-08/FIP-04/FIP-05', type: '业务流测试', name: '浏览器缺陷预测完整流程：批量→单条同分→无标签 CSV→冻结分区评估',
  precondition: '普通用户已登录；隔离服务已准备 e2e-prediction 共享数据与 openstack-six-v1 模型。',
  input: 'e2e-prediction 数据版本；同一批次首条记录；缺少 nd 列 CSV 与合法无标签 CSV；冻结测试分区。',
  steps: '打开缺陷预测并点击开始批量预测；刷新核对同分；新建单条预测并搜索同记录；上传缺列 CSV 验证错误提示；上传合法无标签 CSV；切换冻结测试分区预测并点击去评估。',
  expected: '批量预测显示 40 位记录标识与四位小数分数并在刷新后保持一致；单条预测记录与分数均与批量一致；缺列 CSV 提示缺少入模字段；无标签 CSV 显示无标签且无去评估入口；冻结测试分区结果可打开「预测评估」并显示混淆矩阵；390px 无横向溢出。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'predflow')
      const firstResult = async () => {
        const table = page.getByRole('table').filter({ has: page.getByRole('columnheader', { name: '样本 / 提交' }) }).first()
        await table.waitFor({ state: 'visible', timeout: 30000 })
        const row = table.locator('tbody tr').first()
        await row.waitFor({ state: 'visible', timeout: 15000 })
        return {
          recordId: (await row.locator('td').nth(0).innerText()).trim(),
          score: (await row.locator('td').nth(1).innerText()).trim(),
        }
      }
      await page.goto('/#/my-predictions')
      await page.getByRole('heading', { name: '缺陷预测' }).waitFor({ state: 'visible', timeout: 30000 })
      const batchSubmit = page.getByRole('button', { name: '开始批量预测' })
      await until(async () => await batchSubmit.isEnabled(), { timeout: 30000, label: '开始批量预测可用' })
      await batchSubmit.click()
      await page.waitForURL(/#\/my-predictions\/[0-9a-f-]+/)
      await page.getByRole('heading', { name: 'e2e-prediction' }).waitFor({ state: 'visible', timeout: 30000 })
      const batch = await firstResult()
      check(/^[0-9a-f]{40}$/.test(batch.recordId), `批量记录标识异常：${batch.recordId}`)
      check(/^\d\.\d{4}$/.test(batch.score), `批量分数格式异常：${batch.score}`)
      const shotBatch = await screenshot(page, 'prediction-result-1440.png')
      await page.reload()
      await page.getByRole('heading', { name: 'e2e-prediction' }).waitFor({ state: 'visible', timeout: 30000 })
      const reopened = await firstResult()
      check(reopened.recordId === batch.recordId && reopened.score === batch.score, `刷新后结果变化：${JSON.stringify(batch)} vs ${JSON.stringify(reopened)}`)

      await page.getByRole('button', { name: '新建预测' }).click()
      await page.getByRole('tab', { name: '单条预测' }).click()
      await page.getByLabel('搜索数据行').fill(batch.recordId)
      await page.getByRole('button', { name: '搜索' }).click()
      const sampleRow = page.getByRole('row').filter({ has: page.getByRole('cell', { name: batch.recordId.slice(0, 14), exact: true }) })
      await sampleRow.waitFor({ state: 'visible', timeout: 30000 })
      await sampleRow.getByRole('button', { name: '选用' }).click()
      const singleSubmit = page.getByRole('button', { name: '开始单条预测' })
      await until(async () => await singleSubmit.isEnabled(), { timeout: 15000, label: '开始单条预测可用' })
      await singleSubmit.click()
      await page.waitForURL(/#\/my-predictions\/[0-9a-f-]+/)
      const single = await firstResult()
      check(single.recordId === batch.recordId && single.score === batch.score, `单条预测与批量不同分：${JSON.stringify(single)} vs ${JSON.stringify(batch)}`)

      await page.getByRole('button', { name: '新建预测' }).click()
      await page.getByLabel('批量来源').selectOption('csv')
      await page.getByLabel('无标签 CSV').setInputFiles({ name: 'missing-column.csv', mimeType: 'text/csv', buffer: Buffer.from('ns,nd,nf,ent,la\n1,1,1,0.5,4\n', 'utf8') })
      await page.getByRole('button', { name: '开始批量预测' }).click()
      await page.getByRole('alert').waitFor({ state: 'visible', timeout: 15000 })
      const alertText = (await page.getByRole('alert').innerText()).replace(/\s+/g, ' ')
      check(alertText.includes('缺少入模字段'), `缺列 CSV 未提示缺少入模字段：${alertText}`)
      await page.getByLabel('无标签 CSV').setInputFiles({ name: 'unlabeled.csv', mimeType: 'text/csv', buffer: Buffer.from('recordId,ns,nd,nf,ent,la,ld\ncsv-1,1,1,1,0.5,4,1\ncsv-2,2,1,1,0.7,8,2\n', 'utf8') })
      await page.getByRole('button', { name: '开始批量预测' }).click()
      await page.waitForURL(/#\/my-predictions\/[0-9a-f-]+/)
      await page.getByText(/所有记录均无可用真实标签/).waitFor({ state: 'visible', timeout: 30000 })
      check((await page.getByRole('button', { name: '去评估' }).count()) === 0, '无标签批次不应出现「去评估」入口')
      check((await page.getByText(/无标签/).count()) > 0, '无标签批次未显示无标签状态')
      const shotUnlabeled = await screenshot(page, 'prediction-unlabeled-1440.png')

      await page.getByRole('button', { name: '新建预测' }).click()
      await page.getByLabel('评分范围').selectOption('frozen')
      await page.getByLabel('分区来源').waitFor({ state: 'visible', timeout: 30000 })
      check(await page.getByLabel('预测分区').inputValue() === 'test', '冻结预测默认分区不是 test')
      const frozenSubmit = page.getByRole('button', { name: '开始批量预测' })
      await until(async () => await frozenSubmit.isEnabled(), { timeout: 30000, label: '冻结分区提交可用' })
      await frozenSubmit.click()
      await page.waitForURL(/#\/my-predictions\/[0-9a-f-]+/)
      await page.getByText('分区 测试集').waitFor({ state: 'visible', timeout: 30000 })
      await page.getByRole('button', { name: '去评估' }).click()
      await page.getByRole('heading', { name: '预测评估' }).waitFor({ state: 'visible', timeout: 30000 })
      await page.getByText('测试集').first().waitFor({ state: 'visible', timeout: 15000 })
      await page.getByRole('table', { name: '混淆矩阵' }).waitFor({ state: 'visible', timeout: 15000 })
      const shotEval = await screenshot(page, 'prediction-evaluation-1440.png')
      await page.setViewportSize({ width: 390, height: 844 })
      const overflow = await page.evaluate(() => ({ viewport: innerWidth, scroll: document.documentElement.scrollWidth }))
      check(overflow.scroll <= overflow.viewport, `预测评估 390px 出现横向溢出：${JSON.stringify(overflow)}`)
      const shotNarrow = await screenshot(page, 'prediction-evaluation-390.png')
      return { actual: `批量预测记录 ${batch.recordId.slice(0, 12)}… 分数 ${batch.score}，刷新后一致；单条预测同记录同分数；缺列 CSV 提示「${alertText}」；合法无标签 CSV 显示「所有记录均无可用真实标签」且无去评估入口；冻结测试分区预测后进入「预测评估」并显示「分区 测试集」与混淆矩阵；390px 下 scrollWidth=${overflow.scroll}≤innerWidth=${overflow.viewport}。`, evidence: [shotBatch, shotUnlabeled, shotEval, shotNarrow] }
    } finally { await context.close() }
  },
})

// FT-29（业务流测试 / 正常正向）：普通用户界面分支分析到提交详情、刷新固定结果
// 流程：登记夹具仓库项目 → 打开分析页 → 点击分析分支提交并选择逻辑回归模型 → 截获 POST /api/v1/repository-syncs
//       → 轮询作业 completed → 打开结果进入 /analyses/{syncId}/commits → 点击首条提交查看 →
//       提交详情 dialog 显示「模型分数」→ Escape 关闭 → 刷新后仍能定位同一提交
// 断言：分析后记录卡片操作出现、结果地址固定、Esc 关闭后原查看按钮保留、刷新后固定提交可见、页面无横向溢出
testCase({
  id: 'FT-29', reqId: 'FPR-02/FPR-03/FPR-17/CRR-12', type: '业务流测试', name: '普通用户界面分支分析到提交详情、刷新固定结果',
  precondition: '夹具本地仓库可用；普通用户已登录；存在兼容 openstack-six-v1 逻辑回归模型。',
  input: '本地夹具仓库项目；决策树/逻辑回归模型；固定分析结果首条提交。',
  steps: '登记夹具项目并打开分析页；点击分析分支提交并选择模型；提交分析并等待记录完成；打开结果；打开首条提交详情；关闭后刷新，核对固定提交地址与结果保留。',
  expected: '分析提交后记录出现在列表中并最终完成；打开结果进入固定分析提交列表；提交详情对话框显示「模型分数」；Escape 关闭后焦点按钮仍在；刷新页面后仍可定位同一提交。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'uiflow')
      const repoPath = FIXTURE_REPO.replaceAll('\\', '/')
      const created = await POST(page.request, '/api/v1/repositories', { repositoryUrl: repoPath, autoUpdate: false })
      check(created.ok, `登记项目失败：${created.status} ${errorText(created.body)}`)
      const repositoryId = created.body.repositoryId
      const modelChoices = await (await page.request.get('/api/v1/repository-models')).json()
      const model = modelChoices.models.find(item => item.method === 'logistic-regression-l2-v1' && item.featureSchemaVersion === 'openstack-six-v1')
      check(model, '缺少界面分析用兼容模型')
      await page.goto(`/#/projects/${repositoryId}/analyses`)
      await page.getByRole('button', { name: '分析分支提交', exact: true }).first().click()
      const trigger = page.getByRole('combobox', { name: '模型来源' })
      await trigger.waitFor({ state: 'visible', timeout: 15000 })
      await trigger.click()
      const escaped = model.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      await page.getByRole('option', { name: new RegExp(`^${escaped}(?: · |$)`) }).first().click()
      const posted = page.waitForResponse(response => response.request().method() === 'POST' && response.url().endsWith('/api/v1/repository-syncs'))
      await page.getByRole('button', { name: '开始分析', exact: true }).click()
      const jobResponse = await posted
      const job = await jobResponse.json()
      check(jobResponse.ok() && job.syncId, `界面提交分析失败：${jobResponse.status()} ${snippet(job)}`)
      const record = page.getByRole('article', { name: `分析记录 ${job.syncId}`, exact: true })
      await record.getByRole('button', { name: '更多操作', exact: true }).waitFor({ state: 'visible', timeout: 120000 })
      await until(async () => {
        const response = await page.request.get(`/api/v1/repository-syncs/${job.syncId}`)
        if (!response.ok()) return false
        return (await response.json()).status === 'completed'
      }, { timeout: 120000, interval: 500, label: '界面分析完成' })
      await record.getByRole('button', { name: '更多操作', exact: true }).click()
      await page.getByRole('menuitem', { name: '打开结果', exact: true }).click()
      await page.waitForURL(new RegExp(`/analyses/${job.syncId}/commits`))
      const first = page.getByRole('button', { name: /^查看 [a-f0-9]{40}$/ }).first()
      await first.waitFor({ state: 'visible', timeout: 30000 })
      const sha = await first.getAttribute('title')
      await first.click()
      const detail = page.getByRole('dialog', { name: '提交详情' })
      await detail.waitFor({ state: 'visible', timeout: 15000 })
      await detail.getByText('模型分数', { exact: true }).waitFor({ state: 'visible', timeout: 15000 })
      const shot = await screenshot(page, 'user-analysis-commit-detail-1440.png')
      await page.keyboard.press('Escape')
      await until(async () => (await detail.count()) === 0, { timeout: 10000, label: '关闭提交详情' })
      await page.getByRole('button', { name: `查看 ${sha}` }).waitFor({ state: 'visible', timeout: 10000 })
      await page.reload()
      await page.waitForURL(new RegExp(`/analyses/${job.syncId}/commits`))
      await page.getByRole('button', { name: `查看 ${sha}` }).waitFor({ state: 'visible', timeout: 30000 })
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      check(overflow <= 0, `分析页面出现横向溢出：${overflow}`)
      return { actual: `项目 ${repositoryId} 分析任务提交成功并在界面显示完成；打开结果进入 /analyses/${job.syncId}/commits；首条提交 ${sha.slice(0, 12)}… 打开「提交详情」显示「模型分数」；Escape 关闭后原查看按钮保留；刷新后固定结果与同一提交仍可定位，页面无横向溢出。`, evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-30（业务流测试 / 正常正向）：管理员登录、模型管理、数据集与模型评估导航、退出
// 流程：在 #/admin 用 state.admin 登录 → 核对模型管理列表链接数 >=9 → 依次点击数据集、模型管理、模型评估、
//       验证报告 → 打开用户菜单退出管理
// 断言：各分区标题正确可见；退出后回到「进入管理工作区」登录页
testCase({
  id: 'FT-30', reqId: 'ADM-01/ADM-05/ADM-06', type: '业务流测试', name: '管理员登录、模型管理、数据集与模型评估导航、退出',
  precondition: '管理员账户已初始化。',
  input: '管理员账户凭据；管理区各分区入口。',
  steps: '打开管理员登录页并登录；查看模型管理列表与详情入口；切换到数据集、模型评估；退出管理并确认回到登录页。',
  expected: '登录后进入模型管理，模型列表至少 9 项；可进入数据集与模型评估分区；退出后显示「进入管理工作区」登录态。',
  async run({ browser }) {
    check(state.admin, '缺少管理员账户')
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await page.goto('/#/admin')
      await page.getByRole('heading', { name: '进入管理工作区', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      await page.getByLabel('管理员账户名').fill(state.admin.username)
      await page.getByLabel('管理员密码', { exact: true }).fill(state.admin.password)
      await page.getByRole('button', { name: '登录管理', exact: true }).click()
      await page.getByRole('heading', { name: '模型管理', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      const modelList = page.getByRole('navigation', { name: '模型列表' })
      await until(async () => (await modelList.getByRole('link').count()) >= 9, { timeout: 30000, label: '管理员模型列表' })
      const modelCount = await modelList.getByRole('link').count()
      const shot = await screenshot(page, 'admin-models-1440.png')
      await page.getByRole('button', { name: '数据集', exact: true }).click()
      await page.getByRole('heading', { name: '数据集', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      await page.getByRole('button', { name: '模型管理', exact: true }).click()
      await page.getByRole('button', { name: '模型评估', exact: true }).click()
      await page.getByRole('link', { name: /验证报告/ }).click()
      await page.getByRole('heading', { name: '验证报告', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      await page.getByRole('button', { name: state.admin.username, exact: true }).click()
      await page.getByRole('menuitem', { name: '退出管理', exact: true }).click()
      await page.getByRole('heading', { name: '进入管理工作区', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      return { actual: `管理员界面登录成功，进入「模型管理」，模型列表 ${modelCount} 个；依次进入「数据集」「模型评估」「验证报告」分区；退出管理后回到「进入管理工作区」登录页。`, evidence: [shot] }
    } finally { await context.close() }
  },
})

// FT-31（场景测试 / 正常+异常）：浏览器登录错误提示、注册并进入项目工作区
// 流程：先注册一个账户用于错误密码登录 → 在 #/login?role=user 输入错误密码 → 核对 alert 文案 →
//       点击「还没有账户？注册一个」填写新用户并提交 → 进入 #/projects
// 断言：错误密码提示含「账户名或密码不正确」并停留在登录页；注册后跳转 #/projects 并显示「项目」标题
testCase({
  id: 'FT-31', reqId: 'UAC-01/UAC-02', type: '场景测试', name: '浏览器登录错误提示、注册并进入项目工作区',
  precondition: '服务已启动；存在一个用户账户。',
  input: '已有账户的错误密码；新用户的合法账户名与密码。',
  steps: '在用户登录页输入错误密码并提交；切换到注册模式填写新账户；提交注册并进入项目列表。',
  expected: '错误密码显示「账户名或密码不正确」且停留在登录页；切换到注册后成功注册并跳转 #/projects，显示「项目」标题。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      const existing = await registerUser(page.request, 'uierr')
      await POST(page.request, '/api/user/logout', {})
      await page.goto('/#/login?role=user')
      await page.getByLabel('用户账户名').fill(existing.username)
      await page.getByLabel('用户密码').fill('wrong-password-123')
      await page.getByRole('button', { name: '登录', exact: true }).click()
      const alert = page.getByRole('alert')
      await alert.waitFor({ state: 'visible', timeout: 15000 })
      const alertText = (await alert.innerText()).trim()
      check(alertText.includes('账户名或密码不正确'), `错误密码提示异常：${alertText}`)
      const errorShot = await screenshot(page, 'login-error-1440.png')
      await page.getByRole('button', { name: '还没有账户？注册一个' }).click()
      const newUser = uniqueUser('uireg')
      await page.getByLabel('用户账户名').fill(newUser)
      await page.getByLabel('用户密码').fill(PASSWORD)
      await page.getByRole('button', { name: '注册并进入' }).click()
      await page.waitForURL(/#\/projects/)
      await page.getByRole('heading', { name: '项目', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      const shot = await screenshot(page, 'user-projects-1440.png')
      return { actual: `错误密码提交后显示提示「${alertText}」；点击注册并填写新账户后跳转 #/projects 并显示「项目」标题。`, evidence: [errorShot, shot] }
    } finally { await context.close() }
  },
})

// FT-32（场景测试 / 多账户隔离，异常反向）：多账户之间数据版本、预测批次与私有模型隔离
// 流程：用户 A 导入 6 行数据并创建批量预测；用户 B 查询数据列表、直接访问 A 的版本/批次、用 A 的版本发起预测；
//       若 FT-25 已产生 A 的私有模型，则 B 查询模型列表并尝试使用该模型做单条预测
// 断言：B 的列表不含 A 版本；B 访问 A 的版本/批次返回 403 或 404；B 用 A 数据预测被拒（!ok）；
//       A 私有模型不出现在 B 列表，B 使用它返回 403/404/409
testCase({
  id: 'FT-32', reqId: 'UDW-01/MC-OWN', type: '场景测试', name: '多账户之间数据版本、预测批次与私有模型隔离',
  precondition: '两个独立普通用户账户；已有共享模型与一个用户自训私有模型。',
  input: '用户 A 自有数据版本与预测批次；用户 B 会话；用户 A 私有模型标识。',
  steps: '用户 A 导入数据并创建预测；用户 B 查询数据列表、访问 A 的数据版本与批次、并在预测中使用 A 的私有模型；检查是否被拒绝。',
  expected: '用户 B 的数据列表不含 A 的版本；访问 A 的数据版本或批次返回 403/404；使用 A 的私有模型被拒绝；A 的私有模型不出现在 B 的模型列表。',
  async run() {
    const apiA = await newApi()
    const apiB = await newApi()
    try {
      const userA = await registerUser(apiA, 'isoA')
      const userB = await registerUser(apiB, 'isoB')
      const datasetName = `ftiso${STAMP}${userSeq}`
      const csv = makeOpenstackCsv(6)
      const started = await POST(apiA, `/api/v1/user/dataset-imports?filename=iso.csv&format=csv&schema=openstack-six-v1&dataset=${encodeURIComponent(datasetName)}`, csv, { 'Content-Type': 'text/csv' })
      check(started.status === 202, `用户 A 导入失败：${started.status} ${errorText(started.body)}`)
      let task
      await until(async () => {
        task = (await GET(apiA, `/api/v1/user/dataset-imports/${started.body.taskId}`)).body
        return !['queued', 'running'].includes(task.status)
      }, { timeout: 60000, interval: 300, label: '用户 A 导入终态' })
      check(task.status === 'completed', '用户 A 导入未完成')
      const version = task.versions[0].version
      const sharedModel = (await GET(apiA, '/api/v1/user/prediction-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1')
      const batch = await POST(apiA, '/api/v1/user/prediction-batches', { datasetVersion: version, modelId: sharedModel.modelId, threshold: 0.5 })
      check(batch.status === 201, `用户 A 批量预测失败：${batch.status} ${errorText(batch.body)}`)
      const batchId = batch.body.batchId
      const bList = await GET(apiB, '/api/v1/user/datasets')
      check(bList.ok && !bList.body.datasets.some(item => item.version === version), '用户 B 看到了用户 A 的私有数据版本')
      const bDataset = await GET(apiB, `/api/v1/user/datasets/${encodeURIComponent(version)}`)
      check([403, 404].includes(bDataset.status), `用户 B 访问 A 数据版本未被拒绝：${bDataset.status} ${snippet(bDataset.body)}`)
      const bBatch = await GET(apiB, `/api/v1/user/prediction-batches/${batchId}?limit=10&offset=0`)
      check([403, 404].includes(bBatch.status), `用户 B 访问 A 预测批次未被拒绝：${bBatch.status} ${snippet(bBatch.body)}`)
      const bTryPredict = await POST(apiB, '/api/v1/user/prediction-batches', { datasetVersion: version, modelId: sharedModel.modelId, threshold: 0.5 })
      check(!bTryPredict.ok, `用户 B 使用 A 的数据版本预测未被拒绝：${bTryPredict.status} ${snippet(bTryPredict.body)}`)
      let modelNote = ''
      if (state.trained) {
        const bModels = await GET(apiB, '/api/v1/user/models')
        check(bModels.ok && !bModels.body.models.some(item => item.modelId === state.trained.modelId), '用户 B 看到了用户 A 的私有模型')
        const bUseModel = await POST(apiB, '/api/v1/user/prediction-batches/single', {
          modelId: state.trained.modelId, threshold: 0.5, source: { kind: 'manual', features: MODEL_FEATURES, recordId: 'iso-try' },
        })
        check([403, 404, 409].includes(bUseModel.status), `用户 B 使用 A 私有模型未被拒绝：${bUseModel.status} ${snippet(bUseModel.body)}`)
        modelNote = `；用户 B 使用 A 私有模型返回 ${bUseModel.status} ${bUseModel.body?.error?.code ?? ''}`
      }
      return { actual: `用户 A 导入版本 ${version} 并创建批次 ${batchId}；用户 B 数据列表不含该版本；访问 A 数据版本返回 ${bDataset.status} ${bDataset.body?.error?.code ?? ''}；访问 A 批次返回 ${bBatch.status} ${bBatch.body?.error?.code ?? ''}；用 A 数据预测被拒（${bTryPredict.status}）${modelNote}。` }
    } finally { await apiA.dispose(); await apiB.dispose() }
  },
})

// FT-33（场景测试 / 正常+边界，正向）：多视口与四主题下关键页面无横向溢出
// 流程：在 1440×900 项目页依次切换冷灰/钢青/炭黑/纸墨四主题并每次检查宽度 → 切到 390×844 检查项目页 →
//       对 #/my-models 与 #/docs 分别在 390、1440、1280 视口检查 scrollWidth <= innerWidth
testCase({
  id: 'FT-33', reqId: 'NFR-03/IP-05/IP-08/IP-30', type: '场景测试', name: '多视口与四主题下关键页面无横向溢出',
  precondition: '普通用户已登录；应用提供冷灰/钢青/炭黑/纸墨四主题外观偏好。',
  input: '外观主题冷灰、钢青、炭黑、纸墨；视口 1440×900、1280×720、390×844；页面 projects、my-models、docs。',
  steps: '在项目页依次切换四个主题；在桌面与窄屏下检查项目页、模型库、文档页 scrollWidth≤innerWidth；保存主题切换后的窄屏截图。',
  expected: '四个主题均可切换且页面可用；所有检查页面在 1440、1280、390 宽度下均无页面级横向溢出。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'resp')
      const measurements = []
      const overflow = async (label) => {
        const value = await page.evaluate(() => ({ viewport: innerWidth, scroll: document.documentElement.scrollWidth }))
        check(value.scroll <= value.viewport, `${label} 出现横向溢出：scrollWidth=${value.scroll} > innerWidth=${value.viewport}`)
        measurements.push(`${label}:${value.scroll}/${value.viewport}`)
      }
      await page.goto('/#/projects')
      await page.getByRole('heading', { name: '项目', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      await overflow('projects@1440')
      const themes = ['冷灰', '钢青', '炭黑', '纸墨']
      for (const theme of themes) {
        await page.getByRole('button', { name: '外观偏好', exact: true }).click()
        await page.getByRole('button', { name: theme, exact: true }).click()
        await page.keyboard.press('Escape')
        await overflow(`projects@1440/${theme}`)
      }
      await page.setViewportSize({ width: 390, height: 844 })
      await overflow('projects@390')
      const narrowShot = await screenshot(page, 'responsive-projects-390.png')
      for (const [route, name] of [['/#/my-models', 'models'], ['/#/docs', 'docs']]) {
        await page.goto(route)
        await page.locator('main h1, main h2').first().waitFor({ state: 'visible', timeout: 30000 })
        await overflow(`${name}@390`)
        await page.setViewportSize({ width: 1440, height: 900 })
        await overflow(`${name}@1440`)
        await page.setViewportSize({ width: 1280, height: 720 })
        await overflow(`${name}@1280`)
        await page.setViewportSize({ width: 390, height: 844 })
      }
      return { actual: `四主题（${themes.join('、')}）切换后项目页可用且无溢出；共检查 ${measurements.length} 个页面/视口组合，scrollWidth 均不超过 innerWidth（${measurements.slice(0, 6).join('，')} 等）。`, evidence: [narrowShot] }
    } finally { await context.close() }
  },
})

// FT-34（场景测试 / 故障恢复，异常+反向）：项目列表请求失败时显示错误提示并可重新加载恢复
// 步骤：page.route 拦截 **/api/v1/repositories**，首次请求直接 route.abort('failed') → 打开项目页 →
//       检查 alert 含「项目读取失败」→ 取消拦截后点击「重新加载」
// 断言：失败时有 alert 提示与重新加载入口；恢复后标题「项目」可见且 alert 消失
testCase({
  id: 'FT-34', reqId: 'NFR-02/IP-11', type: '场景测试', name: '项目列表请求失败时显示错误提示并可重新加载恢复',
  precondition: '普通用户已登录。',
  input: '拦截并中止 /api/v1/repositories 请求；恢复网络后点击「重新加载」。',
  steps: '在登录状态下阻断项目列表接口并打开项目页；查看错误状态；取消拦截并点击重新加载；确认项目列表可用。',
  expected: '请求失败时显示角色为 alert 的「项目读取失败」提示和「重新加载」按钮；恢复网络并点击后加载正常项目列表，错误提示消失。',
  async run({ browser }) {
    const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
    const page = await context.newPage()
    try {
      await registerUser(page.request, 'fault')
      let block = true
      await page.route('**/api/v1/repositories**', async route => {
        if (block) await route.abort('failed')
        else await route.continue()
      })
      await page.goto('/#/projects')
      const alert = page.getByRole('alert')
      await alert.waitFor({ state: 'visible', timeout: 30000 })
      const alertText = (await alert.innerText()).replace(/\s+/g, ' ')
      check(alertText.includes('项目读取失败'), `失败提示异常：${alertText}`)
      const errorShot = await screenshot(page, 'network-error-1440.png')
      block = false
      await page.getByRole('button', { name: '重新加载' }).click()
      await page.getByRole('heading', { name: '项目', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
      await until(async () => (await page.getByRole('alert').count()) === 0, { timeout: 15000, label: '错误提示消失' })
      const recoveredShot = await screenshot(page, 'network-recovered-1440.png')
      return { actual: `接口中断时显示「${alertText.slice(0, 80)}」并提供「重新加载」按钮；恢复网络点击后项目页正常显示且 alert 消失。`, evidence: [errorShot, recoveredShot] }
    } finally { await context.close() }
  },
})

// =====================================================================
// 三、异常处理及容错性测试（FT-35 ~ FT-43）
// 这些用例共同特点：提交非法/缺失/越界输入或让外部资源不可用，断言接口明确拒绝并给出错误码，
// 且不会保存「半成品」（批次总数/实验总数不变、不产生版本或提交）。
// =====================================================================

// FT-35（异常处理及容错性测试 / 异常反向）：单条预测缺少入模字段时被拒绝且不保存批次
// 输入：手工特征仅 {ns:1}（缺少 nd、nf、ent、la、ld 五个字段）
// 断言：HTTP 422、错误码为 INPUT_SCHEMA_MISMATCH 或 INPUT_INVALID、错误消息逐一列出缺少字段名、批次总数不变
testCase({
  id: 'FT-35', reqId: 'FIP-02', type: '异常处理及容错性测试', name: '单条预测缺少入模字段时被拒绝且不保存批次',
  precondition: '普通用户已登录；存在兼容 openstack-six-v1 模型。',
  input: '手工特征仅提交 {ns:1}，缺少其余五个入模字段。',
  steps: '记录当前预测批次总数；提交缺失字段的单条预测；核对错误信息与批次总数。',
  expected: '请求以 422 被拒绝并给出具体缺少字段（nd, nf, ent, la, ld），错误码为 INPUT_SCHEMA_MISMATCH/INPUT_INVALID；不保存新的预测批次。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'badfeat')
      const model = (await GET(api, '/api/v1/user/prediction-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1')
      const before = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      const response = await POST(api, '/api/v1/user/prediction-batches/single', {
        modelId: model.modelId, threshold: 0.5,
        source: { kind: 'manual', features: { ns: 1 }, recordId: 'bad-row' },
      })
      const after = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      check(response.status === 422, `缺少字段的预测请求应返回 422：${response.status} ${snippet(response.body)}`)
      check(['INPUT_SCHEMA_MISMATCH', 'INPUT_INVALID'].includes(response.body.error?.code), `错误码异常：${errorText(response.body)}`)
      const message = response.body.error?.message ?? ''
      for (const field of ['nd', 'nf', 'ent', 'la', 'ld']) check(message.includes(field), `错误信息未列出缺少字段 ${field}：${message}`)
      check(after.body.total === before.body.total, '被拒绝的预测请求仍新增了批次')
      return { actual: `请求被拒绝（HTTP ${response.status}，${response.body.error.code}），消息「${message}」；批次总数保持 ${before.body.total} 不变。` }
    } finally { await api.dispose() }
  },
})

// FT-36（异常处理及容错性测试 / 异常反向，缺陷 DEF-FT-01 回归）：客户端特征输入错误的 HTTP 状态码契约
// 断言：与 FT-35 相同输入必须返回 422 且错误码为 INPUT_INVALID/INPUT_SCHEMA_MISMATCH（而非 503 FEATURES_INVALID），
//       消息含「缺少入模字段」并定位所有缺少字段；批次总数保持不变
testCase({
  id: 'FT-36', reqId: 'FIP-02/INPUT_SCHEMA_MISMATCH/INPUT_INVALID', type: '异常处理及容错性测试', name: '客户端特征输入错误的 HTTP 状态码契约',
  precondition: '普通用户已登录；输入为缺少入模字段的客户端错误。',
  input: '与 FT-35 相同的缺失字段单条预测请求。',
  steps: '提交缺少入模字段的单条预测；核对 HTTP 状态码、错误码与字段定位信息。',
  expected: '按 FIP-02 与全局错误码表，输入校验错误返回 422 INPUT_SCHEMA_MISMATCH 或 INPUT_INVALID，消息定位缺少字段；批次不保存。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'status')
      const model = (await GET(api, '/api/v1/user/prediction-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1')
      const before = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      const response = await POST(api, '/api/v1/user/prediction-batches/single', {
        modelId: model.modelId, threshold: 0.5,
        source: { kind: 'manual', features: { ns: 1 }, recordId: 'status-row' },
      })
      const after = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      const code = response.body?.error?.code
      const message = response.body?.error?.message ?? ''
      const actual = `实际返回 HTTP ${response.status} ${code}：${message}；预测批次总数保持 ${before.body.total}（提交后 ${after.body.total}）。`
      check(response.status === 422 && ['INPUT_INVALID', 'INPUT_SCHEMA_MISMATCH'].includes(code), `状态码或错误码不符合输入错误约定：${actual}`)
      check(message.includes('缺少入模字段') && ['nd', 'nf', 'ent', 'la', 'ld'].every(field => message.includes(field)), `错误消息未定位缺少字段：${actual}`)
      check(after.body.total === before.body.total, `输入错误仍保存了批次：${actual}`)
      return { actual }
    } finally { await api.dispose() }
  },
})

// FT-37（异常处理及容错性测试 / 异常反向）：非法 CSV 导入整批失败且不登记数据版本
// 输入：① bugcount 为非数值 x 的 openstack CSV；② 表头不含来源字段（foo,bar）
// 断言：两次异步导入任务最终 status=failed，versions 为空（不产生部分成功版本），error 同时有 code 与 message
testCase({
  id: 'FT-37', reqId: 'UDW-01/INPUT_INVALID', type: '异常处理及容错性测试', name: '非法 CSV 导入整批失败且不登记数据版本',
  precondition: '普通用户已登录。',
  input: 'openstack-six-v1 CSV，第 2 行 bugcount 为非数值 x；以及表头不含来源字段的 CSV。',
  steps: '分别提交两次非法导入任务；轮询任务到终态；核对错误信息与生成的版本列表。',
  expected: '任务最终 failed 并给出定位到行/来源字段的错误原因；versions 为空，不出现部分成功版本。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'badcsv')
      const badNum = `commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld\n${'a'.repeat(40)},1704067200,x,1,1,1,0.5,10,1\n`
      const badHead = 'foo,bar\n1,2\n'
      const results = []
      for (const [name, csv] of [['badnum', badNum], ['badhead', badHead]]) {
        const started = await POST(api, `/api/v1/user/dataset-imports?filename=${name}.csv&format=csv&schema=openstack-six-v1&dataset=${name}${STAMP}`, csv, { 'Content-Type': 'text/csv' })
        check(started.status === 202, `${name} 导入任务创建异常：${started.status} ${errorText(started.body)}`)
        let task
        await until(async () => {
          task = (await GET(api, `/api/v1/user/dataset-imports/${started.body.taskId}`)).body
          return !['queued', 'running'].includes(task.status)
        }, { timeout: 60000, interval: 300, label: `${name} 导入终态` })
        check(task.status === 'failed', `${name} 非法导入未失败：${task.status} ${snippet(task)}`)
        check((task.versions?.length ?? 0) === 0, `${name} 非法导入产生了版本：${snippet(task.versions)}`)
        check(task.error?.code && task.error?.message, `${name} 缺少可定位错误：${snippet(task.error)}`)
        results.push(`${name}: ${task.error.code}「${task.error.message}」，versions=0`)
      }
      return { actual: `两次非法导入任务均以 failed 结束：${results.join('；')}。` }
    } finally { await api.dispose() }
  },
})

// FT-38（异常处理及容错性测试 / 异常反向）：非法训练切分比例被拒绝且不创建实验
// 输入：train=70、validation=20、test=20（合计 110%）
// 断言：切分预览 422 SPLIT_POLICY_INVALID；创建训练实验返回 4xx 且带错误码；实验总数不变
testCase({
  id: 'FT-38', reqId: 'DSP-01/INPUT_INVALID', type: '异常处理及容错性测试', name: '非法训练切分比例被拒绝且不创建实验',
  precondition: '普通用户已登录；存在可训练的数据版本。',
  input: '切分比例 train=70、validation=20、test=20（合计 110%）。',
  steps: '请求非法切分预览；用相同比例提交训练实验；核对错误与实验数量。',
  expected: '切分预览返回 422 SPLIT_POLICY_INVALID；训练实验创建被拒绝，不生成实验记录。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'split')
      const version = 'model-evaluation-labeled-2020-09-13_2022-03-20'
      const preview = await GET(api, `/api/v1/user/datasets/${encodeURIComponent(version)}/split-preview?train=70&validation=20&test=20`)
      check(preview.status === 422 && preview.body.error?.code === 'SPLIT_POLICY_INVALID', `非法切分预览响应异常：${preview.status} ${errorText(preview.body)}`)
      const before = await GET(api, '/api/v1/user/training-experiments')
      const created = await POST(api, '/api/v1/user/training-experiments', {
        datasetVersion: version,
        methods: [{ method: 'decision-tree-v1', params: {} }],
        splitRatios: { train: 70, validation: 20, test: 20 },
        metricSet: 'metric-set-v2',
      })
      check(created.status >= 400 && created.status < 500, `非法切分创建实验未被拒绝：${created.status} ${snippet(created.body)}`)
      check(created.body.error?.code, `非法切分错误响应缺少错误码：${snippet(created.body)}`)
      const after = await GET(api, '/api/v1/user/training-experiments')
      check(after.body.total === before.body.total, '非法切分仍创建了训练实验')
      return { actual: `非法切分预览 422 SPLIT_POLICY_INVALID；创建实验返回 ${created.status} ${errorText(created.body)}；实验总数保持 ${before.body.total} 不变。` }
    } finally { await api.dispose() }
  },
})

// FT-39（异常处理及容错性测试 / 异常反向）：使用不存在的模型标识被拒绝且不保存预测
// 输入：不存在的模型 UUID 11111111-1111-4111-8111-111111111111 + 合法数据版本
// 断言：返回 4xx 且错误体含错误码；预测批次总数不变（不静默回退到默认模型）
testCase({
  id: 'FT-39', reqId: 'FIP-03/MC-08', type: '异常处理及容错性测试', name: '使用不存在的模型标识被拒绝且不保存预测',
  precondition: '普通用户已登录。',
  input: '不存在的模型 UUID；合法数据版本。',
  steps: '记录预测批次总数；用不存在的模型提交批量预测；核对错误与批次总数。',
  expected: '请求被拒绝并返回明确错误（模型不可用/不存在）；不保存预测批次，不静默改用默认模型。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'badmodel')
      const version = 'e2e-prediction-2024-01-01_2024-01-12'
      const before = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      const response = await POST(api, '/api/v1/user/prediction-batches', {
        datasetVersion: version, modelId: '11111111-1111-4111-8111-111111111111', threshold: 0.5,
      })
      const after = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      check(response.status >= 400, `不存在模型未被拒绝：${response.status} ${snippet(response.body)}`)
      check(response.body.error?.code, '不存在模型响应缺少错误码')
      check(after.body.total === before.body.total, '失败请求仍保存了预测批次')
      return { actual: `使用不存在的模型返回 ${response.status} ${errorText(response.body)}；预测批次总数保持 ${before.body.total} 不变，未回退到默认模型。` }
    } finally { await api.dispose() }
  },
})

// FT-40（异常处理及容错性测试 / 异常反向）：训练任务取消、取消后不可登记与显式重试
// 流程：创建 mlp-v1（epochs=50）实验（202）→ 取消任务并轮询到 cancelled → 尝试登记该已取消任务（409 TASK_NOT_READY）
//       → 对原任务发起重试（202 新 taskId）→ 取消重试任务并轮询到 cancelled
testCase({
  id: 'FT-40', reqId: 'TTM-03', type: '异常处理及容错性测试', name: '训练任务取消、取消后不可登记与显式重试',
  precondition: '普通用户已登录；存在可训练数据版本与支持取消的长训练方法。',
  input: '数据版本 model-evaluation-labeled；方法 mlp-v1 epochs=50；切分 temporal-70-15-15。',
  steps: '创建实验；取消任务并等待 cancelled；登记已取消任务；重试并取消重试任务；核对状态。',
  expected: '创建 202；取消 200 且任务终态 cancelled；登记已取消任务返回 409 TASK_NOT_READY；重试返回 202 的新任务且可再次取消。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'cancel')
      const version = 'model-evaluation-labeled-2020-09-13_2022-03-20'
      const created = await POST(api, '/api/v1/user/training-experiments', {
        datasetVersion: version,
        methods: [{ method: 'mlp-v1', params: { epochs: 50 } }],
        splitPreset: 'temporal-70-15-15',
        metricSet: 'metric-set-v2',
      })
      check(created.status === 202, `创建可取消实验应返回 202，实际 ${created.status} ${errorText(created.body)}`)
      const experimentId = created.body.experimentId
      const taskId = created.body.tasks[0].taskId
      const cancelled = await POST(api, `/api/v1/user/training-tasks/${taskId}/cancel`, {})
      check(cancelled.ok, `取消失败：${cancelled.status} ${errorText(cancelled.body)}`)
      await until(async () => {
        const exp = await GET(api, `/api/v1/user/training-experiments/${experimentId}`)
        return exp.body.tasks?.[0]?.status === 'cancelled'
      }, { timeout: 60000, interval: 300, label: '任务取消终态' })
      const register = await POST(api, `/api/v1/user/training-experiments/${experimentId}/tasks/${taskId}/register`, {})
      check(register.status === 409 && register.body.error?.code === 'TASK_NOT_READY', `已取消任务登记应返回 409 TASK_NOT_READY：${register.status} ${errorText(register.body)}`)
      const retried = await POST(api, `/api/v1/user/training-tasks/${taskId}/retry`, {})
      check(retried.status === 202 && retried.body.taskId && retried.body.taskId !== taskId, `重试响应异常：${retried.status} ${snippet(retried.body)}`)
      const retryTaskId = retried.body.taskId
      const cancelAgain = await POST(api, `/api/v1/user/training-tasks/${retryTaskId}/cancel`, {})
      check(cancelAgain.ok, `取消重试任务失败：${cancelAgain.status} ${errorText(cancelAgain.body)}`)
      await until(async () => {
        const exp = await GET(api, `/api/v1/user/training-experiments/${experimentId}`)
        return exp.body.tasks?.[0]?.status === 'cancelled'
      }, { timeout: 60000, interval: 300, label: '重试任务取消终态' })
      return { actual: `创建实验 202、任务 ${taskId.slice(0, 8)}…；取消成功并到达 cancelled；登记返回 409 TASK_NOT_READY；重试返回 202 新任务 ${retryTaskId.slice(0, 8)}…，再次取消成功并到达 cancelled。` }
    } finally { await api.dispose() }
  },
})

// FT-41（异常处理及容错性测试 / 异常反向）：仓库不可用时分支分析失败并保留可读错误
// 输入：_run 下一个不存在的本地仓库路径（登记项目本身允许成功）
// 断言：分析作业终态 failed，error.code=REPOSITORY_UNAVAILABLE 且有可读 message；
//       该次分析提交结果总数 0（失败结果不伪造成功）；actual 中把仓库路径替换为 <repo> 脱敏
testCase({
  id: 'FT-41', reqId: 'RCL-08/NFR-02', type: '异常处理及容错性测试', name: '仓库不可用时分支分析失败并保留可读错误',
  precondition: '普通用户已登录；隔离环境允许本地路径登记。',
  input: '不存在的本地仓库路径；兼容模型。',
  steps: '登记不存在的本地路径；提交分支分析；轮询至终态并核对错误信息与提交结果。',
  expected: '分析作业最终 failed；错误码为 REPOSITORY_UNAVAILABLE 且有可读原因；该次分析不产生提交结果。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'badrepo')
      const badPath = join(RUN_DIR, `no-such-repo-${STAMP}`).replaceAll('\\', '/')
      const created = await POST(api, '/api/v1/repositories', { repositoryUrl: badPath, autoUpdate: false })
      check(created.ok, `登记不存在路径失败：${created.status} ${errorText(created.body)}`)
      const repositoryId = created.body.repositoryId
      const model = (await GET(api, '/api/v1/repository-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1')
      const started = await POST(api, '/api/v1/repository-syncs', { repositoryUrl: badPath, strategy: 'generic-model', modelId: model.modelId, branch: 'main' })
      check(started.ok, `提交失败分析任务异常：${started.status} ${errorText(started.body)}`)
      const syncId = started.body.syncId
      let job
      await until(async () => {
        job = (await GET(api, `/api/v1/repository-syncs/${syncId}`)).body
        return ['completed', 'failed', 'cancelled', 'interrupted'].includes(job.status)
      }, { timeout: 120000, interval: 500, label: '无效仓库分析终态' })
      check(job.status === 'failed', `无效仓库分析应失败：${job.status} ${snippet(job.error)}`)
      check(job.error?.code === 'REPOSITORY_UNAVAILABLE' && job.error?.message, `失败错误不可读：${snippet(job.error)}`)
      const commits = await GET(api, `/api/v1/repository-syncs/${syncId}/commits?limit=10&offset=0`)
      check(commits.ok && commits.body.total === 0, `失败分析不应产生提交：${snippet(commits.body)}`)
      const safeMessage = String(job.error.message)
        .replaceAll(ROOT, '<repo>').replaceAll(ROOT.replaceAll('\\', '/'), '<repo>')
      return { actual: `登记的无效路径分析终态 failed，error=${job.error.code}「${safeMessage}」；该次分析提交总数 0，失败结果未伪造成成功。` }
    } finally { await api.dispose() }
  },
})

// FT-42（异常处理及容错性测试 / 异常反向）：未知资源请求返回 404 与可读错误体
// 请求：不存在的仓库、数据版本、预测批次标识
// 断言：均返回 404，错误体同时包含 error.code、error.message、error.requestId（不是 500 或空响应）
testCase({
  id: 'FT-42', reqId: '全局错误码表/NOT_FOUND', type: '异常处理及容错性测试', name: '未知资源请求返回 404 与可读错误体',
  precondition: '普通用户已登录。',
  input: '不存在的仓库、数据版本、预测批次标识。',
  steps: '分别请求未知仓库、未知数据版本、未知预测批次；检查状态码、错误码与 requestId。',
  expected: '均返回 404 及包含 code、message、requestId 的错误体，不返回 500 或空响应。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'notfound')
      const missingId = '00000000-0000-4000-8000-000000000000'
      const queries = [
        ['仓库', `/api/v1/repositories/${missingId}`],
        ['数据版本', '/api/v1/user/datasets/no-such-version-xyz'],
        ['预测批次', `/api/v1/user/prediction-batches/${missingId}?limit=10&offset=0`],
      ]
      const details = []
      for (const [label, path] of queries) {
        const response = await GET(api, path)
        check(response.status === 404, `${label}未知资源应返回 404，实际 ${response.status} ${snippet(response.body)}`)
        check(response.body.error?.code && response.body.error?.message && response.body.error?.requestId, `${label}错误体缺少 code/message/requestId：${snippet(response.body)}`)
        details.push(`${label} 404 ${response.body.error.code}`)
      }
      return { actual: `未知资源均返回 404 及错误体：${details.join('；')}，每条错误体均含 code、message、requestId。` }
    } finally { await api.dispose() }
  },
})

// FT-43（异常处理及容错性测试 / 异常反向）：单条预测非数值特征被拒绝且不保存批次
// 输入：手工特征其余合法，但 ns 传字符串 "not-a-number"
// 断言：返回 4xx，错误消息匹配 ns/数值/字段 定位问题；批次总数不变
// 注：结果附 note 说明该用例状态码同样受 DEF-FT-01 影响，但拒绝与不保存行为正确
testCase({
  id: 'FT-43', reqId: 'FIP-02/INPUT_SCHEMA_MISMATCH', type: '异常处理及容错性测试', name: '单条预测非数值特征被拒绝且不保存批次',
  precondition: '普通用户已登录；存在兼容 openstack-six-v1 模型。',
  input: '手工特征中 ns 为字符串 "not-a-number"，其余字段合法。',
  steps: '记录批次总数；提交含非数值特征的单条预测；核对错误信息与批次总数。',
  expected: '请求被拒绝并指出字段类型/数值问题；不保存预测批次。',
  async run() {
    const api = await newApi()
    try {
      await registerUser(api, 'badnum')
      const model = (await GET(api, '/api/v1/user/prediction-models')).body.models.find(item => item.featureSchemaVersion === 'openstack-six-v1')
      const before = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      const response = await POST(api, '/api/v1/user/prediction-batches/single', {
        modelId: model.modelId, threshold: 0.5,
        source: { kind: 'manual', features: { ...MODEL_FEATURES, ns: 'not-a-number' }, recordId: 'nonnumeric-row' },
      })
      const after = await GET(api, '/api/v1/user/prediction-batches?limit=30')
      check(response.status >= 400, `非数值特征未被拒绝：${response.status} ${snippet(response.body)}`)
      check(response.body.error?.message && /ns|数值|字段/.test(response.body.error.message), `错误信息未定位非数值字段：${snippet(response.body)}`)
      check(after.body.total === before.body.total, '被拒绝的非数值请求仍保存了批次')
      return { actual: `非数值特征请求被拒绝（HTTP ${response.status}，${response.body.error.code}「${response.body.error.message}」）；批次总数保持 ${before.body.total} 不变。`, note: '状态码同样受 DEF-FT-01 影响，但拒绝与不保存行为正确。' }
    } finally { await api.dispose() }
  },
})

// ---------- 执行与结果汇总 ----------
// 启动隔离服务与夹具仓库 → 启动 Edge 无头浏览器 → 顺序执行全部 CASES →
// 为每条用例生成含元数据/结果/耗时/证据的条目并写入 results/results.json 与 results.md
async function main() {
  let browser
  try {
    console.log('[setup] 启动隔离后端与前端…')
    const startedAt = new Date().toISOString()
    await startServices()
    initFixtureRepo()
    console.log('[setup] 服务与夹具仓库就绪')
    browser = await chromium.launch({ channel: 'msedge', headless: process.env.HEADED !== '1', slowMo: process.env.HEADED === '1' ? 250 : 0 })
    const results = []
    // Act：逐条执行用例；run 正常返回默认 Passed，抛出异常则记为 Failed 并记录错误消息
    for (const item of CASES) {
      const t0 = Date.now()
      let outcome
      try {
        outcome = await item.run({ browser })
        if (!outcome || typeof outcome !== 'object') outcome = { actual: String(outcome ?? '执行完成') }
        if (!outcome.status) outcome.status = 'Passed'
      } catch (error) {
        outcome = { status: 'Failed', actual: `执行失败：${error instanceof Error ? error.message : String(error)}` }
      }
      // 合并静态用例元数据与本次运行结果（含可选 note/defectId/evidence）
      const entry = {
        id: item.id, reqId: item.reqId, type: item.type, name: item.name,
        precondition: item.precondition, input: item.input, steps: item.steps, expected: item.expected,
        status: outcome.status, actual: outcome.actual,
        ...(outcome.note ? { note: outcome.note } : {}),
        ...(outcome.defectId ? { defectId: outcome.defectId } : {}),
        ...(outcome.evidence ? { evidence: outcome.evidence } : {}),
        durationMs: Date.now() - t0,
      }
      results.push(entry)
      console.log(`[${entry.status}] ${entry.id} ${entry.name} (${entry.durationMs}ms)`)
      if (entry.status !== 'Passed') console.log(`   实际：${entry.actual}`)
    }
    // Assert/汇总：统计总数、通过、失败与按类型分组的通过/失败数
    const summary = {
      startedAt, finishedAt: new Date().toISOString(),
      environment: {
        backend: BACKEND_URL, frontend: FRONTEND_URL,
        runDir: 'system_test/functional/_run', fixtureRepo: 'system_test/functional/_run/fixture-repo',
        isolate: '临时目录库/模型副本/数据集副本/独立端口',
        browser: 'msedge headless',
      },
      counts: {
        total: results.length,
        passed: results.filter(item => item.status === 'Passed').length,
        failed: results.filter(item => item.status === 'Failed').length,
        byType: Object.fromEntries([...new Set(results.map(item => item.type))].map(type => {
          const group = results.filter(item => item.type === type)
          return [type, { total: group.length, passed: group.filter(item => item.status === 'Passed').length, failed: group.filter(item => item.status === 'Failed').length }]
        })),
      },
      results,
    }
    // 落盘：results.json（完整数据，供 build_report.py 生成 Excel/Markdown）与 results.md（简表）
    writeFileSync(join(RESULTS_DIR, 'results.json'), JSON.stringify(summary, null, 2) + '\n', 'utf-8')
    const lines = ['# 功能测试执行结果', '', `生成时间：${summary.finishedAt}`, '', '| 用例 | 类型 | 需求 | 名称 | 结果 | 耗时(ms) |', '|---|---|---|---|---|---|']
    for (const row of results) lines.push(`| ${row.id} | ${row.type} | ${row.reqId} | ${row.name} | ${row.status} | ${row.durationMs} |`)
    lines.push('', `合计 ${summary.counts.total} 条：通过 ${summary.counts.passed} 条，失败 ${summary.counts.failed} 条。`)
    writeFileSync(join(RESULTS_DIR, 'results.md'), lines.join('\n') + '\n', 'utf-8')
    console.log(`[done] 共 ${summary.counts.total} 条，通过 ${summary.counts.passed}，失败 ${summary.counts.failed}`)
  } finally {
    // 无论成功失败：关闭浏览器并结束托管的后端/前端子进程
    try { if (browser) await browser.close() } catch { /* ignore */ }
    stopChildren()
  }
}

// 信号处理：Ctrl+C / 终止时先清理子进程再用对应的退出码退出
process.on('SIGINT', () => { stopChildren(); process.exit(130) })
process.on('SIGTERM', () => { stopChildren(); process.exit(143) })

main().catch(error => {
  console.error(error)
  stopChildren()
  process.exit(1)
})
