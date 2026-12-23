/**
 * PR 审查功能测试（使用项目自带的隔离持续审查预览服务与受控 GitHub 响应）。
 *
 * 启动 backend/tests/project_review_preview.py（临时目录、真实 Git 采集、真实模型推理、受控 GitHub 响应）
 * 与前端开发服务，执行 PR 只读预览与个人审查工作单草稿持久化用例，并把结果合并进 results/results.json。
 *
 * 一、本文件定位（给第一次接触本套件的同学）
 * - 属于「系统功能测试（FT）」的 PR 审查补充脚本，覆盖两条用例：
 *   FT-44 PR 列表同步与固定快照只读预览；FT-45 从只读预览创建个人审查工作单、保存笔记并刷新恢复。
 * - 两条用例都通过 Playwright 驱动本机 Microsoft Edge（msedge 无头通道），前端地址走独立端口 19011，
 *   后端为 project_review_preview.py 提供的预览服务（端口 19010、临时目录、不访问外部网络）。
 * - 运行结束后把条目合并进 system_test/functional/results/results.json 与 results.md
 *   （按用例编号去重替换，并重算 counts），因此通常先跑主套件 run_functional.mjs 再跑本脚本。
 *
 * 二、依赖与运行方式（以下命令均在仓库根目录执行）
 * - 依赖：Node.js（原生 fetch/child_process）、frontend/node_modules 中的 Playwright 1.64.0（channel: msedge）、
 *   后端虚拟环境 Python（运行 backend/tests/project_review_preview.py）。
 * - 运行：node system_test/functional/scripts/run_functional_pr.mjs
 * - 端口：后端 19010、前端 19011（与主套件 18900/18901 隔离，不冲突）
 */
import { spawn, spawnSync } from 'node:child_process'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '../../../frontend/node_modules/playwright/index.mjs'

// ---- 路径与端口常量：脚本位于 system_test/functional/scripts，向上两级定位仓库根目录 ----
const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url))
const FUNCTIONAL_DIR = resolve(SCRIPT_DIR, '..')
const ROOT = resolve(FUNCTIONAL_DIR, '..', '..')
const BACKEND = join(ROOT, 'backend')
const FRONTEND = join(ROOT, 'frontend')
const RESULTS_DIR = join(FUNCTIONAL_DIR, 'results')
const EVIDENCE_DIR = join(FUNCTIONAL_DIR, 'evidence')
const SHOTS_DIR = join(EVIDENCE_DIR, 'screenshots')
// PR 预览段使用独立端口，避免与主套件（18900/18901）互相干扰
const BACKEND_PORT = 19010
const FRONTEND_PORT = 19011
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`
const FRONTEND_URL = `http://127.0.0.1:${FRONTEND_PORT}`
const PASSWORD = 'Jit-Functional-Test-Pass-2026' // 一次性测试账户统一口令（非真实凭据）
const STAMP = Date.now().toString(36) // 本次运行时间戳，用于唯一用户名
let seq = 0 // 用户名自增序号

mkdirSync(SHOTS_DIR, { recursive: true })
mkdirSync(RESULTS_DIR, { recursive: true })

// ---- 通用小工具：休眠、断言、轮询等待、文本截断、截图 ----
const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms))
function check(condition, message) { if (!condition) throw new Error(message) }
async function until(fn, { timeout = 30000, interval = 250, label = '条件' } = {}) {
  const start = Date.now(); let last
  while (Date.now() - start < timeout) {
    try { const value = await fn(); if (value) return value; last = new Error('条件不满足') } catch (error) { last = error }
    await sleep(interval)
  }
  throw new Error(`等待超时（${label}）：${last?.message ?? '条件不满足'}`)
}
function snippet(value, max = 300) {
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return text.length > max ? text.slice(0, max) + '…' : text
}
// 全页截屏到 evidence/screenshots 并返回相对证据路径
async function screenshot(page, name) {
  await page.screenshot({ path: join(SHOTS_DIR, name), fullPage: true })
  return `evidence/screenshots/${name}`
}

// ---- 子进程托管与停服清理（Windows 下用 taskkill /T /F 结束进程树） ----
const children = []
function killTree(pid) {
  if (!pid) return
  try { spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { stdio: 'ignore' }) } catch { /* ignore */ }
}
function stopChildren() { for (const child of children.splice(0)) { try { if (child.pid) killTree(child.pid) } catch { /* ignore */ } } }
// 轮询 HTTP 地址直到返回 2xx 或超时抛错，用于等待隔离后端/前端启动完成
function waitOk(url, timeoutMs, label) {
  return new Promise((resolvePromise, reject) => {
    const started = Date.now()
    const timer = setInterval(async () => {
      try {
        const response = await fetch(url)
        if (response.ok) { clearInterval(timer); resolvePromise(); return }
      } catch { /* retry */ }
      if (Date.now() - started > timeoutMs) { clearInterval(timer); reject(new Error(`等待 ${label} 超时：${url}`)) }
    }, 500)
  })
}

