// 本文件是 VS Code 扩展的入口和“总调度中心”。它把前面各模块串成完整产品链路：
//
// 1. 提交后检查（命令 -> 分析 -> 模型 -> 报告）：
//    Git HEAD 变化（watchGitState 监听 vscode.git 或 15s 轮询）或用户执行「检查最近一次提交」
//    -> runCheck() 读取 settings.ts 的配置、用 git 取 HEAD 与父提交 -> analyze.ts 启动后端
//    Python 执行 pr-check-analyze（使用 models.ts 选定的真实 modelId、目录库与产物目录）
//    -> 生成 JSON 报告 -> load() 解析 report.ts 并核对身份 -> showSummary() 更新状态栏/提醒。
// 2. 报告展示（报告 -> 编辑器/工作台）：
//    ReportTree 证据导航树、Problems 诊断(refreshDiagnostics)、行级证据高亮(refreshLineDecorations)、
//    CodeLens(ReviewCodeLensProvider)、快速修复(ReviewCodeActionProvider)、提交解释虚拟文档
//    (ExplanationProvider)、git blob diff(GitBlobProvider + openCommitFileDiff)、
//    工作台 Webview(WorkbenchProvider + workbench.ts)。
// 3. 模型选择：configure()/selectModel() -> models.ts listCommitModels() -> QuickPick -> 保存真实 modelId。
// 4. AI 辅助：generateAiExplain()/generateAiFix() -> ai.ts 构造提示词并调用 DeepSeek ->
//    结果写入 aiState 并刷新工作台；密钥仅存于 VS Code SecretStorage。
// 5. 本机只读 PR 联动：显式启用后 WorkbenchProvider.loadPullRequests/loadPullRequest 通过
//    localService.ts 的 LocalServiceClient 读取 127.0.0.1 上已保存的 PR 快照。
// 6. 生命周期：activate() 创建资源、注册命令/事件监听并恢复上次报告；deactivate() 清理定时器。
//
// 失败处理原则：配置/环境缺失给出中文提示并引导配置；报告身份 stale/unknown 时只读展示不标注；
// 子进程/Git/AI 错误被捕获并输出到 OutputChannel，不影响扩展其它功能；不自动修改源码或提交。
import * as vscode from 'vscode'
import { execFile } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { existsSync } from 'node:fs'
import { mkdir, readFile, readdir, unlink } from 'node:fs/promises'
import * as path from 'node:path'
import { promisify } from 'node:util'
import {
  identity, parseReport, validLine, type AnalysisCandidate, type AnalysisCommit,
  type AnalysisLineEvidence, type AnalysisLineRanking, type AnalysisLineTier,
  type CommitAnalysisReport, type IdentityResult,
} from './report'
import { buildAnalyzeCommand } from './command'
import { analyzeCommitRange, errorText } from './analyze'
import { candidateEntries, formatRisk, summarize } from './checker'
import { explanationMarkdown } from './explanation'
import { groupModels, listCommitModels, modelChoices, recommendedModels, type CommitModel } from './models'
import { lineEvidenceTargets, SEMANTIC_MODEL_NOTE, suggestionClipboardText } from './review'
import {
  buildCodeLensDescriptors, findCandidateForLocation, isJitDiagnosticSource,
  planReviewCodeActions,
} from './reviewActions'
import {
  lineRankingHoverText, renderWorkbench, EMPTY_AI_STATE,
  type WorkbenchAiState, type WorkbenchLocalState, type WorkbenchMessage,
} from './workbench'
import {
  aiOutputText, buildCodeSnippet, buildExplainPrompt, buildFixPrompt, callDeepSeek,
  DEEPSEEK_DEFAULT_BASE_URL, DEEPSEEK_DEFAULT_MODEL, languageForPath, MAX_SNIPPET_CHARS,
  redactSecret, validateDeepSeekKey,
  type AiCodeSnippet, type BuiltPrompt,
} from './ai'
import { LocalServiceClient, LocalServiceError, parseLocalServiceUrl } from './localService'
import {
  defaultInterpreter, readSettings, resolveEnvironment, resolveSettings, type CheckSettings,
  type ResolvedEnvironment,
} from './settings'

// execFile 的 Promise 包装，用于调用本地 git（rev-parse/status/show/rev-list 等）子进程。
const run = promisify(execFile)
// workspaceState 中保存“上次导入的报告路径”，重启 VS Code 后自动恢复只读视图。
const REPORT_KEY = 'jitReport.path'
// SecretStorage 中保存本机服务会话令牌的键名（不写入设置或日志）。
const LOCAL_SESSION_KEY = 'jitReport.localSession'
// SecretStorage 中保存 DeepSeek API Key 的键名（不写入设置、日志或 Webview）。
const DEEPSEEK_KEY_SECRET = 'jitReport.deepSeekKey'
// 允许导入的报告文件最大 64 MiB，防止误选大文件导致内存占用过高。
const MAX_BYTES = 64 * 1024 * 1024
// AI 读取单个源码文件（git show 或工作区文件）的最大字节数 1 MiB。
const MAX_AI_FILE_BYTES = 1024 * 1024
// 一次 AI 缺陷说明最多附带读取的源码文件数。
const MAX_AI_SOURCE_FILES = 3

// Node 是左侧“证据导航”树（jitReport.view）的节点类型：
// status 身份状态行、heading 分组标题、commit 提交、explanation 提交解释入口、candidate 可疑行。
type Node =
  | { kind: 'status' }
  | { kind: 'heading'; label: string }
  | { kind: 'commit'; commit: AnalysisCommit }
  | { kind: 'explanation'; commit: AnalysisCommit }
  | { kind: 'candidate'; candidate: AnalysisCandidate }

// 模块级单例状态：workbench 提供 Webview 刷新入口；localState 是工作台本机 PR 模式的状态快照。
let workbench: WorkbenchProvider | undefined
let localState: WorkbenchLocalState = {
  enabled: false,
  status: 'off',
  message: '本机服务模式默认关闭；只读取本地报告。',
  pullRequests: [],
  selected: null,
}

// ReportTree 实现 VS Code TreeDataProvider，把当前报告渲染为左侧“证据导航”树：
// 顶层依次是身份状态行、提交分组（每个提交下挂“查看提交解释”）、可疑代码行分组。
// 节点点击命令：提交 -> jitReport.openCommit（打开第一个改动文件），
// 解释 -> jitReport.showExplanation（打开只读 Markdown 虚拟文档），候选 -> jitReport.openCandidate（定位行）。
// refresh() 同时通知树和 Webview 重绘。
class ReportTree implements vscode.TreeDataProvider<Node> {
  private readonly changed = new vscode.EventEmitter<Node | undefined>()
  readonly onDidChangeTreeData = this.changed.event
  report: CommitAnalysisReport | null = null
  identity: IdentityResult | null = null
  reportPath = ''

  // refresh 发送树数据变更事件，并让工作台重绘（例如导入/检查/清除/身份变化后）。
  refresh(): void {
    this.changed.fire(undefined)
    workbench?.refresh()
  }

  // getChildren 根据节点层级返回子节点：根节点依次为状态行、提交标题+提交列表、候选标题+候选列表；
  // heading 没有子节点；commit 节点下一个子节点是 explanation 入口；其它为空。
  getChildren(element?: Node): Node[] {
    if (!this.report) return []
    if (!element) {
      return [
        { kind: 'status' },
        { kind: 'heading', label: `提交（${this.report.coverage.commitsScored}/${this.report.coverage.commitsTotal} 已评分）` },
        ...this.report.commits.map(commit => ({ kind: 'commit' as const, commit })),
        { kind: 'heading', label: `可疑代码行（${this.report.candidates.length}）` },
        ...this.report.candidates.map(candidate => ({ kind: 'candidate' as const, candidate })),
      ]
    }
    if (element.kind === 'heading') return []
    if (element.kind === 'commit') return [{ kind: 'explanation', commit: element.commit }]
    return []
  }

  // getTreeItem 把节点转成 TreeItem：设置标题、描述、悬停 tooltip、图标、contextValue 和点击命令。
  getTreeItem(element: Node): vscode.TreeItem {
    if (element.kind === 'status') {
      const item = new vscode.TreeItem(this.identity?.message ?? '未导入报告')
      item.iconPath = new vscode.ThemeIcon(
        this.identity?.state === 'match' ? 'pass' : this.identity?.state === 'stale' ? 'warning' : 'info')
      item.tooltip = [this.reportPath, ...this.report?.limitations ?? []].join('\n')
      return item
    }
    if (element.kind === 'heading') {
      const item = new vscode.TreeItem(element.label, vscode.TreeItemCollapsibleState.Expanded)
      item.iconPath = new vscode.ThemeIcon('list-unordered')
      return item
    }
    if (element.kind === 'commit') {
      const commit = element.commit
      const item = new vscode.TreeItem(
        `${commit.commitId.slice(0, 10)} ${commit.subject || '(no subject)'}`)
      item.description = `提交级预测分数 ${commit.risk.toFixed(3)} · ${commit.files} 个文件`
      item.tooltip = `${commit.authorName} · ${commit.time}\n提交级预测分数 ${commit.risk.toFixed(6)}（模型估计，不是缺陷概率）\n模型：${this.report?.model.name ?? '未提供'}`
      item.command = { command: 'jitReport.openCommit', title: '打开提交文件', arguments: [commit] }
      item.iconPath = new vscode.ThemeIcon('git-commit')
      item.contextValue = 'jitCommit'
      return item
    }
    if (element.kind === 'explanation') {
      const item = new vscode.TreeItem('查看提交解释')
      item.description = element.commit.commitId.slice(0, 10)
      item.tooltip = '只读展示提交 SHA、模型身份、提交级预测分数、中文摘要与 Top 特征贡献。'
      item.command = {
        command: 'jitReport.showExplanation',
        title: '查看提交解释',
        arguments: [element.commit],
      }
      item.iconPath = new vscode.ThemeIcon('book')
      item.contextValue = 'jitCommitExplanation'
      return item
    }
    const candidate = element.candidate
    const item = new vscode.TreeItem(`${candidate.path}:${candidate.line} · ${candidate.ruleId}`)
    item.description = candidate.message || candidate.evidence || '可疑代码行'
    item.tooltip = [
      `${candidate.evidenceKind === 'model-line' ? '模型' : '规则'} ID：${candidate.ruleId}`,
      `说明：${candidate.message || '静态规则命中'}`,
      `命中证据：${candidate.evidence || '未提供'}`,
      candidate.suggestion?.rationale ?? '',
    ].filter(Boolean).join('\n\n')
    item.command = { command: 'jitReport.openCandidate', title: '打开可疑代码行位置', arguments: [candidate] }
    item.iconPath = new vscode.ThemeIcon('location')
    item.contextValue = 'jitCandidate'
    return item
  }
}

// 模块级资源与状态：在 activate() 中创建，在事件回调/命令处理中共享。
let tree: ReportTree
let extensionContext: vscode.ExtensionContext
// 右侧状态栏项：显示未配置/待检查/分析中/分数/失败/首个提交等状态，点击可触发对应命令。
let statusBar: vscode.StatusBarItem
// Problems 面板诊断集合（id 'jit'）。
let diagnostics: vscode.DiagnosticCollection
// 编辑器行上方 CodeLens 提供器。
let codeLensProvider: ReviewCodeLensProvider | undefined
// PR 行级排序三档装饰类型（top/elevated/baseline）与本地行级研究证据装饰类型。
let lineDecorations: Record<AnalysisLineTier, vscode.TextEditorDecorationType> | undefined
let lineEvidenceDecoration: vscode.TextEditorDecorationType | undefined
// 已应用装饰的行数计数（供测试/激活 API getState 使用）。
let decoratedLines = 0
let decoratedEvidenceLines = 0
// OutputChannel：记录检查开始/失败、模型列表不可用、AI 生成/失败等日志。
let outputChannel: vscode.OutputChannel
// 当前工作区的 Git 仓库根目录（startWatching 时解析），以及最近一次记录的 HEAD SHA。
let repoRoot: string | null = null
let lastHead: string | null = null
// 自动检查防抖定时器（1500ms）；checking/pendingCheck 用作并发保护：
// 检查进行中再次触发时只标记 pendingCheck，结束后 800ms 再补跑一次。
let checkTimer: NodeJS.Timeout | undefined
let checking = false
let pendingCheck = false
// 配置缺失只弹一次警告（用户修正或重新加载前不重复打扰）。
let missingConfigNotified = false
// 每次打开解释虚拟文档递增序号，避免旧文档 URI 缓存冲突。
let explanationSequence = 0
// AI 面板状态与序号：aiSequence 用于丢弃过期请求结果（用户连续发起多次 AI 调用时只保留最新一次）；
// aiReportKey 记录当前 AI 状态所属的报告身份，切换报告时重置面板。
let aiState: WorkbenchAiState = { ...EMPTY_AI_STATE }
let aiSequence = 0
let aiReportKey = ''

// ExplanationProvider 是只读虚拟 Markdown 文档的内容提供器（scheme: jit-commit-explanation）：
// showExplanation() 用 put(key, markdown) 缓存内容并返回虚拟 URI，
// 再用 vscode.window.showTextDocument(uri) 以预览方式打开，不落盘、不修改工作区文件。
// 文档内容由 explanation.ts 的 explanationMarkdown 生成，报告文本只作为纯文本数据。
/** 只读虚拟 Markdown 文档；报告内容只作为文本数据，不注入 Webview 或命令。 */
class ExplanationProvider implements vscode.TextDocumentContentProvider {
  private readonly values = new Map<string, string>()
  private readonly changed = new vscode.EventEmitter<vscode.Uri>()
  readonly onDidChange = this.changed.event

  // put 以 key 缓存内容并构造 jit-commit-explanation://<key>.md 虚拟 URI。
  put(key: string, content: string): vscode.Uri {
    this.values.set(key, content)
    return vscode.Uri.parse(`jit-commit-explanation:/${key}.md`)
  }

  // provideTextDocumentContent 根据 URI 路径去掉前导 / 和 .md 后缀查找缓存内容，找不到时返回提示文本。
  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.values.get(uri.path.replace(/^\//, '').replace(/\.md$/, ''))
      ?? '提交解释不可用。'
  }

  // dispose 释放缓存和事件发射器。
  dispose(): void {
    this.values.clear()
    this.changed.dispose()
  }
}

let explanationProvider: ExplanationProvider

// GitBlobProvider 是供 vscode.diff 读取指定 Git 提交中只读文件内容的内容提供器
// （scheme: jit-git-blob）。openCommitFileDiff() 先把父提交/当前提交的文件文本 put 进内存，
// 再调用 vscode.diff 打开左右对比，不修改工作树文件。
/** 供 vscode.diff 读取指定 git 提交中的只读文件内容。 */
class GitBlobProvider implements vscode.TextDocumentContentProvider {
  private readonly values = new Map<string, string>()

  // put 以完整虚拟 URI 字符串为键缓存内容，返回该 URI 供 diff 使用。
  put(key: string, content: string): vscode.Uri {
    const uri = vscode.Uri.parse(`jit-git-blob:/${encodeURIComponent(key)}`)
    this.values.set(uri.toString(), content)
    return uri
  }

  // provideTextDocumentContent 读取缓存的文件文本；不存在时返回空字符串。
  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.values.get(uri.toString()) ?? ''
  }

  // dispose 清空缓存。
  dispose(): void {
    this.values.clear()
  }
}

let gitBlobProvider: GitBlobProvider | undefined

// readGitBlob 异步读取 git 仓库 root 在提交 ref 中某个相对路径的文件内容：
// 使用 `git -C root show ref:path`，最大 8 MiB、超时 10 秒；
// 包含 NUL 字节视为二进制文件返回 null；任何失败（文件不存在、ref 无效等）返回 null。
async function readGitBlob(root: string, ref: string, relativePath: string): Promise<string | null> {
  try {
    const { stdout } = await run('git', ['-C', root, 'show', `${ref}:${relativePath}`], {
      env: gitEnv(), maxBuffer: 8 * 1024 * 1024, timeout: 10_000,
    })
    const text = String(stdout)
    return text.includes('\0') ? null : text
  } catch {
    return null
  }
}

