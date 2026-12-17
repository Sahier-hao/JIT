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
import { spawn } from 'node:child_process'
import { createServer } from 'node:net'
import { existsSync, lstatSync, mkdirSync, readdirSync, rmdirSync, unlinkSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const root = resolve(import.meta.dirname, '..', '..')
const frontend = resolve(root, 'frontend')
const runtime = resolve(root, 'backend/.cache/acceptance-runtime')
const records = resolve(root, 'acceptance_test/execution_records')
const servicePort = Number(process.env.JIT_ACCEPTANCE_SERVICE_PORT ?? 4284)
const frontendPort = Number(process.env.JIT_ACCEPTANCE_FRONTEND_PORT ?? 4283)
const docsPort = Number(process.env.JIT_ACCEPTANCE_DOCS_PORT ?? 4299)
const localPython = resolve(root, 'backend/.venv/Scripts/python.exe')
const python = existsSync(localPython) ? localPython : (process.env.JIT_PYTHON || 'python')
const args = process.argv.slice(2)
const skipBuild = args.includes('--skip-build')
const onlyIndex = args.indexOf('--only')
const only = onlyIndex >= 0 ? args[onlyIndex + 1] : null

function removePath(target) {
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
if (!only) {
  // 完整重跑先生成新的执行记录；定向调试（--only）保留其他用例证据。
  // 不使用 rmSync(recursive)：本机 Node 24/Windows 下它对目录静默不删除，会残留旧下载与旧夹具。
  for (const name of ['traces', 'screenshots', 'downloads', 'network', 'metrics', 'docs', 'functional', 'data', 'ui']) {
    removePath(resolve(records, name))
  }
  removePath(resolve(records, 'playwright-results.json'))
  removePath(resolve(records, 'run-summary.json'))
  mkdirSync(records, { recursive: true })
}
// 每次运行前清掉 e2e 共享夹具，避免上次运行的 Git 仓库残留让固定日期提交失败。
removePath(resolve(root, 'docs/evidence/_run/fixtures'))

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
  return new Promise(resolvePromise => {
    const server = createServer()
    server.once('error', error => resolvePromise(error.code === 'EADDRINUSE'))
    server.once('listening', () => server.close(() => resolvePromise(false)))
    server.listen(port, '127.0.0.1')
  })
}

function run(command, commandArgs, options = {}) {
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
  return spawn(command, commandArgs, {
    cwd: options.cwd ?? root,
    env: { ...env, ...(options.env ?? {}) },
    stdio: ['ignore', 'pipe', 'pipe'],
    shell: options.shell ?? false,
  })
}

function collect(child, logFile) {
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
  if (!child || child.exitCode !== null) return
  if (process.platform === 'win32') {
    spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
  } else {
    child.kill('SIGTERM')
  }
}

async function waitFor(url, timeout = 180_000) {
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
  let backend
  let preview
  const flushBackend = []
  try {
    for (const [name, port] of [['后端', servicePort], ['前端预览', frontendPort]]) {
      if (await portInUse(port)) {
        throw new Error(`${name}端口 ${port} 已被占用；不会结束其他会话进程，请释放或通过环境变量改用隔离端口`)
      }
    }
    if (!skipBuild) {
      const buildCode = await run('npm', ['run', 'build'], { cwd: frontend, shell: process.platform === 'win32' })
      if (buildCode !== 0) throw new Error(`生产构建失败，退出码 ${buildCode}`)
    }
    if (!existsSync(resolve(frontend, 'dist/index.html'))) {
      throw new Error('缺少 frontend/dist/index.html；请先运行 npm run build')
    }

    backend = start(python, ['acceptance_test/scripts/acceptance_server.py', String(servicePort)], {
      cwd: root,
    })
    flushBackend.push(collect(backend, resolve(runtime, 'backend.log')))
    await waitFor(`http://127.0.0.1:${servicePort}/api/health`)
    await setupAdmin()

    preview = start('npm', ['run', 'preview', '--', '--port', String(frontendPort), '--strictPort'], {
      cwd: frontend,
      shell: process.platform === 'win32',
    })
    flushBackend.push(collect(preview, resolve(runtime, 'frontend.log')))
    await waitFor(`http://127.0.0.1:${frontendPort}/`)

    const playwrightArgs = ['playwright', 'test', '--config=playwright.acceptance.config.ts']
    if (only) playwrightArgs.push('-g', process.platform === 'win32' ? `"${only}"` : only)
    const testCode = await run('npx', playwrightArgs, {
      cwd: frontend,
      shell: process.platform === 'win32',
    })

    await run(python, ['acceptance_test/scripts/recompute_metrics.py',
      '--artifact-root', env.JIT_ARTIFACT_ROOT,
      '--output', resolve(records, 'metrics/recomputation.json')], { cwd: root })

    const docs = await capture(python, ['acceptance_test/scripts/verify_docs_commands.py',
      '--runtime', resolve(runtime, 'docs-check'),
      '--output', resolve(records, 'docs/docs-commands.json'),
      '--port', String(docsPort)], { cwd: root })
    const links = await capture(python, ['backend/scripts/check_docs_links.py'], { cwd: root })
    const openapi = await capture(python, ['backend/scripts/check_openapi_paths.py'], { cwd: root })
    const inventory = await capture(python, ['acceptance_test/scripts/inventory_deliverables.py',
      '--output', resolve(records, 'docs/deliverables-inventory.json')], { cwd: root })
    mkdirSync(resolve(records, 'docs'), { recursive: true })
    writeFileSync(resolve(records, 'docs/docs-links.json'), JSON.stringify({
      exitCode: links.code, stdout: links.stdout, stderr: links.stderr,
    }, null, 2) + '\n', 'utf8')
    writeFileSync(resolve(records, 'docs/openapi-paths.json'), JSON.stringify({
      exitCode: openapi.code, stdout: openapi.stdout, stderr: openapi.stderr,
    }, null, 2) + '\n', 'utf8')
    writeFileSync(resolve(records, 'docs/deliverables-inventory.log'), inventory.stdout + inventory.stderr, 'utf8')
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

    return testCode
  } finally {
    stop(preview)
    stop(backend)
    await delay(500)
    for (const flush of flushBackend) flush()
  }
}

main().then(code => {
  console.log(`验收运行结束，Playwright 退出码 ${code}`)
  process.exit(code)
}).catch(error => {
  console.error(error)
  process.exit(1)
})
