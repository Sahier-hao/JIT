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

const run = promisify(execFile)
const REPORT_KEY = 'jitReport.path'
const LOCAL_SESSION_KEY = 'jitReport.localSession'
const DEEPSEEK_KEY_SECRET = 'jitReport.deepSeekKey'
const MAX_BYTES = 64 * 1024 * 1024
const MAX_AI_FILE_BYTES = 1024 * 1024
const MAX_AI_SOURCE_FILES = 3

type Node =
  | { kind: 'status' }
  | { kind: 'heading'; label: string }
  | { kind: 'commit'; commit: AnalysisCommit }
  | { kind: 'explanation'; commit: AnalysisCommit }
  | { kind: 'candidate'; candidate: AnalysisCandidate }

let workbench: WorkbenchProvider | undefined
let localState: WorkbenchLocalState = {
  enabled: false,
  status: 'off',
  message: '本机服务模式默认关闭；只读取本地报告。',
  pullRequests: [],
  selected: null,
}

class ReportTree implements vscode.TreeDataProvider<Node> {
  private readonly changed = new vscode.EventEmitter<Node | undefined>()
  readonly onDidChangeTreeData = this.changed.event
  report: CommitAnalysisReport | null = null
  identity: IdentityResult | null = null
  reportPath = ''

  refresh(): void {
    this.changed.fire(undefined)
    workbench?.refresh()
  }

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

let tree: ReportTree
let extensionContext: vscode.ExtensionContext
let statusBar: vscode.StatusBarItem
let diagnostics: vscode.DiagnosticCollection
let codeLensProvider: ReviewCodeLensProvider | undefined
let lineDecorations: Record<AnalysisLineTier, vscode.TextEditorDecorationType> | undefined
let lineEvidenceDecoration: vscode.TextEditorDecorationType | undefined
let decoratedLines = 0
let decoratedEvidenceLines = 0
let outputChannel: vscode.OutputChannel
let repoRoot: string | null = null
let lastHead: string | null = null
let checkTimer: NodeJS.Timeout | undefined
let checking = false
let pendingCheck = false
let missingConfigNotified = false
let explanationSequence = 0
let aiState: WorkbenchAiState = { ...EMPTY_AI_STATE }
let aiSequence = 0
let aiReportKey = ''

/** 只读虚拟 Markdown 文档；报告内容只作为文本数据，不注入 Webview 或命令。 */
class ExplanationProvider implements vscode.TextDocumentContentProvider {
  private readonly values = new Map<string, string>()
  private readonly changed = new vscode.EventEmitter<vscode.Uri>()
  readonly onDidChange = this.changed.event

  put(key: string, content: string): vscode.Uri {
    this.values.set(key, content)
    return vscode.Uri.parse(`jit-commit-explanation:/${key}.md`)
  }

  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.values.get(uri.path.replace(/^\//, '').replace(/\.md$/, ''))
      ?? '提交解释不可用。'
  }

  dispose(): void {
    this.values.clear()
    this.changed.dispose()
  }
}

let explanationProvider: ExplanationProvider

/** 供 vscode.diff 读取指定 git 提交中的只读文件内容。 */
class GitBlobProvider implements vscode.TextDocumentContentProvider {
  private readonly values = new Map<string, string>()

  put(key: string, content: string): vscode.Uri {
    const uri = vscode.Uri.parse(`jit-git-blob:/${encodeURIComponent(key)}`)
    this.values.set(uri.toString(), content)
    return uri
  }

  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.values.get(uri.toString()) ?? ''
  }

  dispose(): void {
    this.values.clear()
  }
}

let gitBlobProvider: GitBlobProvider | undefined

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

class WorkbenchProvider implements vscode.WebviewViewProvider {
  private view: vscode.WebviewView | undefined
  private localRequest: AbortController | undefined

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view
    view.webview.options = { enableScripts: true, localResourceRoots: [] }
    view.webview.onDidReceiveMessage((message: unknown) => this.receive(message))
    this.refresh()
  }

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
      if (message.path !== undefined || message.line !== undefined) {
        if (typeof message.path !== 'string' || !message.path
            || !Number.isSafeInteger(message.line) || Number(message.line) < 1) return
        await generateAiFix({ path: message.path, line: Number(message.line) })
      } else {
        await generateAiFix()
      }
      return
    }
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

function workspaceFolder(): vscode.WorkspaceFolder | undefined {
  return vscode.workspace.workspaceFolders?.[0]
}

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

