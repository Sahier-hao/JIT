/**
 * 功能测试补充套件（持续审查预览隔离服务段）：FS-09 ~ FS-13。
 *
 * 启动 backend/tests/project_review_preview.py 的临时目录、真实 Git 采集与真实模型推理，
 * 受控 GitHub 响应；AI 建议链路使用该测试服务提供的本地 MockTransport（不访问真实 DeepSeek）。
 * 独立端口 19130 / 19131；[AI生成] 本文件与配套断言需人工复核。
 */
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'
import {
  BACKEND, FAKE_DEEPSEEK_KEY, FRONTEND, PASSWORD, PYTHON, RUN_DIR, SHOTS_DIR, STAMP,
  GET, POST, PUT, check, ensureAdmin, ensureDir, errorText, http, launchBrowser, makeApi,
  newPage, publicMeta, randomSecret, registerUser, resetDir, runCase, screenshot,
  selectDefinitions, sleep, snippet, spawnTracked, stopChildren, until, waitForHttp, writeResults,
} from './supplement_lib.mjs'

const BACKEND_PORT = 19130
const FRONTEND_PORT = 19131
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`
const FRONTEND_URL = `http://127.0.0.1:${FRONTEND_PORT}`
const RUN_ROOT = join(RUN_DIR, 'preview')
const JAVA_PATH = 'src/main/java/demo/ReviewHandler.java'
const JAVA_FILE = 'ReviewHandler.java'
const JAVA_SNIPPET = '空 catch 块忽略了异常，失败不会留下可核对记录。'

async function startPreviewServer(children, parentDir) {
  ensureDir(join(RUN_ROOT, 'logs'))
  ensureDir(parentDir)
  const backendLog = join(RUN_ROOT, 'logs', 'backend.log')
  const frontendLog = join(RUN_ROOT, 'logs', 'frontend.log')
  spawnTracked(children, {
    command: PYTHON,
    args: [
      join(BACKEND, 'tests', 'project_review_preview.py'),
      '--port', String(BACKEND_PORT),
      '--parent', parentDir,
    ],
    cwd: BACKEND,
    env: {
      ...process.env,
      PYTHONUTF8: '1',
      PYTHONIOENCODING: 'utf-8',
      JIT_FRONTEND_PORT: String(FRONTEND_PORT),
      JIT_SECRET_KEY: randomSecret(),
      PYTHONPATH: [BACKEND, process.env.PYTHONPATH].filter(Boolean).join(delimiter),
    },
    logFile: backendLog,
  })
  await waitForHttp(`${BACKEND_URL}/__test/context`, 240000, '持续审查预览后端', backendLog)
  const contextRes = await fetch(`${BACKEND_URL}/__test/context`)
  check(contextRes.ok, `读取预览上下文失败：HTTP ${contextRes.status}`)
  const preview = await contextRes.json()
  const seeded = await fetch(`${BACKEND_URL}/__test/seed-deepseek`, { method: 'POST' })
  check(seeded.ok, `注入受控 DeepSeek 响应失败：HTTP ${seeded.status}`)

  spawnTracked(children, {
    command: 'npm run dev',
    args: [],
    cwd: FRONTEND,
    env: { ...process.env, JIT_FRONTEND_PORT: String(FRONTEND_PORT), JIT_API_PROXY_TARGET: BACKEND_URL },
    logFile: frontendLog,
    shell: true,
  })
  await waitForHttp(`${FRONTEND_URL}/`, 120000, '预览前端', frontendLog)
  return { preview, backendLog, frontendLog }
}

function expectError(response, status, code, label) {
  check(response.status === status, `${label}：期望 HTTP ${status}，实际 ${response.status} ${errorText(response.body)}`)
  check(response.body?.error?.code === code,
    `${label}：期望错误码 ${code}，实际 ${response.body?.error?.code ?? '无'} ${snippet(response.body)}`)
}

function collectSources(value, found = []) {
  if (Array.isArray(value)) {
    for (const item of value) collectSources(item, found)
  } else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (key === 'source' && typeof item === 'string') found.push(item)
      else collectSources(item, found)
    }
  }
  return found
}

async function openPreview(browser, username, password) {
  const { context, page } = await newPage(browser, FRONTEND_URL)
  const registered = await http(context.request, 'POST', '/api/user/register', {
    data: { username, password },
  })
  check(registered.status === 201, `注册预览测试账户失败：${registered.status} ${errorText(registered.body)}`)
  await page.goto(`${FRONTEND_URL}/#/reviews/preview/project/3`)
  await page.getByRole('heading', { name: /Java 规则与模板建议/ }).waitFor({ state: 'visible', timeout: 40000 })
  await page.getByRole('row', { name: /调整审查示例 25/ }).click()
  await page.getByRole('region', { name: '源码阅读区' }).waitFor({ state: 'visible', timeout: 30000 })
  return { context, page }
}

