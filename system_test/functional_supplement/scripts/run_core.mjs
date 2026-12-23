/**
 * 功能测试补充套件（核心隔离服务段）：FS-01 ~ FS-08。
 *
 * 启动一次性隔离后端（临时 SQLite、模型副本、数据集副本）与前端开发服务，
 * 使用独立端口 19120 / 19121；执行数据配额、训练参数与切分、预测边界、
 * 管理训练工作台、模型停用边界和 GitHub Check 发布权限边界。
 * [AI生成] 本文件由 AI 生成，核心断言需人工复核。
 *
 * 一、本文件定位（给第一次接触本套件的同学）
 * - 属于「系统功能测试—补充套件」的核心段（FS-01~FS-08），用于补齐主套件（FT）未覆盖的
 *   配额、边界与异常输入；用例性质多为「边界 / 异常 / 反向（reverse=true）」。
 * - 本段全部通过 HTTP 接口断言（复用 supplement_lib.mjs 的请求封装与一次性账户夹具），
 *   其中 FS-05/FS-06 额外用浏览器（Playwright + 本机 msedge）打开管理端页面核对 UI 行为。
 *
 * 二、环境与依赖
 * - 后端由 frontend/e2e/server.py 启动（通过后端虚拟环境 Python 运行），数据库/产物/数据集
 *   全部指向 _run/core/ 下的临时目录，并开启仅限测试的 E2E 预测与训练评估模式；
 * - 前端用 npm run dev 启动，监听 19121 并把 /api 代理到隔离后端 127.0.0.1:19120；
 * - 依赖 Node.js 内置模块与 frontend/node_modules 中的 Playwright 1.64.0（msedge 通道）。
 *
 * 三、运行方式（仓库根目录执行）
 * - 全量：node system_test/functional_supplement/scripts/run_core.mjs
 * - 只跑部分：先设置环境变量 SUPPLEMENT_ONLY=FS-01,FS-05 再执行同一命令
 * - 结果写到 system_test/functional_supplement/results/core-results.json，截图写到 evidence/screenshots/
 */
import { join } from 'node:path'
import {
  BACKEND, FRONTEND, PYTHON, RUN_DIR, SHOTS_DIR, STAMP,
  GET, POST, PUT, PATCH, DELETE, check, ensureAdmin, ensureDir, errorText, launchBrowser,
  makeApi, newPage, publicMeta, randomSecret, registerUser, resetDir, runCase, screenshot,
  selectDefinitions, sleep, snippet, spawnTracked, stopChildren, until, waitForHttp, writeResults,
} from './supplement_lib.mjs'

// ---- 本段专用端口与运行目录（与主套件 18900/18901、预览段 19130/19131 均错开） ----
const BACKEND_PORT = 19120
const FRONTEND_PORT = 19121
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`
const FRONTEND_URL = `http://127.0.0.1:${FRONTEND_PORT}`
const RUN_ROOT = join(RUN_DIR, 'core') // 本段临时库、日志、产物都放在 _run/core 下
// 测试用小型 openstack-six-v1 CSV 表头（与真实导入 schema 字段一致）
const OPENSTACK_HEADER = 'commit_id,author_date,bugcount,ns,nd,nf,ent,la,ld'

// 生成若干行合法的 openstack-six-v1 CSV：commit_id 为 40 位十六进制，其余字段为小整数/小数；
// seed 用于让不同测试版本的 commit_id 互不重复
function openstackRows(rows = 2, seed = 0) {
  const lines = [OPENSTACK_HEADER]
  for (let index = 0; index < rows; index += 1) {
    const epoch = 1704067200 + (index % 2) * 86400
    const identity = (seed * 1000 + index + 1).toString(16).padStart(40, '0')
    lines.push(`${identity},${epoch},${index % 2},${1 + index % 3},${1 + index % 2},1,0.5,${4 + index},1`)
  }
  return lines.join('\n') + '\n'
}

// 启动核心段的隔离后端与前端：
// - 后端环境变量指定临时 catalog 数据库、模型产物目录、数据集目录与测试专用 E2E 开关；
// - 每次运行生成新的 JIT_SECRET_KEY（会话密钥），避免与其它环境共享；
// - 依次等待后端 /api/health 与前端首页可访问后返回日志路径。
async function startCore(children) {
  ensureDir(join(RUN_ROOT, 'logs'))
  const backendLog = join(RUN_ROOT, 'logs', 'backend.log')
  const frontendLog = join(RUN_ROOT, 'logs', 'frontend.log')
  const backendEnv = {
    ...process.env,
    PYTHONUTF8: '1',
    PYTHONIOENCODING: 'utf-8',
    JIT_SYNC_ALLOW_LOCAL: '1',
    JIT_CATALOG_DATABASE: join(RUN_ROOT, 'catalog.sqlite3'),
    JIT_ARTIFACT_ROOT: join(RUN_ROOT, 'artifacts'),
    JIT_DATASET_ROOT: join(RUN_ROOT, 'datasets'),
    JIT_E2E_PREDICTION_MODE: '1',
    JIT_E2E_TRAINING_EVALUATION_MODE: '1',
    JIT_FRONTEND_PORT: String(FRONTEND_PORT),
    JIT_SECRET_KEY: randomSecret(),
  }
  spawnTracked(children, {
    command: PYTHON,
    args: [join(FRONTEND, 'e2e', 'server.py'), String(BACKEND_PORT)],
    cwd: BACKEND,
    env: backendEnv,
    logFile: backendLog,
  })
  await waitForHttp(`${BACKEND_URL}/api/health`, 180000, '隔离后端', backendLog)
  spawnTracked(children, {
    command: 'npm run dev',
    args: [],
    cwd: FRONTEND,
    env: { ...process.env, JIT_FRONTEND_PORT: String(FRONTEND_PORT), JIT_API_PROXY_TARGET: BACKEND_URL },
    logFile: frontendLog,
    shell: true,
  })
  await waitForHttp(`${FRONTEND_URL}/`, 120000, '隔离前端', frontendLog)
  return { backendLog, frontendLog }
}

// 调用数据集异步导入接口提交 CSV（应为 202），然后轮询任务接口直到离开 queued/running；
// 返回任务终态对象（含 status、versions 或 error）
async function importOpenstack(api, datasetName, filename, csv) {
  const started = await POST(
    api,
    `/api/v1/user/dataset-imports?format=csv&filename=${encodeURIComponent(filename)}&schema=openstack-six-v1&dataset=${encodeURIComponent(datasetName)}`,
    csv,
    { 'Content-Type': 'text/csv' },
  )
  check(started.status === 202, `提交导入任务失败：HTTP ${started.status} ${errorText(started.body)}`)
  let task
  await until(async () => {
    const current = await GET(api, `/api/v1/user/dataset-imports/${started.body.taskId}`)
    task = current.body
    return !['queued', 'running'].includes(task.status)
  }, { timeout: 60000, interval: 150, label: `导入任务 ${filename}` })
  return task
}

// 在「可用数据 scope=usable」列表中按数据集名查找版本条目，找不到直接断言失败
async function userDataset(api, datasetName) {
  const list = await GET(api, '/api/v1/user/datasets?scope=usable')
  check(list.status === 200, `读取数据列表失败：HTTP ${list.status} ${errorText(list.body)}`)
  const item = (list.body.datasets || []).find(entry => entry.dataset === datasetName)
  check(item, `未找到数据集 ${datasetName}`)
  return item
}

// 从当前用户可选预测模型中挑选 openstack-six-v1 兼容且方法匹配的模型（默认逻辑回归 L2）
async function predictionModel(api, method = 'logistic-regression-l2-v1') {
  const models = await GET(api, '/api/v1/user/prediction-models')
  check(models.status === 200, `读取预测模型失败：HTTP ${models.status} ${errorText(models.body)}`)
  const item = (models.body.models || []).find(model =>
    model.featureSchemaVersion === 'openstack-six-v1' && model.method === method)
  check(item, `未找到可用的 openstack-six-v1 模型（method=${method}）`)
  return item
}