async function gitHead(folder: string): Promise<string | null> {
  try {
    const { stdout } = await run('git', ['-C', folder, 'rev-parse', 'HEAD'], { env: gitEnv() })
    return stdout.trim() || null
  } catch {
    return null
  }
}

async function gitDirty(folder: string): Promise<boolean | null> {
  try {
    const { stdout } = await run('git', ['-C', folder, 'status', '--porcelain'], { env: gitEnv() })
    return stdout.trim().length > 0
  } catch {
    // 读不到工作树状态时不能当作“干净”：宁可拒绝定位，也不在可能已改动的代码上标注。
    return null
  }
}

/** 单个路径在工作树中的状态；空表示与 HEAD 一致。 */
async function gitPathStatus(folder: string, relativePath: string): Promise<string> {
  try {
    const { stdout } = await run('git', ['-C', folder, 'status', '--porcelain', '--', relativePath], { env: gitEnv() })
    return stdout.trim()
  } catch {
    return 'git-status-failed'
  }
}

function insideWorkspace(root: string, relativePath: string): string | null {
  const resolvedRoot = path.resolve(root)
  const absolute = path.resolve(resolvedRoot, relativePath)
  if (absolute !== resolvedRoot && !absolute.startsWith(resolvedRoot + path.sep)) return null
  return absolute
}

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

async function openAt(relativePath: string, line: number | null, codeText?: string): Promise<void> {
  const report = tree.report
  if (!report) { vscode.window.showWarningMessage('先导入 JIT 提交分析报告。'); return }
  if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') {
    vscode.window.showWarningMessage(tree.identity?.message ?? '报告身份未核对，不在当前代码上定位。')
    return
  }
  const folder = workspaceFolder()
  if (!folder) { vscode.window.showWarningMessage('当前没有工作区，无法定位文件。'); return }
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
      if (!validLine(document.getText(), effectiveLine)) {
        vscode.window.showWarningMessage(`${relativePath} 只有 ${document.lineCount} 行，报告行号 ${effectiveLine} 已过期。`)
        return
      }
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

async function input(title: string, value?: string, prompt?: string): Promise<string | undefined> {
  return vscode.window.showInputBox({ title, value, prompt, ignoreFocusOut: true })
}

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

function samePath(left: string, right: string): boolean {
  const a = path.resolve(left)
  const b = path.resolve(right)
  return process.platform === 'win32' ? a.toLowerCase() === b.toLowerCase() : a === b
}

function withinRoot(root: string, target: string): boolean {
  const relative = path.relative(root, target)
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative))
}

function firstLines(text: string, count = 4): string {
  const lines = text.split(/\r?\n/).map(line => line.trim()).filter(Boolean)
  return lines.slice(0, count).join(' ') || text.slice(0, 300)
}

function setStatus(text: string, tooltip: string, command: string, warning = false): void {
  statusBar.text = text
  statusBar.tooltip = tooltip
  statusBar.command = command
  statusBar.backgroundColor = warning ? new vscode.ThemeColor('statusBarItem.warningBackground') : undefined
  statusBar.show()
}

function updateIdleStatus(settings: CheckSettings): void {
  if (!settings.modelId) {
    setStatus('$(shield) JIT 未配置', '点击配置提交后自动检查', 'jitReport.configure')
    return
  }
  setStatus('$(shield) JIT 待检查',
    settings.autoCheck ? '提交后自动检查已开启；点击立即检查' : '自动检查已关闭；点击立即检查',
    'jitReport.checkHead')
}

/** 工作树里已改动的文件不画报告行号，避免把旧快照标到新内容上。 */
async function gitChangedPaths(root: string): Promise<Set<string>> {
  const changed = new Set<string>()
  try {
    const { stdout } = await run('git', ['-C', root, 'status', '--porcelain'], { env: gitEnv() })
    for (const line of stdout.split(/\r?\n/)) {
      if (!line.trim()) continue
      let value = line.slice(3).trim()
      if (value.includes(' -> ')) value = value.split(' -> ').pop() ?? value
      changed.add(value.replace(/^"|"$/g, '').replace(/\\/g, '/'))
    }
  } catch {
    // 读不到改动状态时保留全部候选，让 Problems 与报告保持一致。
  }
  return changed
}

