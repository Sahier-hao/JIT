#!/usr/bin/env node
/**
 * Q5 演示主线走查脚本（隔离脱敏副本）。
 *
 * 用法（由 run_demo.py 编排，或手工提供以下环境变量）：
 *   DEMO_BASE_URL=http://127.0.0.1:<frontend-port>
 *   DEMO_MODE=online|offline
 *   DEMO_EVIDENCE_DIR=<repo>/docs/evidence/demo-walkthrough
 *   DEMO_USER_USERNAME / DEMO_USER_PASSWORD / DEMO_ADMIN_USERNAME / DEMO_ADMIN_PASSWORD
 *   DEMO_REPO=<repo root>（可选，默认按脚本位置推断）
 *   DEMO_CHROME=<chrome path>（可选，默认系统 Chrome）
 *   DEMO_EXPECT_STALE_OVERVIEW=1（离线回退时要求概览展示上次缓存说明）
 *
 * 只访问隔离副本服务；不读取正式库、正式模型或真实账户。截图与结果只写入证据目录。
 * 不打印口令；不把 Cookie、会话或密钥写入任何输出。
 */
import { createRequire } from 'node:module'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const REPO = process.env.DEMO_REPO || path.resolve(HERE, '../../../..')
const require = createRequire(path.join(REPO, 'frontend', 'package.json'))
const { chromium } = require('playwright')

const BASE = (process.env.DEMO_BASE_URL || 'http://127.0.0.1:19381').replace(/\/$/, '')
const MODE = process.env.DEMO_MODE === 'offline' ? 'offline' : 'online'
const EVIDENCE = process.env.DEMO_EVIDENCE_DIR || path.resolve(HERE, '..')
const SHOTS = path.join(EVIDENCE, 'screenshots', MODE)
const DATA = path.join(EVIDENCE, 'data')
const CHROME = process.env.DEMO_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const EXPECT_STALE_OVERVIEW = process.env.DEMO_EXPECT_STALE_OVERVIEW === '1'
const USER = { username: process.env.DEMO_USER_USERNAME, password: process.env.DEMO_USER_PASSWORD }
const ADMIN = { username: process.env.DEMO_ADMIN_USERNAME, password: process.env.DEMO_ADMIN_PASSWORD }

const IDS = {
  core: 'b10d24a6-7d67-5843-8f25-f4aad784b9d4',
  cli: '382b2733-2384-5752-b7bf-c4db74adc69d',
  claude: '8014faa6-8eec-5ed0-9f20-6f4d9344b12a',
  jit: '1e4e22fd-38bf-5739-b51c-630dcac0c075',
  coreSnapshot: '24f33815-6385-57b8-93a0-7507a95f9e75',
  cliSnapshot: 'ac2ff551-dcc8-54d0-81a6-343b6e2215a6',
  coreSync: '9655133c-5baf-4d86-aea7-e25dc01a0f53',
  cliSync: 'f56efd72-d0ac-4a05-addd-6def75236edb',
  jitSync: 'ad4af00c-1f9f-4880-a08c-69017e6e6ee1',
  jitCommit: '01ce66edeaa404d03bdc25ea7267bfca9f32dba8',
  cliDataset: 'kamei14-git-v2-commons-cli-2010-03-08_2024-12-27',
  flaskDataset: 'kamei14-git-v2-flask-2016-01-02_2024-11-27',
  flaskExperiment: '06ce4f1d-8aa7-4e77-8b4a-e338645dcc9e',
  trendView: '25525ade-2e08-41fe-a060-f308d33ff4fb',
  calibratedModel: '1f35f9bf-f02a-51c5-9067-39026559b4c2',
  jitSmart: '85ab1108-c3e6-5022-9518-ec966475b450',
  flaskLogistic: '277b0e22-3df2-4886-8bab-0920ad18dd76',
  flaskLogisticRun: '18468a72-bd3',
}

const steps = []
const findings = []
let current = null
let userPage = null
let adminPage = null

function cleanText(value) {
  return String(value ?? '').replace(/\s+/g, ' ').trim()
}

function check(name, ok, detail = '') {
  current.checks.push({ name, ok: Boolean(ok), detail: cleanText(detail).slice(0, 160) })
  if (!ok) findings.push({ step: current.id, kind: 'assertion', name, detail: cleanText(detail).slice(0, 160) })
}

async function shot(page, name, { fullPage = false, scrollTo = null, clip = null } = {}) {
  if (scrollTo) {
    await scrollTo.scrollIntoViewIfNeeded()
    await page.waitForTimeout(200)
  }
  const rel = `screenshots/${MODE}/${name}.png`
  await page.screenshot({ path: path.join(EVIDENCE, rel), fullPage, ...(clip ? { clip } : {}) })
  current.screenshots.push(rel)
}

