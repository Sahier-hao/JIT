// 本文件负责“读配置 + 校验环境”，是命令执行前的第一道关卡。
// 它从 VS Code 用户设置（jitCommitAnalysis.*）读取所有选项，并解析出实际可用的：
//   后端目录 backend、Python 解释器 python/pythonArgs、目录库 database、模型产物目录 artifacts，
//   以及可选的 modelId。任何一项缺失都返回带中文说明的 issue，而不是抛异常，
//   上层（extension.ts 的 runCheck / configure / selectModel）据此引导用户去配置。
// 数据流：settings.ts -> models.ts（列模型） / extension.ts（运行 pr-check-analyze 或 AI / 本机服务）。
import { existsSync } from 'node:fs'
import * as path from 'node:path'
import * as vscode from 'vscode'
import { DEEPSEEK_DEFAULT_BASE_URL, DEEPSEEK_DEFAULT_MODEL } from './ai'
import { resolvePython } from './python'

// 重新导出解释器相关工具，便于其它模块只从 settings 导入，同时保留与原 python.ts 的兼容。
export { defaultInterpreter, defaultPython, resolvePython } from './python'

// VS Code 配置命名空间：设置项完整名字是 jitCommitAnalysis.<字段>，见 package.json 的 configuration。
export const SETTINGS_SECTION = 'jitCommitAnalysis'

// CheckSettings 是“原始配置快照”：所有字段都已 trim/夹紧到合法范围，但还没检查磁盘路径是否存在。
export interface CheckSettings {
  // 是否在 Git HEAD 变化后自动分析最近一次提交。
  autoCheck: boolean
  // 后端目录设置，空字符串表示默认使用 <工作区>/backend。
  backendPath: string
  // 解释器设置，空字符串表示自动探测。
  pythonPath: string
  // 已登记模型 ID，空字符串表示尚未配置模型。
  modelId: string
  // 目录库路径，空字符串表示 <backend>/storage/catalog.sqlite3。
  databasePath: string
  // 模型产物根目录，空字符串表示 <backend>/artifacts。
  artifactRoot: string
  // 状态栏提醒阈值（0~1），默认 0.5。
  riskThreshold: number
  // 是否把可疑代码行写入 Problems 诊断。
  showCandidates: boolean
  // 是否在编辑器中高亮行级研究证据。
  showLineEvidence: boolean
  // 是否在编辑器行上方显示 JIT CodeLens。
  showCodeLens: boolean
  // 是否显式启用本机只读 PR 服务（默认 false，不发起任何网络请求）。
  localServiceEnabled: boolean
  // 本机服务地址，只允许 http://127.0.0.1:<port>。
  localServiceUrl: string
  // 本机服务请求超时（毫秒），夹紧到 500~30000。
  localServiceTimeoutMs: number
  // DeepSeek 模型名，默认 deepseek-chat。
  deepSeekModel: string
  // DeepSeek/OpenAI 兼容 API 根地址，默认 https://api.deepseek.com。
  deepSeekBaseUrl: string
}

// ResolvedSettings 是“可直接执行提交检查”的配置：路径已解析为绝对路径且已通过存在性校验。
export interface ResolvedSettings {
  autoCheck: boolean
  backend: string
  python: string
  pythonArgs: string[]
  modelId: string
  database: string
  artifacts: string
  riskThreshold: number
  showCandidates: boolean
  showLineEvidence: boolean
  showCodeLens: boolean
}

// ResolvedEnvironment 是“列表/分析所需的最小环境”：不要求 modelId，
// 选择模型（selectModel）或配置流程阶段只需要后端、解释器、目录库和产物目录。
export interface ResolvedEnvironment {
  backend: string
  python: string
  pythonArgs: string[]
  database: string
  artifacts: string
}

// ResolveResult / EnvironmentResolveResult 用“成功值或错误文案”二选一的结构表示结果，
// 调用方先判断 settings/environment 是否存在，再读取 issue 给用户提示。
export interface ResolveResult {
  settings: ResolvedSettings | null
  issue: string | null
}

export interface EnvironmentResolveResult {
  environment: ResolvedEnvironment | null
  issue: string | null
}