async function checkJavaRules(page) {
  await page.getByRole('button', { name: '检查文件', exact: true }).click()
  await page.getByText(/处规则命中/).waitFor({ state: 'visible', timeout: 30000 })
  const panel = page.getByRole('region', { name: '可疑行与修复建议' })
  await panel.getByRole('button', { name: /定位目标第 \d+ 行/ }).first().click()
  await panel.getByRole('button', { name: 'AI 修复建议', exact: true }).click()
  const aiPanel = page.getByRole('region', { name: 'AI 修复建议' })
  await aiPanel.waitFor({ state: 'visible', timeout: 20000 })
  return aiPanel
}

async function openProfileDeepSeek(page, username) {
  await page.getByTitle(username).click()
  await page.getByRole('menuitem', { name: '个人中心' }).click()
  const profile = page.getByRole('dialog')
  await profile.getByRole('heading', { name: '个人中心' }).waitFor({ state: 'visible', timeout: 15000 })
  await profile.getByRole('tab', { name: 'DeepSeek' }).click()
  return profile
}

function runCliPrReport(bundlePath, outputPath, format = 'json') {
  const result = spawnSync(PYTHON, [
    '-m', 'jit_baseline.cli', 'pr-check-report',
    '--bundle', bundlePath, '--output', outputPath, '--format', format,
  ], {
    cwd: BACKEND,
    env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
    encoding: 'utf8',
    timeout: 60000,
  })
  return { status: result.status, stdout: result.stdout || '', stderr: result.stderr || '' }
}