/** 页面主内容文本：跳过左侧导航与最近项目，避免把导航中的无关项目名写入证据。 */
function contentText(raw) {
  const index = raw.indexOf('工作空间 /')
  return index >= 0 ? raw.slice(index) : raw
}

function attach(page, role) {
  page.on('console', message => {
    if (message.type() !== 'error' || !current) return
    const source = typeof message.location === 'function' ? (message.location().url || '') : ''
    if (/favicon\.ico/.test(source)) return
    current.consoleErrors.push(message.text().slice(0, 200))
  })
  page.on('pageerror', error => {
    if (current) current.pageErrors.push(error.message.slice(0, 200))
  })
  page.on('response', response => {
    if (response.status() < 400 || !current) return
    const url = response.url().replace(BASE, '')
    if (url.includes('/favicon.ico')) return
    const entry = { role, status: response.status(), path: url.split('?')[0] }
    current.apiErrors.push(entry)
    response.json().then(body => {
      if (body && body.error && body.error.code) entry.code = body.error.code
    }).catch(() => {})
  })
}

async function runStep(id, title, fn, { role = 'user' } = {}) {
  const record = {
    id, title, role, mode: MODE, status: 'running', readyMs: null,
    checks: [], screenshots: [], consoleErrors: [], pageErrors: [], apiErrors: [],
    subTimings: {}, bodySnippet: '',
  }
  current = record
  steps.push(record)
  const page = role === 'admin' ? adminPage : userPage
  const started = Date.now()
  try {
    const extra = await fn(page) || {}
    record.readyMs = extra.readyMs ?? (Date.now() - started)
    if (extra.subTimings) record.subTimings = extra.subTimings
    if (extra.note) record.note = extra.note
    if (extra.bodySnippet != null) record.bodySnippet = cleanText(extra.bodySnippet).slice(0, 400)
    const failedChecks = record.checks.filter(item => !item.ok)
    record.status = failedChecks.length ? 'failed' : 'passed'
  } catch (error) {
    record.status = 'failed'
    record.error = cleanText(error && error.message ? error.message : error).slice(0, 300)
    findings.push({ step: id, kind: 'exception', detail: record.error })
  } finally {
    record.finishedAt = new Date().toISOString()
    record.totalMs = Date.now() - started
    current = null
    const flag = record.status === 'passed' ? 'PASS' : 'FAIL'
    const slow = record.readyMs > 3000 ? ` [>3s ${record.readyMs}ms]` : ''
    console.log(`${flag} ${MODE} ${id} (${record.readyMs ?? '-'}ms)${slow}${record.error ? ' :: ' + record.error : ''}`)
    for (const item of record.checks.filter(entry => !entry.ok)) {
      console.log(`     check failed: ${item.name} :: ${item.detail}`)
    }
  }
}

async function bodyText(page) {
  return page.locator('body').innerText()
}

async function waitText(page, text, timeout = 25000) {
  if (typeof text === 'string') {
    await page.getByText(text, { exact: false }).first().waitFor({ state: 'visible', timeout })
  } else {
    await page.getByText(text).first().waitFor({ state: 'visible', timeout })
  }
}