// 读取当前用户预测批次列表的 total（用于断言失败请求不新增批次）
async function batchTotal(api) {
  const list = await GET(api, '/api/v1/user/prediction-batches?limit=1')
  check(list.status === 200, `读取预测批次列表失败：HTTP ${list.status} ${errorText(list.body)}`)
  return list.body.total
}

// 统一错误断言：同时核对 HTTP 状态码与 body.error.code，失败时打印期望值与实际值
function expectError(response, status, code, label) {
  check(response.status === status, `${label}：期望 HTTP ${status}，实际 ${response.status} ${errorText(response.body)}`)
  check(response.body?.error?.code === code,
    `${label}：期望错误码 ${code}，实际 ${response.body?.error?.code ?? '无'} ${snippet(response.body)}`)
}

// 本段浏览器用例固定使用的桌面视口标识（仅记录到结果 meta）
const ADMIN_VIEWPORTS = '1440×900'

const DEFINITIONS = [
  // FS-01（功能点测试 / 边界型，含反向断言 reverse=true）
  // 目的：验证普通用户的「自有数据版本」名额上限为 20；管理员共享版本不占名额；
  //       第 21 次导入应以 QUOTA_EXCEEDED 失败且不新增版本；删除 1 个自有版本后应能恢复导入。
  // 步骤：注册新账户 → 读取初始列表限额与共享版本数 → 连续导入 20 份合法 CSV →
  //       再导入第 21 份并核对任务失败/错误码/自有数量仍为 20 → 删除 1 个自有版本 → 再导入成功恢复 20。
  {
    id: 'FS-01',
    reqId: 'UDW-03 / UDW-06',
    type: '功能点测试',
    name: '自有数据版本 20 个名额边界、共享版本不占名额与删除后恢复',
    nature: '边界',
    reverse: true,
    focus: false,
    precondition: '隔离服务已启动；新注册普通账户；存在管理员共享数据版本。',
    input: '20 份不同的合法 openstack-six-v1 小 CSV；第 21 份 CSV；删除其中 1 个自有版本后再导入 1 份。',
    steps: '记录初始列表上限与共享版本数；依次完成 20 次异步导入；核对自有 20 个且共享版本仍可见；提交第 21 次导入并观察终态；删除 1 个自有版本后再次导入。',
    expected: '列表限额为 20；第 20 个版本成功登记且共享版本不占名额；第 21 次导入失败并返回 QUOTA_EXCEEDED，不新增版本；删除 1 个自有版本后可以成功登记新版本。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run() {
      const api = await makeApi(BACKEND_URL)
      try {
        // Arrange：注册全新普通账户，读取列表限额（应为 20）与初始共享版本数（应大于 0）
        const user = await registerUser(api, 'quota')
        const initial = await GET(api, '/api/v1/user/datasets?scope=usable')
        check(initial.status === 200, `读取初始数据列表失败：${initial.status} ${errorText(initial.body)}`)
        check(initial.body.limit === 20, `列表限额应为 20，实际 ${initial.body.limit}`)
        const sharedBefore = (initial.body.datasets || []).filter(item => !item.mine).length
        check(sharedBefore > 0, '隔离环境缺少共享数据版本')

        // Act 1：连续导入 20 份不同数据集，填满自有版本名额，并记录生成的 version 标识
        const owned = []
        for (let index = 0; index < 20; index += 1) {
          const datasetName = `supp-quota-${STAMP}-${index}`
          const task = await importOpenstack(api, datasetName, `quota-${index}.csv`, openstackRows(2, index + 1))
          check(task.status === 'completed', `第 ${index + 1} 个版本导入未完成：${snippet(task.error ?? task)}`)
          check(task.versions?.length === 1, `第 ${index + 1} 个版本返回数量异常：${snippet(task.versions)}`)
          owned.push(task.versions[0].version)
        }
        // Assert：自有版本正好 20 个，且共享版本数量没有因为占名额而变化
        const atLimitMine = await GET(api, '/api/v1/user/datasets?scope=mine')
        check(atLimitMine.status === 200, `读取自有数据失败：${atLimitMine.status}`)
        check(atLimitMine.body.datasets.length === 20, `额度应允许 20 个自有版本，实际 ${atLimitMine.body.datasets.length}`)
        const atLimitUsable = await GET(api, '/api/v1/user/datasets?scope=usable')
        const sharedAtLimit = (atLimitUsable.body.datasets || []).filter(item => !item.mine).length
        check(sharedAtLimit === sharedBefore, `共享版本数量发生变化：${sharedBefore} → ${sharedAtLimit}`)

        // Act 2（反向）：第 21 次导入应因超限失败，错误码 QUOTA_EXCEEDED，自有数量保持 20
        const extraDataset = `supp-quota-${STAMP}-extra`
        const overflow = await importOpenstack(api, extraDataset, 'quota-extra.csv', openstackRows(2, 99))
        check(overflow.status === 'failed', `第 21 个版本应失败，实际 ${overflow.status} ${snippet(overflow)}`)
        check(overflow.error?.code === 'QUOTA_EXCEEDED',
          `超限错误码应为 QUOTA_EXCEEDED，实际 ${overflow.error?.code ?? '无'}`)
        const afterOverflow = await GET(api, '/api/v1/user/datasets?scope=mine')
        check(afterOverflow.body.datasets.length === 20, `超限后自有版本数应保持 20，实际 ${afterOverflow.body.datasets.length}`)

        // Act 3 + Assert：删除 1 个自有版本后剩 19 个，腾出名额后可再次导入并恢复到 20 个
        const removed = owned[0]
        const deletion = await DELETE(api, `/api/v1/user/datasets/${encodeURIComponent(removed)}`)
        check(deletion.status === 200 && deletion.body.deleted === removed,
          `删除自有版本失败：HTTP ${deletion.status} ${errorText(deletion.body)}`)
        const afterDelete = await GET(api, '/api/v1/user/datasets?scope=mine')
        check(afterDelete.body.datasets.length === 19, `删除后应剩 19 个自有版本，实际 ${afterDelete.body.datasets.length}`)

        const recoverName = `supp-quota-${STAMP}-recover`
        const recovered = await importOpenstack(api, recoverName, 'quota-recover.csv', openstackRows(2, 100))
        check(recovered.status === 'completed', `删除后重新导入失败：${snippet(recovered.error ?? recovered)}`)
        const finalMine = await GET(api, '/api/v1/user/datasets?scope=mine')
        check(finalMine.body.datasets.length === 20, `恢复后应回到 20 个自有版本，实际 ${finalMine.body.datasets.length}`)
        return {
          actual: `限额返回 20；连续登记 20 个自有版本，共享版本保持 ${sharedBefore} 个且不占名额；第 21 个导入任务失败，错误码 QUOTA_EXCEEDED，自有版本保持 20；删除 1 个版本后成功登记新版本，自有版本恢复为 20。`,
        }
      } finally {
        await api.dispose()
      }
    },
  },
  // FS-02（异常处理及容错性测试 / 异常型，反向，重点用例 focus=true）
  // 目的：验证训练切分参数、算法方法/参数校验与活动实验并发配额的边界拒绝，且所有失败请求都不新增实验。
  // 覆盖：切分预览非法（train=0、未知预设、缺比例、非整数比例）；
  //       训练请求非法（未知方法 404 ALGORITHM_UNKNOWN、未声明参数/越界参数 422 INPUT_INVALID、
  //       epochs 与多方法超过用户上限 429 QUOTA_EXCEEDED、同时给 preset 与 ratios 422 SPLIT_POLICY_INVALID）；
  //       已有一个活动实验时再创建第二个实验应被 429 QUOTA_EXCEEDED 拒绝；原任务可取消至 cancelled。
  {
    id: 'FS-02',
    reqId: 'DSP-01 / CTP-01 / UDW-03',
    type: '异常处理及容错性测试',
    name: '训练切分、受控参数与活动实验配额边界',
    nature: '异常',
    reverse: true,
    focus: true,
    precondition: '普通账户已登录；存在可训练的共享成熟标签数据集。',
    input: '默认切分预览；train=0/50/50、未知预设、缺一个比例、非整数比例等切分请求；未知方法、未声明参数、越界参数、超过用户上限的 epochs、5 个方法、同时提交 preset 与 ratios 的训练实验；一个活动单方法实验期间再次创建另一实验。',
    steps: '读取默认切分预览；依次提交非法切分与非法训练实验请求并核对错误码与错误类型；记录实验总数不变；创建一个活动实验后立即创建另一个实验，随后取消活动任务并轮询终态。',
    expected: '默认切分可用且使用 temporal-70-15-15；非法切分返回 SPLIT_POLICY_INVALID 或 INPUT_INVALID；未知方法返回 ALGORITHM_UNKNOWN；未声明/越界参数返回 INPUT_INVALID；超过用户上限返回 QUOTA_EXCEEDED；上述失败均不新增实验；活动实验存在时第二个实验被 QUOTA_EXCEEDED 拒绝，原任务可取消至 cancelled。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run() {
      const api = await makeApi(BACKEND_URL)
      try {
        // Arrange：注册普通用户，取共享成熟标签数据集版本；读取默认切分预览（应可用且为 temporal-70-15-15）
        await registerUser(api, 'train')
        const dataset = await userDataset(api, 'model-evaluation-labeled')
        const version = dataset.version
        const encodedVersion = encodeURIComponent(version)

        const defaultPreview = await GET(api, `/api/v1/user/datasets/${encodedVersion}/split-preview`)
        check(defaultPreview.status === 200 && defaultPreview.body.available === true,
          `默认切分预览应可用：${defaultPreview.status} ${snippet(defaultPreview.body)}`)
        check(defaultPreview.body.preset?.id === 'temporal-70-15-15',
          `默认切分预设异常：${defaultPreview.body.preset?.id}`)

        // Act + Assert 1：4 类非法切分预览参数应被拒绝（并核对具体状态码与错误码）
        const invalidSplits = [
          ['zero-train', `train=0&validation=50&test=50`, 422, 'SPLIT_POLICY_INVALID'],
          ['unknown-preset', `preset=random-70-15-15`, 422, 'SPLIT_POLICY_INVALID'],
          ['missing-test', `train=70&validation=15`, 422, 'SPLIT_POLICY_INVALID'],
          ['fractional', `train=70.5&validation=14.5&test=15`, 422, 'INPUT_INVALID'],
        ]
        for (const [label, query, status, code] of invalidSplits) {
          const response = await GET(api, `/api/v1/user/datasets/${encodedVersion}/split-preview?${query}`)
          expectError(response, status, code, `切分边界 ${label}`)
        }

        // 记录实验总数作为基线：后续所有被拒绝的训练请求都不应改变该数量
        const experimentsBefore = await GET(api, '/api/v1/user/training-experiments?limit=100')
        check(experimentsBefore.status === 200, `读取实验列表失败：${experimentsBefore.status}`)
        const countBefore = experimentsBefore.body.total

        // Act + Assert 2：6 类非法训练实验请求（未知方法/参数/配额/冲突切分）逐一核对错误码
        const payloadBase = { datasetVersion: version, splitPreset: 'temporal-70-15-15', metricSet: 'metric-set-v2' }
        const invalidExperiments = [
          ['unknown-method', { ...payloadBase, methods: [{ method: 'supplement-unknown-v1' }] }, 404, 'ALGORITHM_UNKNOWN'],
          ['unknown-param', { ...payloadBase, methods: [{ method: 'logistic-regression-l2-v1', params: { C: 1, extra: 2 } }] }, 422, 'INPUT_INVALID'],
          ['out-of-range', { ...payloadBase, methods: [{ method: 'logistic-regression-l2-v1', params: { C: 0 } }] }, 422, 'INPUT_INVALID'],
          ['user-epoch-cap', { ...payloadBase, methods: [{ method: 'mlp-v1', params: { epochs: 51 } }] }, 429, 'QUOTA_EXCEEDED'],
          ['too-many-methods', { ...payloadBase, methods: [
            { method: 'logistic-regression-l2-v1' }, { method: 'decision-tree-v1' },
            { method: 'random-forest-v1' }, { method: 'gaussian-naive-bayes-v1' },
            { method: 'gradient-boosting-v1' },
          ] }, 429, 'QUOTA_EXCEEDED'],
          ['conflicting-split', {
            datasetVersion: version, metricSet: 'metric-set-v2',
            splitPreset: 'temporal-70-15-15', splitRatios: { train: 65, validation: 20, test: 15 },
            methods: [{ method: 'decision-tree-v1' }],
          }, 422, 'SPLIT_POLICY_INVALID'],
        ]
        for (const [label, payload, status, code] of invalidExperiments) {
          const response = await POST(api, '/api/v1/user/training-experiments', payload)
          expectError(response, status, code, `训练请求 ${label}`)
        }
        const afterInvalid = await GET(api, '/api/v1/user/training-experiments?limit=100')
        check(afterInvalid.body.total === countBefore,
          `非法训练请求不应创建实验：${countBefore} → ${afterInvalid.body.total}`)

        // Act 3：创建一个合法的活动实验（mlp-v1，epochs=50），再立即创建第二个实验应被 429 拒绝
        const active = await POST(api, '/api/v1/user/training-experiments', {
          ...payloadBase, methods: [{ method: 'mlp-v1', params: { epochs: 50 } }],
        })
        check(active.status === 202, `创建活动实验失败：HTTP ${active.status} ${errorText(active.body)}`)
        const experimentId = active.body.experimentId
        const taskId = active.body.tasks?.[0]?.taskId
        check(experimentId && taskId, `活动实验响应缺少标识：${snippet(active.body)}`)
        const concurrent = await POST(api, '/api/v1/user/training-experiments', {
          ...payloadBase, methods: [{ method: 'decision-tree-v1' }],
        })
        expectError(concurrent, 429, 'QUOTA_EXCEEDED', '同时运行第二个实验')
        const afterConcurrent = await GET(api, '/api/v1/user/training-experiments?limit=100')
        check(afterConcurrent.body.total === countBefore + 1,
          `并发拒绝不应新增实验：期望 ${countBefore + 1}，实际 ${afterConcurrent.body.total}`)

        // Act 4 + Assert：取消原任务并轮询到终态应为 cancelled
        const cancel = await POST(api, `/api/v1/user/training-tasks/${encodeURIComponent(taskId)}/cancel`, {})
        check([200, 202].includes(cancel.status), `取消活动任务失败：HTTP ${cancel.status} ${errorText(cancel.body)}`)
        let cancelled = null
        await until(async () => {
          const view = await GET(api, `/api/v1/user/training-experiments/${encodeURIComponent(experimentId)}`)
          const task = view.body?.tasks?.[0]
          if (task && !['queued', 'running'].includes(task.status)) {
            cancelled = task
            return true
          }
          return false
        }, { timeout: 60000, interval: 250, label: '活动任务取消终态' })
        check(cancelled.status === 'cancelled', `任务终态应为 cancelled，实际 ${cancelled.status}`)
        return {
          actual: `默认切分 ${defaultPreview.body.preset.id} 可用；4 类非法切分与 6 类非法训练请求分别返回预期错误码且未新增实验（总数保持 ${countBefore}）；第 1 个 MLP 活动实验创建后，第 2 个实验被 429 QUOTA_EXCEEDED 拒绝；取消原任务后终态为 cancelled。`,
        }
      } finally {
        await api.dispose()
      }
    },
  },
  // FS-03（异常处理及容错性测试 / 边界型，反向，重点用例 focus=true）
  // 目的：验证预测阈值 0/1 两端边界行为，以及越界/类型错误/缺失参数的阈值请求被 422 INPUT_INVALID 拒绝。
  // 断言：阈值 0 标记全部可用标签记录、阈值 1 标记数为 0；两次合法预测均 201 且保留请求模型身份；
  //       7 类非法请求均 422 INPUT_INVALID 且批次总数不变（不保存新批次）。
  {
    id: 'FS-03',
    reqId: 'FIP-03 / UME-07',
    type: '异常处理及容错性测试',
    name: '预测阈值 0/1 边界与非法阈值拒绝',
    nature: '边界',
    reverse: true,
    focus: true,
    precondition: '普通账户已登录；存在共享成熟标签预测数据集与可用 openstack-six-v1 模型。',
    input: '阈值 0、1；阈值 -0.1、1.01、"0.5"、true、null 与缺失数据版本/模型标识。',
    steps: '记录批次总数；分别以边界阈值 0 和 1 创建批量预测并读取计数；分别提交非法阈值与缺少必要字段的请求；核对错误码与批次总数不变。',
    expected: '阈值 0 时所有可用标签记录均被标记，阈值 1 时标记数下降；非法阈值返回 422 INPUT_INVALID，缺少数据版本或模型返回 422 INPUT_INVALID，均不保存新批次。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run() {
      const api = await makeApi(BACKEND_URL)
      try {
        // Arrange：注册普通用户，取共享预测数据集与 openstack-six-v1 模型，并记录批次总数基线
        await registerUser(api, 'threshold')
        const dataset = await userDataset(api, 'e2e-prediction')
        const model = await predictionModel(api)
        const before = await batchTotal(api)

        // Act + Assert 1（边界）：阈值 0 应标记全部可用标签记录；阈值 1 应标记 0 条；模型身份保持请求值
        const zero = await POST(api, '/api/v1/user/prediction-batches', {
          datasetVersion: dataset.version, modelId: model.modelId, threshold: 0,
        })
        check(zero.status === 201, `阈值 0 预测失败：HTTP ${zero.status} ${errorText(zero.body)}`)
        const one = await POST(api, '/api/v1/user/prediction-batches', {
          datasetVersion: dataset.version, modelId: model.modelId, threshold: 1,
        })
        check(one.status === 201, `阈值 1 预测失败：HTTP ${one.status} ${errorText(one.body)}`)
        check(zero.body.threshold === 0 && one.body.threshold === 1, '阈值 0/1 未按原值保存')
        const flaggedZero = zero.body.counts?.flagged
        const flaggedOne = one.body.counts?.flagged
        const available = zero.body.counts?.labeledAvailable
        check(available > 0, `边界测试数据集应包含可用标签：${snippet(zero.body.counts)}`)
        check(flaggedZero === available, `阈值 0 应标记全部可用标签记录：期望 ${available}，实际 ${flaggedZero}`)
        check(flaggedOne === 0, `阈值 1 不应标记分数小于 1 的记录：实际 ${flaggedOne}`)
        check(zero.body.model?.modelId === model.modelId && one.body.model?.modelId === model.modelId,
          '批量预测未保留请求模型身份')

        const afterValid = await batchTotal(api)
        check(afterValid === before + 2, `两次合法边界预测应新增 2 个批次：${before} → ${afterValid}`)

        // Act + Assert 2（反向）：负值、>1、字符串、布尔、null、缺数据版本、缺模型共 7 类请求都应 422 INPUT_INVALID
        // 且批次总数保持 afterValid，不会被保存成新批次
        const invalid = [
          ['negative', { datasetVersion: dataset.version, modelId: model.modelId, threshold: -0.01 }],
          ['over-one', { datasetVersion: dataset.version, modelId: model.modelId, threshold: 1.01 }],
          ['string', { datasetVersion: dataset.version, modelId: model.modelId, threshold: '0.5' }],
          ['boolean', { datasetVersion: dataset.version, modelId: model.modelId, threshold: true }],
          ['null', { datasetVersion: dataset.version, modelId: model.modelId, threshold: null }],
          ['missing-dataset', { modelId: model.modelId, threshold: 0.5 }],
          ['missing-model', { datasetVersion: dataset.version, threshold: 0.5 }],
        ]
        for (const [label, payload] of invalid) {
          const response = await POST(api, '/api/v1/user/prediction-batches', payload)
          expectError(response, 422, 'INPUT_INVALID', `非法阈值/参数 ${label}`)
        }
        const afterInvalid = await batchTotal(api)
        check(afterInvalid === afterValid, `非法阈值请求不应保存批次：${afterValid} → ${afterInvalid}`)
        return {
          actual: `阈值 0 批次 flagged=${flaggedZero}/${available}，阈值 1 批次 flagged=${flaggedOne}，两次均 201 且保留模型 ${model.method}；7 类非法阈值/缺参请求均 422 INPUT_INVALID，批次总数保持 ${afterValid}。`,
        }
      } finally {
        await api.dispose()
      }
    },
  },
  // FS-04（异常处理及容错性测试 / 边界型，反向）
  // 目的：验证无标签 CSV 批量预测的输入校验与行数边界（20000 行上限）。
  // 断言：空文件、仅表头、非 UTF-8 字节、重复 recordId、含 bugcount 标签列、空表头字段均 422 INPUT_INVALID
  //       且不保存批次；20001 行返回 413 PREDICTION_TOO_LARGE 且不保存批次；20000 行成功 201 并保存 20000 条。
  {
    id: 'FS-04',
    reqId: 'UME-06 / FIP-02',
    type: '异常处理及容错性测试',
    name: '无标签 CSV 空文件、表头、编码、重复标识、标签列与 20000 行边界',
    nature: '边界',
    reverse: true,
    focus: false,
    precondition: '普通账户已登录；存在可用 openstack-six-v1 模型。',
    input: '0 字节文件、仅表头、非 UTF-8 字节、重复 recordId、包含 bugcount 标签列、表头空字段、20000 行合法 CSV 与 20001 行 CSV。',
    steps: '记录批次总数；依次上传非法 CSV 并核对错误码；核对批次总数不变；上传 20000 行与 20001 行无标签 CSV 并核对边界响应。',
    expected: '空文件、仅表头、非 UTF-8、重复标识、含标签列与空表头返回 422 INPUT_INVALID 且不保存批次；20000 行无标签 CSV 成功保存 20000 条记录；20001 行返回 413 PREDICTION_TOO_LARGE 且不保存批次。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run() {
      const api = await makeApi(BACKEND_URL)
      try {
        // Arrange：注册普通用户并取兼容模型；构造无标签 CSV 接口路径与批次总数基线
        await registerUser(api, 'csvbound')
        const model = await predictionModel(api)
        const path = `/api/v1/user/prediction-batches/unlabeled?modelId=${encodeURIComponent(model.modelId)}&threshold=0.5&filename=`
        const before = await batchTotal(api)
        // 6 类非法内容：0 字节、仅表头无数据、非 UTF-8 字节、重复 recordId、含 bugcount 标签列、表头首字段为空
        const bad = [
          ['empty', Buffer.alloc(0), 'empty.csv'],
          ['header-only', Buffer.from('recordId,ns,nd,nf,ent,la,ld\n', 'utf8'), 'header.csv'],
          ['non-utf8', Buffer.from([0xff, 0xfe, 0x00, 0x81]), 'bytes.csv'],
          ['duplicate-id', Buffer.from('recordId,ns,nd,nf,ent,la,ld\nsame,1,1,1,0.5,4,1\nsame,2,1,1,0.6,5,2\n', 'utf8'), 'dup.csv'],
          ['label-column', Buffer.from('recordId,ns,nd,nf,ent,la,ld,bugcount\na,1,1,1,0.5,4,1,0\n', 'utf8'), 'label.csv'],
          ['empty-header', Buffer.from(',ns,nd,nf,ent,la,ld\n1,1,1,1,0.5,4,1\n', 'utf8'), 'badheader.csv'],
        ]
        // Act + Assert 1（反向）：逐一上传非法 CSV，均应 422 INPUT_INVALID 且不新增批次
        for (const [label, buffer, filename] of bad) {
          const response = await POST(api, `${path}${filename}`, buffer, { 'Content-Type': 'text/csv' })
          expectError(response, 422, 'INPUT_INVALID', `非法无标签 CSV ${label}`)
        }
        const afterBad = await batchTotal(api)
        check(afterBad === before, `非法 CSV 不应保存批次：${before} → ${afterBad}`)

        // 构造指定行数的合法无标签 CSV（recordId + 六个特征列）
        const makeRows = (count) => {
          const lines = ['recordId,ns,nd,nf,ent,la,ld']
          for (let index = 0; index < count; index += 1) {
            const safe = 0.2 + (index % 50) / 100
            lines.push(`row-${index + 1},${1 + index % 3},${1 + index % 2},1,${safe.toFixed(2)},${4 + index % 7},1`)
          }
          return lines.join('\n') + '\n'
        }
        // Act + Assert 2（边界）：20001 行超出上限应 413 PREDICTION_TOO_LARGE 且不保存批次
        const rows20001 = makeRows(20001)
        const overflow = await POST(api, `${path}over.csv`, rows20001, { 'Content-Type': 'text/csv' })
        expectError(overflow, 413, 'PREDICTION_TOO_LARGE', '20001 行无标签 CSV')
        const afterOverflow = await batchTotal(api)
        check(afterOverflow === afterBad, `超限 CSV 不应保存批次：${afterBad} → ${afterOverflow}`)

        // Act + Assert 3（边界）：恰好 20000 行应成功 201，保存 20000 条记录并新增 1 个批次
        const rows20000 = makeRows(20000)
        const exact = await POST(api, `${path}exact.csv`, rows20000, { 'Content-Type': 'text/csv' })
        check(exact.status === 201, `20000 行边界应允许：HTTP ${exact.status} ${errorText(exact.body)}`)
        check(exact.body.counts?.records === 20000, `20000 行批次记录数异常：${snippet(exact.body.counts)}`)
        const afterExact = await batchTotal(api)
        check(afterExact === afterOverflow + 1, `20000 行预测应新增 1 个批次：${afterOverflow} → ${afterExact}`)
        return {
          actual: `6 类非法无标签 CSV 均 422 INPUT_INVALID，批次总数保持 ${before}；20001 行 CSV 返回 413 PREDICTION_TOO_LARGE 且批次总数保持 ${afterBad}；20000 行 CSV 返回 201，保存 20000 条无标签记录，批次总数 ${afterExact}。`,
        }
      } finally {
        await api.dispose()
      }
    },
  },
  // FS-05（功能点测试 / 正常型，正向，重点用例 focus=true）
  // 目的：验证管理端训练任务列表、成功任务详情与未授权访问边界。
  // 步骤：匿名与普通用户访问 /api/v1/training-tasks 应 401 AUTH_REQUIRED；管理员初始化并创建
  //       gaussian-naive-bayes-v1 任务，轮询到 succeeded 并检查 runId/AP 指标/登记模型；
  //       浏览器打开 #/admin/training，核对列表行、详情页（数据版本、业务运行、AP、ROC-AUC），
  //       返回列表应清除旧详情，直接刷新详情地址应恢复同一任务。
  {
    id: 'FS-05',
    reqId: 'AWW-01 / AWW-02 / TTM-04 / TTM-05',
    type: '功能点测试',
    name: '管理训练任务列表、成功任务详情与未授权访问边界',
    nature: '正常',
    reverse: false,
    focus: true,
    precondition: '隔离服务已初始化管理员；存在可训练的共享成熟标签数据集。',
    input: '匿名与普通用户读取训练任务接口；管理员创建逻辑回归训练任务；管理页训练任务列表与详情地址。',
    steps: '匿名和普通用户请求训练任务接口；管理员创建任务并轮询到 succeeded；打开管理端训练任务页，核对列表行并点击查看详情；返回列表后再直接刷新详情地址。',
    expected: '匿名与普通用户返回 401 AUTH_REQUIRED 且不泄露任务；管理员任务最终 succeeded 并记录指标与运行/数据身份；列表显示该任务，详情展示训练任务详情、数据版本、业务运行与指标；返回列表清除旧详情，直接刷新详情地址恢复同一任务。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run(ctx) {
      const anon = await makeApi(BACKEND_URL)
      const userApi = await makeApi(BACKEND_URL)
      let taskId
      try {
        // Arrange 1（反向/权限边界）：匿名访问训练任务列表与数据集列表都应 401 AUTH_REQUIRED
        const anonList = await GET(anon, '/api/v1/training-tasks')
        expectError(anonList, 401, 'AUTH_REQUIRED', '匿名访问训练任务列表')
        await registerUser(userApi, 'notadmin')
        const userList = await GET(userApi, '/api/v1/training-tasks')
        expectError(userList, 401, 'AUTH_REQUIRED', '普通用户访问训练任务列表')
        const anonDatasets = await GET(anon, '/api/v1/datasets')
        expectError(anonDatasets, 401, 'AUTH_REQUIRED', '匿名访问数据集列表')

        // Arrange 2：初始化管理员，挑选成熟标签数据集版本，提交 gaussian-naive-bayes-v1 训练任务
        await ensureAdmin(anon)
        const datasets = await GET(anon, '/api/v1/datasets')
        check(datasets.status === 200, `管理员读取数据集失败：${datasets.status} ${errorText(datasets.body)}`)
        const group = (datasets.body.datasets || []).find(item => item.dataset === 'model-evaluation-labeled')
        check(group?.versions?.length, '未找到 model-evaluation-labeled 数据集')
        const version = group.versions[0].version

        const method = 'gaussian-naive-bayes-v1'
        const created = await POST(anon, '/api/v1/training-tasks', {
          datasetVersion: version,
          method,
          metricSet: 'metric-set-v2',
          splitPreset: 'temporal-70-15-15',
          maturityPolicy: 'mature-only',
        })
        check(created.status === 202, `创建管理训练任务失败：HTTP ${created.status} ${errorText(created.body)}`)
        taskId = created.body.taskId
        check(taskId, `任务响应缺少 taskId：${snippet(created.body)}`)
        // Act：轮询任务接口直到进入终态；若失败/取消则立即抛出，避免空等
        let done = null
        await until(async () => {
          const current = await GET(anon, `/api/v1/training-tasks/${encodeURIComponent(taskId)}`)
          if (current.body?.status === 'succeeded') {
            done = current.body
            return true
          }
          if (['failed', 'cancelled', 'interrupted'].includes(current.body?.status)) {
            throw new Error(`训练任务未成功：${current.body.status} ${snippet(current.body.error)}`)
          }
          return false
        }, { timeout: 120000, interval: 500, label: '管理训练任务成功终态' })
        // Assert 1：成功任务应带运行标识、AP 指标数值，并已登记模型
        check(done.runId && done.artifactRunId, '成功任务缺少运行身份')
        check(done.metrics?.averagePrecision && typeof done.metrics.averagePrecision.value === 'number',
          '成功任务缺少 AP 指标')
        check(done.modelId, '管理员训练任务成功应已登记模型')

        // Assert 2（浏览器 UI）：打开管理端训练任务列表与详情，核对展示字段、返回列表清除旧详情、刷新恢复详情
        const { context, page } = await newPage(ctx.browser, FRONTEND_URL)
        try {
          await ensureAdmin(context.request)
          await page.goto(`${FRONTEND_URL}/#/admin/training`)
          await page.getByRole('heading', { name: '训练任务', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
          const row = page.locator(`#training-task-${taskId}`)
          await row.waitFor({ state: 'visible', timeout: 30000 })
          const rowText = (await row.innerText()).replace(/\s+/g, ' ').trim()
          check(rowText.includes(version), `训练任务列表未显示数据版本 ${version}：${rowText}`)
          await row.getByRole('button', { name: '查看', exact: true }).click()
          await page.getByRole('heading', { name: '训练任务详情', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
          await page.getByText('业务运行', { exact: true }).waitFor({ state: 'visible', timeout: 15000 })
          const detailText = (await page.locator('main').innerText()).replace(/\s+/g, ' ')
          check(detailText.includes(done.runId), '任务详情未显示业务运行标识')
          check(detailText.includes(version), '任务详情未显示数据版本')
          check(detailText.includes('AP'), '任务详情未显示 AP 指标')
          check(detailText.includes('ROC-AUC'), '任务详情未显示 ROC-AUC 指标')
          const shot = await screenshot(page, 'admin-training-detail-1440.png')
          await page.getByRole('button', { name: '返回任务列表', exact: true }).click()
          await page.getByRole('heading', { name: '训练任务', exact: true }).waitFor({ state: 'visible', timeout: 15000 })
          check(await page.getByRole('heading', { name: '训练任务详情', exact: true }).count() === 0,
            '返回列表后仍显示旧任务详情')
          await page.goto(`${FRONTEND_URL}/#/admin/training/${encodeURIComponent(taskId)}`)
          await page.reload()
          await page.getByRole('heading', { name: '训练任务详情', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
          await page.getByText(done.runId, { exact: false }).first().waitFor({ state: 'visible', timeout: 15000 })
          return {
            actual: `匿名与普通用户访问训练任务列表均 401 AUTH_REQUIRED；管理员创建任务 ${taskId} 最终 succeeded（方法 ${method}，数据版本 ${version}，runId ${done.runId.slice(0, 12)}…）；列表行显示数据版本，详情展示 AP/ROC-AUC、业务运行与数据版本；返回列表清除旧详情，刷新详情地址恢复同一任务。`,
            evidence: [shot],
          }
        } finally {
          await context.close()
        }
      } finally {
        await anon.dispose()
        await userApi.dispose()
      }
    },
  },
  // FS-06（业务流测试 / 异常型，反向）
  // 目的：走通管理端训练任务「创建 → 取消 → 重试 → 再取消」流程，确认重试生成新任务记录并保留父任务标识，
  //       原任务保持 cancelled 不被复活，重试任务复用相同方法/数据/参数且可再次取消。
  // 步骤：创建 mlp-v1（epochs=200）任务；在管理详情页点击「取消任务」并轮询到 cancelled；
  //       点击「重试」进入新任务地址并核对 parentTaskId=原任务、method/数据版本/epochs 不变；
  //       再取消重试任务至 cancelled，并确认原任务仍为 cancelled。
  {
    id: 'FS-06',
    reqId: 'TTM-03 / AWW-02',
    type: '业务流测试',
    name: '管理训练任务取消、显式重试与父任务保留',
    nature: '异常',
    reverse: true,
    focus: false,
    precondition: '管理员会话有效；存在可训练的共享成熟标签数据集；训练工作器空闲或可排队。',
    input: 'MLP（epochs=200）管理训练任务；在管理页取消任务；重试已取消任务；再次取消重试任务。',
    steps: '创建 MLP 训练任务并立即打开管理详情；点击取消任务并等待状态变为已取消；点击重试，核对新任务与父任务标识；再次取消重试任务并核对原任务仍可查询。',
    expected: '取消后任务终态为 cancelled；重试创建新的任务记录且父任务为原任务，方法、数据与参数不变；原任务保持已取消不被复活；重试任务可再次取消。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run(ctx) {
      // Arrange：初始化管理员，读取共享成熟数据集版本，创建 MLP（epochs=200）长任务
      const api = await makeApi(BACKEND_URL)
      try {
        await ensureAdmin(api)
        const datasets = await GET(api, '/api/v1/datasets')
        const group = (datasets.body.datasets || []).find(item => item.dataset === 'model-evaluation-labeled')
        const version = group?.versions?.[0]?.version
        check(version, '未找到 model-evaluation-labeled 数据集')

        const created = await POST(api, '/api/v1/training-tasks', {
          datasetVersion: version,
          method: 'mlp-v1',
          params: { epochs: 200 },
          metricSet: 'metric-set-v2',
          splitPreset: 'temporal-70-15-15',
          maturityPolicy: 'mature-only',
        })
        check(created.status === 202, `创建 MLP 管理任务失败：HTTP ${created.status} ${errorText(created.body)}`)
        const originalId = created.body.taskId

        // Act + Assert（浏览器 UI）：打开任务详情页 → 点击取消 → 轮询原任务终态为 cancelled
        const { context, page } = await newPage(ctx.browser, FRONTEND_URL)
        try {
          await ensureAdmin(context.request)
          await page.goto(`${FRONTEND_URL}/#/admin/training/${encodeURIComponent(originalId)}`)
          await page.getByRole('heading', { name: '训练任务详情', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
          const cancelButton = page.getByRole('button', { name: '取消任务', exact: true })
          await cancelButton.waitFor({ state: 'visible', timeout: 15000 })
          await cancelButton.click()
          await page.getByText('已取消', { exact: true }).first().waitFor({ state: 'visible', timeout: 60000 })
          let original = null
          await until(async () => {
            const current = await GET(api, `/api/v1/training-tasks/${encodeURIComponent(originalId)}`)
            original = current.body
            return original.status === 'cancelled'
          }, { timeout: 30000, interval: 300, label: '原任务取消终态' })

          // 点击「重试」：应跳转到一个新的任务详情地址，并保留父任务标识、方法、数据版本与参数
          const retryButton = page.getByRole('button', { name: '重试', exact: true })
          await retryButton.waitFor({ state: 'visible', timeout: 15000 })
          await retryButton.click()
          await page.waitForURL(new RegExp(`/#/admin/training/(?!${originalId}$)[^/]+`), { timeout: 15000 })
          const retriedId = decodeURIComponent(new URL(page.url()).hash.split('/admin/training/')[1])
          check(retriedId && retriedId !== originalId, `重试未进入新任务地址：${page.url()}`)
          await page.getByRole('heading', { name: '训练任务详情', exact: true }).waitFor({ state: 'visible', timeout: 30000 })
          await page.getByText(originalId, { exact: true }).first().waitFor({ state: 'visible', timeout: 15000 })
          const retried = await GET(api, `/api/v1/training-tasks/${encodeURIComponent(retriedId)}`)
          check(retried.status === 200, `读取重试任务失败：${retried.status}`)
          check(retried.body.parentTaskId === originalId, `重试任务父任务应为 ${originalId}，实际 ${retried.body.parentTaskId}`)
          check(retried.body.method === 'mlp-v1' && retried.body.datasetVersion === version,
            '重试任务未保留方法与数据版本')
          check(retried.body.parameters?.epochs === 200, `重试任务未保留 epochs=200：${snippet(retried.body.parameters)}`)
          // 再次取消重试任务并轮询至 cancelled；同时确认原任务仍保持 cancelled 未被复活
          const retryCancel = await POST(api, `/api/v1/training-tasks/${encodeURIComponent(retriedId)}/cancel`, {})
          check([200, 202].includes(retryCancel.status), `取消重试任务失败：${retryCancel.status} ${errorText(retryCancel.body)}`)
          let retriedDone = null
          await until(async () => {
            const current = await GET(api, `/api/v1/training-tasks/${encodeURIComponent(retriedId)}`)
            retriedDone = current.body
            return !['queued', 'running'].includes(retriedDone.status)
          }, { timeout: 60000, interval: 300, label: '重试任务取消终态' })
          check(retriedDone.status === 'cancelled', `重试任务终态应为 cancelled，实际 ${retriedDone.status}`)
          const originalAgain = await GET(api, `/api/v1/training-tasks/${encodeURIComponent(originalId)}`)
          check(originalAgain.body.status === 'cancelled', '原任务状态被重试改写')
          await page.getByText('已取消', { exact: true }).first().waitFor({ state: 'visible', timeout: 15000 })
          const shot = await screenshot(page, 'admin-training-retry-1440.png')
          return {
            actual: `原任务 ${originalId} 取消后终态 cancelled；界面点击重试进入新任务 ${retriedId}，父任务字段等于原任务且保留 mlp-v1/epochs=200/数据版本；重试任务再次取消为 cancelled，原任务保持 cancelled。`,
            evidence: [shot],
          }
        } finally {
          await context.close()
        }
      } finally {
        await api.dispose()
      }
    },
  },
  // FS-07（功能点测试 / 异常型，反向，重点用例 focus=true）
  // 目的：验证模型停用相关的业务边界——默认模型不可停用（409 DEFAULT_MODEL_REQUIRED）；
  //       非默认模型停用后用户可选列表移除该模型，新预测 409 MODEL_DISABLED 且不静默换模型、不新增批次；
  //       已保存的旧批次仍可读取原模型身份与分数；恢复启用后同输入新预测分数与原批次一致（误差 < 1e-12）。
  {
    id: 'FS-07',
    reqId: 'MC-08 / FIP-03 / MC-OWN',
    type: '功能点测试',
    name: '默认模型不可停用、停用后拒绝新预测且历史批次与模型身份保留',
    nature: '异常',
    reverse: true,
    focus: true,
    precondition: '隔离服务已有管理员与共享 openstack-six-v1 模型；普通用户已登录。',
    input: '管理员停用默认模型请求；用户使用非默认模型创建单条手工预测；管理员停用该模型后用户再次预测并读取旧批次；恢复启用后以相同输入再次预测。',
    steps: '识别默认与非默认可用模型；尝试停用默认模型并核对拒绝与状态不变；用户创建单条手工预测；管理员停用该模型；核对用户可选模型列表、旧批次可读性与新的相同预测请求被拒绝；恢复启用后再次预测。',
    expected: '默认模型停用返回 409 DEFAULT_MODEL_REQUIRED 且保持启用；非默认模型停用后不再出现在用户预测模型列表，新预测返回 409 MODEL_DISABLED 且不静默换模型、批次总数不变；已保存批次仍可读取原模型身份与分数；恢复后同输入新预测分数与原批次一致。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run() {
      const admin = await makeApi(BACKEND_URL)
      const user = await makeApi(BACKEND_URL)
      try {
        // Arrange：初始化管理员、注册普通用户；在模型目录中找出默认模型与一个可用的非默认候选模型
        await ensureAdmin(admin)
        await registerUser(user, 'modeloff')
        const modelsRes = await GET(admin, '/api/v1/models')
        check(modelsRes.status === 200, `管理员读取模型失败：${modelsRes.status} ${errorText(modelsRes.body)}`)
        const models = modelsRes.body.models || []
        const defaultModel = models.find(item => item.isDefault)
        check(defaultModel, '未找到默认模型')
        const candidate = models.find(item =>
          item.featureSchemaVersion === 'openstack-six-v1' && item.enabled && item.state === 'ready' && !item.isDefault)
        check(candidate, '未找到可用非默认 openstack-six-v1 模型')

        // Assert 1（反向）：尝试停用默认模型应 409 DEFAULT_MODEL_REQUIRED，且默认模型仍为启用/默认状态
        const disableDefault = await PATCH(admin, `/api/v1/models/${encodeURIComponent(defaultModel.modelId)}/policy`, { enabled: false })
        expectError(disableDefault, 409, 'DEFAULT_MODEL_REQUIRED', '停用默认模型')
        const afterDefault = await GET(admin, '/api/v1/models')
        const defaultStill = (afterDefault.body.models || []).find(item => item.modelId === defaultModel.modelId)
        check(defaultStill?.enabled === true && defaultStill?.isDefault === true, '默认模型停用被拒后状态发生变化')

        // Arrange：用户在候选模型仍启用时先用手工特征创建一条单条预测作为「停用前旧批次」
        const manual = {
          modelId: candidate.modelId, threshold: 0.5,
          source: { kind: 'manual', features: { ns: 1, nd: 1, nf: 1, ent: 0.5, la: 10, ld: 1 }, recordId: 'fs07-old' },
        }
        const oldCreated = await POST(user, '/api/v1/user/prediction-batches/single', manual)
        check(oldCreated.status === 201, `停用前单条预测失败：${oldCreated.status} ${errorText(oldCreated.body)}`)
        const oldBatchId = oldCreated.body.batchId
        const oldDetail = await GET(user, `/api/v1/user/prediction-batches/${encodeURIComponent(oldBatchId)}?limit=5`)
        check(oldDetail.status === 200 && oldDetail.body.records?.length === 1,
          `读取旧批次失败：${oldDetail.status} ${snippet(oldDetail.body)}`)
        const oldRisk = oldDetail.body.records[0].risk
        check(oldDetail.body.model?.modelId === candidate.modelId && typeof oldDetail.body.model?.runId === 'string' && oldDetail.body.model.runId.length > 0,
          '旧批次未保留原模型身份')

        // Act 1：管理员停用候选模型；失败时也要在 finally 里恢复启用，避免影响其它用例
        const disabled = await PATCH(admin, `/api/v1/models/${encodeURIComponent(candidate.modelId)}/policy`, { enabled: false })
        check(disabled.status === 200 && disabled.body.enabled === false,
          `停用候选模型失败：${disabled.status} ${errorText(disabled.body)}`)
        try {
          // Assert 2：停用后用户可选模型列表移除该模型；用该模型新预测 409 MODEL_DISABLED 且批次总数不变；
          //           已保存的旧批次仍能读取原分数与原模型身份（历史不被改写）
          const userModels = await GET(user, '/api/v1/user/prediction-models')
          check(userModels.status === 200, `读取用户预测模型失败：${userModels.status}`)
          check(!(userModels.body.models || []).some(item => item.modelId === candidate.modelId),
            '停用模型仍出现在用户可选预测模型中')
          const beforeReject = await batchTotal(user)
          const rejected = await POST(user, '/api/v1/user/prediction-batches/single', { ...manual, source: { ...manual.source, recordId: 'fs07-blocked' } })
          expectError(rejected, 409, 'MODEL_DISABLED', '停用模型新预测')
          const afterReject = await batchTotal(user)
          check(afterReject === beforeReject, `停用模型拒绝后不应保存批次：${beforeReject} → ${afterReject}`)
          const oldAgain = await GET(user, `/api/v1/user/prediction-batches/${encodeURIComponent(oldBatchId)}?limit=5`)
          check(oldAgain.status === 200 && oldAgain.body.records?.[0]?.risk === oldRisk &&
            oldAgain.body.model?.modelId === candidate.modelId, '停用后已保存批次或模型身份不可读/改变')
        } finally {
          const restored = await PATCH(admin, `/api/v1/models/${encodeURIComponent(candidate.modelId)}/policy`, { enabled: true })
          check(restored.status === 200 && restored.body.enabled === true,
            `恢复启用失败：${restored.status} ${errorText(restored.body)}`)
        }
        // Act 2 + Assert 3：恢复启用后用相同输入再预测一次，新批次分数应与旧批次一致且模型身份相同
        const newCreated = await POST(user, '/api/v1/user/prediction-batches/single', { ...manual, source: { ...manual.source, recordId: 'fs07-new' } })
        check(newCreated.status === 201, `恢复启用后预测失败：${newCreated.status} ${errorText(newCreated.body)}`)
        const newDetail = await GET(user, `/api/v1/user/prediction-batches/${encodeURIComponent(newCreated.body.batchId)}?limit=5`)
        check(newDetail.status === 200, `读取新批次失败：${newDetail.status}`)
        check(Math.abs(newDetail.body.records[0].risk - oldRisk) < 1e-12,
          `恢复启用后同输入分数变化：${oldRisk} vs ${newDetail.body.records[0].risk}`)
        check(newDetail.body.model?.modelId === candidate.modelId && newDetail.body.model?.runId === oldDetail.body.model?.runId,
          '恢复启用后新批次模型身份变化')
        return {
          actual: `停用默认模型返回 409 DEFAULT_MODEL_REQUIRED 且仍为默认/启用；停用 ${candidate.method} 后用户可选列表移除该模型，新预测 409 MODEL_DISABLED、批次总数不变；旧批次 ${oldBatchId} 仍返回原模型身份与分数 ${oldRisk.toFixed(6)}；恢复启用后同输入新预测分数一致。`,
        }
      } finally {
        await admin.dispose()
        await user.dispose()
      }
    },
  },
  // FS-08（异常处理及容错性测试 / 异常型，反向）
  // 目的：验证 GitHub Check 发布配置的默认关闭、权限边界与参数校验（未配置真实 GitHub App 凭据，
  //       仅验证隔离服务内的拒绝路径，不访问外部网络）。
  // 断言：新项目默认 enabled=false、owner 可管理（canManage=true）且无发布记录；
  //       非所有者/匿名 PUT 返回 403 CHECK_PUBLICATION_FORBIDDEN；缺 confirmPublic 返回
  //       409 CHECK_PUBLICATION_CONFIRM_REQUIRED；字段类型错误或携带未知 permissions 字段返回 422 INPUT_INVALID；
  //       未关联 GitHub 账户时开启返回 409 GITHUB_CONNECTION_REQUIRED；所有失败请求均不改变发布状态。
  {
    id: 'FS-08',
    reqId: 'GHP-01 / GHP-06',
    type: '异常处理及容错性测试',
    name: 'GitHub Check 发布默认关闭、二次确认、所有者与未关联账户边界',
    nature: '异常',
    reverse: true,
    focus: false,
    precondition: '隔离服务已启动；普通用户可创建公开仓库地址项目；未配置真实 GitHub App 凭据。',
    input: '项目所有者、非所有者与匿名用户对 GitHub Check 发布配置的 GET/PUT 请求；缺少公开确认、非法字段、未关联 GitHub 账户时开启请求。',
    steps: '创建项目并读取默认发布状态；由非所有者尝试开启；由所有者提交缺少 confirmPublic 的请求；提交不合法字段类型；在未关联 GitHub 账户时确认开启；最后核对发布状态仍为关闭且无发布记录。',
    expected: '项目默认关闭且所有者可管理、其他账户不可管理；非所有者开启返回 403 CHECK_PUBLICATION_FORBIDDEN；缺少确认返回 409 CHECK_PUBLICATION_CONFIRM_REQUIRED；非法字段返回 422 INPUT_INVALID；未关联 GitHub 账户返回 409 GITHUB_CONNECTION_REQUIRED；所有失败均不把发布开关置为开启，不产生发布记录或敏感凭据输出。',
    automation: 'system_test/functional_supplement/scripts/run_core.mjs',
    async run() {
      const owner = await makeApi(BACKEND_URL)
      const other = await makeApi(BACKEND_URL)
      const anon = await makeApi(BACKEND_URL)
      try {
        // Arrange：注册项目所有者、其他用户两个账户；所有者创建一个仅示例地址的项目（不触发网络）
        await registerUser(owner, 'checkown')
        await registerUser(other, 'checkother')
        const repoUrl = `https://github.com/example/supplement-check-${STAMP}`
        const created = await POST(owner, '/api/v1/repositories', { repositoryUrl: repoUrl, autoUpdate: false })
        check(created.status === 201, `创建项目失败：${created.status} ${errorText(created.body)}`)
        const repositoryId = created.body.repositoryId
        check(repositoryId, '创建项目响应缺少 repositoryId')

        // Assert 1：新项目默认关闭 Check 发布、所有者可管理、无发布记录；其他用户只能只读查看
        const initial = await GET(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`)
        check(initial.status === 200, `读取 Check 发布状态失败：${initial.status} ${errorText(initial.body)}`)
        check(initial.body.enabled === false && initial.body.canManage === true,
          `新项目应默认关闭且所有者可管理：${snippet(initial.body)}`)
        check(initial.body.lastPublication === null, '新项目不应有发布记录')

        const otherView = await GET(other, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`)
        check(otherView.status === 200 && otherView.body.canManage === false && otherView.body.enabled === false,
          `非所有者视图异常：${snippet(otherView.body)}`)
        // Act + Assert 2（反向/权限）：非所有者与匿名尝试开启都应 403 CHECK_PUBLICATION_FORBIDDEN
        const otherPut = await PUT(other, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: true, confirmPublic: true })
        expectError(otherPut, 403, 'CHECK_PUBLICATION_FORBIDDEN', '非所有者开启 Check 发布')

        const anonPut = await PUT(anon, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: true, confirmPublic: true })
        expectError(anonPut, 403, 'CHECK_PUBLICATION_FORBIDDEN', '匿名开启 Check 发布')

        // Act + Assert 3（反向/参数校验与账户前置）：缺公开确认、非法字段类型、附加未知权限字段、
        // 未关联 GitHub 账户四种请求分别返回 409 / 422 / 422 / 409，且最终发布状态仍为关闭且无发布记录
        const noConfirm = await PUT(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: true, confirmPublic: false })
        expectError(noConfirm, 409, 'CHECK_PUBLICATION_CONFIRM_REQUIRED', '缺少公开确认')
        const badFields = await PUT(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: true, confirmPublic: 'yes' })
        expectError(badFields, 422, 'INPUT_INVALID', '非法确认字段类型')
        const extraField = await PUT(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: true, confirmPublic: true, permissions: { admin: true } })
        expectError(extraField, 422, 'INPUT_INVALID', '客户端声明额外权限字段')

        const noGithub = await PUT(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: true, confirmPublic: true })
        expectError(noGithub, 409, 'GITHUB_CONNECTION_REQUIRED', '未关联 GitHub 账户时开启')
        const after = await GET(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`)
        check(after.status === 200 && after.body.enabled === false && after.body.lastPublication === null,
          `失败的开启请求不应改变发布状态：${snippet(after.body)}`)

        // 关闭请求应幂等返回 enabled=false
        const disable = await PUT(owner, `/api/v1/repositories/${encodeURIComponent(repositoryId)}/check-publication`, { enabled: false, confirmPublic: false })
        check(disable.status === 200 && disable.body.enabled === false, `关闭请求应幂等返回关闭状态：${disable.status}`)
        return {
          actual: `项目 ${repositoryId} 默认关闭且所有者可管理；非所有者与匿名开启均 403 CHECK_PUBLICATION_FORBIDDEN；缺确认 409 CHECK_PUBLICATION_CONFIRM_REQUIRED；非法字段与越权声明字段 422 INPUT_INVALID；未关联 GitHub 账户开启 409 GITHUB_CONNECTION_REQUIRED；最终仍为未开启且无发布记录。`,
        }
      } finally {
        await owner.dispose()
        await other.dispose()
        await anon.dispose()
      }
    },
  },
]

async function main() {
  const children = [] // 托管的后端/前端子进程列表，finally 中统一清理
  let browser
  try {
    // Arrange：清空本段运行目录并创建截图目录；启动隔离后端+前端并等待健康检查通过
    resetDir(RUN_ROOT)
    ensureDir(SHOTS_DIR)
    console.log('[setup] 启动隔离后端与前端（19120 / 19121）…')
    const { backendLog } = await startCore(children)
    browser = await launchBrowser()
    const ctx = { browser, backendLog } // 传给每条用例的执行上下文
    const definitions = selectDefinitions(DEFINITIONS)
    console.log(`[setup] 服务就绪，执行 ${definitions.length} 条补充用例`)
    // Act：按定义顺序逐条执行用例（runCase 内部捕获异常并给出 Passed/Failed）
    const entries = []
    for (const definition of definitions) {
      entries.push(await runCase(definition, ctx))
    }
    // Assert/落盘：写入 core-results.json 与 meta（端口、视口、隔离范围、浏览器）；有失败时进程退出码为 1
    const meta = publicMeta('core', {
      ports: { backend: BACKEND_PORT, frontend: FRONTEND_PORT },
      viewport: ADMIN_VIEWPORTS,
      dataScope: '一次性临时目录库、模型副本、数据集副本、一次性账户',
      browser: 'Microsoft Edge（Playwright headless）',
    })
    writeResults('core-results', entries, meta)
    const failed = entries.filter(item => item.status !== 'Passed').length
    console.log(`[done] core 共 ${entries.length} 条，通过 ${entries.length - failed}，失败 ${failed}`)
    process.exitCode = failed ? 1 : 0
  } catch (error) {
    console.error(error)
    process.exitCode = 1
  } finally {
    // 无论成功失败都关闭浏览器并结束托管子进程，避免端口被占用
    try {
      if (browser) await browser.close()
    } catch {
      // 浏览器可能已关闭。
    }
    stopChildren(children)
  }
}

process.on('SIGINT', () => { stopChildren([]) ; process.exit(130) })
process.on('SIGTERM', () => { stopChildren([]) ; process.exit(143) })

main()