const DEFINITIONS = [
  {
    id: 'FS-09',
    reqId: 'AWW-01 / AWW-04 / AWW-10',
    type: '功能点测试',
    name: '管理员多项目实验报告只读核查与模型详情收益证据',
    nature: '正常',
    reverse: false,
    focus: false,
    precondition: '持续审查预览隔离服务已启动；存在真实多项目实验报告与基线模型收益报告；管理员会话可用。',
    input: '未登录访问管理报告接口；管理员打开多项目实验列表、报告详情与基线模型详情。',
    steps: '匿名读取管理报告接口；管理员登录后读取报告列表与详情字段；浏览器打开实验列表并进入报告详情，核对只读声明并按地址刷新；打开模型详情核对审查收益与模型身份。',
    expected: '匿名访问返回 401 AUTH_REQUIRED；管理员列表与详情返回真实报告标识、版本与边界字段；页面显示“只读报告；宏平均不是全局最佳模型，不改变默认模型”，刷新后保持同一报告；模型详情可读取收益报告并展示“审查收益”与模型指标身份。',
    automation: 'system_test/functional_supplement/scripts/run_preview.mjs',
    async run(ctx) {
      const anon = await makeApi(BACKEND_URL)
      const { context, page } = await newPage(ctx.browser, FRONTEND_URL)
      try {
        const denied = await GET(anon, '/api/admin/multi-project-reports')
        expectError(denied, 401, 'AUTH_REQUIRED', '匿名读取多项目实验报告')
        await ensureAdmin(context.request)
        const list = await http(context.request, 'GET', '/api/admin/multi-project-reports')
        check(list.status === 200, `管理员读取多项目实验列表失败：${list.status} ${errorText(list.body)}`)
        const reports = list.body.reports || []
        check(reports.length > 0, '预览环境没有多项目实验报告')
        const report = reports.find(item => item.status === 'complete') || reports[0]
        const detail = await http(context.request, 'GET', `/api/admin/multi-project-reports/${encodeURIComponent(report.reportId)}`)
        check(detail.status === 200, `读取多项目报告详情失败：${detail.status} ${errorText(detail.body)}`)
        check(detail.body.reportId === report.reportId, '报告详情标识与列表不一致')
        check(detail.body.report?.kind === 'multi-project-training-report', '报告类型不是 multi-project-training-report')
        check(detail.body.report?.boundary?.defaultModelChanged === false, '报告边界应声明未改变默认模型')
        check(detail.body.report?.boundary?.bestMethodDeclared === false, '报告边界应声明未宣布最佳方法')

        await page.goto(`${FRONTEND_URL}/#/admin/experiments`)
        await page.getByRole('heading', { name: '多项目实验', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        await page.getByRole('button', { name: '查看', exact: true }).first().waitFor({ state: 'visible', timeout: 30000 })
        await page.getByRole('button', { name: '查看', exact: true }).first().click()
        await page.waitForURL(/#\/admin\/experiments\/[^/?]+/, { timeout: 15000 })
        await page.getByRole('heading', { name: '多项目实验报告', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        const readonlyText = '只读报告；宏平均不是全局最佳模型，不改变默认模型。融合权重只用各目标项目的验证段选择。'
        await page.getByText(readonlyText).waitFor({ state: 'visible', timeout: 15000 })
        const reportUrl = page.url()
        const bodyText = (await page.locator('main').innerText()).replace(/\s+/g, ' ')
        check(bodyText.includes(report.source), `报告详情未显示来源 ${report.source}`)
        if ((detail.body.report.failures || []).length === 0) {
          await page.getByText('报告没有失败记录。', { exact: true }).waitFor({ state: 'visible', timeout: 15000 })
        }
        const shot = await screenshot(page, 'admin-multi-project-report-1440.png')
        await page.reload()
        await page.getByRole('heading', { name: '多项目实验报告', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        await page.getByText(readonlyText).waitFor({ state: 'visible', timeout: 15000 })
        check(page.url() === reportUrl, '刷新后报告地址发生变化')

        const benefit = await http(context.request, 'GET', `/api/v1/models/${encodeURIComponent(ctx.preview.modelId)}/benefit`)
        check(benefit.status === 200 && benefit.body.available === true,
          `模型收益报告不可用：${benefit.status} ${snippet(benefit.body)}`)
        await page.goto(`${FRONTEND_URL}/#/admin/models/${encodeURIComponent(ctx.preview.modelId)}`)
        await page.getByRole('heading', { name: '审查收益', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        await page.getByRole('rowheader', { name: '模型分数', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        const modelText = (await page.locator('main').innerText()).replace(/\s+/g, ' ')
        check(modelText.includes(ctx.preview.modelId), '模型详情未显示模型标识')
        const shotModel = await screenshot(page, 'admin-model-detail-1440.png')
        return {
          actual: `匿名访问管理报告接口 401 AUTH_REQUIRED；管理员读取报告 ${report.reportId.slice(0, 12)}…（${report.methodCount} 种方法、${report.protocolCount} 种口径、${report.projectCount} 个项目）与只读边界字段；页面显示只读声明并在刷新后保持同一地址；模型详情展示“审查收益”与“模型分数”表及模型标识。`,
          evidence: [shot, shotModel],
        }
      } finally {
        await context.close()
        await anon.dispose()
      }
    },
  },
  {
    id: 'FS-10',
    reqId: 'AIRS-01 / AIRS-02 / AIRS-03 / AIRS-06',
    type: '异常处理及容错性测试',
    name: 'DeepSeek 未接入拒绝、密钥格式边界、脱敏保存与跨账户隔离',
    nature: '异常',
    reverse: true,
    focus: true,
    precondition: '持续审查预览隔离服务已启动并注入本地 MockTransport；未配置真实 DeepSeek；普通用户已注册。',
    input: '未接入密钥时的 PR 预览 AI 修复建议入口与生成请求；过短密钥、未知模型、附带自定义地址的保存请求；合法固定假密钥；另一账户与管理员读取密钥状态；服务日志。',
    steps: '打开 Java 规则预览并打开 AI 修复建议，核对未接入提示与入口；提交未接入生成请求并核对拒绝与空记录；提交非法密钥配置请求；在个人中心保存固定假密钥并核对脱敏文案；读取接口状态与另一账户视图；核对响应和服务日志不含明文密钥。',
    expected: '未接入时页面提示去个人中心接入，服务端返回 409 DEEPSEEK_KEY_REQUIRED 且不创建请求；短密钥、未知模型与自定义地址返回 422 INPUT_INVALID；保存后仅返回“已接入 · sk-…末 4 位 · deepseek-chat”等脱敏状态且固定 baseUrl，响应与日志不含明文密钥或密文；其他账户状态独立为未接入，管理员无法读取用户密钥状态。',
    automation: 'system_test/functional_supplement/scripts/run_preview.mjs',
    async run(ctx) {
      const username = `fsuppaikey${STAMP}`
      const { context, page } = await openPreview(ctx.browser, username, PASSWORD)
      const userApi = await makeApi(BACKEND_URL)
      const other = await makeApi(BACKEND_URL)
      const admin = await makeApi(BACKEND_URL)
      try {
        await page.getByRole('button', { name: 'AI 修复建议', exact: true }).first().click()
        const aiPanel = page.getByRole('region', { name: 'AI 修复建议' })
        await aiPanel.waitFor({ state: 'visible', timeout: 20000 })
        await aiPanel.getByText('请先在个人中心接入自己的 DeepSeek API Key', { exact: true }).waitFor({ state: 'visible', timeout: 20000 })
        await aiPanel.getByRole('button', { name: '去个人中心接入', exact: true }).waitFor({ state: 'visible' })
        const shotNoKey = await screenshot(page, 'ai-no-key-1440.png', { fullPage: false })

        const login = await POST(userApi, '/api/user/login', { username, password: PASSWORD })
        check(login.status === 200, `登录密钥测试账户失败：${login.status} ${errorText(login.body)}`)
        const status0 = await GET(userApi, '/api/v1/user/deepseek')
        check(status0.status === 200 && status0.body.configured === false && status0.body.baseUrl === 'https://api.deepseek.com',
          `初始 DeepSeek 状态异常：${snippet(status0.body)}`)
        const noKeyRequest = await POST(userApi, '/api/v1/user/ai-review-requests', {
          snapshotId: ctx.preview.javaSnapshotId,
          path: JAVA_PATH, side: 'head', startLine: 14, endLine: 14,
        })
        expectError(noKeyRequest, 409, 'DEEPSEEK_KEY_REQUIRED', '未接入密钥生成 AI 建议')
        const noKeyList = await GET(userApi, `/api/v1/user/ai-review-requests?snapshotId=${encodeURIComponent(ctx.preview.javaSnapshotId)}&path=${encodeURIComponent(JAVA_PATH)}`)
        check(noKeyList.status === 200 && (noKeyList.body.requests || []).length === 0, '未接入密钥被拒后不应存在 AI 请求')

        const invalidKeys = [
          ['short', { apiKey: 'short', model: 'deepseek-chat' }],
          ['unknown-model', { apiKey: FAKE_DEEPSEEK_KEY, model: 'deepseek-unknown' }],
          ['custom-base-url', { apiKey: FAKE_DEEPSEEK_KEY, model: 'deepseek-chat', baseUrl: 'https://example.invalid' }],
        ]
        for (const [label, payload] of invalidKeys) {
          const response = await PUT(userApi, '/api/v1/user/deepseek', payload)
          expectError(response, 422, 'INPUT_INVALID', `非法 DeepSeek 配置 ${label}`)
        }
        const stillUnset = await GET(userApi, '/api/v1/user/deepseek')
        check(stillUnset.body.configured === false, '非法配置请求不应保存密钥')

        await aiPanel.getByRole('button', { name: '去个人中心接入', exact: true }).click()
        const profile = page.getByRole('dialog')
        await profile.getByRole('heading', { name: '个人中心' }).waitFor({ state: 'visible', timeout: 15000 })
        await profile.getByRole('tab', { name: 'DeepSeek' }).click()
        await profile.getByLabel('DeepSeek API Key').fill(FAKE_DEEPSEEK_KEY)
        await profile.getByRole('button', { name: '保存密钥', exact: true }).click()
        await profile.getByText(/已接入 · sk-…4321 · deepseek-chat/).waitFor({ state: 'visible', timeout: 20000 })
        const dialogText = await profile.innerText()
        check(!dialogText.includes(FAKE_DEEPSEEK_KEY), '个人中心界面不应包含 API Key 明文')
        const shotMasked = await screenshot(page, 'deepseek-key-masked-1440.png', { fullPage: false })
        await profile.getByRole('button', { name: '关闭' }).click()

        const saved = await GET(userApi, '/api/v1/user/deepseek')
        check(saved.status === 200 && saved.body.configured === true && saved.body.needsReentry === false,
          `保存后状态异常：${snippet(saved.body)}`)
        check(saved.body.maskedKey?.endsWith('4321') && saved.body.model === 'deepseek-chat',
          `脱敏状态或模型异常：${snippet(saved.body)}`)
        check(saved.body.baseUrl === 'https://api.deepseek.com', `固定 baseUrl 异常：${saved.body.baseUrl}`)
        check(!saved.text.includes(FAKE_DEEPSEEK_KEY), '状态接口响应不应包含密钥明文')
        check(!/ciphertext/i.test(saved.text), '状态接口响应不应包含密文')

        await registerUser(other, 'aiother')
        const otherStatus = await GET(other, '/api/v1/user/deepseek')
        check(otherStatus.status === 200 && otherStatus.body.configured === false, '另一账户不应看到该用户密钥状态')
        const otherList = await GET(other, `/api/v1/user/ai-review-requests?snapshotId=${encodeURIComponent(ctx.preview.javaSnapshotId)}&path=${encodeURIComponent(JAVA_PATH)}`)
        check(otherList.status === 200 && (otherList.body.requests || []).length === 0, '另一账户不应看到该用户 AI 请求')

        const adminAg = await ensureAdmin(admin)
        check(adminAg, '管理员初始化失败')
        const adminStatus = await GET(admin, '/api/v1/user/deepseek')
        expectError(adminStatus, 401, 'AUTH_REQUIRED', '管理员读取用户密钥状态')

        await sleep(300)
        const logText = ctx.backendLog()
        check(!logText.includes(FAKE_DEEPSEEK_KEY), '服务日志不应包含 DeepSeek API Key 明文')
        return {
          actual: `未接入时页面提示“请先在个人中心接入自己的 DeepSeek API Key”，生成请求 409 DEEPSEEK_KEY_REQUIRED 且请求列表为 0；短密钥、未知模型、附带 baseUrl 均 422 INPUT_INVALID；个人中心保存后仅显示“已接入 · sk-…4321 · deepseek-chat”，接口 configured=true、baseUrl 固定且无明文/密文字段；另一账户为未接入，管理员访问用户密钥接口 401；响应与日志均未检出明文密钥。`,
          evidence: [shotNoKey, shotMasked],
        }
      } finally {
        await context.close()
        await userApi.dispose()
        await other.dispose()
        await admin.dispose()
      }
    },
  },
  {
    id: 'FS-11',
    reqId: 'AIRS-03 / AIRS-04 / AIRS-05 / RSG-01',
    type: '业务流测试',
    name: 'AI 修复建议生成、刷新复用、删除密钥保留与建议来源隔离',
    nature: '正常',
    reverse: false,
    focus: true,
    precondition: '持续审查预览隔离服务已启动并注入本地 MockTransport；普通用户已注册且已接入固定假 DeepSeek 密钥；Java 规则样本可用。',
    input: 'PR #3 Java 规则命中的第一处可疑行；MockTransport 固定返回一条中风险建议；刷新页面；个人中心删除密钥；提交级模板建议接口。',
    steps: '保存固定假密钥后打开预览并检查 Java 文件；定位规则命中行并打开 AI 修复建议；确认公开片段提示后生成建议；读取接口记录核对来源/模型/模板/用量与行号；刷新页面重开面板核对建议保留且未新增请求；删除密钥并核对状态未接入但已保存建议仍可查看；读取提交级 review-suggestions 接口核对无 llm 来源。',
    expected: '生成前显示“将把以上公开代码片段发送到 DeepSeek”；生成成功并显示“AI 生成 · DeepSeek · deepseek-chat · 未验证”与固定建议文本；记录 source=llm、verified=false、templateVersion=fix-suggest-v1、usage.totalTokens=200、suggestion 行号在目标范围内；刷新后已保存建议可读且请求仍为 1 条；删除密钥后接入状态为未接入而建议仍可读；提交级建议接口仅返回 rule/template 来源，不混入 llm。',
    automation: 'system_test/functional_supplement/scripts/run_preview.mjs',
    async run(ctx) {
      const username = `fsuppai${STAMP}`
      const { context, page } = await openPreview(ctx.browser, username, PASSWORD)
      try {
        const keySaved = await http(context.request, 'PUT', '/api/v1/user/deepseek', {
          data: { apiKey: FAKE_DEEPSEEK_KEY, model: 'deepseek-chat' },
        })
        check(keySaved.status === 200 && keySaved.body.configured === true, `保存假密钥失败：${keySaved.status} ${errorText(keySaved.body)}`)

        await checkJavaRules(page)
        const aiPanel = page.getByRole('region', { name: 'AI 修复建议' })
        await aiPanel.getByText('将把以上公开代码片段发送到 DeepSeek', { exact: true }).waitFor({ state: 'visible', timeout: 20000 })
        const generate = aiPanel.getByRole('button', { name: '生成建议', exact: true })
        await generate.waitFor({ state: 'visible', timeout: 15000 })
        await generate.click()
        await aiPanel.getByText('AI 生成 · DeepSeek · deepseek-chat · 未验证', { exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        await aiPanel.getByText(JAVA_SNIPPET, { exact: true }).waitFor({ state: 'visible', timeout: 20000 })
        const shot = await screenshot(page, 'ai-suggestion-1440.png', { fullPage: false })

        const listPath = `/api/v1/user/ai-review-requests?snapshotId=${encodeURIComponent(ctx.preview.javaSnapshotId)}&path=${encodeURIComponent(JAVA_PATH)}`
        const listed = await http(context.request, 'GET', listPath)
        check(listed.status === 200 && listed.body.requests?.length === 1,
          `AI 请求记录数应为 1：${listed.status} ${snippet(listed.body)}`)
        const record = listed.body.requests[0]
        check(record.status === 'completed' && record.source === 'llm' && record.verified === false,
          `AI 请求状态/来源异常：${snippet(record)}`)
        check(record.label === 'AI 生成 · DeepSeek · deepseek-chat · 未验证', `建议标签异常：${record.label}`)
        check(record.templateVersion === 'fix-suggest-v1', `模板版本异常：${record.templateVersion}`)
        check(/^[0-9a-f]{64}$/.test(record.promptSha256 || '') && /^[0-9a-f]{64}$/.test(record.responseSha256 || ''),
          'AI 请求缺少有效 prompt/response 哈希')
        check(record.usage?.totalTokens === 200, `token 用量异常：${snippet(record.usage)}`)
        check(record.suggestions?.length === 1 && record.suggestions[0].line === record.startLine,
          `建议条目或行号异常：${snippet(record.suggestions)} startLine=${record.startLine}`)
        check(record.suggestions[0].risk === 'medium' && record.suggestions[0].problem === JAVA_SNIPPET,
          `建议内容与受控响应不符：${snippet(record.suggestions[0])}`)

        await page.reload()
        await page.getByRole('heading', { name: /Java 规则与模板建议/ }).waitFor({ state: 'visible', timeout: 40000 })
        await page.getByRole('row', { name: /调整审查示例 25/ }).click()
        await page.getByRole('button', { name: 'AI 修复建议', exact: true }).first().click()
        const afterReloadPanel = page.getByRole('region', { name: 'AI 修复建议' })
        await afterReloadPanel.getByText(JAVA_SNIPPET, { exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        const listedAfterReload = await http(context.request, 'GET', listPath)
        check(listedAfterReload.body.requests?.length === 1, '刷新页面不应新增 AI 请求记录')

        const profile = await openProfileDeepSeek(page, username)
        await profile.getByRole('button', { name: '删除', exact: true }).click()
        await profile.getByRole('button', { name: '确认删除', exact: true }).click()
        await profile.getByText('未接入', { exact: true }).waitFor({ state: 'visible', timeout: 20000 })
        await profile.getByRole('button', { name: '关闭' }).click()
        const statusAfterDelete = await http(context.request, 'GET', '/api/v1/user/deepseek')
        check(statusAfterDelete.status === 200 && statusAfterDelete.body.configured === false,
          `删除密钥后状态应未接入：${snippet(statusAfterDelete.body)}`)

        if (!(await page.getByRole('region', { name: 'AI 修复建议' }).isVisible().catch(() => false))) {
          await page.getByRole('button', { name: 'AI 修复建议', exact: true }).first().click()
        }
        const afterDeletePanel = page.getByRole('region', { name: 'AI 修复建议' })
        await afterDeletePanel.getByText(JAVA_SNIPPET, { exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        const listedAfterDelete = await http(context.request, 'GET', listPath)
        check(listedAfterDelete.body.requests?.length === 1 && listedAfterDelete.body.requests[0].status === 'completed',
          '删除密钥后已保存 AI 建议应仍可读取')

        const templatePath = `/api/v1/repositories/${encodeURIComponent(ctx.preview.repositoryId)}/commits/${encodeURIComponent(ctx.preview.javaHeadSha)}/review-suggestions?viewSyncId=${encodeURIComponent(ctx.preview.javaSyncId)}&path=${encodeURIComponent(JAVA_PATH)}`
        const template = await http(context.request, 'GET', templatePath)
        check(template.status === 200, `提交级建议接口读取失败：${template.status} ${errorText(template.body)}`)
        const sources = collectSources(template.body)
        check(!sources.includes('llm'), `提交级建议接口不应返回 llm 来源：${snippet(sources)}`)
        check(!template.text.includes('AI 生成 · DeepSeek'), '提交级建议接口不应混入 AI 生成建议')
        return {
          actual: `生成后界面显示“AI 生成 · DeepSeek · deepseek-chat · 未验证”与固定建议文本；记录 source=llm、verified=false、templateVersion=fix-suggest-v1、totalTokens=200、目标行 ${record.startLine}；刷新后建议可见且请求仍为 1 条；删除密钥后状态 configured=false 而已保存建议仍可读取（1 条 completed）；提交级建议接口未返回 llm 来源（当前无已保存解释，sources=${JSON.stringify([...new Set(sources)])}），也未混入 AI 生成建议。`,
          evidence: [shot],
        }
      } finally {
        await context.close()
      }
    },
  },
  {
    id: 'FS-12',
    reqId: 'PPR-01 / IDC-01 / IDC-03 / PR-check-report',
    type: '功能点测试',
    name: '固定 PR 离线分析包下载、身份核对与 CLI 只读报告生成',
    nature: '正常',
    reverse: false,
    focus: true,
    precondition: '持续审查预览隔离服务已启动并提供已完成的固定 PR 分析；普通用户已登录。',
    input: 'PR #3 只读预览的“下载分析 → CLI 分析包”下载文件；CLI pr-check-report --format json 生成的离线报告。',
    steps: '在只读预览页核对风险摘要并点击下载 CLI 分析包；读取分析包核对格式、快照/提交/模型/运行身份与内容哈希；使用离线 CLI 生成 JSON 报告并核对报告身份、提交分数与覆盖计数。',
    expected: '页面可下载 jit-pr-check-bundle-v1 分析包；包内快照标识/baseSha/headSha、分析 syncId、模型 modelId/runId 与预览上下文一致，personalDataIncluded=false 且包含非空提交分数；CLI 退出码 0 并生成 jit-pr-check-v1 报告，报告保留相同身份、提交风险与覆盖计数，不加载模型或重新推理。',
    automation: 'system_test/functional_supplement/scripts/run_preview.mjs',
    async run(ctx) {
      const username = `fsuppoff${STAMP}`
      const { context, page } = await openPreview(ctx.browser, username, PASSWORD)
      try {
        await page.getByRole('button', { name: '下载分析', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
        const shot = await screenshot(page, 'offline-export-1440.png', { fullPage: false })
        const downloadsDir = ensureDir(join(RUN_ROOT, 'downloads'))
        const downloadPromise = page.waitForEvent('download', { timeout: 30000 })
        await page.getByRole('button', { name: '下载分析', exact: true }).click()
        await page.getByRole('menuitem', { name: 'CLI 分析包', exact: true }).click()
        const download = await downloadPromise
        const bundlePath = join(downloadsDir, download.suggestedFilename())
        await download.saveAs(bundlePath)
        const bundle = JSON.parse(readFileSync(bundlePath, 'utf8'))
        check(bundle.format === 'jit-pr-check-bundle-v1', `分析包格式异常：${bundle.format}`)
        check(bundle.snapshot?.snapshotId === ctx.preview.javaSnapshotId, '分析包快照标识与预览上下文不一致')
        check(bundle.snapshot?.headSha === ctx.preview.javaHeadSha, '分析包 headSha 与预览上下文不一致')
        check(bundle.analysis?.syncId === ctx.preview.javaSyncId, '分析包分析标识与预览上下文不一致')
        check(bundle.analysis?.modelId === ctx.preview.modelId && bundle.model?.modelId === ctx.preview.modelId,
          '分析包模型身份与预览上下文不一致')
        check(bundle.analysis?.runId === bundle.model?.runId, '分析包模型运行身份不一致')
        check(bundle.personalDataIncluded === false, '分析包不应包含个人草稿数据')
        check(Array.isArray(bundle.commits) && bundle.commits.length > 0, '分析包缺少提交分数')
        check(bundle.commits.every(item => typeof item.risk === 'number' && item.risk >= 0 && item.risk <= 1),
          '分析包提交风险不在 [0,1]')
        check(/^[0-9a-f]{64}$/.test(bundle.contentSha256 || ''), '分析包缺少 contentSha256')

        const reportsDir = ensureDir(join(RUN_ROOT, 'reports'))
        const reportPath = join(reportsDir, 'offline-report.json')
        const cli = runCliPrReport(bundlePath, reportPath, 'json')
        check(cli.status === 0, `CLI 生成离线报告失败（退出码 ${cli.status}）：${snippet(cli.stderr || cli.stdout)}`)
        const report = JSON.parse(readFileSync(reportPath, 'utf8'))
        check(report.format === 'jit-pr-check-v1', `报告格式异常：${report.format}`)
        check(report.snapshotId === ctx.preview.javaSnapshotId && report.baseSha === bundle.snapshot.baseSha &&
          report.headSha === ctx.preview.javaHeadSha, '报告快照身份与分析包不一致')
        check(report.analysis?.syncId === ctx.preview.javaSyncId && report.model?.modelId === ctx.preview.modelId &&
          report.model?.runId === bundle.model.runId, '报告模型或分析身份与分析包不一致')
        check(report.coverage?.commitsScored === bundle.commits.length, '报告覆盖计数与提交数不一致')
        check(report.commits.length === bundle.commits.length &&
          report.commits.every((item, index) => item.commitId === bundle.commits[index].commitId && item.risk === bundle.commits[index].risk),
          '报告提交身份或分数与分析包不一致')
        check(report.personalDataIncluded === false, '报告不应包含个人草稿数据')
        check(/^[0-9a-f]{64}$/.test(report.contentSha256 || ''), '报告缺少 contentSha256')
        return {
          actual: `页面下载 ${download.suggestedFilename()}（${bundle.format}），快照 ${bundle.snapshot.snapshotId.slice(0, 8)}…/head ${bundle.snapshot.headSha.slice(0, 12)}…、模型 ${bundle.model.modelId.slice(0, 8)}… 与预览上下文一致，提交 ${bundle.commits.length} 条且 personalDataIncluded=false；CLI 退出码 0 生成 ${report.format} 报告，保留相同提交分数与覆盖 ${report.coverage.commitsScored}/${report.coverage.commitsTotal}，未加载模型。`,
          evidence: [shot],
        }
      } finally {
        await context.close()
      }
    },
  },
]

const FS13 = {
  id: 'FS-13',
  reqId: 'PR-check-report / IDENTITY_MISMATCH',
  type: '异常处理及容错性测试',
  name: '被篡改或模型身份不一致的离线分析包拒绝生成报告',
  nature: '异常',
  reverse: true,
  focus: false,
  precondition: '持续审查预览隔离服务已启动并提供可导出的固定 PR 分析；普通用户已登录。',
  input: '导出的合法 CLI 分析包；修改提交分数但保留旧 contentSha256 的篡改包；修改 analysis.modelId 并重新计算 contentSha256 的身份不一致包。',
  steps: '通过接口导出分析包；构造分数篡改包并运行 CLI pr-check-report；构造模型身份不一致但内容哈希自洽的分析包并再次运行 CLI；核对退出码、错误码与未生成报告文件。',
  expected: '分数篡改包被拒绝且退出码非 0、错误码 INPUT_INVALID，不生成报告文件；模型身份不一致包即使内容哈希自洽仍被拒绝，错误码 IDENTITY_MISMATCH，不生成报告文件。',
  automation: 'system_test/functional_supplement/scripts/run_preview.mjs',
  async run(ctx) {
    const api = await makeApi(BACKEND_URL)
    try {
      await registerUser(api, 'tamper')
      const exported = await GET(api, `/api/v1/pr-snapshots/${encodeURIComponent(ctx.preview.javaSnapshotId)}/analyses/${encodeURIComponent(ctx.preview.javaSyncId)}/export/bundle`)
      check(exported.status === 200, `导出离线分析包失败：${exported.status} ${errorText(exported.body)}`)
      const bundle = exported.body
      check(bundle.format === 'jit-pr-check-bundle-v1', `导出包格式异常：${bundle.format}`)
      const tamperDir = ensureDir(join(RUN_ROOT, 'tamper'))
      const reportsDir = ensureDir(join(RUN_ROOT, 'reports'))
      const sourcePath = join(tamperDir, 'source-bundle.json')
      writeFileSync(sourcePath, JSON.stringify(bundle, null, 2), 'utf8')

      const scoreTampered = JSON.parse(JSON.stringify(bundle))
      scoreTampered.commits[0].risk = scoreTampered.commits[0].risk >= 0.5 ? 0.01 : 0.99
      const scorePath = join(tamperDir, 'score-tampered.json')
      writeFileSync(scorePath, JSON.stringify(scoreTampered, null, 2), 'utf8')
      const scoreReport = join(reportsDir, 'tampered-score-report.json')
      const scoreRun = runCliPrReport(scorePath, scoreReport, 'json')
      check(scoreRun.status !== 0, '篡改分数但保留旧哈希的分析包不应生成报告')
      check(scoreRun.stderr.includes('INPUT_INVALID') || scoreRun.stderr.includes('哈希'),
        `篡改内容错误信息不符：${snippet(scoreRun.stderr)}`)
      check(!existsSync(scoreReport), '篡改内容被拒绝时不应写出报告文件')

      const identityPath = join(tamperDir, 'identity-tampered.json')
      const code = [
        'import hashlib, json, sys',
        'src, dst, forged = sys.argv[1], sys.argv[2], sys.argv[3]',
        'data = json.load(open(src, encoding="utf-8"))',
        'data["analysis"]["modelId"] = forged',
        'body = {k: v for k, v in data.items() if k != "contentSha256"}',
        'data["contentSha256"] = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()',
        'open(dst, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False, indent=2))',
      ].join('\n')
      const forged = `${ctx.preview.modelId}-forged`
      const mutate = spawnSync(PYTHON, ['-c', code, sourcePath, identityPath, forged], {
        cwd: BACKEND,
        env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
        encoding: 'utf8',
      })
      check(mutate.status === 0, `构造身份不一致分析包失败：${snippet(mutate.stderr)}`)
      const identityReport = join(reportsDir, 'tampered-identity-report.json')
      const identityRun = runCliPrReport(identityPath, identityReport, 'json')
      check(identityRun.status !== 0, '模型身份不一致的分析包不应生成报告')
      check(identityRun.stderr.includes('IDENTITY_MISMATCH'),
        `模型身份不一致错误码不符：${snippet(identityRun.stderr)}`)
      check(!existsSync(identityReport), '身份不一致被拒绝时不应写出报告文件')
      const scoreError = scoreRun.stderr.trim().replace(/\s+/g, ' ')
      const identityError = identityRun.stderr.trim().replace(/\s+/g, ' ')
      return {
        actual: `分数篡改包 CLI 退出码 ${scoreRun.status}，stderr=${scoreError}，未生成报告；模型身份不一致且重新计算内容哈希的包 CLI 退出码 ${identityRun.status}，stderr=${identityError}，未生成报告。`,
      }
    } finally {
      await api.dispose()
    }
  },
}

let previewTemp = ''

async function main() {
  const children = []
  let browser
  try {
    resetDir(RUN_ROOT)
    ensureDir(SHOTS_DIR)
    const previewParent = mkdtempSync(join(tmpdir(), 'jit-functional-supplement-preview-'))
    previewTemp = previewParent
    console.log('[setup] 启动持续审查预览后端与前端（19130 / 19131）…')
    const { preview, backendLog } = await startPreviewServer(children, previewParent)
    browser = await launchBrowser()
    const ctx = {
      browser,
      preview,
      backendLog: () => {
        try {
          return readFileSync(backendLog, 'utf8')
        } catch {
          return ''
        }
      },
    }
    const definitions = selectDefinitions([...DEFINITIONS, FS13])
    console.log(`[setup] 服务就绪，执行 ${definitions.length} 条补充用例`)
    const entries = []
    for (const definition of definitions) {
      entries.push(await runCase(definition, ctx))
    }
    const meta = publicMeta('preview', {
      ports: { backend: BACKEND_PORT, frontend: FRONTEND_PORT },
      viewport: '1440×900',
      dataScope: '预览服务临时目录、真实 Git 夹具、真实模型副本、一次性账户',
      externalServices: 'GitHub 与 DeepSeek 均为本地受控响应/MockTransport，未访问外部网络',
      browser: 'Microsoft Edge（Playwright headless）',
    })
    writeResults('preview-results', entries, meta)
    const failed = entries.filter(item => item.status !== 'Passed').length
    console.log(`[done] preview 共 ${entries.length} 条，通过 ${entries.length - failed}，失败 ${failed}`)
    process.exitCode = failed ? 1 : 0
  } catch (error) {
    console.error(error)
    process.exitCode = 1
  } finally {
    try {
      if (browser) await browser.close()
    } catch {
      // 浏览器可能已关闭。
    }
    stopChildren(children)
    if (previewTemp) {
      try {
        rmSync(previewTemp, { recursive: true, force: true })
      } catch {
        // 临时目录可能已被清理。
      }
    }
  }
}

main()