async function login(page, role) {
  const target = role === 'admin' ? ADMIN : USER
  await page.goto(`${BASE}/#/login?role=${role}`, { waitUntil: 'domcontentloaded' })
  if (role === 'admin') {
    await page.getByLabel('管理员账户名').fill(target.username)
    await page.getByLabel('管理员密码').fill(target.password)
    await page.getByRole('button', { name: '登录管理', exact: true }).click()
    await page.waitForFunction(() => location.hash.startsWith('#/admin'), null, { timeout: 25000 })
    await waitText(page, '已登记模型', 25000)
  } else {
    await page.getByLabel('用户账户名').fill(target.username)
    await page.getByLabel('用户密码').fill(target.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForFunction(() => location.hash.startsWith('#/projects'), null, { timeout: 25000 })
    await page.waitForFunction(() => document.querySelector('h1')?.textContent?.includes('项目'), null, { timeout: 25000 })
    await waitText(page, '9 个项目', 25000)
  }
}

async function selectPredictionDataset(page, labelPart) {
  const trigger = page.getByRole('combobox', { name: '预测数据版本' })
  const text = cleanText(await trigger.innerText())
  if (text.includes(labelPart)) return text
  await trigger.click()
  await page.getByRole('option', { name: new RegExp(labelPart) }).first().click()
  await page.waitForTimeout(400)
  return cleanText(await trigger.innerText())
}

async function choosePredictionModel(page, runPrefix) {
  const optionsLocator = page.getByRole('option', { name: /^逻辑回归 · kamei14-git-v2/ })
  for (let index = 0; index < 4; index += 1) {
    await page.getByRole('combobox', { name: '模型' }).click()
    await optionsLocator.first().waitFor({ state: 'visible', timeout: 15000 })
    const count = await optionsLocator.count()
    if (index >= count) break
    await optionsLocator.nth(index).click()
    await page.waitForTimeout(350)
    const shown = cleanText(await page.locator('body').innerText())
    if (shown.includes(`运行 ${runPrefix}`)) return { index, shownRun: runPrefix }
  }
  throw new Error(`未能在预测模型选择器中选中运行 ${runPrefix}`)
}

async function coreSteps(page) {
  await runStep('01-landing-login', '产品首页与用户登录', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/`, { waitUntil: 'domcontentloaded' })
    await page.waitForFunction(() => document.querySelector('h1')?.textContent?.includes('把提交数据变成可训练'), null, { timeout: 20000 })
    const landingMs = Date.now() - started
    check('landing-heading', true, '产品首页 h1 可见')
    await shot(page, '01-landing')
    await login(page, 'user')
    const readyMs = Date.now() - started
    check('login-projects', (await page.locator('h1').first().innerText()).includes('项目'))
    check('projects-count', (await bodyText(page)).includes('9 个项目'))
    // 只截取公开仓库所在的前两行，避免带入未公开仓库卡片。
    await shot(page, '02-projects', { clip: { x: 0, y: 0, width: 1440, height: 700 } })
    const summaryLine = (await bodyText(page)).split('\n').find(line => line.includes('个项目 ·')) ?? ''
    return { readyMs, subTimings: { landingMs, loginMs: readyMs - landingMs },
      bodySnippet: summaryLine }
  })

  await runStep('02-dataset-szz-quality', '采集与 SZZ / 特征与数据质量（commons-cli）', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/my-data?datasetVersion=${IDS.cliDataset}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: 'kamei14-git-v2-commons-cli', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, 'SZZ 标签流程', 25000)
    await waitText(page, '质量评价', 25000)
    await waitText(page, '未分类', 25000)
    await waitText(page, '完整性', 25000)
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('dataset-title', text.includes('kamei14-git-v2-commons-cli'))
    check('dataset-rows', text.includes('1,141') && text.includes('66'))
    check('szz-rule', text.includes('szz-full-v1'))
    check('defect-types-summary', text.includes('未分类'))
    check('quality-dimensions', text.includes('完整性') && text.includes('一致性') && text.includes('准确性'))
    await shot(page, '03-dataset-overview')
    const szzHeading = page.getByRole('heading', { name: 'SZZ 标签流程' })
    const szzStarted = Date.now()
    await shot(page, '03b-dataset-szz', { scrollTo: szzHeading })
    const qualityHeading = page.getByRole('heading', { name: '质量评价' })
    await shot(page, '03c-dataset-quality', { scrollTo: qualityHeading })
    const rowsStarted = Date.now()
    await page.getByRole('button', { name: '数据明细', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByText('1,201 行 · 18 列').first().waitFor({ timeout: 20000 })
    const rowsMs = Date.now() - rowsStarted
    check('rows-dialog', await dialog.getByText('数据明细', { exact: true }).isVisible())
    check('rows-contract', cleanText(await dialog.innerText()).includes('数据行'))
    await shot(page, '03d-dataset-rows')
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden', timeout: 10000 })
    return { readyMs, subTimings: { szzScrollMs: Date.now() - szzStarted - rowsMs, rowsDialogMs: rowsMs },
      bodySnippet: text.slice(text.indexOf('kamei14-git-v2-commons-cli'), text.indexOf('kamei14-git-v2-commons-cli') + 380) }
  })

  await runStep('03-training-and-model-eval', '训练实验与冻结测试集评估', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/my-training/${IDS.flaskExperiment}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '训练实验', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '4 个，已完成 4 个', 25000)
    const experimentMs = Date.now() - started
    const trainingText = cleanText(await bodyText(page))
    check('training-methods', ['逻辑回归', '随机森林', 'MLP', 'jitline-user-train-v1'].every(name => trainingText.includes(name)))
    await shot(page, '04-training-experiment')
    const evalStarted = Date.now()
    await page.getByRole('button', { name: '评估本次训练', exact: true }).click()
    await waitText(page, '在验证集选择缺陷阈值', 25000)
    await page.waitForFunction(() => location.hash.includes('model-evaluation'), null, { timeout: 15000 })
    const validationMs = Date.now() - evalStarted
    check('eval-model', cleanText(await bodyText(page)).includes('逻辑回归'))
    await shot(page, '05-model-evaluation-validation')
    const verifyStarted = Date.now()
    await page.getByRole('button', { name: '在测试集复核', exact: true }).click()
    await waitText(page, '冻结测试集结果', 30000)
    const verifyMs = Date.now() - verifyStarted
    const text = cleanText(await bodyText(page))
    check('frozen-test-result', text.includes('固定成员') && (text.includes('Precision') || text.includes('精确率')) && text.includes('冻结测试集结果'))
    await shot(page, '05b-model-evaluation-test')
    return { readyMs: experimentMs,
      subTimings: { experimentMs, validationMs, testVerifyMs: verifyMs },
      bodySnippet: contentText(text).slice(contentText(text).indexOf('冻结测试集结果'), contentText(text).indexOf('冻结测试集结果') + 320) }
  })

  await runStep('04-model-card-calibration', '我的模型与概率校准', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/my-models`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '模型库', exact: true }).waitFor({ timeout: 25000 })
    const item = page.getByRole('button', { name: /isotonic 保序回归校准/ }).first()
    await item.waitFor({ state: 'visible', timeout: 25000 })
    await item.click()
    await page.getByRole('article', { name: '模型详情' }).waitFor({ timeout: 20000 })
    await waitText(page, '校准后概率', 20000)
    const openCard = page.getByRole('button', { name: '查看可靠性曲线与前后指标', exact: true })
    await openCard.waitFor({ state: 'visible', timeout: 20000 })
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('calibration-visible', text.includes('校准后概率') && text.includes('isotonic 保序回归'))
    await shot(page, '06-model-calibration')
    const dialogStarted = Date.now()
    await openCard.click()
    const dialog = page.getByRole('dialog')
    await dialog.waitFor({ state: 'visible', timeout: 15000 })
    await waitText(dialog, '测试集 Brier', 20000)
    const dialogText = cleanText(await dialog.innerText())
    check('calibration-dialog', dialogText.includes('校准器') && dialogText.includes('Brier'))
    const calibrationHeading = dialog.getByRole('heading', { name: '概率校准', exact: true })
    if (await calibrationHeading.count()) await calibrationHeading.first().scrollIntoViewIfNeeded()
    await page.waitForTimeout(250)
    await shot(page, '06b-calibration-dialog')
    await page.keyboard.press('Escape')
    return { readyMs, subTimings: { dialogMs: Date.now() - dialogStarted }, bodySnippet: contentText(text).slice(contentText(text).indexOf('概率校准') > -1 ? contentText(text).indexOf('概率校准') : 0).slice(0, 300) }
  })

  await runStep('05-prediction-create-evaluate', '缺陷预测、特征归因与预测评估', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/my-predictions`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '缺陷预测', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '数据版本预览', 20000)
    await waitText(page, '1,829 行 · 18 列', 20000)
    const datasetText = await selectPredictionDataset(page, 'kamei14-git-v2-flask')
    check('prediction-dataset', datasetText.includes('kamei14-git-v2-flask'), datasetText)
    const modelStarted = Date.now()
    const model = await choosePredictionModel(page, IDS.flaskLogisticRun)
    const modelMs = Date.now() - modelStarted
    check('prediction-model-identity', true, `运行 ${model.shownRun}`)
    await page.getByLabel('评分范围').selectOption('frozen')
    await waitText(page, '分区来源', 15000)
    await page.getByLabel('预测分区').selectOption('test')
    const setupMs = Date.now() - started
    await shot(page, '07-prediction-setup')
    const createStarted = Date.now()
    await page.getByRole('button', { name: '开始批量预测', exact: true }).click()
    await page.waitForFunction(() => /#\/my-predictions\/[0-9a-f-]{36}/.test(location.hash), null, { timeout: 60000 })
    const batchId = await page.evaluate(() => location.hash.split('/').pop().split('?')[0])
    await waitText(page, '导出 CSV', 30000)
    await waitText(page, '结果边界', 30000)
    await page.getByText(/1–50 \/ 265/).first().waitFor({ timeout: 30000 })
    const createMs = Date.now() - createStarted
    const resultText = cleanText(await bodyText(page))
    check('batch-created', Boolean(batchId), batchId)
    check('prediction-counts', resultText.includes('可用真实标签') && resultText.includes('265'))
    check('prediction-boundary', resultText.includes('结果边界'))
    await shot(page, '08-prediction-result')
    const explainStarted = Date.now()
    await page.getByRole('button', { name: /查看解释|生成解释/ }).first().click()
    const dialog = page.getByRole('dialog')
    await dialog.waitFor({ state: 'visible', timeout: 15000 })
    await waitText(dialog, '解释方法', 20000)
    const generateButton = dialog.getByRole('button', { name: '显式生成解释', exact: true })
    const baselineText = dialog.getByText('基线口径')
    await Promise.race([
      generateButton.waitFor({ state: 'visible', timeout: 20000 }).catch(() => {}),
      baselineText.first().waitFor({ state: 'visible', timeout: 20000 }).catch(() => {}),
    ])
    if (await generateButton.count() && await generateButton.isVisible() && await generateButton.isEnabled()) {
      await generateButton.click()
    }
    await baselineText.first().waitFor({ state: 'visible', timeout: 60000 })
    const explainMs = Date.now() - explainStarted
    const dialogText = cleanText(await dialog.innerText())
    check('explanation-dialog', dialogText.includes('特征') && dialogText.includes('带符号贡献') && dialogText.includes('基线口径'))
    await shot(page, '08b-prediction-explanation')
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden', timeout: 10000 })
    const evalStarted = Date.now()
    await page.getByRole('button', { name: '去评估', exact: true }).click()
    await page.waitForFunction(() => location.hash.startsWith('#/my-evaluation'), null, { timeout: 20000 })
    await waitText(page, '阈值工作点', 25000)
    await waitText(page, '混淆矩阵', 25000)
    const evalMs = Date.now() - evalStarted
    const evalText = cleanText(await bodyText(page))
    check('prediction-evaluation', evalText.includes('精确率') && evalText.includes('召回率') && evalText.includes('F1'))
    await shot(page, '09-prediction-evaluation')
    return { readyMs: setupMs,
      subTimings: { setupMs, modelMs, batchCreateMs: createMs, explanationMs: explainMs, evaluationMs: evalMs },
      bodySnippet: `batchId=${batchId}; ${contentText(evalText).slice(contentText(evalText).indexOf('预测评估'), contentText(evalText).indexOf('预测评估') + 300)}` }
  })

  await runStep('06-commit-explanation', '分支分析提交风险与解释（JIT）', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/projects/${IDS.jit}/analyses/${IDS.jitSync}/commits/${IDS.jitCommit}`, { waitUntil: 'domcontentloaded' })
    await waitText(page, '模型为什么给这个分数', 30000)
    await waitText(page, /新增行数（la）本次值 5605/, 30000)
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('commit-risk', text.includes('0.87') || text.includes('0.866'))
    check('template-suggestion', /新增行数（la）本次值 5605/.test(text) && text.includes('基于模型解释的模板建议'))
    check('explanation-limitation', text.includes('不是缺陷结论') && text.includes('不是'))
    await shot(page, '10-commit-explanation', { scrollTo: page.getByRole('heading', { name: '模型为什么给这个分数' }) })
    return { readyMs, bodySnippet: contentText(text).slice(contentText(text).indexOf('模型为什么给这个分数'), contentText(text).indexOf('模型为什么给这个分数') + 360) }
  })

  await runStep('07-dashboard-trends-overview', '风险趋势看板与项目概览', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/projects/${IDS.claude}/trends/${IDS.trendView}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '风险趋势', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '平均模型风险分', 20000)
    await waitText(page, '高分提交占已评分提交比例', 20000)
    const trendMs = Date.now() - started
    const trendText = cleanText(await bodyText(page))
    check('trend-week-window', trendText.includes('按周'))
    check('trend-min-sample-note', trendText.includes('少于最小样本 20'))
    check('trend-sources', trendText.includes('1 次分析') || trendText.includes('来源分析'))
    await shot(page, '11-risk-trend')
    const overviewStarted = Date.now()
    await page.goto(`${BASE}/#/projects/${IDS.claude}/overview`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: 'claude-scholar', exact: true }).first().waitFor({ timeout: 25000 })
    await waitText(page, '仓库活跃度', 45000)
    await page.waitForTimeout(600)
    const overviewMs = Date.now() - overviewStarted
    const overviewText = cleanText(await bodyText(page))
    const stale = overviewText.includes('显示上次缓存的概览')
    if (MODE === 'offline' && EXPECT_STALE_OVERVIEW) {
      check('overview-stale-fallback', stale, overviewText.slice(Math.max(0, overviewText.indexOf('显示上次缓存')), overviewText.indexOf('显示上次缓存') + 90))
    } else {
      check('overview-activity', overviewText.includes('仓库活跃度') && (overviewText.includes('近一年 · 按周') || overviewText.includes('最近 12 周')))
    }
    check('overview-language', overviewText.includes('语言构成') || overviewText.includes('语言'))
    await shot(page, '12-project-overview')
    return { readyMs: trendMs,
      subTimings: { trendMs, overviewMs },
      bodySnippet: `stale=${stale}; ${contentText(overviewText).slice(contentText(overviewText).indexOf('仓库活跃度'), contentText(overviewText).indexOf('仓库活跃度') + 240)}` }
  })

  await runStep('08-pr-line-ranking', 'PR 行级分色：JIT-Smart（vuejs/core #16546）', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/projects/${IDS.core}/prs/vuejs/core/16546?snapshotId=${IDS.coreSnapshot}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: /固定快照 · PR #16546/ }).waitFor({ timeout: 25000 })
    await page.getByRole('switch', { name: '行级排序高亮' }).waitFor({ state: 'visible', timeout: 25000 })
    await page.waitForFunction(() => /前 10%\s*43/.test(document.body.innerText), null, { timeout: 25000 })
    await waitText(page, 'JIT-Smart · 跨语言试用', 15000)
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('pr-core-model', text.includes('JIT-Smart · 跨语言试用'))
    check('line-tier-counts', /前 10%\s*43/.test(text) && /10–30%\s*101/.test(text) && /其余已评分\s*353/.test(text), text.match(/前 10%.{0,80}/)?.[0])
    check('line-tier-research-only', text.includes('研究排序'))
    const markers = await page.locator('[data-tier]').count()
    check('diff-tier-markers', markers > 0, `markers=${markers}`)
    await shot(page, '13-pr-core-lines')
    const panelStarted = Date.now()
    await page.getByRole('button', { name: '行级排序', exact: true }).first().click()
    await waitText(page, 'HAN 行分类分', 25000)
    await waitText(page, /行可定位/, 25000)
    const panelMs = Date.now() - panelStarted
    const panelText = cleanText(await page.locator('aside[aria-label="审查侧栏"]').innerText())
    check('line-panel', panelText.includes('HAN 行分类分') && panelText.includes('行可定位') && panelText.includes('JIT-Smart'))
    await shot(page, '13b-pr-core-line-panel')
    return { readyMs, subTimings: { panelMs }, bodySnippet: contentText(text).slice(contentText(text).indexOf('JIT-Smart'), contentText(text).indexOf('JIT-Smart') + 320) }
  })

  await runStep('09-pr-rules-ai', 'PR 规则命中、工作单与 AI 前置状态（apache/commons-cli #418）', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/projects/${IDS.cli}/prs/apache/commons-cli/418?snapshotId=${IDS.cliSnapshot}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: /固定快照 · PR #418/ }).waitFor({ timeout: 25000 })
    await waitText(page, 'CodeBERT 语义 + 专家 · 我的训练', 25000)
    await waitText(page, '行级排序', 15000)
    const previewReadyMs = Date.now() - started
    const initialText = cleanText(await bodyText(page))
    check('pr-cli-model', initialText.includes('CodeBERT 语义 + 专家 · 我的训练'))
    check('pr-cli-no-line-ranking-error', !initialText.includes('这次分析没有保存行级模型证据'), '语义模型不触发行级排序报错')
    await shot(page, '14-pr-cli-preview')
    const checksStarted = Date.now()
    await page.getByRole('button', { name: '检查文件', exact: true }).first().click()
    const line712 = page.getByRole('button', { name: /定位目标第 712 行/ }).first()
    await line712.waitFor({ state: 'visible', timeout: 20000 })
    await line712.click()
    await waitText(page, 'IO、流或连接未在 try-with-resources 中声明，且未看到 close()', 20000)
    const candidateText = cleanText(await bodyText(page))
    check('rule-suggestion', candidateText.includes('修改前示例') && candidateText.includes('修改后示例'))
    check('rule-lines', ['712 行', '968 行', '979 行'].every(line => candidateText.includes(line)))
    await shot(page, '14b-pr-cli-rule-detail')
    const checksMs = Date.now() - checksStarted
    const workStarted = Date.now()
    await page.getByRole('button', { name: '开始审查此固定版本', exact: true }).click()
    await page.waitForFunction(() => !location.hash.includes('snapshotId=') && location.hash.includes('/prs/apache/commons-cli/418'), null, { timeout: 20000 })
    await waitText(page, '草稿已保存', 25000)
    await waitText(page, '提交风险排序', 15000)
    const workMs = Date.now() - workStarted
    await page.getByRole('row').filter({ hasText: 'e98489e582ed' }).first().click()
    await page.getByRole('button', { name: '检查文件', exact: true }).first().waitFor({ state: 'visible', timeout: 20000 })
    await page.getByRole('button', { name: '检查文件', exact: true }).first().click()
    const workLine = page.getByRole('button', { name: /定位目标第 712 行/ }).first()
    await workLine.waitFor({ state: 'visible', timeout: 20000 })
    await workLine.click()
    await waitText(page, 'IO、流或连接未在 try-with-resources 中声明，且未看到 close()', 20000)
    const aiButton = page.getByRole('button', { name: 'AI 修复建议', exact: true }).first()
    await aiButton.waitFor({ state: 'visible', timeout: 15000 })
    await aiButton.click()
    const aiRegion = page.getByRole('region', { name: 'AI 修复建议' })
    await aiRegion.waitFor({ state: 'visible', timeout: 15000 })
    await aiRegion.getByText(/DeepSeek|无法确认|仓库|公开|个人中心|不能生成/).first().waitFor({ timeout: 25000 })
    await page.waitForTimeout(500)
    const aiText = cleanText(await aiRegion.innerText())
    check('ai-prerequisite', /(DeepSeek|个人中心|无法确认|公开状态|不能生成)/.test(aiText), aiText.slice(0, 140))
    check('ai-no-fake-result', !/生成失败|api[_-]?key/i.test(aiText))
    await shot(page, '15-pr-cli-ai')
    const persisted = await page.evaluate(async () => {
      const response = await fetch('/api/v1/user/review-works', { headers: { Accept: 'application/json' } })
      if (!response.ok) return { ok: false, status: response.status }
      const body = await response.json()
      const work = (body.works || []).find(item => item.key === 'apache/commons-cli#418')
      return { ok: Boolean(work), revision: work ? work.revision : null }
    })
    check('work-order-persisted', persisted.ok === true, `revision=${persisted.revision ?? 'none'}`)
    return { readyMs: previewReadyMs,
      subTimings: { previewReadyMs, checksMs, workOrderMs: workMs },
      bodySnippet: `AI: ${aiText.slice(0, 200)}` }
  })

  await runStep('10-algorithms-evidence', '算法库与多语言证据', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/algorithms`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '算法库', exact: true }).waitFor({ timeout: 25000 })
    const evidenceHeading = page.getByRole('heading', { name: '多语言证据', exact: true })
    await evidenceHeading.waitFor({ timeout: 25000 })
    await page.waitForTimeout(600)
    const readyMs = Date.now() - started
    await evidenceHeading.evaluate(el => el.scrollIntoView({ block: 'start' }))
    await page.waitForTimeout(500)
    const text = cleanText(await bodyText(page))
    check('languages-listed', ['Java', 'JavaScript', 'TypeScript', 'Python', 'C', 'C++', 'Go'].every(item => text.includes(item)))
    check('evidence-scope', /探索|验证|区间|交集|不一致|局限/.test(text))
    await shot(page, '16-algorithms-multilang')
    return { readyMs, bodySnippet: contentText(text).slice(contentText(text).indexOf('多语言证据'), contentText(text).indexOf('多语言证据') + 360) }
  })

  await runStep('11-ide-plugin', 'IDE 插件与离线报告入口', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/plugins/vscode`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: 'IDE 插件', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '从报告到代码行', 20000)
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('plugin-report-copy', text.includes('生成提交分析报告') || text.includes('jit-commit-analysis'))
    check('plugin-readonly', text.includes('只读') || text.includes('不修改'))
    await shot(page, '17-ide-plugin')
    return { readyMs, bodySnippet: contentText(text).slice(contentText(text).indexOf('IDE 插件'), contentText(text).indexOf('IDE 插件') + 300) }
  })
}