// openCommitFileDiff 在工作台点击“查看 diff”时打开该提交中某文件的只读 Git diff：
// 校验目标提交 commitId 是 40 位 SHA 且属于当前报告的提交；路径必须通过 safeAiRelativePath；
// 需要当前本地 Git 仓库 root 与 gitBlobProvider；
// 用 `git rev-list --parents -n 1 <commitId>` 找父提交（首提交 parent 为 null，左侧为空内容），
// 再分别读取父提交和当前提交的文件内容（左/右），调用 vscode.diff 打开对比；
// 任何校验失败或读取不到内容都给出中文警告并返回，不抛未捕获异常。
async function openCommitFileDiff(commitId: string, relativePath: string): Promise<void> {
  const report = tree.report
  const safe = safeAiRelativePath(relativePath)
  if (!report || !/^[a-f0-9]{40}$/i.test(commitId) || !report.commits.some(item => item.commitId === commitId)) {
    void vscode.window.showWarningMessage('目标文件不属于当前报告的提交。')
    return
  }
  if (!safe) {
    void vscode.window.showWarningMessage('目标文件路径无效，拒绝打开 diff。')
    return
  }
  const folder = workspaceFolder()
  const root = repoRoot ?? (folder ? await gitRoot(folder) : null)
  if (!root || !gitBlobProvider) {
    void vscode.window.showWarningMessage('当前没有可用的本地 Git 仓库，无法打开该提交 diff。')
    return
  }
  let parent: string | null = null
  try {
    const { stdout } = await run('git', ['-C', root, 'rev-list', '--parents', '-n', '1', commitId], { env: gitEnv(), timeout: 10_000 })
    const parts = stdout.trim().split(/\s+/)
    if (parts[0]?.toLowerCase() !== commitId.toLowerCase()) throw new Error('commit mismatch')
    parent = parts[1] ?? null
  } catch {
    void vscode.window.showWarningMessage('该提交不在当前本地 Git 仓库中，无法打开 diff（导入的 PR 报告请回到 Web 或使用行号定位）。')
    return
  }
  // 读取左右两侧文本：左为父提交（无父时为空），右为目标提交；两边都读不到才报错。
  const rightText = await readGitBlob(root, commitId, safe)
  const leftText = parent ? await readGitBlob(root, parent, safe) : ''
  if (rightText === null && (leftText === null || leftText === '')) {
    void vscode.window.showWarningMessage(`无法读取该提交中的文件内容：${safe}`)
    return
  }
  const left = gitBlobProvider.put(`${parent ?? 'empty'}:${safe}`, leftText ?? '')
  const right = gitBlobProvider.put(`${commitId}:${safe}`, rightText ?? '')
  await vscode.commands.executeCommand('vscode.diff', left, right, `${safe} (${commitId.slice(0, 8)})`)
}

// WorkbenchProvider 负责“JIT 审查工作台”Webview 的生命周期与消息桥接：
// - resolveWebviewView 在侧栏视图创建时保存 view、开启脚本、监听 Webview 消息并首次渲染；
// - refresh() 读取当前设置/报告/身份/本机状态/AI 状态，生成随机 nonce 后调用 renderWorkbench 输出 HTML；
// - receive() 是 Webview 消息入口：逐条校验消息类型和参数，再调用对应命令或内部函数；
// - client() 构造只读 LocalServiceClient（要求用户已显式启用本机服务）；
// - loadPullRequests()/loadPullRequest() 异步加载本机 PR 列表/详情，用 AbortController 取消上一次请求，
//   并用 this.localRequest === controller 判定当前请求仍是最新，避免旧响应覆盖新状态。
class WorkbenchProvider implements vscode.WebviewViewProvider {
  private view: vscode.WebviewView | undefined
  private localRequest: AbortController | undefined

  // resolveWebviewView 设置 Webview 选项（仅允许脚本，不加载本地资源）、监听消息并立即渲染一次。
  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view
    view.webview.options = { enableScripts: true, localResourceRoots: [] }
    view.webview.onDidReceiveMessage((message: unknown) => this.receive(message))
    this.refresh()
  }

  // refresh 重新渲染工作台 HTML：
  // - 没有工作区或未启用 localServiceEnabled 时，本机状态回到默认关闭；
  // - 已启用时校验 localServiceUrl（非法地址把本地状态置为 error，但保留启用标记显示错误）；
  // - 生成 18 字节随机 nonce 供 CSP 使用；把当前报告、身份、本机状态、AI 状态交给 renderWorkbench。
  refresh(): void {
    if (!this.view) return
    const folder = workspaceFolder()
    const settings = folder ? readSettings(folder) : null
    if (!settings?.localServiceEnabled) {
      localState = {
        enabled: false,
        status: 'off',
        message: '本机服务模式默认关闭；只读取本地报告。',
        pullRequests: [],
        selected: null,
      }
    } else {
      try {
        parseLocalServiceUrl(settings.localServiceUrl)
        localState = {
          ...localState,
          enabled: true,
          status: localState.status === 'error' ? 'error' : localState.status,
          message: localState.status === 'error'
            ? localState.message
            : '已显式启用，只允许访问 127.0.0.1；所有交互保持只读。',
        }
      } catch (error) {
        localState = {
          enabled: true,
          status: 'error',
          message: error instanceof Error ? error.message : '本机服务地址无效',
          pullRequests: [],
          selected: null,
        }
      }
    }
    const nonce = randomBytes(18).toString('hex')
    this.view.webview.html = renderWorkbench(
      tree?.report ?? null,
      tree?.identity ?? null,
      nonce,
      localState,
      aiState,
    )
  }

  // receive 处理 Webview 发来的消息（未知/非法消息静默忽略）：
  // openCandidate(定位行)、openFileDiff(打开提交 diff)、copySuggestion(复制模板建议)、
  // copyAiResult(复制 AI 文本)、aiExplain/aiFix(AI 生成)、
  // 以及 importReport/refresh/selectModel/setDeepSeekKey/clearDeepSeekKey/checkHead/
  // loadPullRequests/selectPullRequest 等命令。消息参数都先做类型与范围校验再使用。
  private async receive(raw: unknown): Promise<void> {
    if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) return
    const message = raw as Partial<WorkbenchMessage> & Record<string, unknown>
    if (message.type === 'openCandidate') {
      if (typeof message.path !== 'string' || !message.path
          || !Number.isSafeInteger(message.line) || Number(message.line) < 1) return
      await openAt(message.path, Number(message.line))
      return
    }
    if (message.type === 'openFileDiff') {
      if (typeof message.path !== 'string' || !message.path || typeof message.commitId !== 'string') return
      await openCommitFileDiff(message.commitId, message.path)
      return
    }
    if (message.type === 'copySuggestion') {
      if (typeof message.path !== 'string' || !message.path
          || !Number.isSafeInteger(message.line) || Number(message.line) < 1
          || typeof message.ruleId !== 'string') return
      await copySuggestionForLocation(message.path, Number(message.line), message.ruleId)
      return
    }
    if (message.type === 'copyAiResult') {
      // 只有当前 AI 状态为 ready 且有内容时才允许复制，复制文本带来源标签与声明。
      if (aiState.status !== 'ready' || !aiState.content.trim()) {
        void vscode.window.showWarningMessage('当前没有可复制的 AI 内容。')
        return
      }
      const kind = aiState.kind === 'explain' ? 'explain' : 'fix'
      const text = aiOutputText(
        kind, aiState.model || DEEPSEEK_DEFAULT_MODEL, aiState.target, aiState.content,
      )
      await vscode.env.clipboard.writeText(text)
      void vscode.window.showInformationMessage(
        kind === 'fix' ? '已复制 AI 建议文本；不会修改代码。' : '已复制 AI 内容文本；不会修改代码。')
      return
    }
    if (message.type === 'aiExplain') {
      await vscode.commands.executeCommand('jitReport.aiExplain')
      return
    }
    if (message.type === 'aiFix') {
      // 带 path/line 时针对工作台候选行；都不带时针对当前编辑器选区/当前行。
      if (message.path !== undefined || message.line !== undefined) {
        if (typeof message.path !== 'string' || !message.path
            || !Number.isSafeInteger(message.line) || Number(message.line) < 1) return
        await generateAiFix({ path: message.path, line: Number(message.line) })
      } else {
        await generateAiFix()
      }
      return
    }
    // 其余无参/简单命令：导入、重新核对身份、选择模型、密钥管理、手动检查、本机 PR 读取。
    if (message.type === 'importReport') {
      await importReport()
    } else if (message.type === 'refresh') {
      await recomputeIdentity()
    } else if (message.type === 'selectModel') {
      await vscode.commands.executeCommand('jitReport.selectModel')
    } else if (message.type === 'setDeepSeekKey') {
      await vscode.commands.executeCommand('jitReport.setDeepSeekKey')
    } else if (message.type === 'clearDeepSeekKey') {
      await vscode.commands.executeCommand('jitReport.clearDeepSeekKey')
    } else if (message.type === 'checkHead') {
      await runCheck('manual')
    } else if (message.type === 'loadPullRequests') {
      await this.loadPullRequests()
    } else if (message.type === 'selectPullRequest' && typeof message.snapshotId === 'string') {
      await this.loadPullRequest(message.snapshotId)
    }
  }

  // client 构造本机只读服务客户端：
  // 没有工作区或用户未启用 localServiceEnabled 时抛 LOCAL_SERVICE_DISABLED；
  // 会话令牌通过回调从 SecretStorage 异步读取，超时时间来自设置。
  private client(): LocalServiceClient {
    const folder = workspaceFolder()
    if (!folder) throw new LocalServiceError('LOCAL_SERVICE_DISABLED', '当前没有工作区')
    const settings = readSettings(folder)
    if (!settings.localServiceEnabled) {
      throw new LocalServiceError('LOCAL_SERVICE_DISABLED', '本机服务模式未启用')
    }
    return new LocalServiceClient(
      settings.localServiceUrl,
      () => Promise.resolve(extensionContext.secrets.get(LOCAL_SESSION_KEY)),
      settings.localServiceTimeoutMs,
    )
  }

  // loadPullRequests 异步加载本机 PR 列表：
  // 先取消上一次未完成的请求（this.localRequest?.abort()），新建 AbortController 并置 loading 状态；
  // await client().listPullRequests(signal) 成功后更新列表与 ready 文案；
  // 若请求已被取消（signal.aborted）直接返回；失败（未经取消）把状态置为 error 并显示错误消息；
  // 清理 localRequest 后调用 refresh() 更新界面。
  private async loadPullRequests(): Promise<void> {
    this.localRequest?.abort()
    const controller = new AbortController()
    this.localRequest = controller
    localState = { ...localState, status: 'loading', message: '正在读取本机 PR…' }
    this.refresh()
    try {
      const pullRequests = await this.client().listPullRequests(controller.signal)
      if (controller.signal.aborted) return
      localState = {
        enabled: true,
        status: 'ready',
        message: pullRequests.length ? '本机 PR 列表只读加载完成。' : '本机服务没有已保存的可浏览 PR。',
        pullRequests,
        selected: null,
      }
    } catch (error) {
      if (controller.signal.aborted) return
      localState = {
        ...localState,
        status: 'error',
        message: error instanceof Error ? error.message : '本机服务不可用',
      }
    }
    if (this.localRequest === controller) this.localRequest = undefined
    this.refresh()
  }

  // loadPullRequest 异步加载单个固定 PR 快照：
  // 同样取消上一次请求并置 loading；成功后从 files 中取 path（缺失用“文件 N”占位）、
  // 从每个文件的 patch 取前 4000 字符作为 diff 摘要、从 analyses 中取 syncId；
  // 失败/取消的处理与 loadPullRequests 相同。
  private async loadPullRequest(snapshotId: string): Promise<void> {
    this.localRequest?.abort()
    const controller = new AbortController()
    this.localRequest = controller
    localState = { ...localState, status: 'loading', message: '正在读取固定 PR 快照…' }
    this.refresh()
    try {
      const result = await this.client().pullRequest(snapshotId, controller.signal)
      if (controller.signal.aborted) return
      const files = result.files.map((item, index) => {
        if (item && typeof item === 'object') {
          const value = item as Record<string, unknown>
          return typeof value.path === 'string' ? value.path : `文件 ${index + 1}`
        }
        return `文件 ${index + 1}`
      })
      const diffs = result.files.flatMap(item => {
        if (!item || typeof item !== 'object') return []
        const value = item as Record<string, unknown>
        return typeof value.patch === 'string' ? [value.patch.slice(0, 4000)] : []
      })
      localState = {
        ...localState,
        status: 'ready',
        message: '固定 PR 快照已加载；没有提供任何写操作。',
        selected: {
          snapshotId,
          title: String(result.pullRequest.title ?? snapshotId),
          files,
          analyses: result.analyses.map((item, index) =>
            item && typeof item === 'object' && typeof (item as Record<string, unknown>).syncId === 'string'
              ? String((item as Record<string, unknown>).syncId)
              : `分析 ${index + 1}`),
          diffs,
        },
      }
    } catch (error) {
      if (controller.signal.aborted) return
      localState = {
        ...localState,
        status: 'error',
        message: error instanceof Error ? error.message : 'PR 快照读取失败',
      }
    }
    if (this.localRequest === controller) this.localRequest = undefined
    this.refresh()
  }
}

// workspaceFolder 返回当前打开的第一个工作区根目录（扩展按单仓库工作区设计）。
function workspaceFolder(): vscode.WorkspaceFolder | undefined {
  return vscode.workspace.workspaceFolders?.[0]
}

// gitEnv 复制当前进程环境变量，并移除 VS Code 宿主/其它工具注入的 GIT_CONFIG_* 变量，
// 避免外部 git 配置污染 rev-parse/status/show 等只读解析结果。
/** 本地只读 Git 核对不继承宿主注入的命令行配置，避免 GIT_CONFIG_* 污染解析。 */
function gitEnv(): NodeJS.ProcessEnv {
  const env = { ...process.env }
  for (const key of Object.keys(env)) {
    if (key === 'GIT_CONFIG_PARAMETERS' || key === 'GIT_CONFIG_COUNT'
      || key.startsWith('GIT_CONFIG_KEY_') || key.startsWith('GIT_CONFIG_VALUE_')) {
      delete env[key]
    }
  }
  return env
}

// gitHead 异步读取 workspace 根目录当前 HEAD 的完整 SHA；git 失败或输出为空时返回 null。
async function gitHead(folder: string): Promise<string | null> {
  try {
    const { stdout } = await run('git', ['-C', folder, 'rev-parse', 'HEAD'], { env: gitEnv() })
    return stdout.trim() || null
  } catch {
    return null
  }
}

// gitDirty 异步判断工作树是否有未提交改动（git status --porcelain 输出非空即为 dirty）；
// 读取失败返回 null 而不是 false——身份核对时宁可标为 unknown 拒绝定位，也不在可能已改动的代码上标注。
async function gitDirty(folder: string): Promise<boolean | null> {
  try {
    const { stdout } = await run('git', ['-C', folder, 'status', '--porcelain'], { env: gitEnv() })
    return stdout.trim().length > 0
  } catch {
    // 读不到工作树状态时不能当作“干净”：宁可拒绝定位，也不在可能已改动的代码上标注。
    return null
  }
}

// gitPathStatus 查询单个相对路径在工作树中的状态（空字符串表示与 HEAD 一致）；
// 失败返回特殊标记 'git-status-failed'，调用方据此避免跳转行号。
/** 单个路径在工作树中的状态；空表示与 HEAD 一致。 */
async function gitPathStatus(folder: string, relativePath: string): Promise<string> {
  try {
    const { stdout } = await run('git', ['-C', folder, 'status', '--porcelain', '--', relativePath], { env: gitEnv() })
    return stdout.trim()
  } catch {
    return 'git-status-failed'
  }
}

