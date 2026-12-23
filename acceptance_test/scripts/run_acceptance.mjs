/**
 * 课程验收测试的一键运行入口。
 *
 * 1. 生产构建前端；
 * 2. 在 backend/.cache 下建立隔离验收环境（真实模型副本 + 独立 SQLite + 固定数据集）；
 * 3. 启动隔离 FastAPI 与 `vite preview`（生产构建，不是 Vite dev）；
 * 4. 运行 Playwright 验收用例并保留截图、网络与 trace；
 * 5. 独立复算冻结测试分区指标，并运行文档/契约检查；
 * 6. 停止本次启动的进程。
 *
 * 用法（仓库根目录）：
 *   node acceptance_test/scripts/run_acceptance.mjs
 *   node acceptance_test/scripts/run_acceptance.mjs --skip-build
 *   node acceptance_test/scripts/run_acceptance.mjs --only functional
 */
// 对应验收项：驱动 AC-F-01～AC-F-10（功能）、AC-D-01～AC-D-04（数据）、
//   AC-U-01～AC-U-05（界面）、AC-M-01（指标复算）、AC-DOC-01～AC-DOC-04（文档门禁）。
// 工具依赖：Node.js 20.11+（使用内置 fetch 与 import.meta.dirname）、Playwright 1.64.0
//   （frontend 本地依赖，通过 npx playwright 调用）、backend/.venv 中的 Python
//   （缺失时回退到 JIT_PYTHON 或 PATH 中的 python）。
// 隔离设计：运行产物写入 backend/.cache/acceptance-runtime 与
//   acceptance_test/execution_records，不触碰默认开发库、默认模型产物目录或其他会话的服务。
// 运行方式（仓库根目录）：
//   node acceptance_test/scripts/run_acceptance.mjs
//   node acceptance_test/scripts/run_acceptance.mjs --skip-build
//   node acceptance_test/scripts/run_acceptance.mjs --only functional
import { spawn } from 'node:child_process'
import { createServer } from 'node:net'
import { existsSync, lstatSync, mkdirSync, readdirSync, rmdirSync, unlinkSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const root = resolve(import.meta.dirname, '..', '..')
// 仓库根目录、前端目录、隔离运行时目录与执行记录目录（全部由仓库根推导，不硬编码绝对路径）。
const frontend = resolve(root, 'frontend')
const runtime = resolve(root, 'backend/.cache/acceptance-runtime')
const records = resolve(root, 'acceptance_test/execution_records')
const servicePort = Number(process.env.JIT_ACCEPTANCE_SERVICE_PORT ?? 4284)
const frontendPort = Number(process.env.JIT_ACCEPTANCE_FRONTEND_PORT ?? 4283)
const docsPort = Number(process.env.JIT_ACCEPTANCE_DOCS_PORT ?? 4299)
// 三个本机端口都可用环境变量覆盖：默认 4284 后端、4283 前端预览、4299 文档命令检查，避免与开发端口冲突。
const localPython = resolve(root, 'backend/.venv/Scripts/python.exe')
// 优先使用 backend/.venv 自带 Python；不存在时回退到 JIT_PYTHON 或 PATH 中的 python。
const python = existsSync(localPython) ? localPython : (process.env.JIT_PYTHON || 'python')
const args = process.argv.slice(2)
const skipBuild = args.includes('--skip-build')
const onlyIndex = args.indexOf('--only')
const only = onlyIndex >= 0 ? args[onlyIndex + 1] : null
// 命令行参数：--skip-build 跳过前端生产构建；--only <用例名> 只跑标题匹配的 Playwright 用例并保留其他证据。

function removePath(target) {
// 递归删除文件或目录的自实现工具：先用 lstat 判断类型，目录逐个删除子项后再 rmdir。
  if (!existsSync(target)) return
  const stats = lstatSync(target)
  if (stats.isDirectory()) {
    for (const name of readdirSync(target)) removePath(join(target, name))
    rmdirSync(target)
  } else {
    unlinkSync(target)
  }
}

mkdirSync(runtime, { recursive: true })
mkdirSync(records, { recursive: true })
// 创建隔离运行时目录（存放临时数据库、模型副本、日志）与执行记录目录。
// 全量运行前清理上次的 traces/截图/下载/网络/指标/文档与各套用例 JSON，避免旧证据混入本次结果。
if (!only) {
  // 完整重跑先生成新的执行记录；定向调试（--only）保留其他用例证据。
  // 不使用 rmSync(recursive)：本机 Node 24/Windows 下它对目录静默不删除，会残留旧下载与旧夹具。
  for (const name of ['traces', 'screenshots', 'downloads', 'network', 'metrics', 'docs', 'functional', 'data', 'ui']) {
    removePath(resolve(records, name))
  }
  removePath(resolve(records, 'playwright-results.json'))
  removePath(resolve(records, 'run-summary.json'))
  // 清理后重新创建执行记录目录。
  mkdirSync(records, { recursive: true })
}
// 每次运行前清掉 e2e 共享夹具，避免上次运行的 Git 仓库残留让固定日期提交失败。
removePath(resolve(root, 'docs/evidence/_run/fixtures'))

// 注入给所有子进程的公共环境变量：Python 不写字节码且输出 UTF-8；
// 三个 JIT_* 目录指向隔离运行时；前端预览端口与 API 代理指向隔离后端。
const env = {
  ...process.env,
  PYTHONDONTWRITEBYTECODE: '1',
  PYTHONIOENCODING: 'utf-8',
  JIT_ACCEPTANCE_ROOT: runtime,
  JIT_CATALOG_DATABASE: resolve(runtime, 'catalog.sqlite3'),
  JIT_ARTIFACT_ROOT: resolve(runtime, 'artifacts'),
  JIT_DATASET_ROOT: resolve(runtime, 'datasets'),
  JIT_SYNC_ALLOW_LOCAL: '1',
  JIT_FRONTEND_PORT: String(frontendPort),
  JIT_API_PROXY_TARGET: `http://127.0.0.1:${servicePort}`,
  JIT_ACCEPTANCE_SERVICE_PORT: String(servicePort),
  JIT_ACCEPTANCE_FRONTEND_PORT: String(frontendPort),
}

function portInUse(port) {
// 检测本机端口是否已被占用：尝试监听，EADDRINUSE 表示占用，监听成功则立即关闭并返回 false。
  return new Promise(resolvePromise => {
    const server = createServer()
    server.once('error', error => resolvePromise(error.code === 'EADDRINUSE'))
    server.once('listening', () => server.close(() => resolvePromise(false)))
    server.listen(port, '127.0.0.1')
  })
}

function run(command, commandArgs, options = {}) {
// 等待子进程结束并返回退出码；默认 stdio=inherit 让构建与 Playwright 输出直接显示在终端。
  return new Promise((resolvePromise, reject) => {
    const child = spawn(command, commandArgs, {
      cwd: options.cwd ?? root,
      env: { ...env, ...(options.env ?? {}) },
      stdio: options.stdio ?? 'inherit',
      shell: options.shell ?? false,
    })
    child.on('error', reject)
    child.on('exit', code => resolvePromise(code ?? 1))
  })
}

function capture(command, commandArgs, options = {}) {
// 运行子进程并捕获 stdout/stderr（不打印），返回 { code, stdout, stderr }；用于文档/契约/盘点等只读检查。
  return new Promise(resolvePromise => {
    const child = spawn(command, commandArgs, {
      cwd: options.cwd ?? root,
      env: { ...env, ...(options.env ?? {}) },
      stdio: ['ignore', 'pipe', 'pipe'],
      shell: options.shell ?? false,
    })
    const stdout = []
    const stderr = []
    child.stdout?.on('data', data => stdout.push(data))
    child.stderr?.on('data', data => stderr.push(data))
    child.on('error', error => resolvePromise({ code: 1, stdout: '', stderr: String(error) }))
    child.on('exit', code => resolvePromise({
      code: code ?? 1,
      stdout: Buffer.concat(stdout).toString('utf8'),
      stderr: Buffer.concat(stderr).toString('utf8'),
    }))
  })
}

function start(command, commandArgs, options = {}) {
// 启动常驻子进程（隔离后端、前端预览），不等待结束，返回 ChildProcess 由调用方管理生命周期。
  return spawn(command, commandArgs, {
    cwd: options.cwd ?? root,
    env: { ...env, ...(options.env ?? {}) },
    stdio: ['ignore', 'pipe', 'pipe'],
    shell: options.shell ?? false,
  })
}

function collect(child, logFile) {
// 把常驻进程的 stdout+stderr 同时转发到终端并缓存，返回 flush 函数在退出时写入日志文件。
  const chunks = []
  const push = data => {
    chunks.push(data)
    process.stdout.write(data)
  }
  child.stdout?.on('data', push)
  child.stderr?.on('data', push)
  return () => writeFileSync(logFile, Buffer.concat(chunks))
}

function stop(child) {
// 结束本次启动的子进程：Windows 用 taskkill /T /F 结束整个进程树（npm 会再派生子进程），其他平台发 SIGTERM。
  if (!child || child.exitCode !== null) return
  if (process.platform === 'win32') {
    spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
  } else {
    child.kill('SIGTERM')
  }
}

async function waitFor(url, timeout = 180_000) {
// 轮询 URL 直到返回 2xx 或超时（默认 180 秒），用于等待后端健康检查与前端预览就绪。
  const started = Date.now()
  while (Date.now() - started < timeout) {
    try {
      const response = await fetch(url)
      if (response.ok) return
    } catch {
      // 服务尚未监听。
    }
    await delay(500)
  }
  throw new Error(`等待超时：${url}`)
}

async function setupAdmin() {
// 在隔离后端创建验收管理员账户（POST /api/admin/setup）；已存在时返回 409，视为成功。
  const response = await fetch(`http://127.0.0.1:${servicePort}/api/admin/setup`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ username: 'acceptance-admin', password: 'acceptance-test-password-2026' }),
  })
  if (!response.ok && response.status !== 409) {
    throw new Error(`管理员初始化失败：${response.status} ${await response.text()}`)
  }
}