async function refreshDiagnostics(): Promise<void> {
  diagnostics.clear()
  const folder = workspaceFolder()
  const report = tree.report
  if (!folder || !report || !repoRoot) return
  if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') return
  if (!readSettings(folder).showCandidates) return
  const changed = tree.identity.state === 'dirty' ? await gitChangedPaths(repoRoot) : new Set<string>()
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

function diagnosticCount(): number {
  let total = 0
  diagnostics.forEach((_uri, items) => { total += items.length })
  return total
}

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

function hoverMarkdown(text: string): vscode.MarkdownString {
  const markdown = new vscode.MarkdownString()
  text.split('\n').forEach((line, index) => {
    if (index) markdown.appendMarkdown('  \n')
    markdown.appendText(line)
  })
  return markdown
}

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

function workspaceRelativePath(root: string, absolute: string): string | null {
  const relative = path.relative(root, absolute).replace(/\\/g, '/')
  if (!relative || relative.startsWith('../') || path.isAbsolute(relative)) return null
  return relative
}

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

  async provideCodeLenses(document: vscode.TextDocument): Promise<vscode.CodeLens[]> {
    if (document.uri.scheme !== 'file' || document.isDirty) return []
    const report = tree?.report
    const folder = workspaceFolder()
    if (!report || !folder || !repoRoot) return []
    if (tree.identity?.state !== 'match' && tree.identity?.state !== 'dirty') return []
    if (!readSettings(folder).showCodeLens) return []
    const relative = workspaceRelativePath(repoRoot, document.uri.fsPath)
    if (!relative) return []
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

/** Problems / 快速修复菜单中的 JIT 审核动作；仅在状态与诊断匹配时提供。 */
class ReviewCodeActionProvider implements vscode.CodeActionProvider {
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

async function parentCommit(root: string, head: string): Promise<string | null> {
  try {
    const { stdout } = await run('git', ['-C', root, 'rev-parse', '--verify', `${head}~1^{commit}`],
      { env: gitEnv() })
    return stdout.trim() || null
  } catch {
    return null
  }
}

function reportOutputPath(head: string): string {
  return path.join(extensionContext.globalStorageUri.fsPath, 'reports',
    `${Date.now()}-${head.slice(0, 12)}.json`)
}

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

function scheduleCheck(): void {
  const folder = workspaceFolder()
  if (!folder || !readSettings(folder).autoCheck) return
  if (checkTimer) clearTimeout(checkTimer)
  checkTimer = setTimeout(() => {
    checkTimer = undefined
    void runCheck('auto')
  }, 1500)
}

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
    if (pendingCheck) {
      pendingCheck = false
      setTimeout(() => void runCheck('auto'), 800)
    }
  }
}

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

function reportHasPath(report: CommitAnalysisReport, relativePath: string): boolean {
  return report.candidates.some(item => item.path === relativePath)
    || report.commits.some(commit => commit.lineEvidence.lines.some(item => item.path === relativePath))
    || Boolean(report.lineRanking?.lines.some(item => item.path === relativePath))
    || Boolean(report.lineRanking?.files.some(item => item.path === relativePath))
}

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

async function loadAiKeyState(): Promise<void> {
  try {
    const value = await extensionContext.secrets.get(DEEPSEEK_KEY_SECRET)
    aiState = { ...aiState, keyConfigured: Boolean(value) }
    workbench?.refresh()
  } catch {
    // 读不到密钥状态时保持未知，不影响其它功能。
  }
}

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

async function clearDeepSeekKey(): Promise<void> {
  await extensionContext.secrets.delete(DEEPSEEK_KEY_SECRET)
  aiState = { ...aiState, keyConfigured: false }
  workbench?.refresh()
  void vscode.window.showInformationMessage('已清除 DeepSeek 密钥。')
}

async function confirmAiSend(message: string): Promise<boolean> {
  const choice = await vscode.window.showWarningMessage(message, { modal: true }, '发送到 DeepSeek')
  return choice === '发送到 DeepSeek'
}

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

function setAiErrorState(
  kind: 'explain' | 'fix', title: string, target: string, model: string, message: string,
): void {
  aiState = {
    ...EMPTY_AI_STATE, kind, status: 'error', title, target, model, error: message,
    updatedAt: new Date().toISOString(), keyConfigured: true,
  }
  workbench?.refresh()
}

function notifyMissingDeepSeekKey(): void {
  void vscode.window.showWarningMessage(
    '尚未配置 DeepSeek 密钥。请运行「JIT: 设置 DeepSeek 密钥」。', '设置密钥',
  ).then(action => {
    if (action === '设置密钥') void setDeepSeekKey()
  })
}

async function generateAiExplain(commitArg?: AnalysisCommit): Promise<void> {
  const report = tree.report
  if (!report) {
    void vscode.window.showWarningMessage('先导入或生成一份提交分析报告。')
    return
  }
  let commit: AnalysisCommit | null = null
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
  const accepted = await confirmAiSend(
    `将把当前提交 ${commit.commitId.slice(0, 10)} 的报告摘要与相关代码片段发送到 DeepSeek 生成缺陷说明。`
    + '不会发送密钥；不会自动修改源码。')
  if (!accepted) return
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
    try { await vscode.commands.executeCommand('jitReport.workbench.focus') } catch { /* 保持结果 */ }
  } catch (error) {
    if (sequence !== aiSequence) return
    const message = redactSecret(error instanceof Error ? error.message : 'AI 缺陷说明失败', apiKey)
    setAiErrorState('explain', 'AI 缺陷说明', target, model, message)
    outputChannel.appendLine(`[${new Date().toISOString()}] AI 缺陷说明失败：${message}`)
    void vscode.window.showErrorMessage(`AI 缺陷说明失败：${message}`)
  }
}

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
  const sequence = ++aiSequence
  aiState = {
    ...EMPTY_AI_STATE, kind: 'fix', status: 'loading', title: 'AI 修复建议',
    target: targetLabel, model, keyConfigured: true,
  }
  workbench?.refresh()
  try {
    const language = languageForPath(relativePath)
    const rangeTargets = startLine === endLine ? [startLine] : [startLine, endLine]
    const snippet = buildCodeSnippet(
      relativePath, language, lines, rangeTargets,
      { contextLines: 10, maxLines: 120, maxChars: MAX_SNIPPET_CHARS },
    )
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

type ModelPickItem = vscode.QuickPickItem & { modelId?: string; showAll?: boolean }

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

async function clearLocalSession(): Promise<void> {
  await extensionContext.secrets.delete(LOCAL_SESSION_KEY)
  vscode.window.showInformationMessage('本机服务会话已清除。')
}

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

/** 已配置或工作区自带的 backend 直接确认；否则让用户选 JIT 项目的目录。 */
async function chooseBackend(folder: vscode.WorkspaceFolder,
                             settings: CheckSettings): Promise<string | undefined> {
  const workspaceBackend = path.join(folder.uri.fsPath, 'backend')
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

async function toggleAutoCheck(): Promise<void> {
  const config = vscode.workspace.getConfiguration('jitCommitAnalysis')
  const next = !config.get<boolean>('autoCheck', true)
  await config.update('autoCheck', next, vscode.ConfigurationTarget.Global)
  const folder = workspaceFolder()
  if (folder) updateIdleStatus(readSettings(folder))
  void vscode.window.showInformationMessage(next ? '已开启提交后自动检查。' : '已关闭提交后自动检查。')
}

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

/** 优先监听内置 Git 扩展；不可用时回退到低频轮询。 */
async function watchGitState(root: string): Promise<void> {
  const extension = vscode.extensions.getExtension<GitExtensionLike>('vscode.git')
  if (extension) {
    try {
      const exports = extension.isActive ? extension.exports : await extension.activate()
      const api = exports.getAPI(1)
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

export function activate(context: vscode.ExtensionContext): {
  importReport: (path: string) => Promise<void>
  getState: () => object
  runCheckNow: () => Promise<void>
  configure: () => Promise<void>
} {
  extensionContext = context
  tree = new ReportTree()
  statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 90)
  diagnostics = vscode.languages.createDiagnosticCollection('jit')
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
    vscode.workspace.onDidChangeTextDocument(event => {
      if (event.contentChanges.length) {
        diagnostics.delete(event.document.uri)
        clearLineDecorations(event.document.uri)
        codeLensProvider?.refresh()
      }
    }),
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
    vscode.workspace.onDidSaveTextDocument(document => {
      if (document.uri.scheme === 'file' && tree.report) void recomputeIdentity()
    }),
    vscode.window.onDidChangeVisibleTextEditors(() => { void refreshLineDecorations() }),
    vscode.window.onDidChangeActiveTextEditor(() => { void refreshLineDecorations() }),
  )
  context.subscriptions.push(vscode.window.registerTreeDataProvider('jitReport.view', tree))
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider('jitReport.workbench', workbench, {
      webviewOptions: { retainContextWhenHidden: true },
    }),
  )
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
  const saved = context.workspaceState.get<string>(REPORT_KEY)
  if (saved) void load(saved, true).catch(() => { /* 旧路径失效时保持空视图 */ })
  void loadAiKeyState()
  void startWatching()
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

export function deactivate(): void {
  if (checkTimer) clearTimeout(checkTimer)
}