// insideWorkspace 把相对路径解析到工作区根目录 root 内，并检查结果仍在 root 之下；
// 越界（如 ../）或解析到其它目录时返回 null，用于阻止路径穿越打开工作区外文件。
function insideWorkspace(root: string, relativePath: string): string | null {
  const resolvedRoot = path.resolve(root)
  const absolute = path.resolve(resolvedRoot, relativePath)
  if (absolute !== resolvedRoot && !absolute.startsWith(resolvedRoot + path.sep)) return null
  return absolute
}

// recomputeIdentity 异步重新核对“报告目标提交”与当前工作区 HEAD/工作树状态：
// - 没有报告时清空 identity/诊断/装饰并刷新树与 CodeLens；
// - 有报告时读取当前 HEAD 与 dirty 状态，调用 report.ts 的 identity() 得到 match/dirty/stale/unknown，
//   然后刷新树、Problems 诊断、编辑器行装饰和 CodeLens。
// 在保存文件、刷新命令、清理仓库或工作台“重新核对”按钮时调用。
async function recomputeIdentity(): Promise<void> {
  if (!tree.report) {
    tree.identity = null
    diagnostics?.clear()
    clearLineDecorations()
    tree.refresh()
    codeLensProvider?.refresh()
    return
  }
  const folder = workspaceFolder()
  const head = folder ? await gitHead(folder.uri.fsPath) : null
  const dirty = folder ? await gitDirty(folder.uri.fsPath) : null
  tree.identity = identity(tree.report, head, dirty)
  tree.refresh()
  await refreshDiagnostics()
  await refreshLineDecorations()
  codeLensProvider?.refresh()
}

// load 异步读取并导入一份分析报告 JSON：
// - 先用 workspace.fs.stat 检查文件大小，超过 MAX_BYTES（64 MiB）直接拒绝；
// - readFile 读 UTF-8 文本 -> JSON.parse -> parseReport 严格校验，任何格式问题抛错给调用方提示；
// - 报告身份键（headSha:runId:analysisId）变化时重置 AI 面板状态（保留密钥配置标记）并递增 aiSequence，
//   丢弃旧报告的进行中 AI 请求结果；
// - 保存到 tree.report/reportPath 与 workspaceState（下次启动可恢复），再 recomputeIdentity 刷新所有视图；
// - silent=true（自动检查/启动恢复）时不弹“已导入”提示，否则显示提交/候选/目标提交摘要。
async function load(pathValue: string, silent = false): Promise<void> {
  const stat = await vscode.workspace.fs.stat(vscode.Uri.file(pathValue))
  if (stat.size > MAX_BYTES) throw new Error('报告超过 64 MiB，拒绝读取')
  const raw = await readFile(pathValue, 'utf8')
  const parsed = parseReport(JSON.parse(raw))
  const nextKey = `${parsed.repository.headSha}:${parsed.model.runId}:${parsed.analysisId}`
  if (nextKey !== aiReportKey) {
    aiReportKey = nextKey
    aiSequence += 1
    aiState = { ...EMPTY_AI_STATE, keyConfigured: aiState.keyConfigured }
  }
  tree.report = parsed
  tree.reportPath = pathValue
  await extensionContext.workspaceState.update(REPORT_KEY, pathValue)
  await recomputeIdentity()
  if (silent) return
  const target = tree.report.repository.headSha.slice(0, 12)
  vscode.window.showInformationMessage(
    `已导入 ${tree.report.commits.length} 个提交、${tree.report.candidates.length} 条可疑代码行（目标提交 ${target}）。`)
}

// openAt 在编辑器中定位到报告中的某个文件行号（点击候选/行级证据行时调用）：
// 前置校验（任何一项失败都弹出中文提示并返回）：
//   - 必须已有报告；身份必须是 match 或 dirty（stale/unknown 拒绝在当前代码上定位）；
//   - 程序化重新读取当前 HEAD，必须仍等于报告 headSha（防止身份计算后 HEAD 又变化）；
//   - 路径必须解析在工作区内（insideWorkspace 防穿越）；
//   - 若该文件在工作树中有未提交改动（gitPathStatus 非空），不跳转到报告行号（effectiveLine=null），
//     只以只读方式打开文件；
//   - 若行号超出文档行数，或文档已被修改（isDirty），或 codeText 与当前行文本不一致，
//     不跳行号并给出警告，避免把旧行号定位到新内容。
// 最后调用 vscode.window.showTextDocument 以预览方式打开并选中目标行行首；文件打不开时提示不可用。
async function openAt(relativePath: string, line: number | null, codeText?: string): Promise<void> {
  const report = tree.report
  if (!report) { vscode.window.showWarningMessage('先导入 JIT 提交分析报告。'); return }
  if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') {
    vscode.window.showWarningMessage(tree.identity?.message ?? '报告身份未核对，不在当前代码上定位。')
    return
  }
  const folder = workspaceFolder()
  if (!folder) { vscode.window.showWarningMessage('当前没有工作区，无法定位文件。'); return }
  // 定位前再核对一次 HEAD，并确认 tree.report 没有被并发替换成另一份报告。
  if (await gitHead(folder.uri.fsPath) !== report.repository.headSha || tree.report !== report) {
    vscode.window.showWarningMessage('当前 Git HEAD 已变化，报告保留为只读。')
    return
  }
  const absolute = insideWorkspace(folder.uri.fsPath, relativePath)
  if (absolute === null) {
    vscode.window.showWarningMessage(`路径越出工作区，拒绝打开：${relativePath}`)
    return
  }
  let effectiveLine = line
  if (line !== null) {
    const status = await gitPathStatus(folder.uri.fsPath, relativePath)
    if (status) {
      vscode.window.showWarningMessage(
        `${relativePath} 在工作树中有未提交改动（${String(status).split(String.fromCharCode(10))[0]}）；按报告快照只读打开，不跳到报告行号。`)
      effectiveLine = null
    }
  }
  try {
    const document = await vscode.workspace.openTextDocument(vscode.Uri.file(absolute))
    const options: vscode.TextDocumentShowOptions = { preview: true }
    if (effectiveLine !== null) {
      // 校验行号范围；过期行号直接停止，不打开到错误行。
      if (!validLine(document.getText(), effectiveLine)) {
        vscode.window.showWarningMessage(`${relativePath} 只有 ${document.lineCount} 行，报告行号 ${effectiveLine} 已过期。`)
        return
      }
      // 文档有未保存修改或行文本与报告 codeText 不一致时，只打开文件但不选中行号。
      if (document.isDirty || (codeText !== undefined && document.lineAt(effectiveLine - 1).text !== codeText)) {
        vscode.window.showWarningMessage('当前文件内容已变化，报告保留为只读。')
      } else {
        const position = new vscode.Position(effectiveLine - 1, 0)
        options.selection = new vscode.Range(position, position)
      }
    }
    await vscode.window.showTextDocument(document, options)
  } catch {
    vscode.window.showWarningMessage(`文件不可用：${relativePath}`)
  }
}

// copySuggestionForLocation 按 路径+行号(+规则 ID) 查找报告候选，生成静态模板建议文本并写入剪贴板；
// 只复制文本，不修改源码；候选不存在或没有 suggestion 时警告并返回。
async function copySuggestionForLocation(relativePath: string, line: number, ruleId?: string): Promise<void> {
  const report = tree.report
  const candidate = report ? findCandidateForLocation(report, relativePath, line, ruleId) : null
  const text = candidate ? suggestionClipboardText(candidate) : null
  if (!text) {
    void vscode.window.showWarningMessage('当前报告没有这条候选的修复建议文本。')
    return
  }
  await vscode.env.clipboard.writeText(text)
  void vscode.window.showInformationMessage('已复制修复建议文本；不会修改代码。')
}

// importReport 导入报告：未传路径时弹出文件选择对话框（只选单个 json）；
// 用户取消返回；选中后调用 load()，任何失败（读取/解析/格式校验）显示“导入失败：原因”。
async function importReport(pathValue?: string): Promise<void> {
  let target = pathValue
  if (!target) {
    const picked = await vscode.window.showOpenDialog({
      canSelectMany: false, filters: { 'JIT 报告': ['json'] }, title: '选择提交分析报告',
    })
    if (!picked?.length) return
    target = picked[0].fsPath
  }
  try { await load(target) }
  catch (error) { vscode.window.showErrorMessage(`导入失败：${error instanceof Error ? error.message : String(error)}`) }
}

// input 是 showInputBox 的简单封装：带标题、默认值、提示文字和 ignoreFocusOut（切出窗口不丢输入）。
async function input(title: string, value?: string, prompt?: string): Promise<string | undefined> {
  return vscode.window.showInputBox({ title, value, prompt, ignoreFocusOut: true })
}

// copyAnalyzeCommand 交互式收集生成报告所需参数并复制一条终端命令到剪贴板：
// 依次询问后端目录、Python 可执行文件、基准提交（默认 HEAD~10）、目标提交（默认 HEAD）、
// 已登记模型 ID、目录库、产物根目录和输出路径；任一步取消即中止。
// 使用 command.ts 的 buildAnalyzeCommand 生成带引号的命令（与真实执行共享校验），
// 扩展自身只复制命令不运行；校验失败（如空值/换行）显示错误。
async function copyAnalyzeCommand(): Promise<void> {
  const folder = workspaceFolder()?.uri.fsPath ?? process.cwd()
  const backend = await input('后端目录', `${folder}/backend`)
  if (backend === undefined) return
  const python = await input('Python 可执行文件', defaultInterpreter(backend))
  if (python === undefined) return
  const base = await input('基准提交', 'HEAD~10')
  if (base === undefined) return
  const head = await input('目标提交', 'HEAD')
  if (head === undefined) return
  const modelId = await input('已登记模型 ID', '', '从管理工作区的模型详情复制真实 modelId')
  if (modelId === undefined) return
  const database = await input('目录库路径', `${backend}/storage/catalog.sqlite3`)
  if (database === undefined) return
  const artifactRoot = await input('模型产物根目录', `${backend}/artifacts`)
  if (artifactRoot === undefined) return
  const output = await input('报告输出路径', `${folder}/jit-report.json`)
  if (output === undefined) return
  try {
    const command = buildAnalyzeCommand({
      backend, python, repo: folder, base, head, modelId, database, artifactRoot, output,
    })
    await vscode.env.clipboard.writeText(command)
    vscode.window.showInformationMessage('报告生成命令已复制。请在后端 Python 环境运行，再用「JIT: 导入提交分析报告」导入结果。')
  } catch (error) {
    vscode.window.showErrorMessage(`无法生成命令：${error instanceof Error ? error.message : String(error)}`)
  }
}

// samePath 比较两个路径是否指向同一位置：统一 resolve 后在 Windows 上做小写比较（大小写不敏感）。
function samePath(left: string, right: string): boolean {
  const a = path.resolve(left)
  const b = path.resolve(right)
  return process.platform === 'win32' ? a.toLowerCase() === b.toLowerCase() : a === b
}

// withinRoot 判断 target 是否位于 root 目录内（允许等于 root 本身）；用于防止读取根目录外文件。
function withinRoot(root: string, target: string): boolean {
  const relative = path.relative(root, target)
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative))
}

// firstLines 取文本前 count 行非空内容并 trim 后以空格拼接，用于把较长的 stderr/错误压缩成单行提示；
// 没有有效行时退回文本前 300 字符。
function firstLines(text: string, count = 4): string {
  const lines = text.split(/\r?\n/).map(line => line.trim()).filter(Boolean)
  return lines.slice(0, count).join(' ') || text.slice(0, 300)
}

// setStatus 更新状态栏文字、tooltip、点击命令，并在 warning=true 时使用警告背景色；
// 每次调用都会 show() 确保状态栏可见。
function setStatus(text: string, tooltip: string, command: string, warning = false): void {
  statusBar.text = text
  statusBar.tooltip = tooltip
  statusBar.command = command
  statusBar.backgroundColor = warning ? new vscode.ThemeColor('statusBarItem.warningBackground') : undefined
  statusBar.show()
}

// updateIdleStatus 设置“空闲/待检查”状态：未配置模型时提示去配置；已配置时根据 autoCheck 开关显示不同 tooltip，
// 点击状态栏都会触发检查。在初始化、保存配置、切换模型、切换自动检查时调用。
function updateIdleStatus(settings: CheckSettings): void {
  if (!settings.modelId) {
    setStatus('$(shield) JIT 未配置', '点击配置提交后自动检查', 'jitReport.configure')
    return
  }
  setStatus('$(shield) JIT 待检查',
    settings.autoCheck ? '提交后自动检查已开启；点击立即检查' : '自动检查已关闭；点击立即检查',
    'jitReport.checkHead')
}

// gitChangedPaths 异步解析 `git status --porcelain` 输出，返回工作树中已改动（含未暂存/已暂存/重命名目标）的
// 相对路径集合（统一正斜杠、去掉 git 输出对含空格/中文路径的引号）。
// 失败时返回空集合：调用方保留全部候选，让 Problems 与报告保持一致（不会因 git 失败把所有文件当干净）。
/** 工作树里已改动的文件不画报告行号，避免把旧快照标到新内容上。 */
async function gitChangedPaths(root: string): Promise<Set<string>> {
  const changed = new Set<string>()
  try {
    const { stdout } = await run('git', ['-C', root, 'status', '--porcelain'], { env: gitEnv() })
    for (const line of stdout.split(/\r?\n/)) {
      if (!line.trim()) continue
      // porcelain 格式前 3 个字符是状态码和空格，第 4 个字符起是路径。
      let value = line.slice(3).trim()
      // 重命名格式 "旧 -> 新" 只取新路径。
      if (value.includes(' -> ')) value = value.split(' -> ').pop() ?? value
      changed.add(value.replace(/^"|"$/g, '').replace(/\\/g, '/'))
    }
  } catch {
    // 读不到改动状态时保留全部候选，让 Problems 与报告保持一致。
  }
  return changed
}

// refreshDiagnostics 把报告中的可疑代码行写入 VS Code Problems 诊断集合：
// - 清空旧诊断后，要求有工作区、有报告、有 repoRoot、身份为 match/dirty 且 showCandidates 开启；
// - 身份为 dirty 时获取工作树改动路径集合，跳过改动文件，避免旧行号标到新内容；
// - 只处理解析到工作区内的文件，读取文件文本后逐行检查：行号不越界、若有 codeText 则要求当前行一致；
// - model-line 证据生成 Hint 级别、source=“JIT 模型行级证据”诊断；静态规则生成 Warning 级别、
//   source=“JIT 可疑代码行”诊断；code 设为 ruleId，message 来自 checker.ts；
// - 异步读取期间若报告被替换（tree.report !== report）立即放弃本次刷新；
// - 内存中已修改（isDirty）的文档不写入诊断，避免与用户未保存内容冲突。
async function refreshDiagnostics(): Promise<void> {
  diagnostics.clear()
  const folder = workspaceFolder()
  const report = tree.report
  if (!folder || !report || !repoRoot) return
  if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') return
  if (!readSettings(folder).showCandidates) return
  const changed = tree.identity.state === 'dirty' ? await gitChangedPaths(repoRoot) : new Set<string>()
  // 按绝对路径分组候选，便于一次读取文件后生成该文件的所有诊断。
  const grouped = new Map<string, ReturnType<typeof candidateEntries>>()
  for (const entry of candidateEntries(report)) {
    if (changed.has(entry.path)) continue
    const absolute = path.resolve(repoRoot, entry.path)
    if (!withinRoot(folder.uri.fsPath, absolute)) continue
    const list = grouped.get(absolute) ?? []
    list.push(entry)
    grouped.set(absolute, list)
  }
  for (const [absolute, entries] of grouped) {
    if (vscode.workspace.textDocuments.some(document => document.uri.fsPath === absolute && document.isDirty)) continue
    let bytes: Uint8Array
    try {
      bytes = await vscode.workspace.fs.readFile(vscode.Uri.file(absolute))
    } catch {
      continue
    }
    const lines = Buffer.from(bytes).toString('utf8').split(/\r\n|\r|\n/)
    const items: vscode.Diagnostic[] = []
    for (const entry of entries) {
      if (entry.line > lines.length) continue
      if (entry.codeText !== undefined && lines[entry.line - 1] !== entry.codeText) continue
      const end = lines[entry.line - 1].trimEnd().length
      const diagnostic = new vscode.Diagnostic(
        new vscode.Range(entry.line - 1, 0, entry.line - 1, end),
        entry.message, entry.evidenceKind === 'model-line' ? vscode.DiagnosticSeverity.Hint : vscode.DiagnosticSeverity.Warning)
      diagnostic.source = entry.evidenceKind === 'model-line' ? 'JIT 模型行级证据' : 'JIT 可疑代码行'
      diagnostic.code = entry.ruleId
      items.push(diagnostic)
    }
    if (tree.report !== report) return
    const uri = vscode.Uri.file(absolute)
    const document = vscode.workspace.textDocuments.find(item => item.uri.toString() === uri.toString())
    if (items.length && !document?.isDirty) diagnostics.set(uri, items)
  }
}