// 启动隔离持续审查预览后端（临时目录+真实 Git 夹具+真实模型推理+受控 GitHub 响应）
// 与前端开发服务（npm run dev，JIT_API_PROXY_TARGET 指向上面的后端）
async function startPreview() {
  const backend = spawn(
    join(BACKEND, '.venv', 'Scripts', 'python.exe'),
    ['tests/project_review_preview.py', '--port', String(BACKEND_PORT)],
    {
      cwd: BACKEND,
      env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8', PYTHONPATH: BACKEND },
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  )
  let backendLog = ''
  backend.stdout.on('data', chunk => { backendLog += chunk.toString('utf8') })
  backend.stderr.on('data', chunk => { backendLog += chunk.toString('utf8') })
  children.push(backend)
  await waitOk(`${BACKEND_URL}/__test/context`, 240000, '持续审查预览服务')

  const frontend = spawn('npm run dev', {
    cwd: FRONTEND,
    shell: true,
    env: { ...process.env, JIT_FRONTEND_PORT: String(FRONTEND_PORT), JIT_API_PROXY_TARGET: BACKEND_URL },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  frontend.stdout.on('data', () => {})
  frontend.stderr.on('data', () => {})
  children.push(frontend)
  await waitOk(`${FRONTEND_URL}/`, 120000, '预览前端')
}

// 生成唯一一次性用户名（ftpr + 标签 + 时间戳 + 序号，小写）
function uniqueUser(tag) { seq += 1; return `ftpr${tag}${STAMP}${seq}`.toLowerCase() }
// 通过页面请求上下文注册一次性用户，期望 201 并返回用户名
async function register(page, tag) {
  const username = uniqueUser(tag)
  const response = await page.request.post('/api/user/register', { data: { username, password: PASSWORD } })
  check(response.status() === 201, `注册 PR 测试用户失败：${response.status()} ${await response.text()}`)
  return username
}

// 打开 PR 审查预览流程的公共 UI 步骤：
// 读取隔离服务上下文（repositoryId）→ 打开项目 PR 页 → 点击「刷新/同步 PR 列表」→
// 等待 PR #1「修正审查示例」出现 → 点击该行的「查看 PR/继续审查」→ 等待「只读预览」标识可见
async function openPrPreview(page) {
  const context = await fetch(`${BACKEND_URL}/__test/context`).then(response => response.json())
  await page.goto(`/#/projects/${context.repositoryId}/prs`)
  await until(async () => {
    const refresh = page.getByRole('button', { name: /刷新 PR 列表|同步 PR 列表/ })
    if (await refresh.count()) { await refresh.first().click(); return true }
    return false
  }, { timeout: 30000, interval: 300, label: 'PR 列表同步入口' })
  await page.getByRole('heading', { name: /#1 修正审查示例/ }).first().waitFor({ state: 'visible', timeout: 45000 })
  const row = page.getByRole('article').filter({ has: page.getByRole('heading', { name: /#1 修正审查示例/ }) })
  const viewButton = row.getByRole('button', { name: /^(查看 PR|继续审查)$/ })
  await viewButton.waitFor({ state: 'visible', timeout: 15000 })
  await viewButton.click()
  await page.getByText('只读预览', { exact: true }).waitFor({ state: 'visible', timeout: 30000 })
  return context
}

// 在个人审查工作单中找到「个人笔记」输入框：
// 若当前显示提交风险排序区则先点击「调整审查示例」行；若笔记不可见则点击「规则与问题」打开「问题草稿」标签
async function ensureNoteField(page) {
  const commits = page.getByRole('region', { name: 'PR 提交风险排序' })
  const code = page.getByRole('region', { name: '源码阅读区' })
  await commits.or(code).first().waitFor({ state: 'visible', timeout: 30000 })
  if (await commits.isVisible().catch(() => false)) {
    const row = commits.getByRole('row').filter({ hasText: '调整审查示例' }).first()
    if (await row.count()) await row.click()
  }
  let note = page.getByLabel('个人笔记', { exact: true })
  if (!(await note.isVisible().catch(() => false))) {
    const ruleButton = page.getByRole('button', { name: '规则与问题' })
    if (await ruleButton.count()) await ruleButton.first().click()
    const tab = page.getByRole('tab', { name: '问题草稿' })
    if (await tab.count()) await tab.click()
  }
  note = page.getByLabel('个人笔记', { exact: true })
  await note.waitFor({ state: 'visible', timeout: 15000 })
  return note
}

async function main() {
  let browser
  const entries = []
  try {
    console.log('[setup] 启动持续审查预览后端与前端…')
    const startedAt = new Date().toISOString()
    await startPreview()
    browser = await chromium.launch({ channel: 'msedge', headless: process.env.HEADED !== '1', slowMo: process.env.HEADED === '1' ? 250 : 0 })
    console.log('[setup] 预览服务就绪')

    // FT-44：PR 列表同步 + 只读预览
    // FT-44（功能点测试 / 正常型，正向）：PR 列表同步与固定快照只读预览
    // 目的：PR 列表能同步出受控 PR #1「修正审查示例」；点击查看后进入只读预览，显示「只读预览」标识与模型风险摘要。
    // 步骤：注册一次性普通用户 → 打开项目 PR 页并刷新列表 → 点击 PR #1 查看 → 核对标识与风险摘要并截图。
    // 断言：只读预览标识可见；PR 标题可见；[data-testid="pr-risk-line"] 文本非空。
    {
      const t0 = Date.now()
      let outcome
      const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
      const page = await context.newPage()
      try {
        await register(page, 'preview')
        await openPrPreview(page)
        const riskLine = page.locator('[data-testid="pr-risk-line"]')
        await riskLine.waitFor({ state: 'visible', timeout: 30000 })
        const heading = (await page.getByRole('heading', { name: /修正审查示例/ }).first().innerText()).trim()
        const riskText = (await riskLine.innerText()).replace(/\s+/g, ' ').trim()
        const previewBadge = await page.getByText('只读预览', { exact: true }).first().isVisible()
        const shot = await screenshot(page, 'pr-preview-1440.png')
        check(previewBadge, '只读预览标识不可见')
        check(riskText.length > 0, 'PR 只读预览缺少模型风险摘要')
        outcome = {
          status: 'Passed',
          actual: `PR 列表同步后显示标题「${heading}」；进入只读预览后可见「只读预览」标识与风险摘要「${riskText.slice(0, 80)}」；URL hash 为 ${new URL(page.url()).hash.split('?')[0]}。`,
          evidence: [shot],
        }
      } catch (error) {
        outcome = { status: 'Failed', actual: `执行失败：${error.message}` }
      } finally { await context.close() }
      entries.push({
        id: 'FT-44', reqId: 'PPR-01/PPR-03/PPR-05/PPR-08', type: '功能点测试', name: 'PR 列表同步与固定快照只读预览',
        precondition: '持续审查预览服务提供受控公开 GitHub PR 响应、真实 Git 提交与真实模型推理；普通用户已登录。',
        input: '项目 PR 审查页；PR #1「修正审查示例 · 版本 25」。',
        steps: '打开项目 PR 审查页；刷新 PR 列表；点击 PR #1 的查看 PR；核对只读预览标识与风险摘要。',
        expected: 'PR 列表显示 PR #1；点击后进入只读预览，显示「只读预览」标识，并展示模型风险摘要。',
        ...outcome, durationMs: Date.now() - t0,
      })
      console.log(`[${outcome.status}] FT-44 PR 列表同步与固定快照只读预览 (${Date.now() - t0}ms)`)
      if (outcome.status !== 'Passed') console.log('   ' + outcome.actual)
    }

    // FT-45：创建个人审查工作单、填写个人笔记、刷新恢复
    // FT-45（业务流测试 / 正常型，正向）：从只读预览创建个人审查工作单、填写个人笔记、刷新恢复
    // 目的：在只读预览页点击「创建审查工作单」进入个人工作单，填写个人笔记后触发保存，刷新页面后笔记仍属于当前账户且不丢失。
    // 步骤：注册新用户 → 打开 PR #1 只读预览 → 点击创建审查工作单 → 在个人笔记输入固定文本 → 等待保存 → 刷新并回读输入框。
    // 断言：创建后标题可见；笔记输入后出现「草稿已保存」或输入内容仍在；刷新后个人笔记 inputValue 严格等于原文。
    {
      const t0 = Date.now()
      let outcome
      const context = await browser.newContext({ baseURL: FRONTEND_URL, viewport: { width: 1440, height: 900 } })
      const page = await context.newPage()
      try {
        const username = await register(page, 'work')
        await openPrPreview(page)
        // Act：创建个人工作单并定位「个人笔记」输入框，填入文本后等待保存状态
        await page.getByRole('button', { name: '创建审查工作单', exact: true }).click()
        await page.getByRole('heading', { name: /修正审查示例/ }).first().waitFor({ state: 'visible', timeout: 30000 })
        const noteField = await ensureNoteField(page)
        const noteText = '功能测试个人笔记：刷新后应保留，只属于当前账户。'
        await noteField.fill(noteText)
        await until(async () => {
          const body = await page.locator('body').innerText()
          return body.includes('草稿已保存') || body.includes('功能测试个人笔记')
        }, { timeout: 15000, label: '草稿保存状态' })
        await sleep(1200)
        // Assert：刷新页面后重新定位个人笔记输入框，其值应与输入文本完全一致
        await page.reload()
        await page.getByRole('heading', { name: /修正审查示例/ }).first().waitFor({ state: 'visible', timeout: 30000 })
        const afterReload = await ensureNoteField(page)
        const value = await afterReload.inputValue()
        check(value === noteText, `刷新后个人笔记不一致：实际「${value}」`)
        const shot = await screenshot(page, 'pr-workbench-1440.png')
        const savedState = (await page.locator('body').innerText()).includes('草稿已保存') ? '页面显示「草稿已保存」' : '页面保留已保存草稿'
        outcome = {
          status: 'Passed',
          actual: `用户 ${username} 从只读预览点击「创建审查工作单」进入个人工作单（${new URL(page.url()).hash.split('?')[0]}）；输入个人笔记后${savedState}；刷新页面后「个人笔记」仍为「${value}」，未丢失。`,
          evidence: [shot],
        }
      } catch (error) {
        outcome = { status: 'Failed', actual: `执行失败：${error.message}` }
      } finally { await context.close() }
      entries.push({
        id: 'FT-45', reqId: 'PRW-01/PRW-02/PRW-08/PRR-05', type: '业务流测试', name: '从只读预览创建个人审查工作单、保存笔记并刷新恢复',
        precondition: '持续审查预览服务可用；普通用户已登录；PR #1 尚无个人工作单。',
        input: 'PR #1 只读预览；个人笔记文本「功能测试个人笔记：刷新后应保留，只属于当前账户。」。',
        steps: '打开 PR #1 只读预览；点击创建审查工作单；在个人工作单填写个人笔记；等待保存后刷新页面；核对笔记值。',
        expected: '点击创建后进入个人工作单地址；个人笔记内容保存到服务端；刷新后同一账户的个人笔记仍为输入内容。',
        ...outcome, durationMs: Date.now() - t0,
      })
      console.log(`[${outcome.status}] FT-45 从只读预览创建工作单并刷新恢复 (${Date.now() - t0}ms)`)
      if (outcome.status !== 'Passed') console.log('   ' + outcome.actual)
    }

    // 合并进主功能测试结果：读取主套件生成的 results.json，按用例编号去重替换 FT-44/FT-45，
    // 重算总数/通过/失败与按类型统计，并回写 results.json 与 Markdown 表格 results.md
    const resultsPath = join(RESULTS_DIR, 'results.json')
    const summary = JSON.parse(readFileSync(resultsPath, 'utf-8'))
    summary.results = [...summary.results.filter(item => !entries.some(entry => entry.id === item.id)), ...entries]
    summary.preview = { startedAt, finishedAt: new Date().toISOString(), backend: BACKEND_URL, frontend: FRONTEND_URL }
    const results = summary.results
    summary.counts = {
      total: results.length,
      passed: results.filter(item => item.status === 'Passed').length,
      failed: results.filter(item => item.status === 'Failed').length,
      byType: Object.fromEntries([...new Set(results.map(item => item.type))].map(type => {
        const group = results.filter(item => item.type === type)
        return [type, { total: group.length, passed: group.filter(item => item.status === 'Passed').length, failed: group.filter(item => item.status === 'Failed').length }]
      })),
    }
    writeFileSync(resultsPath, JSON.stringify(summary, null, 2) + '\n', 'utf-8')
    const lines = ['# 功能测试执行结果', '', `生成时间：${summary.finishedAt}`, '', '| 用例 | 类型 | 需求 | 名称 | 结果 | 耗时(ms) |', '|---|---|---|---|---|---|']
    for (const row of results) lines.push(`| ${row.id} | ${row.type} | ${row.reqId} | ${row.name} | ${row.status} | ${row.durationMs} |`)
    lines.push('', `合计 ${summary.counts.total} 条：通过 ${summary.counts.passed} 条，失败 ${summary.counts.failed} 条。`)
    writeFileSync(join(RESULTS_DIR, 'results.md'), lines.join('\n') + '\n', 'utf-8')
    console.log(`[done] 合并后共 ${summary.counts.total} 条，通过 ${summary.counts.passed}，失败 ${summary.counts.failed}`)
  } finally {
    // 无论成功失败：关闭浏览器并结束本脚本启动的预览服务与前端子进程
    try { if (browser) await browser.close() } catch { /* ignore */ }
    stopChildren()
  }
}

// 收到 Ctrl+C / 终止信号时先清理子进程再退出（130/143 为 POSIX 约定的中断/终止退出码）
process.on('SIGINT', () => { stopChildren(); process.exit(130) })
process.on('SIGTERM', () => { stopChildren(); process.exit(143) })

main().catch(error => { console.error(error); stopChildren(); process.exit(1) })