async function adminSteps(page) {
  await runStep('12-admin-model', '管理工作区：模型目录与发布评价（demo-admin）', async page => {
    const started = Date.now()
    await login(page, 'admin')
    await page.goto(`${BASE}/#/admin/models?selected=${IDS.jitSmart}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '模型管理', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '已登记模型', 25000)
    await waitText(page, '生命周期', 25000)
    await waitText(page, 'JIT-Smart · 跨语言试用', 25000)
    await waitText(page, '人工发布', 20000)
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('admin-model-count', text.includes('58 个'))
    check('admin-model-lifecycle', text.includes('已发布') && text.includes('人工发布') && text.includes('生命周期'))
    check('admin-model-identity', text.includes('JIT-Smart · 跨语言试用'))
    await shot(page, '18-admin-model')
    return { readyMs, bodySnippet: contentText(text).slice(contentText(text).indexOf('JIT-Smart · 跨语言试用'), contentText(text).indexOf('JIT-Smart · 跨语言试用') + 320) }
  }, { role: 'admin' })

  await runStep('13-admin-reports', '管理工作区：验证报告与数据集目录', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/admin/reports`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '验证报告', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '运行概览', 25000)
    await waitText(page, 'Average Precision', 25000)
    const readyMs = Date.now() - started
    const text = cleanText(await bodyText(page))
    check('report-fixed-batch', text.includes('1,853'))
    check('report-metrics', text.includes('ROC-AUC') && text.includes('Recall@20%LOC'))
    check('report-disclaimer', text.includes('不代表已确认缺陷') || text.includes('未经概率校准'))
    await shot(page, '19-admin-reports')
    const datasetStarted = Date.now()
    await page.goto(`${BASE}/#/admin/datasets/kamei14-git-v2-commons-cli/${IDS.cliDataset}`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: '数据集', exact: true }).waitFor({ timeout: 25000 })
    await waitText(page, '质量评价', 25000)
    await waitText(page, '完整性', 25000)
    const dsReadyMs = Date.now() - datasetStarted
    const dsText = cleanText(await page.locator('body').innerText())
    check('admin-datasets', dsText.includes('kamei14-git-v2-commons-cli') && dsText.includes('完整性'))
    await shot(page, '20-admin-datasets')
    return { readyMs, subTimings: { datasetMs: dsReadyMs }, bodySnippet: contentText(text).slice(contentText(text).indexOf('验证报告'), contentText(text).indexOf('验证报告') + 260) }
  }, { role: 'admin' })
}