// diagnosticCount 统计当前诊断集合中的诊断总数（供 getState 测试接口使用）。
function diagnosticCount(): number {
  let total = 0
  diagnostics.forEach((_uri, items) => { total += items.length })
  return total
}

// clearLineDecorations 清空编辑器中的 PR 行级排序三档装饰和行级研究证据装饰；
// 传入 uri 时只清该文档所在编辑器，否则清空所有可见编辑器。
function clearLineDecorations(uri?: vscode.Uri): void {
  decoratedLines = 0
  decoratedEvidenceLines = 0
  for (const editor of vscode.window.visibleTextEditors) {
    if (uri && editor.document.uri.toString() !== uri.toString()) continue
    if (lineDecorations) {
      for (const tier of Object.keys(lineDecorations) as AnalysisLineTier[]) {
        editor.setDecorations(lineDecorations[tier], [])
      }
    }
    if (lineEvidenceDecoration) editor.setDecorations(lineEvidenceDecoration, [])
  }
}

// hoverMarkdown 把多行纯文本转成 MarkdownString：用 appendText 添加每行（自动转义 Markdown 特殊字符，
// 不解释为 HTML/链接），行间用两个空格+换行实现 Markdown 硬换行。
function hoverMarkdown(text: string): vscode.MarkdownString {
  const markdown = new vscode.MarkdownString()
  text.split('\n').forEach((line, index) => {
    if (index) markdown.appendMarkdown('  \n')
    markdown.appendText(line)
  })
  return markdown
}

// refreshLineDecorations 刷新可见编辑器中的行级装饰：
// - 前置：要求有报告、工作区、repoRoot、身份为 match/dirty；
// - dirty 时获取改动文件集合并跳过这些文件，防止旧报告行号标到已改文件；
// - 只处理 file scheme 且未修改的文档，并计算相对 repoRoot 的路径；
// - PR 行级排序：仅对 lineRanking.files 中 status='scored' 的文件，逐行核对行文本一致后，
//   按 tier（top/elevated/baseline）分组应用整行高亮与悬停文本（lineRankingHoverText）；
// - 本地行级研究证据：showLineEvidence 开启时，遍历所有提交，用 review.ts 的 lineEvidenceTargets
//   做路径/行号/逐行文本匹配，同一行去重后应用行尾标记（markerText）和悬停详细说明（hoverText）。
/** 只把 PR 范围档位和本地行级证据画到当前内容与报告逐行一致的目标侧行。 */
async function refreshLineDecorations(): Promise<void> {
  if (!lineDecorations && !lineEvidenceDecoration) return
  clearLineDecorations()
  const report = tree.report
  const folder = workspaceFolder()
  if (!report || !folder || !repoRoot) return
  if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') return
  const changed = tree.identity.state === 'dirty' ? await gitChangedPaths(repoRoot) : new Set<string>()
  if (tree.report !== report) return
  const showEvidence = lineEvidenceDecoration !== undefined && readSettings(folder).showLineEvidence
  for (const editor of vscode.window.visibleTextEditors) {
    if (editor.document.uri.scheme !== 'file' || editor.document.isDirty) continue
    const relative = path.relative(repoRoot, editor.document.uri.fsPath).replace(/\\/g, '/')
    if (!relative || relative.startsWith('../') || path.isAbsolute(relative)) continue
    if (changed.has(relative)) continue
    const text = editor.document.getText()
    const documentLines = text.split(/\r\n|\r|\n/)
    // 应用 PR 行级排序档位装饰（仅限已评分文件）。
    if (lineDecorations && report.lineRanking) {
      const file = report.lineRanking.files.find(item => item.path === relative)
      if (file && file.status === 'scored') {
        const grouped: Record<AnalysisLineTier, vscode.DecorationOptions[]> = { top: [], elevated: [], baseline: [] }
        for (const line of report.lineRanking.lines) {
          if (line.path !== relative || !validLine(text, line.line)) continue
          if (documentLines[line.line - 1] !== line.text) continue
          const hoverMessage = new vscode.MarkdownString()
          hoverMessage.appendText(lineRankingHoverText(report.lineRanking, line))
          grouped[line.tier].push({
            hoverMessage,
            range: new vscode.Range(line.line - 1, 0, line.line - 1,
              documentLines[line.line - 1].length),
          })
        }
        for (const tier of Object.keys(grouped) as AnalysisLineTier[]) {
          editor.setDecorations(lineDecorations[tier], grouped[tier])
          decoratedLines += grouped[tier].length
        }
      }
    }
    // 应用本地行级研究证据装饰：行尾显示研究排序分标记，悬停显示模型/归因/贡献/限制。
    if (showEvidence && lineEvidenceDecoration) {
      const options: vscode.DecorationOptions[] = []
      const seen = new Set<number>()
      for (const commit of report.commits) {
        for (const target of lineEvidenceTargets(commit.lineEvidence, relative, documentLines)) {
          if (seen.has(target.line) || !validLine(text, target.line)) continue
          seen.add(target.line)
          options.push({
            range: new vscode.Range(target.line - 1, 0, target.line - 1,
              documentLines[target.line - 1].length),
            hoverMessage: hoverMarkdown(target.hoverText),
            renderOptions: { after: { contentText: target.markerText } },
          })
        }
      }
      if (options.length) {
        editor.setDecorations(lineEvidenceDecoration, options)
        decoratedEvidenceLines += options.length
      }
    }
  }
}

// workspaceRelativePath 把文档绝对路径转成相对 repoRoot 的正斜杠路径；
// 根目录自身、以 ../ 开头（仓库外）或绝对路径返回 null。
function workspaceRelativePath(root: string, absolute: string): string | null {
  const relative = path.relative(root, absolute).replace(/\\/g, '/')
  if (!relative || relative.startsWith('../') || path.isAbsolute(relative)) return null
  return relative
}

// ReviewCodeLensProvider 在编辑器行上方显示 JIT CodeLens（行级分数/规则 ID + AI 修复建议入口）：
// provideCodeLenses 的过滤条件：
// - 文档必须是 file scheme 且未修改（isDirty 返回空）；
// - 必须存在报告、工作区、repoRoot，身份为 match/dirty，且 showCodeLens 开启；
// - 文档路径必须在仓库内；dirty 状态下再检查该文件是否被改动，改动文件不生成 CodeLens；
// - 通过 reviewActions.ts 的 buildCodeLensDescriptors 生成每行最多 1 个描述，
//   点击命令为 jitReport.aiFix，参数 { path, line } 会走工作台 AI 修复流程。
/** 编辑器行上方 CodeLens：仅当前报告身份 match/dirty、文档未修改且行文本匹配时显示。 */
class ReviewCodeLensProvider implements vscode.CodeLensProvider {
  private readonly changed = new vscode.EventEmitter<void>()
  readonly onDidChangeCodeLenses = this.changed.event

  refresh(): void {
    this.changed.fire()
  }

  dispose(): void {
    this.changed.dispose()
  }

  // provideCodeLenses 由 VS Code 在打开/编辑文档时按需调用，返回该文档当前的 CodeLens 数组。
  async provideCodeLenses(document: vscode.TextDocument): Promise<vscode.CodeLens[]> {
    if (document.uri.scheme !== 'file' || document.isDirty) return []
    const report = tree?.report
    const folder = workspaceFolder()
    if (!report || !folder || !repoRoot) return []
    if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') return []
    if (!readSettings(folder).showCodeLens) return []
    const relative = workspaceRelativePath(repoRoot, document.uri.fsPath)
    if (!relative) return []
    // dirty 状态下读取改动文件集合；期间报告可能被替换，需再检查 tree.report === report。
    if (tree.identity.state === 'dirty') {
      const changed = await gitChangedPaths(repoRoot)
      if (tree.report !== report) return []
      if (changed.has(relative)) return []
    }
    const documentLines = document.getText().split(/\r\n|\r|\n/)
    return buildCodeLensDescriptors(report, relative, documentLines).map(item => new vscode.CodeLens(
      new vscode.Range(item.line - 1, 0, item.line - 1, 0),
      {
        title: item.label,
        command: 'jitReport.aiFix',
        arguments: [{ path: item.path, line: item.line }],
      },
    ))
  }
}

// ReviewCodeActionProvider 在 Problems / 快速修复（灯泡）菜单中提供 JIT 审核动作：
// provideCodeActions 过滤非当前报告/身份不匹配/非 file 文档/已修改文档/工作区外路径；
// 只把来源属于 JIT 的诊断（source/code/行号）交给 reviewActions.ts 的 planReviewCodeActions 规划，
// 再把计划转成 vscode.CodeAction(QuickFix)：
// - aiFix 设为 isPreferred，命令 jitReport.aiFix 带 { path, line }；
// - copySuggestion 调 jitReport.copySuggestionAt 带 { path, line, ruleId }；
// - showExplanation 聚焦工作台视图（jitReport.openWorkbench）。
/** Problems / 快速修复菜单中的 JIT 审核动作；仅在状态与诊断匹配时提供。 */
class ReviewCodeActionProvider implements vscode.CodeActionProvider {
  // provideCodeActions 由 VS Code 在光标处/诊断悬停时调用，返回可用快速修复列表。
  provideCodeActions(
    document: vscode.TextDocument,
    _range: vscode.Range | vscode.Selection,
    context: vscode.CodeActionContext,
  ): vscode.CodeAction[] {
    const report = tree?.report
    if (!report || !repoRoot) return []
    if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') return []
    if (document.uri.scheme !== 'file' || document.isDirty) return []
    const relative = workspaceRelativePath(repoRoot, document.uri.fsPath)
    if (!relative) return []
    // 把 vscode.Diagnostic 转成纯数据（1 起始行号），非 JIT 来源的诊断直接丢弃。
    const diagnostics = context.diagnostics
      .filter(item => isJitDiagnosticSource(item.source))
      .map(item => ({
        source: item.source,
        code: item.code as unknown,
        line: item.range.start.line + 1,
      }))
    const plans = planReviewCodeActions(report, tree.identity?.state ?? null, relative, diagnostics)
    const actions: vscode.CodeAction[] = []
    for (const plan of plans) {
      const action = new vscode.CodeAction(plan.title, vscode.CodeActionKind.QuickFix)
      if (plan.kind === 'aiFix') {
        action.isPreferred = true
        action.command = {
          command: 'jitReport.aiFix',
          title: plan.title,
          arguments: [{ path: plan.path, line: plan.line }],
        }
      } else if (plan.kind === 'copySuggestion') {
        action.command = {
          command: 'jitReport.copySuggestionAt',
          title: plan.title,
          arguments: [{ path: plan.path, line: plan.line, ruleId: plan.ruleId }],
        }
      } else {
        action.command = { command: 'jitReport.openWorkbench', title: plan.title }
      }
      actions.push(action)
    }
    return actions
  }
}

// gitRoot 异步获取工作区对应的 Git 仓库根目录（git rev-parse --show-toplevel）；
// 不是 Git 仓库或命令失败返回 null。
async function gitRoot(folder: vscode.WorkspaceFolder): Promise<string | null> {
  try {
    const { stdout } = await run('git', ['-C', folder.uri.fsPath, 'rev-parse', '--show-toplevel'],
      { env: gitEnv() })
    const value = stdout.trim()
    return value ? path.resolve(value) : null
  } catch {
    return null
  }
}

// parentCommit 异步获取 head 的父提交 SHA（git rev-parse --verify <head>~1^{commit}）；
// 用于确定自动检查范围 base..head（默认 HEAD~1..HEAD）；首个提交（无父提交）或失败返回 null。
async function parentCommit(root: string, head: string): Promise<string | null> {
  try {
    const { stdout } = await run('git', ['-C', root, 'rev-parse', '--verify', `${head}~1^{commit}`],
      { env: gitEnv() })
    return stdout.trim() || null
  } catch {
    return null
  }
}

// reportOutputPath 为一次自动/手动检查生成报告 JSON 的保存路径：
// 放在扩展 globalStorageUri/reports/ 下，文件名 = 时间戳 + 短 HEAD SHA，避免覆盖历史报告。
function reportOutputPath(head: string): string {
  return path.join(extensionContext.globalStorageUri.fsPath, 'reports',
    `${Date.now()}-${head.slice(0, 12)}.json`)
}

// pruneReports 清理 globalStorageUri/reports/ 下旧的报告文件，只保留最新 20 个（按文件名排序）；
// 目录不存在或删除失败时静默忽略，不影响检查结果。
async function pruneReports(): Promise<void> {
  const dir = path.join(extensionContext.globalStorageUri.fsPath, 'reports')
  try {
    const files = (await readdir(dir)).filter(name => name.endsWith('.json')).sort()
    for (const name of files.slice(0, Math.max(0, files.length - 20))) {
      await unlink(path.join(dir, name)).catch(() => undefined)
    }
  } catch {
    // 目录不存在时无需清理。
  }
}

// scheduleCheck 在 Git HEAD 变化后调度自动检查：
// 若用户关闭 autoCheck 或没有工作区直接忽略；用 1500ms 防抖定时器合并短时间内的多次 HEAD 变化，
// 定时器到期后清除句柄并异步调用 runCheck('auto')。
function scheduleCheck(): void {
  const folder = workspaceFolder()
  if (!folder || !readSettings(folder).autoCheck) return
  if (checkTimer) clearTimeout(checkTimer)
  checkTimer = setTimeout(() => {
    checkTimer = undefined
    void runCheck('auto')
  }, 1500)
}