// readSettings 读取当前工作区（或指定 folder）的配置并做基础清洗：
// - 字符串统一 trim，避免用户输入多余空格导致路径找不到；
// - riskThreshold 非有限数时回退 0.5，否则夹紧到 [0,1]；
// - localServiceTimeoutMs 夹紧到 [500,30000] 毫秒；
// - DeepSeek 的模型名和地址为空时回退默认值。
// 这里只读配置，不访问网络、不检查路径是否存在，属于同步轻量操作。
export function readSettings(folder?: vscode.WorkspaceFolder): CheckSettings {
  const config = vscode.workspace.getConfiguration(SETTINGS_SECTION, folder?.uri)
  const threshold = config.get<number>('riskThreshold', 0.5)
  return {
    autoCheck: config.get<boolean>('autoCheck', true),
    backendPath: (config.get<string>('backendPath', '') ?? '').trim(),
    pythonPath: (config.get<string>('pythonPath', '') ?? '').trim(),
    modelId: (config.get<string>('modelId', '') ?? '').trim(),
    databasePath: (config.get<string>('databasePath', '') ?? '').trim(),
    artifactRoot: (config.get<string>('artifactRoot', '') ?? '').trim(),
    riskThreshold: Number.isFinite(threshold) ? Math.min(Math.max(threshold, 0), 1) : 0.5,
    showCandidates: config.get<boolean>('showCandidates', true),
    showLineEvidence: config.get<boolean>('showLineEvidence', true),
    showCodeLens: config.get<boolean>('showCodeLens', true),
    localServiceEnabled: config.get<boolean>('localServiceEnabled', false),
    localServiceUrl: (config.get<string>('localServiceUrl', 'http://127.0.0.1:8000') ?? '').trim(),
    localServiceTimeoutMs: Math.min(
      Math.max(config.get<number>('localServiceTimeoutMs', 5000), 500),
      30000,
    ),
    deepSeekModel: (config.get<string>('deepSeekModel', DEEPSEEK_DEFAULT_MODEL) ?? '').trim()
      || DEEPSEEK_DEFAULT_MODEL,
    deepSeekBaseUrl: (config.get<string>('deepSeekBaseUrl', DEEPSEEK_DEFAULT_BASE_URL) ?? '').trim()
      || DEEPSEEK_DEFAULT_BASE_URL,
  }
}

// resolveEnvironment 把原始配置解析成真实可用环境，逐步检查：
//   1) backend 目录下必须存在 jit_baseline 包（被分析仓库不一定自带后端，可通过设置指向别处）；
//   2) 能找到可执行的 Python 解释器（resolvePython，见 python.ts）；
//   3) 目录库 catalog.sqlite3 存在；
//   4) 模型产物根目录 artifacts 存在。
// 任何一步失败都返回 environment=null + 中文 issue，不抛异常；成功则返回解析后的路径。
/** 选择模型前先解析后端、解释器、目录库和产物目录；不要求已有模型。 */
export function resolveEnvironment(folder: vscode.WorkspaceFolder,
                                   settings: CheckSettings): EnvironmentResolveResult {
  // 默认后端目录是工作区下的 backend；用户配置了 backendPath 则使用配置值。
  const backend = settings.backendPath || path.join(folder.uri.fsPath, 'backend')
  // 检查 jit_baseline 目录，确保指向的是 JIT 项目后端而不是普通文件夹。
  if (!existsSync(path.join(backend, 'jit_baseline'))) {
    return {
      environment: null,
      issue: `后端目录不可用：${backend}。被分析仓库不必包含 backend；把 jitCommitAnalysis.backendPath 指向 JIT 项目的 backend 即可。`,
    }
  }
  // 按优先级探测 Python 解释器；探测内部有 5 秒超时与异常捕获。
  const python = resolvePython(backend, settings.pythonPath)
  if (!python) {
    return {
      environment: null,
      issue: '找不到可用的 Python 解释器，请设置 jitCommitAnalysis.pythonPath。',
    }
  }
  // 目录库和产物目录未配置时，按后端目录的标准结构推导默认路径。
  const database = settings.databasePath || path.join(backend, 'storage', 'catalog.sqlite3')
  if (!existsSync(database)) {
    return {
      environment: null,
      issue: `目录库不存在：${database}。请在「JIT: 配置提交后检查」里重新选择 JIT 项目的目录库。`,
    }
  }
  const artifacts = settings.artifactRoot || path.join(backend, 'artifacts')
  if (!existsSync(artifacts)) {
    return {
      environment: null,
      issue: `模型产物目录不存在：${artifacts}。请在配置里重新选择 JIT 项目的产物根目录。`,
    }
  }
  // 所有检查通过，返回解析好的环境与解释器启动参数。
  return {
    issue: null,
    environment: {
      backend,
      python: python.command,
      pythonArgs: python.args,
      database,
      artifacts,
    },
  }
}

// resolveSettings 在 resolveEnvironment 基础上再要求已配置 modelId。
// 模型 ID 决定用哪个已登记产物打分，留空时不能自动检查；不会替用户挑选或替换模型。
// 返回的 ResolvedSettings 同时保留诊断/装饰/CodeLens 等显示开关和提醒阈值。
/** 模型 ID、后端目录和解释器必须可用；其余路径按仓库结构推导。 */
export function resolveSettings(folder: vscode.WorkspaceFolder,
                                settings: CheckSettings): ResolveResult {
  // 先检查模型 ID：未配置时直接给出提示，不继续检查环境。
  if (!settings.modelId) {
    return { settings: null, issue: 'JIT 提交检查还需要配置模型 ID。' }
  }
  // 再校验后端、解释器、目录库和产物目录。
  const resolved = resolveEnvironment(folder, settings)
  if (!resolved.environment) {
    return { settings: null, issue: resolved.issue }
  }
  // 合并成可执行配置；modelId 使用用户保存的原始真实 ID，不做任何替换。
  return {
    issue: null,
    settings: {
      autoCheck: settings.autoCheck,
      backend: resolved.environment.backend,
      python: resolved.environment.python,
      pythonArgs: resolved.environment.pythonArgs,
      modelId: settings.modelId,
      database: resolved.environment.database,
      artifacts: resolved.environment.artifacts,
      riskThreshold: settings.riskThreshold,
      showCandidates: settings.showCandidates,
      showLineEvidence: settings.showLineEvidence,
      showCodeLens: settings.showCodeLens,
    },
  }
}