async function offlineSteps(page) {
  await runStep('14-offline-pr-refresh', '离线恢复：PR 列表刷新失败保留缓存', async page => {
    const started = Date.now()
    await page.goto(`${BASE}/#/projects/${IDS.core}/prs`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('heading', { name: 'PR 列表', exact: true }).waitFor({ timeout: 25000 })
    const closed = page.getByText('已结束', { exact: true }).first()
    await closed.waitFor({ state: 'visible', timeout: 15000 })
    await closed.click()
    for (let index = 0; index < 3; index += 1) {
      const next = page.getByRole('button', { name: '下一页', exact: true }).first()
      await next.waitFor({ state: 'visible', timeout: 15000 })
      await next.click()
      await page.waitForTimeout(800)
    }
    await waitText(page, '#16546', 20000)
    const listReadyMs = Date.now() - started
    const refreshStarted = Date.now()
    await page.getByRole('button', { name: '刷新 PR 列表' }).click()
    await page.getByText(/PR_SOURCE_UNAVAILABLE/).first().waitFor({ timeout: 30000 })
    const refreshMs = Date.now() - refreshStarted
    const text = cleanText(await bodyText(page))
    check('offline-cache-retained', text.includes('#16546'))
    check('offline-refresh-error', text.includes('PR_SOURCE_UNAVAILABLE') || text.includes('远端检查未完成'))
    await shot(page, '21-offline-pr-refresh')
    const anchor = text.indexOf('远端检查未完成')
    return { readyMs: Date.now() - started, subTimings: { listMs: listReadyMs, refreshMs },
      bodySnippet: contentText(text).slice(Math.max(0, contentText(text).indexOf('远端检查未完成')), Math.max(0, contentText(text).indexOf('远端检查未完成')) + 220) }
  })
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ['--disable-gpu'] })
try {
  await mkdir(SHOTS, { recursive: true })
  await mkdir(DATA, { recursive: true })
  const userContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' })
  const adminContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' })
  userPage = await userContext.newPage()
  adminPage = await adminContext.newPage()
  attach(userPage, 'user')
  attach(adminPage, 'admin')

  await coreSteps(userPage)
  await adminSteps(adminPage)
  if (MODE === 'offline') await offlineSteps(userPage)

  const slow = steps.flatMap(step => {
    const items = []
    if (step.readyMs != null && step.readyMs > 3000) items.push({ id: step.id, title: step.title, view: 'ready', readyMs: step.readyMs })
    for (const [view, value] of Object.entries(step.subTimings || {})) {
      if (typeof value === 'number' && value > 3000) items.push({ id: step.id, title: step.title, view, readyMs: value })
    }
    return items
  })
  const failed = steps.filter(step => step.status !== 'passed').map(step => ({ id: step.id, error: step.error, checks: step.checks.filter(c => !c.ok) }))
  const summary = {
    mode: MODE,
    baseUrl: BASE,
    finishedAt: new Date().toISOString(),
    steps: steps.length,
    passed: steps.filter(step => step.status === 'passed').length,
    failed: failed.length,
    slowSteps: slow,
    checks: steps.reduce((sum, step) => sum + step.checks.length, 0),
    failedChecks: steps.reduce((sum, step) => sum + step.checks.filter(c => !c.ok).length, 0),
    consoleErrors: steps.reduce((sum, step) => sum + step.consoleErrors.length, 0),
    pageErrors: steps.reduce((sum, step) => sum + step.pageErrors.length, 0),
    apiErrors: steps.flatMap(step => step.apiErrors.map(entry => ({ step: step.id, ...entry }))),
  }
  await writeFile(path.join(DATA, `walkthrough-${MODE}.json`), JSON.stringify({
    summary, findings: findings.filter(item => item.step && steps.some(step => step.id === item.step)),
    steps,
  }, null, 2) + '\n', 'utf8')
  console.log(`\n${MODE}: ${summary.passed}/${summary.steps} passed, failedChecks=${summary.failedChecks}, slow=${slow.length}, apiErrors=${summary.apiErrors.length}`)
  if (summary.failed || summary.failedChecks) process.exitCode = 1
} finally {
  await browser.close()
}