// runCheck 执行一次“提交后检查”（自动 trigger='auto' 或手动 trigger='manual'）：
// 流程：
// 1) 读取设置；自动触发但 autoCheck 关闭时直接返回；
// 2) 并发保护：checking 为 true 时只标记 pendingCheck=true 并返回（结束后再补跑）；
// 3) resolveSettings 失败（缺模型 ID/后端/Python/目录库/产物目录）时状态栏显示“JIT 未就绪”，
//    首次缺失弹一次带“去配置”的警告，点击进入 configure()；
// 4) 找 Git 仓库根目录、当前 HEAD、父提交；任一失败在状态栏显示原因（非 Git/无法读取/首个提交）；
// 5) 设置 checking=true、状态栏“分析中”，创建输出目录并调用 analyzeCommitRange 异步运行后端；
//    成功后 load(output, true) 静默导入新报告、showSummary 更新状态栏/提醒、pruneReports 清理旧报告；
//    失败时把 errorText 写入 OutputChannel，状态栏显示“JIT 检查失败”，手动触发额外弹错误消息；
// 6) finally 重置 checking=false；若期间有 pendingCheck，则 800ms 后自动补跑一次。
async function runCheck(trigger: 'auto' | 'manual'): Promise<void> {
  const folder = workspaceFolder()
  if (!folder) return
  const settings = readSettings(folder)
  if (trigger === 'auto' && !settings.autoCheck) return
  if (checking) {
    pendingCheck = true
    return
  }
  const resolved = resolveSettings(folder, settings)
  if (!resolved.settings) {
    const issue = resolved.issue ?? 'JIT 提交检查未配置完成。'
    setStatus('$(warning) JIT 未就绪', issue, 'jitReport.configure')
    if (!missingConfigNotified) {
      missingConfigNotified = true
      void vscode.window.showWarningMessage(issue, '去配置').then(action => {
        if (action === '去配置') void configure()
      })
    }
    return
  }
  const check = resolved.settings
  const root = repoRoot ?? await gitRoot(folder)
  if (!root) {
    setStatus('$(warning) JIT 非 Git 仓库', '当前工作区没有 Git 仓库', 'jitReport.configure')
    return
  }
  const head = await gitHead(root)
  if (!head) {
    setStatus('$(error) JIT 无法读取提交', 'git rev-parse HEAD 失败', 'jitReport.checkHead')
    return
  }
  const base = await parentCommit(root, head)
  if (!base) {
    setStatus('$(shield) JIT 首个提交', '没有父提交，无法计算提交特征', 'jitReport.checkHead')
    return
  }
  checking = true
  setStatus('$(sync~spin) JIT 分析中', '正在分析最近一次提交', 'jitReport.checkHead')
  outputChannel.appendLine(`[${new Date().toISOString()}] 检查 ${base.slice(0, 10)}..${head.slice(0, 10)}（${trigger}）`)
  try {
    const output = reportOutputPath(head)
    await mkdir(path.dirname(output), { recursive: true })
    // 调用后端 Python 执行 pr-check-analyze；使用真实 modelId 与解析后的路径，不经过 shell。
    await analyzeCommitRange({
      backend: check.backend,
      python: check.python,
      pythonArgs: check.pythonArgs,
      repo: root,
      base,
      head,
      modelId: check.modelId,
      database: check.database,
      artifactRoot: check.artifacts,
      output,
    })
    await load(output, true)
    showSummary(readSettings(folder), trigger)
    await pruneReports()
  } catch (error) {
    const message = firstLines(errorText(error))
    outputChannel.appendLine(`[${new Date().toISOString()}] 检查失败：${errorText(error)}`)
    setStatus('$(error) JIT 检查失败', message, 'jitReport.checkHead')
    if (trigger === 'manual') void vscode.window.showErrorMessage(`JIT 检查失败：${message}`)
  } finally {
    checking = false
    // 检查期间如果有新的检查请求（pendingCheck），延迟 800ms 自动补跑。
    if (pendingCheck) {
      pendingCheck = false
      setTimeout(() => void runCheck('auto'), 800)
    }
  }
}

// showSummary 根据最新报告更新状态栏并决定是否弹出提醒：
// - 用 checker.ts 的 summarize 取最高提交分数；没有可评分提交时显示“JIT 未评分”（如合并提交），
//   手动触发时给出说明弹窗；
// - 有分数时格式化两位小数，risk >= riskThreshold（默认 0.5）时状态栏标黄；
// - 自动触发且分数低于阈值且没有可疑行时静默（不打扰用户）；否则弹出信息框，
//   按情况提供“查看问题”（打开 Problems 视图）、“查看解释”（打开提交解释）、“详情”（聚焦左侧证据导航）。
function showSummary(settings: CheckSettings, trigger: 'auto' | 'manual'): void {
  const report = tree.report
  if (!report) return
  const summary = summarize(report)
  if (summary.risk === null) {
    setStatus('$(shield) JIT 未评分', '本次提交没有可评分的改动（可能是合并提交）', 'jitReport.checkHead')
    if (trigger === 'manual') void vscode.window.showInformationMessage('JIT：本次提交没有可评分的改动。')
    return
  }
  const score = formatRisk(summary.risk)
  const high = summary.risk >= settings.riskThreshold
  const tooltip = [
    `${summary.commitId?.slice(0, 10) ?? ''} ${summary.subject}`.trim(),
    `提交级预测分数 ${summary.risk.toFixed(6)}（模型估计，不是缺陷概率）`,
    `可疑代码行 ${summary.candidates} 条`,
    report.model.name ? `模型 ${report.model.name}` : '',
  ].filter(Boolean).join('\n')
  setStatus(`$(shield) JIT 提交级 ${score}`, tooltip, 'jitReport.checkHead', high)
  if (trigger === 'auto' && !high && summary.candidates === 0) return
  const topCommit = report.commits.find(commit => commit.commitId === summary.commitId)
    ?? report.commits[0] ?? null
  const actions = [
    ...(summary.candidates > 0 ? ['查看问题'] : []),
    ...(topCommit ? ['查看解释'] : []),
    '详情',
  ]
  void vscode.window.showInformationMessage(
    `JIT：提交级预测分数 ${score}，${summary.candidates} 条可疑代码行。`, ...actions).then(action => {
    if (action === '查看问题') void vscode.commands.executeCommand('workbench.actions.view.problems')
    if (action === '查看解释' && topCommit) void showExplanation(topCommit)
    if (action === '详情') void vscode.commands.executeCommand('jitReport.view.focus')
  })
}

// showExplanation 打开某提交的只读 Markdown 解释文档：
// - 必须有报告；传入 commit 时校验它属于当前报告（防止旧报告/其它报告的提交）；
// - 未指定时：只有一个提交直接选它，多个提交用 QuickPick 选择（显示短 SHA、分数、标题、摘要）；
// - 用 explanationSequence + 短 SHA 生成唯一 key，写入 ExplanationProvider 并 showTextDocument 预览打开；
// - 文档内容来自 explanation.ts 的纯 Markdown 生成函数，报告内容只作数据。
async function showExplanation(commit?: AnalysisCommit): Promise<void> {
  if (!tree.report) {
    void vscode.window.showWarningMessage('先导入或生成一份提交分析报告。')
    return
  }
  let selected = commit ?? null
  if (selected && !tree.report.commits.some(item => item.commitId === selected?.commitId)) {
    void vscode.window.showWarningMessage('所选提交不属于当前报告。')
    return
  }
  if (!selected) {
    if (tree.report.commits.length === 1) {
      selected = tree.report.commits[0]
    } else {
      const picked = await vscode.window.showQuickPick(
        tree.report.commits.map(item => ({
          label: `${item.commitId.slice(0, 10)} · 提交级预测分数 ${item.risk.toFixed(3)}`,
          description: item.subject,
          detail: item.explanation?.summary,
          commit: item,
        })),
        { title: '选择要查看解释的提交', matchOnDescription: true },
      )
      if (!picked) return
      selected = picked.commit
    }
  }
  if (!selected) return
  explanationSequence += 1
  const key = `${explanationSequence}-${selected.commitId.slice(0, 12)}`
  const uri = explanationProvider.put(key, explanationMarkdown(tree.report, selected))
  await vscode.window.showTextDocument(uri, { preview: true })
}

// safeAiRelativePath 校验并规范化“发送给 AI/读取源码/diff”的相对路径：
// 拒绝空值、超过 1024 字符、包含 NUL/CR/LF、绝对路径或 Windows 盘符、空段/./.. 段，
// 以及任何 .git 目录段（大小写不敏感）；反斜杠归一成正斜杠后返回，非法返回 null。
/** 仅接受工作区内的相对源码路径；拒绝 `.git`、绝对路径和越界路径。 */
function safeAiRelativePath(value: string): string | null {
  if (typeof value !== 'string' || !value || value.length > 1024 || /[\0\r\n]/.test(value)) return null
  const normalized = value.replace(/\\/g, '/')
  if (normalized.startsWith('/') || /^[A-Za-z]:/.test(normalized)) return null
  const parts = normalized.split('/')
  if (!parts.length || parts.some(part => !part || part === '.' || part === '..')) return null
  if (parts.some(part => part.toLowerCase() === '.git')) return null
  return parts.join('/')
}

// reportHasPath 判断某相对路径是否出现在当前报告的任何证据里：
// 候选行、任意提交的行级证据、PR 行级排序的行或文件列表；用于校验工作台 AI 修复目标属于当前报告。
function reportHasPath(report: CommitAnalysisReport, relativePath: string): boolean {
  return report.candidates.some(item => item.path === relativePath)
    || report.commits.some(commit => commit.lineEvidence.lines.some(item => item.path === relativePath))
    || Boolean(report.lineRanking?.lines.some(item => item.path === relativePath))
    || Boolean(report.lineRanking?.files.some(item => item.path === relativePath))
}

// commitTargetLines 汇总某个提交涉及的“目标行”映射（安全相对路径 -> 行号数组）：
// 候选行（仅当候选属于该提交改动文件，或提交未记录 filePaths 时全部纳入）、
// 该提交的行级证据行、以及 PR 行级排序中绑定该提交的行（没有按提交绑定的行时退回按改动文件路径匹配）。
// 非法路径/行号被跳过，用于 AI 缺陷说明提示词里给代码片段定位重点行。
function commitTargetLines(report: CommitAnalysisReport, commit: AnalysisCommit): Map<string, number[]> {
  const map = new Map<string, Set<number>>()
  const add = (value: string, line: number): void => {
    const safe = safeAiRelativePath(value)
    if (!safe || !Number.isSafeInteger(line) || line < 1) return
    const set = map.get(safe) ?? new Set<number>()
    set.add(line)
    map.set(safe, set)
  }
  for (const candidate of report.candidates) {
    if (commit.filePaths.length && !commit.filePaths.includes(candidate.path)) continue
    add(candidate.path, candidate.line)
  }
  for (const item of commit.lineEvidence.lines) add(item.path, item.line)
  if (report.lineRanking) {
    const ranked = report.lineRanking.lines.filter(item => item.commitId === commit.commitId)
    const source = ranked.length
      ? ranked
      : report.lineRanking.lines.filter(item => commit.filePaths.includes(item.path))
    for (const item of source) add(item.path, item.line)
  }
  const result = new Map<string, number[]>()
  for (const [key, value] of map) result.set(key, [...value])
  return result
}

// commitSnippetPaths 为 AI 缺陷说明挑选要读取源码的文件（最多 MAX_AI_SOURCE_FILES=3 个）：
// 依次收集提交改动文件、有目标行的路径、候选路径、行级证据路径，安全化去重；
// 有明确目标行的文件排前面，没有目标行的文件排后面，最后截取前 3 个。
function commitSnippetPaths(report: CommitAnalysisReport, commit: AnalysisCommit,
                            targets: Map<string, number[]>): string[] {
  const ordered: string[] = []
  const push = (value: string): void => {
    const safe = safeAiRelativePath(value)
    if (safe && !ordered.includes(safe)) ordered.push(safe)
  }
  for (const value of commit.filePaths) push(value)
  for (const value of targets.keys()) push(value)
  for (const candidate of report.candidates) {
    if (!commit.filePaths.length || commit.filePaths.includes(candidate.path)) push(candidate.path)
  }
  for (const item of commit.lineEvidence.lines) push(item.path)
  const withTargets = ordered.filter(value => (targets.get(value)?.length ?? 0) > 0)
  const withoutTargets = ordered.filter(value => !(targets.get(value)?.length ?? 0))
  return [...withTargets, ...withoutTargets].slice(0, MAX_AI_SOURCE_FILES)
}

// readRepoFileText 异步读取被分析仓库中的源码文本，供 AI 提示词片段使用：
// - 先校验路径安全（safeAiRelativePath）；
// - 若提供 40 位 commitId，先用 `git show <commitId>:<path>` 读取固定提交内容（5 秒超时、1 MiB 缓冲），
//   成功且非二进制（不含 NUL）时直接返回（保证读取的是报告对应提交而不是当前工作区）；
// - 否则回退读取当前工作区文件：必须位于工作区内、不是目录、大小不超过 1 MiB、非二进制；
// - 任何失败/不存在/过大/二进制都返回 null，由调用方跳过该文件或提示无法读取。
/** 只读取报告提交涉及的文件；先取固定提交内容，读不到时回退到当前工作区文件。 */
async function readRepoFileText(root: string, commitId: string | null,
                               relativePath: string): Promise<string | null> {
  const safe = safeAiRelativePath(relativePath)
  if (!safe || !root) return null
  if (commitId && /^[a-f0-9]{40}$/i.test(commitId)) {
    try {
      const { stdout } = await run('git', ['-C', root, 'show', `${commitId}:${safe}`], {
        env: gitEnv(), maxBuffer: MAX_AI_FILE_BYTES, timeout: 5000,
      })
      const text = String(stdout)
      if (text && !text.includes('\0')) return text
    } catch {
      // 提交不在本地或文件过大时尝试当前工作区文件。
    }
  }
  const absolute = insideWorkspace(root, safe)
  if (!absolute) return null
  try {
    const stat = await vscode.workspace.fs.stat(vscode.Uri.file(absolute))
    if ((stat.type & vscode.FileType.Directory) !== 0 || stat.size > MAX_AI_FILE_BYTES) return null
    const bytes = await vscode.workspace.fs.readFile(vscode.Uri.file(absolute))
    const text = Buffer.from(bytes).toString('utf8')
    return text.includes('\0') ? null : text
  } catch {
    return null
  }
}

// collectCommitSnippets 为「AI 缺陷说明」收集代码片段：
// 没有仓库根目录返回空数组；计算目标行映射与候选文件列表；
// 每个文件分到的字符预算 = max(1000, floor(MAX_SNIPPET_CHARS / 文件数))，避免单个大文件吃光预算；
// 依次读取文件文本（读不到的跳过），按目标行用 buildCodeSnippet 取上下文（前后 10 行、最多 120 行），
// 返回片段数组；最终总预算还会由 buildExplainPrompt 的 budgetSnippets 再限制 3 段/12000 字符。
async function collectCommitSnippets(root: string | null, report: CommitAnalysisReport,
                                     commit: AnalysisCommit): Promise<AiCodeSnippet[]> {
  if (!root) return []
  const targets = commitTargetLines(report, commit)
  const paths = commitSnippetPaths(report, commit, targets)
  if (!paths.length) return []
  const perFileBudget = Math.max(1000, Math.floor(MAX_SNIPPET_CHARS / paths.length))
  const snippets: AiCodeSnippet[] = []
  for (const relativePath of paths) {
    const text = await readRepoFileText(root, commit.commitId, relativePath)
    if (text == null) continue
    const lines = text.split(/\r\n|\r|\n/)
    snippets.push(buildCodeSnippet(
      relativePath,
      languageForPath(relativePath),
      lines,
      targets.get(relativePath) ?? [],
      { contextLines: 10, maxLines: 120, maxChars: perFileBudget },
    ))
  }
  return snippets
}

// loadAiKeyState 异步读取 SecretStorage 中是否已保存 DeepSeek 密钥，只更新 keyConfigured 标志
// 并刷新工作台（不读取密钥内容到界面）；读取失败时保持未知状态，不影响其它功能。
async function loadAiKeyState(): Promise<void> {
  try {
    const value = await extensionContext.secrets.get(DEEPSEEK_KEY_SECRET)
    aiState = { ...aiState, keyConfigured: Boolean(value) }
    workbench?.refresh()
  } catch {
    // 读不到密钥状态时保持未知，不影响其它功能。
  }
}

// setDeepSeekKey 让用户以密码输入框输入 DeepSeek API Key：
// 用户取消返回；用 ai.ts 的 validateDeepSeekKey 校验格式（长度 16~512、无空白/控制字符），
// 校验失败显示错误且不保存；成功存入 VS Code SecretStorage（不写设置/日志/Webview），
// 更新 aiState.keyConfigured=true 并刷新工作台，最后提示已保存。
async function setDeepSeekKey(): Promise<void> {
  const key = await vscode.window.showInputBox({
    title: '设置 DeepSeek 密钥',
    prompt: '密钥只存入 VS Code SecretStorage，不会写入设置、日志或 Webview。',
    password: true,
    placeHolder: 'sk-...',
    ignoreFocusOut: true,
  })
  if (key === undefined) return
  let validated: string
  try {
    validated = validateDeepSeekKey(key)
  } catch (error) {
    void vscode.window.showErrorMessage(error instanceof Error ? error.message : 'DeepSeek 密钥格式无效')
    return
  }
  await extensionContext.secrets.store(DEEPSEEK_KEY_SECRET, validated)
  aiState = { ...aiState, keyConfigured: true }
  workbench?.refresh()
  void vscode.window.showInformationMessage('DeepSeek 密钥已保存到 VS Code SecretStorage。')
}