async function main() {
// 编排主流程并返回 Playwright 退出码；finally 中确保停止本次启动的前端预览与后端进程。
  let backend
  let preview
  const flushBackend = []
  // 收集各个常驻进程的日志落盘函数，退出时统一写文件。
  try {
    // 步骤 1：确认后端与前端预览端口空闲；已被占用时报错退出，不结束其他会话的进程。
    for (const [name, port] of [['后端', servicePort], ['前端预览', frontendPort]]) {
      if (await portInUse(port)) {
        throw new Error(`${name}端口 ${port} 已被占用；不会结束其他会话进程，请释放或通过环境变量改用隔离端口`)
      }
    }
    // 步骤 2：可选地执行前端生产构建（npm run build），随后确认 dist/index.html 存在。
    if (!skipBuild) {
      const buildCode = await run('npm', ['run', 'build'], { cwd: frontend, shell: process.platform === 'win32' })
      if (buildCode !== 0) throw new Error(`生产构建失败，退出码 ${buildCode}`)
    }
    if (!existsSync(resolve(frontend, 'dist/index.html'))) {
      throw new Error('缺少 frontend/dist/index.html；请先运行 npm run build')
    }

    // 步骤 3：启动隔离验收后端（恢复内置模型、导入冻结数据集、使用独立 SQLite 与模型目录），
    // 并把后端输出实时转发到终端、缓存到 runtime/backend.log。
    backend = start(python, ['acceptance_test/scripts/acceptance_server.py', String(servicePort)], {
      cwd: root,
    })
    flushBackend.push(collect(backend, resolve(runtime, 'backend.log')))
    await waitFor(`http://127.0.0.1:${servicePort}/api/health`)
    // 健康检查通过后创建验收管理员账户（已存在时忽略 409）。
    await setupAdmin()

    // 步骤 4：用 vite preview 启动生产构建的前端预览（不是 Vite dev 服务器），请求代理到隔离后端。
    preview = start('npm', ['run', 'preview', '--', '--port', String(frontendPort), '--strictPort'], {
      cwd: frontend,
      shell: process.platform === 'win32',
    })
    flushBackend.push(collect(preview, resolve(runtime, 'frontend.log')))
    await waitFor(`http://127.0.0.1:${frontendPort}/`)
    // 步骤 5：运行 Playwright 验收用例；--only 时通过 -g 过滤标题（Windows 下需要给标题加引号）。

    const playwrightArgs = ['playwright', 'test', '--config=playwright.acceptance.config.ts']
    if (only) playwrightArgs.push('-g', process.platform === 'win32' ? `"${only}"` : only)
    const testCode = await run('npx', playwrightArgs, {
      cwd: frontend,
      shell: process.platform === 'win32',
    })

    // 步骤 6：独立复算冻结测试分区指标（AC-M-01），结果写入 execution_records/metrics/recomputation.json。
    await run(python, ['acceptance_test/scripts/recompute_metrics.py',
      '--artifact-root', env.JIT_ARTIFACT_ROOT,
      '--output', resolve(records, 'metrics/recomputation.json')], { cwd: root })

    // 步骤 7：文档门禁检查——实跑 README 部署命令（AC-DOC-01）、文档链接（AC-DOC-03）、
    // OpenAPI 路由（AC-DOC-02）与交付物盘点（AC-DOC-04）。
    const docs = await capture(python, ['acceptance_test/scripts/verify_docs_commands.py',
      '--runtime', resolve(runtime, 'docs-check'),
      '--output', resolve(records, 'docs/docs-commands.json'),
      '--port', String(docsPort)], { cwd: root })
    const links = await capture(python, ['backend/scripts/check_docs_links.py'], { cwd: root })
    const openapi = await capture(python, ['backend/scripts/check_openapi_paths.py'], { cwd: root })
    const inventory = await capture(python, ['acceptance_test/scripts/inventory_deliverables.py',
      '--output', resolve(records, 'docs/deliverables-inventory.json')], { cwd: root })
    mkdirSync(resolve(records, 'docs'), { recursive: true })
    // 把链接检查与 OpenAPI 检查的退出码和输出写成 JSON，供 compare_doc_gates.py 与证据打包使用。
    writeFileSync(resolve(records, 'docs/docs-links.json'), JSON.stringify({
      exitCode: links.code, stdout: links.stdout, stderr: links.stderr,
    }, null, 2) + '\n', 'utf8')
    writeFileSync(resolve(records, 'docs/openapi-paths.json'), JSON.stringify({
      exitCode: openapi.code, stdout: openapi.stdout, stderr: openapi.stderr,
    }, null, 2) + '\n', 'utf8')
    writeFileSync(resolve(records, 'docs/deliverables-inventory.log'), inventory.stdout + inventory.stderr, 'utf8')
    // 只读对照当前工作区与默认历史提交（若对象存在）的 DOC-001～004 门禁结果。
    const docGates = await capture(python, [
      'acceptance_test/scripts/compare_doc_gates.py',
      '--repo', root,
      '--output', resolve(records, 'docs/doc-gates-by-version.json'),
      '--docs-commands', resolve(records, 'docs/docs-commands.json'),
      '--openapi-paths', resolve(records, 'docs/openapi-paths.json'),
      '--docs-links', resolve(records, 'docs/docs-links.json'),
    ], { cwd: root })
    writeFileSync(resolve(records, 'docs/doc-gates-by-version.log'),
      docGates.stdout + docGates.stderr, 'utf8')
    // 记录本次运行的候选提交/分支、实际端口与各项退出码到 run-summary.json。
    const gitHead = await capture('git', ['rev-parse', 'HEAD'], { cwd: root })
    const gitBranch = await capture('git', ['rev-parse', '--abbrev-ref', 'HEAD'], { cwd: root })
    writeFileSync(resolve(records, 'run-summary.json'), JSON.stringify({
      candidateCommit: gitHead.stdout.trim(),
      candidateBranch: gitBranch.stdout.trim(),
      frontendMode: 'production-preview',
      servicePort,
      frontendPort,
      docsCommandPort: docsPort,
      playwrightExitCode: testCode,
      docsCommandsExitCode: docs.code,
      docsLinksExitCode: links.code,
      openapiPathsExitCode: openapi.code,
      deliverablesInventoryExitCode: inventory.code,
      docGatesCompareExitCode: docGates.code,
      generatedAt: new Date().toISOString(),
    }, null, 2) + '\n', 'utf8')

    // 以 Playwright 退出码作为主退出码；文档门禁等结果已写入 run-summary.json 供后续查证。
    return testCode
  } finally {
    // 无论成功或失败都停止本次启动的预览与后端进程，并把缓存的日志写入磁盘。
    stop(preview)
    stop(backend)
    await delay(500)
    for (const flush of flushBackend) flush()
  }
}

// 入口：打印退出码并以同一退出码结束进程；出现异常时打印错误并返回 1。
main().then(code => {
  console.log(`验收运行结束，Playwright 退出码 ${code}`)
  process.exit(code)
}).catch(error => {
  console.error(error)
  process.exit(1)
})
