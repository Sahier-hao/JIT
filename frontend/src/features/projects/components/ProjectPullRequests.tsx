import { AlertDialog, AlertDialogContent, AlertDialogDescription, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/native-select'
import { ArrowUpDown, ArrowUpRight, ChevronDown, LoaderCircle, RefreshCw, Settings2 } from 'lucide-react'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'

import { useCallback, useEffect, useRef, useState } from 'react'





import { EmptyState, FailureNotice, LoadingNotice } from '@/components/shared/Feedback'
import { Risk } from '@/components/shared/Risk'
import { record, recordList } from '@/lib/apiContract'
import { displayTime } from '@/lib/domain'
import { repositoryModels, type ModelChoice } from '@/features/models/modelClient'
import { usableModel } from '@/features/models/components/ModelSelect'
import { RecommendedModelSelect } from '@/features/models/components/RecommendedModelSelect'
import { recommendModels } from '@/features/models/modelRecommendation'
import { useRepositoryLanguages } from '@/features/projects/repositoryLanguages'
import { analyzeProjectPR, cancelProjectPRBatch, getTracking, latestProjectPRBatch, projectPRs, retryProjectPRBatch, type PRBatch, type PRState, type PRTracking, type ProjectPR, type ProjectPRPage } from '@/features/projects/projectActivityClient'
import { readWorks, remoteStateLabels as remoteLabel, workKey } from '@/features/reviews/prReview'
import { useReviewAccount } from '@/features/reviews/reviewAccount'
import { repositoryRoute, type Route } from '@/app/navigation'
import { PRBatchLauncher } from '@/features/projects/components/PRBatchLauncher'
import { PRTrackingPanel } from '@/features/reviews/components/PRTrackingPanel'
import { ProgressBar } from '@/features/projects/components/JobProgress'
import { ACTIVE_STATUSES, parseSync, type SyncView } from '@/features/projects/repositoryContract'
import { hasTrackedAnalysisJob, trackAnalysisJob } from '@/features/projects/analysisJobs'
import { cn } from '@/lib/utils'

// 单个 PR 分析状态的中文映射，用于 PR 行上的状态标签。
const analysisLabel: Record<string, string> = { checking: '检查中', unchanged: '版本未变', 'snapshot-ready': '快照就绪', queued: '排队中', running: '分析中', completed: '分析完成', failed: '分析失败', cancelled: '已取消', interrupted: '已中断', collecting: '采集中', registering: '登记中', training: '处理中', scoring: '评分中' }
// 批次状态中文映射，用于批量进度条的标题说明。
const batchLabel: Record<string, string> = { discovering: '正在获取 PR 范围', running: '正在提交分析', completed: '提交完成', partial: '部分完成', failed: '未能开始', interrupted: '已中断', cancelled: '已取消' }
// PR 列表的分析状态筛选项；“all”表示不筛选。
const ANALYSIS_FILTERS = [
  { value: 'all', label: '全部状态' },
  { value: 'unscored', label: '未分析' },
  { value: 'running', label: '分析中' },
  { value: 'failed', label: '可重试' },
  { value: 'completed', label: '已分析' },
] as const
type AnalysisFilter = typeof ANALYSIS_FILTERS[number]['value']

// 把服务端返回的 analysisStatus（含尚未分析时的 null）归并成四个筛选组：
// completed=已分析；queued/running 等=分析中；failed/cancelled/interrupted=可重试/失败组；其余=未分析。
function analysisGroup(status: string | null): Exclude<AnalysisFilter, 'all'> {
  if (status === 'completed') return 'completed'
  if (['queued', 'running', 'checking', 'collecting', 'registering', 'training', 'scoring'].includes(status ?? '')) return 'running'
  if (['failed', 'cancelled', 'interrupted'].includes(status ?? '')) return 'failed'
  return 'unscored'
}

// 批量分析阶段的展示节点：发现 PR → 提交任务 → 分析评分 → 完成。
const BATCH_STAGES = ['发现 PR', '提交任务', '分析评分', '完成'] as const

// 批次阶段条：根据批次状态与计数推算出当前停在 4 个阶段中的第几个，用于顶部进度示意。
function BatchStageBar({ batch }: { batch: PRBatch }) {
  // 已结束条目数 = 完成 + 失败 + 取消 + 中断；
  // 阶段索引：正在发现范围停在第 0 步；有排队/运行任务停在第 2 步；已发现条目且全部结束停在第 3 步；否则为提交阶段第 1 步。
  const finished = batch.counts.completed + batch.counts.failed
    + batch.counts.cancelled + batch.counts.interrupted
  const current = batch.status === 'discovering' ? 0
    : batch.counts.queued + batch.counts.running > 0 ? 2
      : finished >= batch.discovered && batch.discovered > 0 ? 3
        : 1
  // 下方 JSX 逐个渲染阶段节点，已到达/当前阶段高亮，后续阶段使用弱化颜色。
  return <div className="grid grid-cols-4 gap-2" aria-label="批量分析阶段">
    {BATCH_STAGES.map((label, index) => <span key={label}
      className={cn('flex items-center gap-1.5 text-[11px]', index === current ? 'font-medium text-foreground' : index < current ? 'text-foreground-2' : 'text-foreground-4')}>
      <span className={cn('size-1.5 shrink-0 rounded-full', index <= current ? 'bg-accent' : 'bg-border-strong')} aria-hidden="true"/>
      {label}
    </span>)}
  </div>
}

// 项目 PR 审查视图：负责 PR 列表分页/刷新、批量分析进度条、单 PR 分析/重试/换模型，
// 以及自动打分设置入口；只要列表有运行中分析或批次仍在推进，就定时轮询刷新。
export function ProjectPullRequests({ repositoryId, repositoryName = '当前项目', modelId, batchModelId = modelId, navigate }: {
  repositoryId: string
  repositoryName?: string
  modelId?: string
  batchModelId?: string | null
  navigate: (r: Route) => void
}) {
  // 当前查看的 PR 范围（open/closed/all）与页码；切换范围会把页码重置为 1。
  const [state, setState] = useState<PRState>('open')
  const [analysisFilter, setAnalysisFilter] = useState<AnalysisFilter>('all')
  // 排序方式：按最近更新（服务端顺序）或按最高风险分数降序。
  const [sortBy, setSortBy] = useState<'updated' | 'risk'>('updated')
  const [page, setPage] = useState(1)
  // attempt 递增会触发下方 useEffect 重新读取当前页 PR 列表与最新批次。
  const [attempt, setAttempt] = useState(0)
  // listKey 标识“当前仓库 + 范围 + 页码”这一份列表结果；
  // loaded.key 不一致时认为当前页还没有数据，避免切换筛选时短暂显示上一页的旧结果。
  const listKey = `${repositoryId}:${state}:${page}`
  const [loaded, setLoaded] = useState<{ key: string; value: ProjectPRPage } | null>(null)
  const result = loaded?.key === listKey ? loaded.value : null
  // error 是 PR 列表读取失败原因；busy 表示当前页请求进行中。
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  // 自动打分设置（PRTracking）与设置对话框开关。
  const [tracking, setTracking] = useState<PRTracking | null>(null)
  const [trackingOpen, setTrackingOpen] = useState(false)
  // batch 是当前仓库最新一次批量分析批次；batchError 保存批次读取或操作失败原因；
  // batchBusy 表示重试/取消批次请求进行中，避免重复提交。
  const [batch, setBatch] = useState<PRBatch | null>(null)
  const [batchError, setBatchError] = useState('')
  const [batchBusy, setBatchBusy] = useState(false)
  // analyzingNumber 记录正在提交单 PR 分析请求的 PR 编号（null 表示空闲）；
  // analysisError 显示单 PR 分析或换模型操作的失败原因。
  const [analyzingNumber, setAnalyzingNumber] = useState<number | null>(null)
  const [analysisError, setAnalysisError] = useState('')
  // 取消批次确认框开关与提交中标记。
  const [cancelOpen, setCancelOpen] = useState(false)
  const [cancelBusy, setCancelBusy] = useState(false)
  // “换模型/选模型”对话框状态：目标 PR、选中模型 id 与提交中标记。
  const [reanalyzing, setReanalyzing] = useState<ProjectPR | null>(null)
  const [reanalyzeModel, setReanalyzeModel] = useState('')
  const [reanalyzeBusy, setReanalyzeBusy] = useState(false)
  // 当前仓库可用的 PR 模型目录，用于显示模型名称以及计算换模型候选。
  const [models, setModels] = useState<ModelChoice[]>([])
  // 标记用户在换模型对话框里是否手动选过模型，避免语言异步加载后覆盖选择。
  const reanalyzeManual = useRef(false)
  // 读取仓库主导语言，用于推荐换模型候选与语言兼容性提示。
  const { dominant: dominantLanguage } = useRepositoryLanguages(repositoryId)
  // automatic 记录已经自动刷新过的列表 key，保证每个筛选组合只在首次缺缓存时补一次刷新；
  // refreshRequested 标记下一次列表请求要强制走服务端刷新（POST /pull-requests/refresh）。
  const automatic = useRef(new Set<string>()), refreshRequested = useRef(false)
  // 把批次登记到全局“活跃任务”列表（顶栏任务指示器）；同一 batchId 只登记一次。
  const trackBatch = useCallback((value: PRBatch) => {
    const id = `pr-batch:${value.batchId}`
    if (hasTrackedAnalysisJob(id)) return
    trackAnalysisJob({
      id,
      kind: 'pr-batch',
      repositoryId,
      repositoryName,
      label: `PR 批量分析 · ${repositoryName}`,
      route: repositoryRoute(repositoryId, 'prs'),
      createdAt: value.createdAt,
      batchId: value.batchId,
    })
  }, [repositoryId, repositoryName])
  // 把单个 PR 的分析任务登记到全局活跃任务；只记录仍在进行中的状态，已结束的不占位。
  const trackSync = useCallback((job: SyncView, pr: ProjectPR) => {
    if (!(ACTIVE_STATUSES as readonly string[]).includes(job.status)) return
    const id = `pr:${job.syncId}`
    if (hasTrackedAnalysisJob(id)) return
    trackAnalysisJob({
      id,
      kind: 'pr',
      repositoryId,
      repositoryName,
      label: `PR 分析 · #${pr.number} ${pr.title}`,
      route: repositoryRoute(repositoryId, 'prs'),
      createdAt: job.createdAt,
      syncId: job.syncId,
      snapshotId: job.sourceSnapshotId ?? undefined,
    })
  }, [repositoryId, repositoryName])
  // analyzeProjectPR 返回的 analyses 里可能同时包含多个同步任务；逐个解析并登记仍在运行的任务。
  // 响应结构损坏时静默忽略，不影响主流程的请求错误处理。
  const trackActiveSyncs = (raw: unknown, pr: ProjectPR) => {
    try {
      const body = record(raw)
      for (const item of recordList(body.analyses)) {
        const sync = parseSync(record(item).sync)
        if (ACTIVE_STATUSES.includes(sync.status as typeof ACTIVE_STATUSES[number])) trackSync(sync, pr)
      }
    } catch {
      // 响应损坏时不发布无法追踪的任务，原错误仍由调用方处理。
    }
  }
  // 读取当前页 PR 列表：
  // - 首次进入某个“仓库+范围+页码”且服务端尚无 checkedAt 缓存时，自动触发一次 refresh 拉取远端 PR 列表；
  // - 用户点“刷新 PR 列表”时 refreshRequested=true，直接强制刷新；
  // - 筛选/翻页/attempt 变化都会取消旧请求并重新加载。
  useEffect(() => {
    const controller = new AbortController(); setBusy(true); setError(null)
    const refresh = refreshRequested.current; refreshRequested.current = false
    async function load() {
      let value = await projectPRs(repositoryId, state, page, refresh, controller.signal)
      // 服务端还没有同步记录时自动补一次远端刷新；每个 listKey 只自动触发一次，避免循环请求。
      if (!refresh && value.supported && !value.checkedAt && !value.errorCode && !automatic.current.has(listKey)) { automatic.current.add(listKey); value = await projectPRs(repositoryId, state, page, true, controller.signal) }
      if (!controller.signal.aborted) {
        setLoaded({ key: listKey, value })
      }
    }
    // 发起加载；失败信息写入 error，成功或失败后（请求未被取消时）释放 busy。
    void load().catch(e => { if (!controller.signal.aborted) setError(e) }).finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [repositoryId, state, page, listKey, attempt])
  // 读取自动打分设置；失败时静默视为 null（入口仍可打开，由设置面板自行提示）。
  useEffect(() => {
    const controller = new AbortController()
    getTracking(repositoryId, controller.signal).then(value => { if (!controller.signal.aborted) setTracking(value) }).catch(() => { if (!controller.signal.aborted) setTracking(null) })
    return () => controller.abort()
  }, [repositoryId, trackingOpen])
  // 挂载时读取模型目录（用于把 modelId 显示成模型名、以及换模型候选）；失败不影响 PR 列表。
  useEffect(() => {
    const controller = new AbortController()
    repositoryModels(controller.signal, 'pr').then(value => { if (!controller.signal.aborted) setModels(value) }).catch(() => {})
    return () => controller.abort()
  }, [])
  // 批次是否仍在“发现范围/进行中”，以及是否需要继续轮询（批次活跃或仍有排队/运行中的条目）。
  const batchActive = Boolean(batch && ['discovering', 'running'].includes(batch.status))
  const batchPolling = Boolean(batch && (batchActive || batch.counts.queued || batch.counts.running))
  // 以 PR 编号索引批次条目，方便在 PR 行上展示失败原因。
  const batchItemByNumber = new Map((batch?.items ?? []).map(item => [item.number, item]))
  // 汇总失败条目的去重错误原因；若所有失败都是模型不兼容，界面会提示需要换兼容模型才能重试。
  const failedBatchItems = batch ? batch.items.filter(item => item.effectiveStatus === 'failed') : []
  const batchFailureReasons = [...new Set(failedBatchItems.flatMap(item => item.errorMessage ? [item.errorMessage] : []))]
  const incompatibleModelFailure = failedBatchItems.length > 0
    && failedBatchItems.every(item => item.errorCode === 'INPUT_SCHEMA_MISMATCH')
  // 每次 attempt 变化时读取仓库最新批次；有进行中的批次就登记到全局任务栏。
  useEffect(() => {
    const controller = new AbortController()
    latestProjectPRBatch(repositoryId, controller.signal)
      .then(value => {
        if (controller.signal.aborted) return
        setBatch(value)
        setBatchError('')
        // 如果最新批次还在发现/推进，或仍有排队/运行条目，登记到顶栏活跃任务。
        if (value && (value.status === 'discovering' || value.status === 'running'
            || value.counts.queued > 0 || value.counts.running > 0)) trackBatch(value)
      })
      .catch(failure => { if (!controller.signal.aborted) setBatchError(failure instanceof Error ? failure.message : '批次进度读取失败') })
    return () => controller.abort()
  }, [repositoryId, attempt, trackBatch])
  // 重试批次中的失败项或中断项：沿用原批次模型，只重新提交对应条目。
  async function retryItems(kind: 'failed' | 'interrupted') {
    if (!batch) return
    setBatchBusy(true); setBatchError('')
    try {
      const next = await retryProjectPRBatch(repositoryId, batch.batchId, kind)
      // 新批次会立即接管界面进度，并递增 attempt 触发列表与最新批次重新读取。
      trackBatch(next)
      setBatch(next); setAttempt(value => value + 1)
    } catch (failure) {
      setBatchError(failure instanceof Error ? failure.message : '重试批次失败')
    } finally { setBatchBusy(false) }
  }
  // 取消批次前需要用户在确认框中确认；成功后关闭确认框并刷新批次与列表。
  async function cancelBatch() {
    if (!batch) return
    setCancelBusy(true); setBatchError('')
    try {
      const next = await cancelProjectPRBatch(repositoryId, batch.batchId)
      setBatch(next); setCancelOpen(false); setAttempt(value => value + 1)
    } catch (failure) {
      setBatchError(failure instanceof Error ? failure.message : '取消批次失败')
    } finally { setCancelBusy(false) }
  }
  // 打开“换模型/选模型”对话框：候选排除该 PR 当前使用的模型，
  // 默认推荐兼容当前仓库语言的首个可用模型。
  function openReanalyze(pr: ProjectPR) {
    const candidates = models.filter(model => usableModel(model) && model.modelId !== pr.modelId)
    reanalyzeManual.current = false
    setReanalyzing(pr)
    setReanalyzeModel(recommendModels(candidates, 'pr', dominantLanguage).recommended[0]?.model.modelId ?? '')
  }
  // 语言或模型目录异步加载完成后，若用户没手动选过，就重新计算推荐的换模型候选。
  useEffect(() => {
    if (!reanalyzing || reanalyzeManual.current) return
    const pool = models.filter(model => usableModel(model) && model.modelId !== reanalyzing.modelId)
    const next = recommendModels(pool, 'pr', dominantLanguage).recommended[0]?.model.modelId ?? ''
    setReanalyzeModel(previous => previous === next ? previous : next)
  }, [reanalyzing, dominantLanguage, models])
  // 用对话框选定的新模型调用单 PR 分析接口，成功后关闭对话框并刷新列表与批次。
  async function reanalyze() {
    if (!reanalyzing || !reanalyzeModel) return
    setReanalyzeBusy(true); setAnalysisError('')
    try {
      trackActiveSyncs(await analyzeProjectPR(repositoryId, reanalyzing.number, reanalyzeModel), reanalyzing)
      setReanalyzing(null); setAttempt(value => value + 1)
    } catch (failure) {
      setAnalysisError(failure instanceof Error ? failure.message : `提交 #${reanalyzing.number} 重新分析失败`)
    } finally { setReanalyzeBusy(false) }
  }
  // 直接分析单个 PR：若该 PR 上次分析属于失败/取消/中断组，则带 retry=true 并沿用原模型；
  // 其它情况使用项目当前模型（modelId）发起新分析。同一时间只允许提交一个 PR 分析请求。
  async function analyzeOne(pr: ProjectPR) {
    if (analyzingNumber !== null) return
    setAnalyzingNumber(pr.number); setAnalysisError('')
    try {
      const retry = analysisGroup(pr.analysisStatus) === 'failed'
      trackActiveSyncs(await analyzeProjectPR(repositoryId, pr.number, retry ? pr.modelId ?? modelId : modelId, retry), pr)
      setAttempt(value => value + 1)
    } catch (failure) {
      setAnalysisError(failure instanceof Error ? failure.message : `提交 #${pr.number} 分析失败`)
    } finally { setAnalyzingNumber(null) }
  }
  // 根据模型目录把模型 id 转成名称；目录里找不到时退回显示 id 前 8 位。
  const modelName = (id?: string | null) => id ? (models.find(model => model.modelId === id)?.name ?? id.slice(0, 8)) : ''
  // 换模型候选：必须可用且不同于该 PR 当前使用的模型。
  const reanalyzePool = reanalyzing
    ? models.filter(model => usableModel(model) && model.modelId !== reanalyzing.modelId)
    : []
  // 当前页是否有正在分析中的 PR，或自动打分订阅是否开启；它们决定下方轮询的间隔。
  const hasRunning = Boolean(result?.pullRequests.some(pr => analysisGroup(pr.analysisStatus) === 'running'))
  const autoPolling = Boolean(tracking?.enabled)
  // 轮询调度：列表请求进行中时暂停；有运行中 PR 或批次仍在推进时每 4 秒刷新，
  // 否则只要自动打分开启就每 10 秒刷新一次。
  useEffect(() => {
    if (busy || (!hasRunning && !batchPolling && !autoPolling)) return
    const timer = setTimeout(() => setAttempt(value => value + 1), hasRunning || batchPolling ? 4000 : 10000)
    return () => clearTimeout(timer)
  }, [busy, hasRunning, batchPolling, autoPolling, attempt])
  // 读取本账户本地保存的审查工作（localStorage），用于把按钮文案切换为“继续审查”；
  // 本地存储损坏时忽略，仍允许查看远端 PR。
  let localWorks: Set<string> = new Set()
  const { account } = useReviewAccount()
  try { localWorks = account ? new Set(readWorks(account).map(work => work.key)) : new Set() } catch { /* 本地存储损坏时仍允许查看远端 PR */ }
  // 手动刷新入口：标记强制刷远端 PR 列表，并递增 attempt 触发重新加载。
  const refresh = () => { refreshRequested.current = true; setAttempt(v => v + 1) }
  // 按当前排序方式生成行数据：风险最高按 maxRisk 降序（无风险值排最后），同分按更新时间倒序；默认保持最近更新顺序。
  const rows = result ? (sortBy === 'risk' ? [...result.pullRequests].sort((a, b) => (b.maxRisk ?? -1) - (a.maxRisk ?? -1) || b.updatedAt.localeCompare(a.updatedAt)) : result.pullRequests) : []
  // 统计本页各分析状态的数量，供筛选下拉框展示计数（all 使用整页行数，其余按分组累加）。
  const summary = { all: rows.length, completed: 0, running: 0, failed: 0, unscored: 0 }
  for (const pr of rows) summary[analysisGroup(pr.analysisStatus)] += 1
  // 应用分析状态筛选；“全部”直接显示整页。
  const visible = analysisFilter === 'all' ? rows : rows.filter(pr => analysisGroup(pr.analysisStatus) === analysisFilter)
  // 私有仓库或非 GitHub 来源没有 PR 读取能力，界面会给出对应说明。
  const privateRepository = result?.errorCode === 'PR_PRIVATE_REPOSITORY'
  // 当前列表范围的展示名称。
  const scopeLabel = state === 'open' ? '开放' : state === 'closed' ? '已结束' : '全部'
  // 渲染 PR 工具栏（自动打分设置、刷新、批量分析入口）、筛选与排序、批次进度与重试/取消，
  // PR 列表行（分析/重试分析/选模型/换模型/查看或继续审查），以及自动打分与换模型弹窗。
  return <section className="grid gap-4" aria-label="项目 PR 审查">
    <h2 className="sr-only">PR 审查</h2>
    {result?.supported === false
      ? <EmptyState title="此项目不是公开 GitHub 来源" description="PR 发现和自动分析只读取公开 GitHub；分支分析和风险趋势仍可使用。"/>
      : <>
        {error ? <FailureNotice error={error} onRetry={refresh}/> : null}
        {busy && !result ? <LoadingNotice label="正在读取项目 PR 清单"/> : null}
        {result ? <div className="min-w-0 overflow-hidden rounded-xl border border-border-soft bg-card shadow-[var(--sh-1)]">
          <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border-soft px-4 py-4 sm:px-5">
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
              <h2 className="text-base font-semibold">PR 列表</h2>
              <span className="rounded-full bg-soft px-2 py-0.5 text-xs text-foreground-3">{scopeLabel}</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {tracking?.supported === false ? null : <Button onClick={() => setTrackingOpen(true)} variant="ghost" size="sm" type="button" aria-label="PR 自动打分设置">
                <Settings2 aria-hidden="true" size={15}/>自动打分
                {tracking ? <span className={cn('rounded-full px-1.5 py-0.5 text-xs', tracking.enabled ? 'bg-accent-soft text-accent' : 'bg-soft text-foreground-3')}>{tracking.enabled ? '已开启' : '未开启'}</span> : null}
              </Button>}
              <Button variant="ghost" size="sm" disabled={busy} onClick={refresh} type="button" aria-label="刷新 PR 列表" title="只刷新远端 PR 列表，不拉取分支代码或运行模型">
                {busy ? <LoaderCircle className="animate-spin" aria-hidden="true" size={15}/> : <RefreshCw aria-hidden="true" size={15}/>}刷新 PR 列表
              </Button>
              <PRBatchLauncher key={repositoryId} repositoryId={repositoryId} modelId={batchModelId ?? undefined} variant="default"
                openPage={state === 'open' ? page : undefined}
                onStarted={next => { trackBatch(next); setBatch(next); setBatchError(''); setAttempt(value => value + 1) }}/>
            </div>
          </header>

          <div className="flex flex-wrap items-center gap-2 border-b border-border-soft bg-sunken/45 px-4 py-2.5 sm:px-5">
            <ToggleGroup type="single" size="sm" value={String(state)} onValueChange={nextValue => { if (nextValue) (value => { setState(value as PRState); setPage(1) })(nextValue as typeof state); }} aria-label="PR 范围">{([{ label: '开放', value: 'open' }, { label: '已结束', value: 'closed' }, { label: '全部', value: 'all' }]).map(option => <ToggleGroupItem key={String(option.value)} value={String(option.value)} disabled={'disabled' in option && option.disabled === true}>{option.label}</ToggleGroupItem>) }</ToggleGroup>
            <span aria-hidden="true" className="hidden h-5 w-px bg-border-soft sm:block"/>
            <label className="flex items-center gap-1.5 text-xs text-foreground-3 [&_[data-slot=native-select-wrapper]]:w-auto">
              分析状态
              <NativeSelect aria-label="本页分析状态" size="sm" value={analysisFilter} onChange={event => setAnalysisFilter(event.target.value as AnalysisFilter)}>
                {ANALYSIS_FILTERS.map(filter => <option key={filter.value} value={filter.value}>{filter.label}（{summary[filter.value]}）</option>)}
              </NativeSelect>
            </label>
            <DropdownMenu modal={false}><DropdownMenuTrigger asChild><Button variant="ghost" size="sm" aria-haspopup="menu" aria-label={`排序方式：${sortBy === 'updated' ? '按最近更新' : '按风险最高'}`} type="button"><ArrowUpDown aria-hidden="true" size={14}/>{sortBy === 'updated' ? '最近更新' : '风险最高'}<ChevronDown aria-hidden="true" focusable="false" strokeWidth={1.5} size={13}/></Button></DropdownMenuTrigger><DropdownMenuContent align="end">{([{ key: 'updated', label: '按最近更新' }, { key: 'risk', label: '按风险最高' }]).map(item => <DropdownMenuItem key={item.key} disabled={'disabled' in item && item.disabled === true} variant={'danger' in item && item.danger ? 'destructive' : 'default'} onSelect={() => (key => setSortBy(key as 'updated' | 'risk'))(item.key)}>{item.label}</DropdownMenuItem>)}</DropdownMenuContent></DropdownMenu>
          </div>

          {batch ? <div className="grid gap-2 border-b border-border-soft bg-sunken/30 px-4 py-3 sm:px-5">
            <ProgressBar value={batch.discovered ? Math.round(((batch.counts.completed + batch.counts.failed + batch.counts.cancelled + batch.counts.interrupted) / batch.discovered) * 100) : null}
              state={batch.status === 'failed' ? 'failed' : batch.status === 'completed' && batch.counts.completed + batch.counts.failed + batch.counts.cancelled + batch.counts.interrupted >= batch.discovered ? 'done' : batch.status === 'discovering' ? 'queued' : 'running'}
              label="批量分析进度"/>
            <BatchStageBar batch={batch}/>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-foreground-3">
              <span className={cn('font-medium', batch.status === 'failed' ? 'text-rose' : batch.status === 'completed' ? 'text-teal-deep' : 'text-foreground-2')}>批量分析 · {batchLabel[batch.status] ?? batch.status}</span>
              <span>{batch.discoveryComplete ? `范围 ${batch.discovered} 个开放 PR` : `已发现 ${batch.discovered} 个，范围未完整获取`}</span>
              <span>已入队 {batch.submission.submitted} · 复用 {batch.submission.reused} · 失败 {batch.counts.failed} · 待处理 {batch.submission.pending}</span>
              {batch.counts.cancelled || batch.counts.interrupted ? <span>取消/中断 {batch.counts.cancelled + batch.counts.interrupted}</span> : null}
              {batch.counts.queued || batch.counts.running ? <span>分析中 {batch.counts.queued + batch.counts.running}</span> : null}
              <span>模型 {modelName(batch.modelId)}</span>
              {batchFailureReasons.length ? <span role="status" className="basis-full text-xs text-rose-deep">
                失败原因：{batchFailureReasons[0]}{batchFailureReasons.length > 1 ? `（共 ${batchFailureReasons.length} 类原因，见各 PR）` : ''}
              </span> : null}
              {incompatibleModelFailure && !batchActive ? <span className="basis-full text-xs text-amber-deep">
                当前模型不兼容这些改动；“仅重试失败项”沿用当前模型，请更换兼容模型后重新批量分析。
              </span> : null}
              {batch.error ? <span role="alert" className="text-rose">{batch.error.message}</span> : null}
              {batchError ? <span role="alert" className="text-rose">{batchError}</span> : null}
              {batch.status !== 'cancelled' && (batch.status === 'discovering' || batch.status === 'running') ? <Button size="sm" disabled={batchBusy || cancelBusy || batch.cancelRequested} onClick={() => setCancelOpen(true)} variant="outline" type="button">{batch.cancelRequested || cancelBusy ? '正在取消…' : '取消批次'}</Button> : null}
              {batch.counts.failed > 0 && !batchActive ? <Button size="sm" disabled={batchBusy} onClick={() => void retryItems('failed')} variant="outline" type="button">{batchBusy ? '正在重试…' : '仅重试失败项'}</Button> : null}
              {batch.counts.interrupted > 0 && !batchActive ? <Button size="sm" disabled={batchBusy} onClick={() => void retryItems('interrupted')} variant="outline" type="button">{batchBusy ? '正在重试…' : '重新分析中断项'}</Button> : null}
            </div>
          </div> : null}
          {batchError && !batch ? <div className="border-b border-border-soft px-4 py-2 sm:px-5"><div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose/30 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert"><span>{batchError}</span><Button size="sm" onClick={() => setAttempt(value => value + 1)} variant="outline" type="button">重试读取</Button></div></div> : null}
          {result.errorCode ? <div className="border-b border-border-soft px-4 py-2 sm:px-5"><div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber/30 bg-amber-soft px-3 py-2 text-xs text-amber-deep" role="alert"><span>{privateRepository ? '当前站点只支持公开 GitHub 仓库的 PR。' : `远端检查未完成（${result.errorCode}）；以下是上次缓存，缺失条目不能认定为已关闭。`}</span>{!privateRepository ? <Button size="sm" disabled={busy} onClick={refresh} variant="outline" type="button">重试检查</Button> : null}</div></div> : null}
          {analysisError ? <div className="border-b border-border-soft px-4 py-2 sm:px-5"><div className="rounded-lg border border-rose/30 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert">{analysisError}</div></div> : null}
          {busy ? <div className="border-b border-border-soft px-4 py-2 sm:px-5"><ProgressBar value={null} state="queued" label="正在读取 PR 列表"/></div> : null}

          {visible.length ? <div className="divide-y divide-border-soft">
            {visible.map(pr => {
              const hasWork = Boolean(result.owner && result.name && localWorks.has(workKey(result.owner, result.name, pr.number)))
              const group = analysisGroup(pr.analysisStatus)
              const rowRunning = group === 'running'
              const batchItem = batchItemByNumber.get(pr.number)
              const rowFailureReason = pr.analysisStatus === 'failed' && batchItem?.effectiveStatus === 'failed'
                && batchItem.errorMessage && (!pr.syncId || !batchItem.syncId || batchItem.syncId === pr.syncId)
                ? batchItem.errorMessage : null
              const rowLabel = analyzingNumber === pr.number ? '提交中…' : rowRunning ? '分析中…' : group === 'failed' ? '重试分析' : '分析'
              const statusText = pr.analysisStatus ? analysisLabel[pr.analysisStatus] ?? pr.analysisStatus : '尚无分析'
              const statusTone = group === 'completed' ? 'bg-teal-soft text-teal-deep'
                : group === 'running' ? 'bg-accent-soft text-accent'
                  : group === 'failed' ? 'bg-rose-soft text-rose-deep' : 'bg-soft text-foreground-3'
              return <article key={pr.number} className="grid min-w-0 gap-3 px-4 py-4 transition-colors hover:bg-sunken/25 sm:px-5 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-start">
                <div className="grid min-w-0 gap-1.5">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <h3 className="min-w-0 text-sm font-medium text-foreground [overflow-wrap:anywhere]"><span className="font-mono text-xs text-foreground-3">#{pr.number}</span> {pr.title}</h3>
                    <span className={cn('rounded-sm px-1.5 py-0.5 text-xs', pr.remoteState === 'open' ? 'bg-teal-soft text-teal-deep' : 'bg-soft text-foreground-3')}>{remoteLabel[pr.remoteState]}</span>
                    {pr.draft ? <span className="rounded-sm bg-soft px-1.5 py-0.5 text-xs text-foreground-3">草稿</span> : null}
                    <span className={cn('rounded-sm px-1.5 py-0.5 text-xs', statusTone)}>{statusText}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-foreground-3">
                    <span>{pr.author}</span>
                    <span>更新于 {displayTime(pr.updatedAt)}</span>
                    {pr.checkedAt ? <span>检查于 {displayTime(pr.checkedAt)}</span> : null}
                    {pr.modelId ? <span>{modelName(pr.modelId)}</span> : null}
                    {pr.headSha ? <span>head <code className="font-mono text-[11px]">{pr.headSha.slice(0, 10)}</code></span> : null}
                    {pr.commitCount != null ? <span>{pr.commitCount} 个提交{pr.commitsComplete === false ? '（列表不完整）' : ''}</span> : null}
                    {pr.featureSource?.kind === 'repository-features' ? <span>复用已保存特征</span> : null}
                    {pr.maxRisk != null ? <div className="flex items-center gap-1.5 text-foreground-2" title="该 PR 已分析提交中的最高分数；排序参考，不是 PR 整体缺陷概率">
                      <span className="whitespace-nowrap">最高风险</span>
                      <Risk risk={pr.maxRisk}/>
                      {pr.scoredCommits != null ? <span className="whitespace-nowrap text-foreground-4">{pr.scoredCommits} 条有分数</span> : null}
                    </div> : null}
                  </div>
                  {rowFailureReason ? <p className="text-xs text-rose-deep [overflow-wrap:anywhere]">失败原因：{rowFailureReason}</p> : null}
                  {pr.commits.length ? <details className="rounded-md border border-border-soft bg-sunken/30 px-2.5 py-1.5">
                    <summary className="cursor-pointer text-xs text-foreground-3">提交列表（{pr.commits.length}）</summary>
                    <ul className="mt-1.5 max-h-36 overflow-y-auto text-[11px] text-foreground-3">
                      {pr.commits.map(commit => <li key={commit.sha} className="flex min-w-0 gap-2 border-t border-border-soft py-1 first:border-t-0">
                        <code className="shrink-0 font-mono text-foreground-2">{commit.sha.slice(0, 10)}</code>
                        <span className="min-w-0 truncate">{commit.message ?? '无提交说明'}</span>
                        {commit.time ? <span className="ml-auto shrink-0 text-foreground-4">{displayTime(commit.time)}</span> : null}
                      </li>)}
                    </ul>
                  </details> : null}
                </div>
                <div className="flex flex-wrap items-center gap-2 lg:self-start">
                  {result.owner && result.name ? <>
                    {pr.analysisStatus !== 'completed'
                      ? <Button size="sm" variant="ghost" disabled={rowRunning || analyzingNumber !== null} onClick={() => void analyzeOne(pr)} type="button">{rowLabel}</Button>
                      : <Button size="sm" variant="ghost" disabled={analyzingNumber !== null} onClick={() => openReanalyze(pr)} type="button">换模型</Button>}
                    {pr.analysisStatus !== 'completed' && !rowRunning && models.some(model => usableModel(model))
                      ? <Button size="sm" variant="ghost" disabled={analyzingNumber !== null} onClick={() => openReanalyze(pr)} type="button">选模型</Button> : null}
                    <Button size="sm" variant="link" className="gap-1 px-1 text-sm text-accent" onClick={() => navigate({ name: 'pr-work', repositoryId, owner: result.owner!, repositoryName: result.name!, number: pr.number })} type="button">{hasWork ? '继续审查' : '查看 PR'}<ArrowUpRight aria-hidden="true" size={14}/></Button>
                  </> : <a className="text-xs text-accent underline-offset-2 hover:underline" href={pr.url} target="_blank" rel="noreferrer">在 GitHub 核对</a>}
                </div>
              </article>
            })}
          </div> : <p className="px-4 py-10 text-center text-sm text-foreground-3 sm:px-5">{rows.length ? '本页没有符合分析状态的 PR' : '当前范围没有 PR'}</p>}

          <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-border-soft px-4 py-3 text-xs text-foreground-3 sm:px-5">
            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span>{result.checkedAt ? `同步于 ${displayTime(result.checkedAt)}` : '尚未同步远端'}</span>
              <span role="status">{analysisFilter === 'all' ? `本页 ${rows.length} 个` : `本页显示 ${visible.length} / ${rows.length} 个`}</span>
            </span>
            {page > 1 || result.hasMore ? <nav className="flex items-center gap-2" aria-label="PR 分页"><Button size="sm" disabled={busy || page <= 1} onClick={() => setPage(v => v - 1)} variant="outline" type="button">上一页</Button><span>第 {page} 页</span><Button size="sm" disabled={busy || !result.hasMore} onClick={() => setPage(v => v + 1)} variant="outline" type="button">下一页</Button></nav> : null}
          </footer>
        </div> : null}
      </>}

    <Dialog open={trackingOpen} onOpenChange={setTrackingOpen}><DialogContent aria-describedby={undefined} className="max-h-[90vh] overflow-auto" style={{width: `min(92vw, ${620}px)`, maxWidth: 'none'}}><DialogHeader><DialogTitle>PR 自动打分设置</DialogTitle></DialogHeader><PRTrackingPanel repositoryId={repositoryId} onTracking={setTracking}/></DialogContent></Dialog>
    <AlertDialog open={cancelOpen} onOpenChange={setCancelOpen}><AlertDialogContent className="max-h-[90vh] overflow-auto" style={{width: `min(92vw, ${440}px)`, maxWidth: 'none'}}><AlertDialogHeader><AlertDialogTitle>{"取消这次批量分析？"}</AlertDialogTitle><AlertDialogDescription>{"将停止提交后续条目；已入队的单 PR 任务继续执行并保留结果。"}</AlertDialogDescription></AlertDialogHeader><div className="flex justify-end gap-2">
        <Button onClick={() => setCancelOpen(false)} variant="outline" type="button">返回</Button>
        <Button variant='destructive' onClick={() => void cancelBatch()} disabled={Boolean(cancelBusy)} type="button">{cancelBusy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}确认取消</Button>
      </div></AlertDialogContent></AlertDialog>
    <Dialog open={Boolean(reanalyzing)} onOpenChange={next => { if (!next) setReanalyzing(null) }}><DialogContent aria-describedby={undefined} className="max-h-[90vh] overflow-auto" style={{width: `min(92vw, ${480}px)`, maxWidth: 'none'}}><DialogHeader><DialogTitle>{reanalyzing ? `换模型分析 #${reanalyzing.number}` : '换模型分析'}</DialogTitle></DialogHeader>{reanalyzePool.length
        ? <div className="grid gap-2">
          <RecommendedModelSelect models={reanalyzePool} value={reanalyzeModel}
            onValueChange={value => { reanalyzeManual.current = true; setReanalyzeModel(value) }}
            label="重新分析模型" task="pr" language={dominantLanguage}/>
          {!reanalyzeModel ? <p className="text-xs text-amber-deep" role="status">
            没有兼容当前仓库语言{dominantLanguage ? `（${dominantLanguage.name}）` : ''}的可用模型。
          </p> : null}
        </div>
        : <p className="text-xs text-foreground-3">没有其他可用的兼容模型</p>}<DialogFooter>{<><Button onClick={() => setReanalyzing(null)} variant="outline" type="button">取消</Button><Button variant='default' disabled={Boolean(!reanalyzeModel) || Boolean(reanalyzeBusy)} onClick={() => void reanalyze()} type="button">{reanalyzeBusy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}开始分析</Button></>}</DialogFooter></DialogContent></Dialog>
  </section>
}