// clearDeepSeekKey 从 SecretStorage 删除 DeepSeek 密钥，把 keyConfigured 置 false 并刷新工作台。
async function clearDeepSeekKey(): Promise<void> {
  await extensionContext.secrets.delete(DEEPSEEK_KEY_SECRET)
  aiState = { ...aiState, keyConfigured: false }
  workbench?.refresh()
  void vscode.window.showInformationMessage('已清除 DeepSeek 密钥。')
}

// confirmAiSend 在发送数据到外部 DeepSeek 前弹出模态确认框：
// 用户点击“发送到 DeepSeek”才返回 true；取消/关闭返回 false，确保外发需显式授权。
async function confirmAiSend(message: string): Promise<boolean> {
  const choice = await vscode.window.showWarningMessage(message, { modal: true }, '发送到 DeepSeek')
  return choice === '发送到 DeepSeek'
}

// invokeDeepSeek 用 VS Code 通知进度条包裹异步 callDeepSeek 请求：
// 把 BuiltPrompt 与凭据（apiKey/model/baseUrl）传给 ai.ts，等待响应或错误；失败会 reject 给调用方 catch。
async function invokeDeepSeek(prompt: BuiltPrompt, credentials: {
  apiKey: string
  model: string
  baseUrl: string
}): Promise<Awaited<ReturnType<typeof callDeepSeek>>> {
  return vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: 'JIT AI 正在调用 DeepSeek…' },
    () => callDeepSeek({
      apiKey: credentials.apiKey,
      model: credentials.model,
      baseUrl: credentials.baseUrl,
      systemPrompt: prompt.systemPrompt,
      userPrompt: prompt.userPrompt,
    }),
  )
}

// setAiErrorState 把 AI 面板状态设为 error 并刷新工作台，记录 kind/title/target/model/错误消息与时间。
// 密钥标记保持 true（错误发生在调用阶段而非缺少密钥）。
function setAiErrorState(
  kind: 'explain' | 'fix', title: string, target: string, model: string, message: string,
): void {
  aiState = {
    ...EMPTY_AI_STATE, kind, status: 'error', title, target, model, error: message,
    updatedAt: new Date().toISOString(), keyConfigured: true,
  }
  workbench?.refresh()
}

// notifyMissingDeepSeekKey 在未配置密钥时弹出警告，并提供“设置密钥”按钮直接进入输入流程。
function notifyMissingDeepSeekKey(): void {
  void vscode.window.showWarningMessage(
    '尚未配置 DeepSeek 密钥。请运行「JIT: 设置 DeepSeek 密钥」。', '设置密钥',
  ).then(action => {
    if (action === '设置密钥') void setDeepSeekKey()
  })
}

// generateAiExplain 执行「JIT: AI 解读本次提交」的完整异步流程：
// 1) 选择提交：参数 commitArg 需属于当前报告；只有一个提交直接用；多个用 QuickPick 选择；
//    没有报告/无提交/取消都给出提示并返回；
// 2) 读取设置里的 DeepSeek 模型名与 Base URL（空则用默认值）；
// 3) 从 SecretStorage 取密钥：没有则把 AI 面板置为 unconfigured、提示并引导设置，返回；
// 4) 弹出模态确认框说明将发送报告摘要与相关代码片段到 DeepSeek（不发送密钥、不改源码），
//    用户拒绝则返回；
// 5) 递增 aiSequence 作为本次请求序号，AI 面板置 loading 并刷新工作台；
// 6) 异步收集代码片段（collectCommitSnippets）、构造提示词（buildExplainPrompt）、
//    调用 DeepSeek（invokeDeepSeek）；
// 7) 响应回来后若序号已变化（用户又发起新请求/切换报告）则丢弃；
//    否则把 AI 面板置为 ready、写 OutputChannel、刷新工作台并尝试聚焦工作台；
// 8) 任何异常：若仍是最新请求，用 redactSecret 隐藏错误文本里的密钥，AI 面板置 error、
//    写日志并弹出错误消息。
async function generateAiExplain(commitArg?: AnalysisCommit): Promise<void> {
  const report = tree.report
  if (!report) {
    void vscode.window.showWarningMessage('先导入或生成一份提交分析报告。')
    return
  }
  let commit: AnalysisCommit | null = null
  // 确定要解读的提交：显式参数 -> 校验归属；单提交直接选；多提交 QuickPick；无提交提示。
  if (commitArg) {
    commit = report.commits.find(item => item.commitId === commitArg.commitId) ?? null
    if (!commit) {
      void vscode.window.showWarningMessage('所选提交不属于当前报告。')
      return
    }
  } else if (report.commits.length === 1) {
    commit = report.commits[0]
  } else if (report.commits.length === 0) {
    void vscode.window.showWarningMessage('当前报告没有可解读的提交。')
    return
  } else {
    const picked = await vscode.window.showQuickPick(
      report.commits.map(item => ({
        label: `${item.commitId.slice(0, 10)} · 提交级预测分数 ${item.risk.toFixed(3)}`,
        description: item.subject,
        detail: item.explanation?.summary,
        commit: item,
      })),
      { title: '选择要解读的提交', matchOnDescription: true },
    )
    if (!picked) return
    commit = picked.commit
  }
  if (!commit) return
  const folder = workspaceFolder()
  const settings = folder ? readSettings(folder) : null
  const model = settings?.deepSeekModel || DEEPSEEK_DEFAULT_MODEL
  const baseUrl = settings?.deepSeekBaseUrl || DEEPSEEK_DEFAULT_BASE_URL
  const target = `提交 ${commit.commitId.slice(0, 10)}`
  const apiKey = await extensionContext.secrets.get(DEEPSEEK_KEY_SECRET)
  if (!apiKey) {
    aiState = {
      ...EMPTY_AI_STATE, kind: 'explain', status: 'unconfigured', title: 'AI 缺陷说明',
      target, model, keyConfigured: false,
    }
    workbench?.refresh()
    notifyMissingDeepSeekKey()
    return
  }
  aiState = { ...aiState, keyConfigured: true }
  // 外发数据前的显式确认：用户必须点击“发送到 DeepSeek”。
  const accepted = await confirmAiSend(
    `将把当前提交 ${commit.commitId.slice(0, 10)} 的报告摘要与相关代码片段发送到 DeepSeek 生成缺陷说明。`
    + '不会发送密钥；不会自动修改源码。')
  if (!accepted) return
  // sequence 用于识别“过期请求”：只有仍等于最新 aiSequence 的响应才写入界面。
  const sequence = ++aiSequence
  aiState = {
    ...EMPTY_AI_STATE, kind: 'explain', status: 'loading', title: 'AI 缺陷说明',
    target, model, keyConfigured: true,
  }
  workbench?.refresh()
  try {
    const root = repoRoot ?? (folder ? await gitRoot(folder) : null)
    const snippets = await collectCommitSnippets(root, report, commit)
    const prompt = buildExplainPrompt({ report, commit, snippets })
    const response = await invokeDeepSeek(prompt, { apiKey, model, baseUrl })
    if (sequence !== aiSequence) return
    aiState = {
      ...EMPTY_AI_STATE, kind: 'explain', status: 'ready', title: 'AI 缺陷说明',
      target, model: response.model || model, content: response.content,
      updatedAt: new Date().toISOString(), keyConfigured: true,
    }
    outputChannel.appendLine(
      `[${new Date().toISOString()}] AI 缺陷说明已生成（模型 ${response.model || model}）`)
    workbench?.refresh()
    // 聚焦工作台失败（例如视图不存在）不影响已生成的结果。
    try { await vscode.commands.executeCommand('jitReport.workbench.focus') } catch { /* 保持结果 */ }
  } catch (error) {
    if (sequence !== aiSequence) return
    // 错误消息中可能出现密钥时用 redactSecret 兜底隐藏，再写入状态、日志与弹窗。
    const message = redactSecret(error instanceof Error ? error.message : 'AI 缺陷说明失败', apiKey)
    setAiErrorState('explain', 'AI 缺陷说明', target, model, message)
    outputChannel.appendLine(`[${new Date().toISOString()}] AI 缺陷说明失败：${message}`)
    void vscode.window.showErrorMessage(`AI 缺陷说明失败：${message}`)
  }
}

// generateAiFix 执行「AI 修复建议」的完整异步流程，支持两种入口：
// A) 工作台/CodeLens/快速修复传入 target={path,line}：
//    - 校验 path 为非空字符串、line 为 >=1 安全整数；
//    - 路径安全化并确认它属于当前报告（reportHasPath），否则拒绝发送；
// B) 没有 target（编辑器右键菜单/命令面板）：
//    - 必须打开 file scheme 的活动编辑器、位于仓库内、路径安全；
//    - 有选区时取选区起止行（若选区结束在下一行第 0 列，自动回退一行）；否则取当前光标行；
//    - 行号夹紧到文档行数范围，source 标记 selection/current-line。
// 之后：读取 DeepSeek 配置 -> 取密钥（缺失则 unconfigured 提示）-> 确认发送内容范围 ->
// 读取目标文件（工作台入口用 readRepoFileText 优先固定提交，编辑器入口用当前文档行）并校验行号；
// 递增 aiSequence、置 loading -> 构造带上下文/候选/行级证据/PR 排序的提示词 -> 调用 DeepSeek；
// 成功且序号未过期则置 ready、记录日志、刷新并聚焦工作台；失败则脱敏后置 error 并提示。
async function generateAiFix(target?: { path?: unknown; line?: unknown }): Promise<void> {
  const report = tree.report
  const folder = workspaceFolder()
  const root = repoRoot ?? (folder ? await gitRoot(folder) : null)
  let explicit: { path: string; line: number } | null = null
  let editorTarget: {
    path: string
    startLine: number
    endLine: number
    source: 'selection' | 'current-line'
    lines: string[]
  } | null = null
  // 分支 A：显式目标（来自 Webview 消息、CodeLens 或快速修复参数）。
  if (target && (target.path !== undefined || target.line !== undefined)) {
    if (typeof target.path !== 'string' || !target.path
        || !Number.isSafeInteger(target.line) || Number(target.line) < 1) return
    const normalized = safeAiRelativePath(target.path)
    if (!normalized) {
      void vscode.window.showWarningMessage('目标路径不受支持，拒绝发送。')
      return
    }
    if (!report || !reportHasPath(report, normalized)) {
      void vscode.window.showWarningMessage('目标位置不属于当前报告，拒绝发送。')
      return
    }
    explicit = { path: normalized, line: Number(target.line) }
  } else {
    // 分支 B：编辑器当前选区/当前行。
    const editor = vscode.window.activeTextEditor
    if (!editor || editor.document.uri.scheme !== 'file') {
      void vscode.window.showWarningMessage('请先在编辑器中打开源码文件并选中要核对的代码行。')
      return
    }
    if (!root) {
      void vscode.window.showWarningMessage('当前没有可用工作区仓库，无法确定文件路径。')
      return
    }
    const absolute = editor.document.uri.fsPath
    if (!withinRoot(root, absolute)) {
      void vscode.window.showWarningMessage('当前文件不在工作区仓库内，拒绝发送。')
      return
    }
    const relative = safeAiRelativePath(path.relative(root, absolute).replace(/\\/g, '/'))
    if (!relative) {
      void vscode.window.showWarningMessage('当前文件路径不受支持，拒绝发送。')
      return
    }
    const lines = editor.document.getText().split(/\r\n|\r|\n/)
    const selection = editor.selection
    let startLine: number
    let endLine: number
    let source: 'selection' | 'current-line'
    if (selection && !selection.isEmpty) {
      startLine = selection.start.line + 1
      // VS Code 选区结束列 character=0 表示结束在下一行行首，计算实际包含行时要回退一行。
      let endLine0 = selection.end.line
      if (selection.end.character === 0 && selection.end.line > selection.start.line) endLine0 -= 1
      endLine = endLine0 + 1
      if (endLine < startLine) endLine = startLine
      source = 'selection'
    } else {
      startLine = (selection?.active.line ?? 0) + 1
      endLine = startLine
      source = 'current-line'
    }
    startLine = Math.min(Math.max(startLine, 1), lines.length)
    endLine = Math.min(Math.max(endLine, startLine), lines.length)
    editorTarget = { path: relative, startLine, endLine, source, lines }
  }
  // 统一两种分支的结果：路径、起止行、来源与目标标签。
  const relativePath = explicit ? explicit.path : editorTarget!.path
  const startLine = explicit ? explicit.line : editorTarget!.startLine
  const endLine = explicit ? explicit.line : editorTarget!.endLine
  const source: 'selection' | 'current-line' | 'workbench' = explicit
    ? 'workbench' : editorTarget!.source
  const targetLabel = `${relativePath}:${startLine}${endLine > startLine ? `–${endLine}` : ''}`
  const settings = folder ? readSettings(folder) : null
  const model = settings?.deepSeekModel || DEEPSEEK_DEFAULT_MODEL
  const baseUrl = settings?.deepSeekBaseUrl || DEEPSEEK_DEFAULT_BASE_URL
  const apiKey = await extensionContext.secrets.get(DEEPSEEK_KEY_SECRET)
  if (!apiKey) {
    aiState = {
      ...EMPTY_AI_STATE, kind: 'fix', status: 'unconfigured', title: 'AI 修复建议',
      target: targetLabel, model, keyConfigured: false,
    }
    workbench?.refresh()
    notifyMissingDeepSeekKey()
    return
  }
  aiState = { ...aiState, keyConfigured: true }
  const scopeText = source === 'selection'
    ? '选中代码片段'
    : source === 'current-line' ? '当前行附近的代码片段' : '目标行附近的代码片段'
  const accepted = await confirmAiSend(
    `将把 ${targetLabel} 的${scopeText}发送到 DeepSeek 生成修复建议。不会发送密钥；不会自动修改文件。`)
  if (!accepted) return
  let lines: string[]
  if (explicit) {
    // 工作台入口：从仓库读取目标文件（优先报告对应提交，其次当前工作区），并校验行号范围。
    if (!root) {
      const message = '当前没有可用工作区仓库，无法读取目标文件。'
      setAiErrorState('fix', 'AI 修复建议', targetLabel, model, message)
      void vscode.window.showWarningMessage(message)
      return
    }
    const text = await readRepoFileText(root, report?.repository.headSha ?? null, explicit.path)
    if (text == null) {
      const message = `无法读取目标文件：${explicit.path}`
      setAiErrorState('fix', 'AI 修复建议', targetLabel, model, message)
      void vscode.window.showWarningMessage(message)
      return
    }
    lines = text.split(/\r\n|\r|\n/)
    if (explicit.line > lines.length) {
      const message = `目标行超出文件范围：${explicit.path} 只有 ${lines.length} 行。`
      setAiErrorState('fix', 'AI 修复建议', targetLabel, model, message)
      void vscode.window.showWarningMessage(message)
      return
    }
  } else {
    lines = editorTarget!.lines
  }
  // 记录本次请求序号并进入 loading 状态。
  const sequence = ++aiSequence
  aiState = {
    ...EMPTY_AI_STATE, kind: 'fix', status: 'loading', title: 'AI 修复建议',
    target: targetLabel, model, keyConfigured: true,
  }
  workbench?.refresh()
  try {
    const language = languageForPath(relativePath)
    // 单选区取当前行做锚点；跨行选区取首尾两行做锚点，中间行会被上下文窗口覆盖。
    const rangeTargets = startLine === endLine ? [startLine] : [startLine, endLine]
    const snippet = buildCodeSnippet(
      relativePath, language, lines, rangeTargets,
      { contextLines: 10, maxLines: 120, maxChars: MAX_SNIPPET_CHARS },
    )
    // 收集与目标文件相关的候选、可用行级证据和 PR 行级排序，供提示词参考。
    const candidates = report
      ? report.candidates.filter(item => item.path === relativePath)
      : []
    const lineEvidence: AnalysisLineEvidence | null = report
      ? report.commits.map(item => item.lineEvidence)
        .find(item => item.status === 'available'
          && item.lines.some(line => line.path === relativePath)) ?? null
      : null
    const lineRanking: AnalysisLineRanking | null = report?.lineRanking ?? null
    const prompt = buildFixPrompt({
      path: relativePath, language, startLine, endLine, source, snippet,
      candidates, lineEvidence, lineRanking,
    })
    const response = await invokeDeepSeek(prompt, { apiKey, model, baseUrl })
    if (sequence !== aiSequence) return
    aiState = {
      ...EMPTY_AI_STATE, kind: 'fix', status: 'ready', title: 'AI 修复建议',
      target: targetLabel, model: response.model || model, content: response.content,
      updatedAt: new Date().toISOString(), keyConfigured: true,
    }
    outputChannel.appendLine(
      `[${new Date().toISOString()}] AI 修复建议已生成（${targetLabel}，模型 ${response.model || model}）`)
    workbench?.refresh()
    try { await vscode.commands.executeCommand('jitReport.workbench.focus') } catch { /* 保持结果 */ }
  } catch (error) {
    if (sequence !== aiSequence) return
    const message = redactSecret(error instanceof Error ? error.message : 'AI 修复建议失败', apiKey)
    setAiErrorState('fix', 'AI 修复建议', targetLabel, model, message)
    outputChannel.appendLine(`[${new Date().toISOString()}] AI 修复建议失败：${message}`)
    void vscode.window.showErrorMessage(`AI 修复建议失败：${message}`)
  }
}

// ModelPickItem 是模型 QuickPick 的扩展项：带 modelId 的模型项，或 showAll=true 的“显示全部模型”项。
type ModelPickItem = vscode.QuickPickItem & { modelId?: string; showAll?: boolean }

// chooseModelFromAll 展示完整模型列表（分组后的 QuickPick）：
// 每个分组先放一个 Separator（组名 + 训练运行数量），再放该组每个模型的选项，并附短 runId；
// 返回用户选中的真实 modelId，取消返回 undefined；SEMANTIC_MODEL_NOTE 作为占位提示。
async function chooseModelFromAll(models: CommitModel[], currentId: string): Promise<string | undefined> {
  const items: ModelPickItem[] = []
  for (const group of groupModels(models, currentId)) {
    items.push({
      label: group.models.length > 1
        ? `${group.label} · ${group.models.length} 个训练运行`
        : group.label,
      kind: vscode.QuickPickItemKind.Separator,
    })
    for (const choice of modelChoices(group.models, currentId)) {
      const runSuffix = group.models.length > 1 ? ` · run ${choice.model.runId.slice(0, 8)}` : ''
      items.push({
        label: `${choice.label}${runSuffix}`,
        description: choice.description,
        detail: choice.detail,
        modelId: choice.model.modelId,
      })
    }
  }
  const picked = await vscode.window.showQuickPick(items, {
    title: `全部本地提交模型（${models.length} 个）`,
    placeHolder: SEMANTIC_MODEL_NOTE,
    matchOnDescription: true,
    matchOnDetail: true,
    ignoreFocusOut: true,
  })
  return picked?.modelId
}

// chooseModel 异步列出并让用户选择提交检查模型：
// - 调用 models.ts 的 listCommitModels 运行后端 pr-check-models；若命令失败（缺依赖/目录库损坏等），
//   写日志并回退为手动输入框，让用户输入目录库里真实存在的 modelId（不编造模型）；
// - 列表为空时警告“没有已启用、ready 且兼容的模型”并返回 undefined；
// - 推荐视图：先显示 recommendedModels（当前模型、默认模型、按方法族代表），
//   如果完整列表更大则在“更多”分组提供“显示全部模型”入口进入 chooseModelFromAll；
// - 当前已保存模型不在列表中时，占位文字提示“不会自动替换”；
// - 用户取消返回 undefined，否则返回所选模型的真实 modelId。
async function chooseModel(environment: ResolvedEnvironment, currentId: string): Promise<string | undefined> {
  let models: CommitModel[]
  try {
    models = await listCommitModels({
      backend: environment.backend,
      python: environment.python,
      pythonArgs: environment.pythonArgs,
      database: environment.database,
      artifactRoot: environment.artifacts,
    })
  } catch (error) {
    const detail = firstLines(errorText(error))
    outputChannel.appendLine(`[${new Date().toISOString()}] 模型列表不可用：${detail}`)
    return input('模型 ID', currentId, '模型列表命令不可用，请手动输入目录库中的真实已登记模型 ID')
  }
  if (models.length === 0) {
    void vscode.window.showWarningMessage(
      '目录库中没有已启用、ready 且支持提交采集字段的模型。请先在 JIT 管理工作区登记并启用模型。')
    return undefined
  }
  const recommended = recommendedModels(models, currentId)
  const items: ModelPickItem[] = [
    { label: '推荐模型', kind: vscode.QuickPickItemKind.Separator },
  ]
  for (const choice of modelChoices(recommended.models, currentId)) {
    items.push({
      label: choice.label,
      description: choice.description,
      detail: choice.detail,
      modelId: choice.model.modelId,
    })
  }
  if (models.length > recommended.models.length) {
    items.push({ label: '更多', kind: vscode.QuickPickItemKind.Separator })
    items.push({
      label: `显示全部模型（${models.length} 个）`,
      description: '包含同名不同训练运行与其它兼容模型',
      detail: SEMANTIC_MODEL_NOTE,
      showAll: true,
    })
  }
  const placeholder = recommended.currentUnavailable
    ? `当前已保存模型 ${currentId} 不在本地兼容列表；不会自动替换。${SEMANTIC_MODEL_NOTE}`
    : `${currentId ? `当前模型 ${currentId}；` : ''}${SEMANTIC_MODEL_NOTE}`
  const picked = await vscode.window.showQuickPick(items, {
    title: '选择提交检查模型（推荐模型）',
    placeHolder: placeholder,
    matchOnDescription: true,
    matchOnDetail: true,
    ignoreFocusOut: true,
  })
  if (!picked) return undefined
  if (picked.showAll) return chooseModelFromAll(models, currentId)
  return picked.modelId
}

// configure 引导用户完成提交后检查的完整配置并写入 VS Code 全局设置：
// 依次选择/确认后端目录（含 jit_baseline 校验）-> 输入 Python 解释器 -> 目录库路径（校验存在）->
// 模型产物根目录（校验存在）-> resolveEnvironment 再校验整体环境 -> chooseModel 选择真实模型；
// 任何一步取消或校验失败都中止且不保存半截配置；成功则把 backendPath/pythonPath/modelId/
// databasePath/artifactRoot 写入 Global 配置，更新状态栏并提示“立即检查”。
async function configure(): Promise<void> {
  const folder = workspaceFolder()
  if (!folder) {
    void vscode.window.showWarningMessage('请先打开仓库根目录。')
    return
  }
  const settings = readSettings(folder)
  const backend = await chooseBackend(folder, settings)
  if (backend === undefined) return
  if (!existsSync(path.join(backend.trim(), 'jit_baseline'))) {
    void vscode.window.showErrorMessage(
      `后端目录不可用：${backend.trim()}。请选择包含 jit_baseline 的 backend 目录。`)
    return
  }
  const python = await input('Python 可执行文件',
    settings.pythonPath && existsSync(settings.pythonPath) ? settings.pythonPath : defaultInterpreter(backend),
    '本机运行 jit_baseline 的解释器')
  if (python === undefined) return
  const database = await input('目录库路径',
    settings.databasePath && existsSync(settings.databasePath)
      ? settings.databasePath
      : path.join(backend, 'storage', 'catalog.sqlite3'))
  if (database === undefined) return
  if (!existsSync(database.trim())) {
    void vscode.window.showErrorMessage(`目录库不存在：${database.trim()}。请选择 JIT 项目的 catalog.sqlite3。`)
    return
  }
  const artifacts = await input('模型产物根目录',
    settings.artifactRoot && existsSync(settings.artifactRoot)
      ? settings.artifactRoot
      : path.join(backend, 'artifacts'))
  if (artifacts === undefined) return
  if (!existsSync(artifacts.trim())) {
    void vscode.window.showErrorMessage(`模型产物目录不存在：${artifacts.trim()}。请选择 JIT 项目的 artifacts 目录。`)
    return
  }
  const environment = resolveEnvironment(folder, {
    ...settings,
    backendPath: backend.trim(),
    pythonPath: python.trim(),
    databasePath: database.trim(),
    artifactRoot: artifacts.trim(),
  })
  if (!environment.environment) {
    void vscode.window.showErrorMessage(environment.issue ?? 'JIT 后端环境不可用。')
    return
  }
  const modelId = await chooseModel(environment.environment, settings.modelId)
  if (modelId === undefined) return
  // 所有步骤成功后再统一写入配置；每一项都写到 Global（用户级）设置。
  const config = vscode.workspace.getConfiguration('jitCommitAnalysis')
  await config.update('backendPath', backend.trim(), vscode.ConfigurationTarget.Global)
  await config.update('pythonPath', python.trim(), vscode.ConfigurationTarget.Global)
  await config.update('modelId', modelId.trim(), vscode.ConfigurationTarget.Global)
  await config.update('databasePath', database.trim(), vscode.ConfigurationTarget.Global)
  await config.update('artifactRoot', artifacts.trim(), vscode.ConfigurationTarget.Global)
  updateIdleStatus(readSettings(folder))
  void vscode.window.showInformationMessage('JIT 提交检查已配置。下一次提交后会自动分析。', '立即检查')
    .then(action => {
      if (action === '立即检查') void runCheck('manual')
    })
}

// configureLocalService 配置并显式启用“本机只读 PR 服务模式”：
// 询问本机服务地址并用 parseLocalServiceUrl 校验（只接受 http://127.0.0.1:<port>）；
// 弹出模态确认框说明只读范围（只会读取 PR/文件/diff/风险/解释/候选，不会评论、改码或合并）；
// 用户确认后把 localServiceUrl 与 localServiceEnabled=true 写入工作区级配置并刷新工作台。
async function configureLocalService(): Promise<void> {
  const folder = workspaceFolder()
  if (!folder) {
    vscode.window.showWarningMessage('请先打开工作区。')
    return
  }
  const current = readSettings(folder)
  const enable = await input(
    '本机 JIT 服务地址',
    current.localServiceUrl || 'http://127.0.0.1:8000',
    '只接受 http://127.0.0.1:<port>；所有 PR 与解释读取保持只读',
  )
  if (enable === undefined) return
  try {
    parseLocalServiceUrl(enable)
  } catch (error) {
    vscode.window.showErrorMessage(error instanceof Error ? error.message : '本机服务地址无效')
    return
  }
  const accepted = await vscode.window.showWarningMessage(
    '启用后扩展只会读取本机已保存的 PR、文件、diff、风险、解释和候选；不会提供评论、草稿、改码或合并操作。',
    { modal: true },
    '启用只读模式',
  )
  if (!accepted) return
  const config = vscode.workspace.getConfiguration('jitCommitAnalysis', folder.uri)
  await config.update('localServiceUrl', enable, vscode.ConfigurationTarget.Workspace)
  await config.update('localServiceEnabled', true, vscode.ConfigurationTarget.Workspace)
  workbench?.refresh()
  vscode.window.showInformationMessage('本机只读服务模式已启用。')
}

// setLocalSession 让用户以密码输入框设置或清除本机服务会话令牌：
// 输入为空字符串表示清除；否则 trim 后只存入 VS Code SecretStorage，不写入设置或 Webview；
// 用户取消（undefined）则不做任何改动。
async function setLocalSession(): Promise<void> {
  const token = await vscode.window.showInputBox({
    title: '设置本机服务会话',
    prompt: '会话值只存入 VS Code SecretStorage，不会写入设置或发送给 Webview。',
    password: true,
    ignoreFocusOut: true,
  })
  if (token === undefined) return
  if (!token.trim()) {
    await extensionContext.secrets.delete(LOCAL_SESSION_KEY)
    vscode.window.showInformationMessage('已清除本机服务会话。')
    return
  }
  await extensionContext.secrets.store(LOCAL_SESSION_KEY, token.trim())
  vscode.window.showInformationMessage('本机服务会话已安全保存。')
}

// clearLocalSession 从 SecretStorage 删除本机服务会话令牌并提示用户。
async function clearLocalSession(): Promise<void> {
  await extensionContext.secrets.delete(LOCAL_SESSION_KEY)
  vscode.window.showInformationMessage('本机服务会话已清除。')
}

// selectModel 独立切换提交检查模型（不修改其它配置）：
// 先用 resolveEnvironment 校验后端/解释器/目录库/产物目录（失败时提示并可点“去配置”），
// 再进入 chooseModel 选择真实 modelId，写入 Global 配置 jitCommitAnalysis.modelId，
// 更新状态栏并提示已选择。取消选择不会修改现有 modelId。
async function selectModel(): Promise<void> {
  const folder = workspaceFolder()
  if (!folder) {
    void vscode.window.showWarningMessage('请先打开仓库根目录。')
    return
  }
  const settings = readSettings(folder)
  const resolved = resolveEnvironment(folder, settings)
  if (!resolved.environment) {
    const issue = resolved.issue ?? 'JIT 后端环境不可用。'
    void vscode.window.showWarningMessage(issue, '去配置').then(action => {
      if (action === '去配置') void configure()
    })
    return
  }
  const modelId = await chooseModel(resolved.environment, settings.modelId)
  if (modelId === undefined) return
  await vscode.workspace.getConfiguration('jitCommitAnalysis')
    .update('modelId', modelId.trim(), vscode.ConfigurationTarget.Global)
  updateIdleStatus(readSettings(folder))
  void vscode.window.showInformationMessage(`已选择提交检查模型 ${modelId.trim()}。`)
}

// chooseBackend 确定后端目录：
// 如果用户已配置的 backendPath 或工作区自带 backend 目录包含 jit_baseline，就用输入框带默认值让用户确认；
// 否则弹出文件夹选择对话框让用户选择 JIT 项目的 backend 目录（允许在工作区之外）；取消返回 undefined。
/** 已配置或工作区自带的 backend 直接确认；否则让用户选 JIT 项目的目录。 */
async function chooseBackend(folder: vscode.WorkspaceFolder,
                             settings: CheckSettings): Promise<string | undefined> {
  const workspaceBackend = path.join(folder.uri.fsPath, 'backend')
  // valid 判断目录存在且包含 jit_baseline 子目录/包。
  const valid = (value: string): boolean => Boolean(value) && existsSync(path.join(value, 'jit_baseline'))
  if (valid(settings.backendPath)) {
    return await input('后端目录（JIT 工具所在处，可在当前仓库外）', settings.backendPath)
  }
  if (valid(workspaceBackend)) {
    return await input('后端目录（JIT 工具所在处，可在当前仓库外）', workspaceBackend)
  }
  const picked = await vscode.window.showOpenDialog({
    canSelectFiles: false,
    canSelectFolders: true,
    canSelectMany: false,
    openLabel: '选择 backend 目录',
    title: '选择 JIT 项目的 backend 目录（不需要在当前仓库内）',
  })
  return picked?.[0]?.fsPath
}

// toggleAutoCheck 翻转全局配置 jitCommitAnalysis.autoCheck 布尔值，更新空闲状态栏并提示开关结果。
async function toggleAutoCheck(): Promise<void> {
  const config = vscode.workspace.getConfiguration('jitCommitAnalysis')
  const next = !config.get<boolean>('autoCheck', true)
  await config.update('autoCheck', next, vscode.ConfigurationTarget.Global)
  const folder = workspaceFolder()
  if (folder) updateIdleStatus(readSettings(folder))
  void vscode.window.showInformationMessage(next ? '已开启提交后自动检查。' : '已关闭提交后自动检查。')
}

// 以下三个接口是 VS Code 内置 Git 扩展暴露的最小 API 类型（只声明本文件用到的字段）。
interface GitRepositoryLike {
  rootUri: vscode.Uri
  state: { HEAD?: { commit?: string }; onDidChange: vscode.Event<void> }
}

interface GitApiLike {
  repositories: GitRepositoryLike[]
  onDidOpenRepository: vscode.Event<GitRepositoryLike>
}

interface GitExtensionLike {
  getAPI(version: number): GitApiLike
}

// watchGitState 监听 Git HEAD 变化并在变化时核对身份、调度自动检查：
// - 优先激活内置 vscode.git 扩展并 getAPI(1)，找到与 root 同路径的仓库，订阅 state.onDidChange：
//   当 HEAD commit 变化（且有效）时更新 lastHead，调用 recomputeIdentity() 与 scheduleCheck()；
//   若仓库尚未出现在列表中，则监听 onDidOpenRepository 在打开时绑定；
// - 如果内置 Git 扩展不可用或激活/取 API 失败，回退到每 15 秒轮询 gitHead(root)，
//   发现新 HEAD 时同样更新并触发核对/检查；定时器注册到 subscriptions 以便停用时清理。
/** 优先监听内置 Git 扩展；不可用时回退到低频轮询。 */
async function watchGitState(root: string): Promise<void> {
  const extension = vscode.extensions.getExtension<GitExtensionLike>('vscode.git')
  if (extension) {
    try {
      const exports = extension.isActive ? extension.exports : await extension.activate()
      const api = exports.getAPI(1)
      // bind 绑定某个 Git 仓库对象：记录初始 HEAD，并在 HEAD 变化时触发身份核对与自动检查。
      const bind = (repository: GitRepositoryLike): vscode.Disposable => {
        lastHead = repository.state.HEAD?.commit ?? lastHead
        return repository.state.onDidChange(() => {
          const commit = repository.state.HEAD?.commit ?? null
          if (!commit || commit === lastHead) return
          lastHead = commit
          void recomputeIdentity()
          scheduleCheck()
        })
      }
      const current = api.repositories.find(repository => samePath(repository.rootUri.fsPath, root))
      if (current) extensionContext.subscriptions.push(bind(current))
      extensionContext.subscriptions.push(api.onDidOpenRepository(repository => {
        if (samePath(repository.rootUri.fsPath, root)) extensionContext.subscriptions.push(bind(repository))
      }))
      return
    } catch {
      // 继续使用轮询兜底。
    }
  }
  const timer = setInterval(() => {
    void (async () => {
      const head = await gitHead(root)
      if (!head || head === lastHead) return
      lastHead = head
      await recomputeIdentity()
      scheduleCheck()
    })()
  }, 15000)
  extensionContext.subscriptions.push(new vscode.Disposable(() => clearInterval(timer)))
}

// startWatching 是激活后的工作区初始化（异步，被 activate 以 void 调用）：
// - 没有工作区时状态栏提示“JIT 无工作区”并返回；
// - 解析 Git 仓库根目录 repoRoot，不是 Git 仓库或工作区不是仓库根目录时状态栏给出对应提示并返回
//   （扩展要求打开仓库根目录，避免相对路径错位）；
// - 记录初始 lastHead、更新空闲状态栏、刷新 Problems 诊断/行装饰与 CodeLens，
//   最后启动 watchGitState 监听后续提交。
async function startWatching(): Promise<void> {
  const folder = workspaceFolder()
  if (!folder) {
    setStatus('$(shield) JIT 无工作区', '请打开 Git 仓库根目录', 'jitReport.configure')
    return
  }
  const root = await gitRoot(folder)
  repoRoot = root
  if (!root) {
    setStatus('$(warning) JIT 非 Git 仓库', '当前工作区没有 Git 仓库', 'jitReport.configure')
    return
  }
  if (!samePath(root, folder.uri.fsPath)) {
    setStatus('$(warning) JIT 请打开仓库根目录', `当前仓库根目录：${root}`, 'jitReport.configure')
    return
  }
  lastHead = await gitHead(root)
  updateIdleStatus(readSettings(folder))
  await refreshDiagnostics()
  await refreshLineDecorations()
  codeLensProvider?.refresh()
  await watchGitState(root)
}

// activate 是 VS Code 扩展激活入口（package.json 的 onStartupFinished 等事件触发）：
// 1) 初始化全局单例：ReportTree、状态栏、诊断集合、三档 PR 行级排序装饰（top 红/elevated 黄/baseline 灰蓝）
//    和行级证据装饰（行尾显示研究排序分标记）、OutputChannel、虚拟文档提供器、工作台与 CodeLens 提供器；
// 2) 通过 context.subscriptions 注册需要随扩展停用而释放的资源：
//    - CodeLens 提供器（file scheme）、QuickFix CodeAction 提供器、两个虚拟文档内容提供器；
//    - 编辑文档变化：删除该文档诊断/行装饰并刷新 CodeLens；
//    - 配置变化：showCandidates/showLineEvidence 变化时刷新诊断与行装饰；showCodeLens 变化时刷新 CodeLens；
//    - 保存文件：重新核对报告身份（可能变为 dirty/stale）；可见编辑器/活动编辑器变化时重画行装饰；
// 3) 注册左侧证据导航树与工作台 Webview 视图（retainContextWhenHidden 保留切换视图时的状态）；
// 4) 注册 package.json 贡献的全部命令以及内部命令（copySuggestionAt/openCommit/openCandidate），
//    命令回调均为异步并委托给对应函数；
// 5) 恢复上次报告（workspaceState 中的路径，失败静默保持空视图）、读取密钥配置状态、启动工作区监听；
// 6) 返回测试接口：importReport/runCheckNow/configure/getState（getState 汇总当前状态供测试断言）。
export function activate(context: vscode.ExtensionContext): {
  importReport: (path: string) => Promise<void>
  getState: () => object
  runCheckNow: () => Promise<void>
  configure: () => Promise<void>
} {
  extensionContext = context
  tree = new ReportTree()
  // 状态栏项放在右侧，优先级 90；具体文字/命令由 setStatus/updateIdleStatus 设置。
  statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 90)
  diagnostics = vscode.languages.createDiagnosticCollection('jit')
  // PR 行级排序三档装饰：整行背景色 + 左侧概览标尺 + 行尾档位文字。
  lineDecorations = {
    top: vscode.window.createTextEditorDecorationType({
      isWholeLine: true,
      backgroundColor: new vscode.ThemeColor('inputValidation.errorBackground'),
      overviewRulerColor: new vscode.ThemeColor('editorError.foreground'),
      overviewRulerLane: vscode.OverviewRulerLane.Left,
      after: { contentText: '  前10%', color: new vscode.ThemeColor('editorError.foreground') },
    }),
    elevated: vscode.window.createTextEditorDecorationType({
      isWholeLine: true,
      backgroundColor: new vscode.ThemeColor('inputValidation.warningBackground'),
      overviewRulerColor: new vscode.ThemeColor('editorWarning.foreground'),
      overviewRulerLane: vscode.OverviewRulerLane.Left,
      after: { contentText: '  10–30%', color: new vscode.ThemeColor('editorWarning.foreground') },
    }),
    baseline: vscode.window.createTextEditorDecorationType({
      isWholeLine: true,
      backgroundColor: new vscode.ThemeColor('inputValidation.infoBackground'),
      overviewRulerColor: new vscode.ThemeColor('editorInfo.foreground'),
      overviewRulerLane: vscode.OverviewRulerLane.Left,
      after: { contentText: '  其余', color: new vscode.ThemeColor('editorInfo.foreground') },
    }),
  }
  // 本地行级研究证据装饰：整行浅色背景 + 右侧概览标尺，行尾标记文本由 refreshLineDecorations 动态提供。
  lineEvidenceDecoration = vscode.window.createTextEditorDecorationType({
    isWholeLine: true,
    backgroundColor: new vscode.ThemeColor('inputValidation.infoBackground'),
    overviewRulerColor: new vscode.ThemeColor('editorInfo.foreground'),
    overviewRulerLane: vscode.OverviewRulerLane.Right,
    after: { color: new vscode.ThemeColor('editorInfo.foreground') },
  })
  outputChannel = vscode.window.createOutputChannel('JIT 提交分析')
  explanationProvider = new ExplanationProvider()
  gitBlobProvider = new GitBlobProvider()
  workbench = new WorkbenchProvider()
  codeLensProvider = new ReviewCodeLensProvider()
  // 注册所有需要释放的对象与事件监听；VS Code 停用扩展时会自动调用它们的 dispose。
  context.subscriptions.push(
    statusBar, diagnostics, outputChannel, explanationProvider, gitBlobProvider, codeLensProvider,
    ...Object.values(lineDecorations),
    lineEvidenceDecoration,
    vscode.languages.registerCodeLensProvider({ scheme: 'file' }, codeLensProvider),
    vscode.languages.registerCodeActionsProvider({ scheme: 'file' }, new ReviewCodeActionProvider(), {
      providedCodeActionKinds: [vscode.CodeActionKind.QuickFix],
    }),
    vscode.workspace.registerTextDocumentContentProvider('jit-commit-explanation', explanationProvider),
    vscode.workspace.registerTextDocumentContentProvider('jit-git-blob', gitBlobProvider),
    // 文档内容变化时，旧的诊断/行装饰可能不再匹配，先清除并刷新 CodeLens。
    vscode.workspace.onDidChangeTextDocument(event => {
      if (event.contentChanges.length) {
        diagnostics.delete(event.document.uri)
        clearLineDecorations(event.document.uri)
        codeLensProvider?.refresh()
      }
    }),
    // 用户修改显示相关设置时，按需刷新诊断/行装饰/CodeLens。
    vscode.workspace.onDidChangeConfiguration(event => {
      if (event.affectsConfiguration('jitCommitAnalysis.showCandidates')
          || event.affectsConfiguration('jitCommitAnalysis.showLineEvidence')) {
        void refreshDiagnostics()
        void refreshLineDecorations()
      }
      if (event.affectsConfiguration('jitCommitAnalysis.showCodeLens')) {
        codeLensProvider?.refresh()
      }
    }),
    // 保存文件后重新核对身份（工作树状态可能变化），从而更新诊断/装饰/定位许可。
    vscode.workspace.onDidSaveTextDocument(document => {
      if (document.uri.scheme === 'file' && tree.report) void recomputeIdentity()
    }),
    vscode.window.onDidChangeVisibleTextEditors(() => { void refreshLineDecorations() }),
    vscode.window.onDidChangeActiveTextEditor(() => { void refreshLineDecorations() }),
  )
  // 注册左侧“证据导航”树视图与“工作台”Webview 视图（隐藏再显示时保留页面上下文）。
  context.subscriptions.push(vscode.window.registerTreeDataProvider('jitReport.view', tree))
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider('jitReport.workbench', workbench, {
      webviewOptions: { retainContextWhenHidden: true },
    }),
  )
  // 注册全部命令（与 package.json contributes.commands 一一对应，另含内部命令）。
  context.subscriptions.push(
    vscode.commands.registerCommand('jitReport.openWorkbench', async () => {
      await vscode.commands.executeCommand('jitReport.workbench.focus')
    }),
    vscode.commands.registerCommand('jitReport.import', async (uri?: vscode.Uri) => {
      await importReport(uri?.fsPath)
    }),
    vscode.commands.registerCommand('jitReport.refresh', async () => {
      await recomputeIdentity()
      vscode.window.showInformationMessage(tree.identity?.message ?? '尚未导入报告。')
    }),
    vscode.commands.registerCommand('jitReport.clear', async () => {
      // 清除当前报告相关状态：树、AI 面板（保留密钥标记）、持久化路径、诊断、装饰与 CodeLens。
      tree.report = null; tree.identity = null; tree.reportPath = ''
      aiReportKey = ''
      aiSequence += 1
      aiState = { ...EMPTY_AI_STATE, keyConfigured: aiState.keyConfigured }
      await context.workspaceState.update(REPORT_KEY, undefined)
      diagnostics.clear()
      clearLineDecorations()
      tree.refresh()
      codeLensProvider?.refresh()
    }),
    vscode.commands.registerCommand('jitReport.copyGenerateCommand', copyAnalyzeCommand),
    vscode.commands.registerCommand('jitReport.checkHead', async () => { await runCheck('manual') }),
    vscode.commands.registerCommand('jitReport.configure', configure),
    vscode.commands.registerCommand('jitReport.selectModel', selectModel),
    vscode.commands.registerCommand('jitReport.configureLocalService', configureLocalService),
    vscode.commands.registerCommand('jitReport.setLocalSession', setLocalSession),
    vscode.commands.registerCommand('jitReport.clearLocalSession', clearLocalSession),
    vscode.commands.registerCommand('jitReport.setDeepSeekKey', setDeepSeekKey),
    vscode.commands.registerCommand('jitReport.clearDeepSeekKey', clearDeepSeekKey),
    vscode.commands.registerCommand('jitReport.aiExplain', async (commit?: AnalysisCommit) => {
      await generateAiExplain(commit)
    }),
    vscode.commands.registerCommand('jitReport.aiFix', async (target?: { path?: unknown; line?: unknown }) => {
      await generateAiFix(target)
    }),
    // 内部命令：快速修复“复制修复建议”按 路径/行号/规则 ID 查找并复制模板文本。
    vscode.commands.registerCommand('jitReport.copySuggestionAt',
      async (target?: { path?: unknown; line?: unknown; ruleId?: unknown }) => {
        if (!target || typeof target.path !== 'string' || !target.path
            || !Number.isSafeInteger(target.line) || Number(target.line) < 1) return
        await copySuggestionForLocation(target.path, Number(target.line),
          typeof target.ruleId === 'string' ? target.ruleId : undefined)
      }),
    vscode.commands.registerCommand('jitReport.toggleAutoCheck', toggleAutoCheck),
    vscode.commands.registerCommand('jitReport.showExplanation', showExplanation),
    vscode.commands.registerCommand('jitReport.openCommit', async (commit: AnalysisCommit) => {
      const first = commit.filePaths[0]
      if (!first) { vscode.window.showInformationMessage('该提交没有可打开的文件路径。'); return }
      await openAt(first, null)
    }),
    vscode.commands.registerCommand('jitReport.openCandidate', async (candidate: AnalysisCandidate) => {
      await openAt(candidate.path, candidate.line, candidate.codeText)
    }),
  )
  // 启动时恢复上次导入的报告（异步加载，旧路径失效时 catch 保持空视图）；
  // 异步读取密钥配置状态；异步初始化工作区监听与自动检查。三者并行发起，不阻塞激活返回。
  const saved = context.workspaceState.get<string>(REPORT_KEY)
  if (saved) void load(saved, true).catch(() => { /* 旧路径失效时保持空视图 */ })
  void loadAiKeyState()
  void startWatching()
  // 返回给扩展宿主/测试的控制与状态接口：手动导入、立即检查、配置，以及当前运行状态快照。
  return {
    importReport: (pathValue: string) => load(pathValue),
    runCheckNow: () => runCheck('manual'),
    configure,
    getState: () => ({
      reportPath: tree.reportPath,
      commits: tree.report?.commits.length ?? 0,
      candidates: tree.report?.candidates.length ?? 0,
      headSha: tree.report?.repository.headSha ?? null,
      modelId: tree.report?.model.modelId ?? null,
      lineRanking: tree.report?.lineRanking ? {
        scoredLines: tree.report.lineRanking.population.scoredLines,
        top: tree.report.lineRanking.population.top,
        elevated: tree.report.lineRanking.population.elevated,
        baseline: tree.report.lineRanking.population.baseline,
      } : null,
      decoratedLines,
      decoratedEvidenceLines,
      identity: tree.identity,
      statusBar: statusBar.text,
      diagnostics: diagnosticCount(),
      checking,
      autoCheck: workspaceFolder() ? readSettings(workspaceFolder()).autoCheck : false,
      aiStatus: aiState.status,
      aiKeyConfigured: aiState.keyConfigured,
    }),
  }
}

// deactivate 在扩展停用时调用：清理自动检查的防抖定时器（其它资源通过 context.subscriptions 自动释放）。
export function deactivate(): void {
  if (checkTimer) clearTimeout(checkTimer)
}
