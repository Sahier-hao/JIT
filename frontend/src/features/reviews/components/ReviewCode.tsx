// ───────────────────────────────────────────────────────────────────────────
// 文件职责：PR 代码阅读与行级/规则结果面板（ReviewCode）。
// 左侧是代码区：Diff（统一/并排）、基准源码、目标源码三种视图，支持在行号上锚定证据、
// 显示规则命中标记与行级研究排序分档高亮；右侧是审查侧栏，包含四个页签：
//   规则命中(checks) / 行级排序(line-evidence) / AI 建议(ai) / 问题草稿(drafts)。
// 本组件不直接读写 localStorage：选中问题、关联证据、加入候选/AI 建议、AI 范围等
// 都通过 props 回调交给父组件 PullRequestWork / FixedPRSnapshot / PullRequestPreview 保存。
//
// 调用链与 props 数据流：
// - 父组件传入固定快照 source（当前版本）、当前文件 file、规则检查 hook checks（usePRCandidateChecks）、
//   模型分析列表 analyses（useSnapshotAnalyses().analyses，用于找到行级模型运行）；
// - ReviewCode → CodeDiff：传 file.patch 渲染真实 diff，传 location 高亮目标行，
//   renderMarker 在规则候选行渲染警示按钮，tierOf 给目标侧新增行显示档位；
// - 规则页签 → ReviewCandidates：按候选行汇总，选中行显示建议/示例/人工确认项，
//   可“加入问题草稿”(onAdd) 或跳到 AI 建议(onAi)，并保存候选判断(candidateDecisions)；
// - 行级排序页签 → PRModelLineEvidence（有可用 lineRuns 时）读取已保存的模型行级证据；
//   若只有提交级模型（modelRuns 非空但被过滤掉）或 Java 试用中，则显示相应说明；
//   否则退回旧的 PRLineEvidence 行级研究证据组件；
// - AI 页签 → AiFixSuggestions：根据起止行生成/读取 AI 修复建议，onAdd 转为问题草稿；
// - 问题草稿页签直接渲染父组件传入的 drafts 节点（QuestionEditor 等）。
//
// 行级结果口径（重要）：
// - 行级排序是“研究排序”，只用于帮助决定先看哪一行，不是缺陷概率，不写草稿/不改提交分数/不阻断合并；
// - lineRuns 只选 contextValid && hasModelEvidence 的运行，并排除只提供提交分的语义融合
//   (codebert-semantic-pr-v1) 与 DeepJIT 消息版 (deepjit-message-*)；
// - ranking (usePRLineRanking) 返回该运行在固定快照所有文件的逐行分数/名次/档位（top/elevated/baseline），
//   tierByLine 只取当前文件，并由 CodeDiff 在新增目标行号旁显示短档位按钮；
// - 无可用行级运行但有 modelRuns 时如实说明“只有提交级证据，不提供行级排序”，不拿别的模型代填。
//
// 异步状态：
// - base/head 源码上下文 useQuery（getPRContext）按需懒加载：只有请求过源码或当前切到 base/head 源码
//   才启用（enabled: requestedSources || codeView === ...）；两个查询都 complete 或 patchComplete 才算
//   readable，父组件据此禁用“标记已阅读/已阅读状态”操作；
// - 读取 sourceContext 失败显示错误与“重试读取源码”，加载中显示“正在读取源码”；
// - 行级排序查询本身的 isPending/error/refetch 在顶部条显示，PRModelLineEvidence 内的证据查询
//   有自己的加载/错误/重试状态；
// - location/selection 定位：外部传入 location + locationRequest 与内部点击 selection 二选一，
//   manualViewAt 记录用户手动切视图时的 jumpKey，避免同一跳转重复强制拉回视图。
// ───────────────────────────────────────────────────────────────────────────
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { LoaderCircle, ScanLine, Sparkles, TriangleAlert, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { CodeDiff } from '@/features/reviews/components/CodeDiff'
import { PRLineEvidence } from '@/features/reviews/components/PRLineEvidence'
import { PRModelLineEvidence } from '@/features/reviews/components/PRModelLineEvidence'
import { AiFixSuggestions } from '@/features/reviews/components/AiFixSuggestions'
import type { SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import { ReviewCandidates } from '@/features/reviews/components/ReviewCandidates'
import { getPRContext, type PRCandidate, type PRCodeLocation, type PRContext, type PRFile, type PRSnapshot } from '@/features/reviews/prReviewClient'
import { codeSideLabels, type CandidateDecision } from '@/features/reviews/prReview'
import { changeLabels } from '@/features/reviews/pages/reviewShared'
import { LINE_TIERS, TIER_LABELS, TIER_SHORT, fileStatusText, formatScoreNumber, highestPositiveLine, positiveLinesByFile, rankingFile, rankingLinesByFile } from '@/features/reviews/lineRanking'
import { addedHeadLines } from '@/features/reviews/lineRisk'
import { usePRLineRanking } from '@/features/reviews/usePRLineRanking'
import { cn } from '@/lib/utils'
import { useReviewAccount } from '@/features/reviews/reviewAccount'
import type { PRCandidateChecks } from '@/features/reviews/usePRCandidateChecks'
import type { ReviewQuestion } from '@/features/reviews/prReview'

const errorMessage = (error: unknown) => error instanceof Error ? error.message : '暂时无法读取'

type DiffView = 'unified' | 'split'

export function ReviewCode({ source, file, checks, view, onViewChange, location, locationRequest = 0, onAnchor, onAdd, onAddAi, aiViewSyncId, onOpenProfile, decisions, onDecision, actions, drafts, compactInspector = false, analyses = [], selectedCommit = null, onOpenLocation }: {
  source: PRSnapshot
  file: PRFile
  checks: PRCandidateChecks
  view: DiffView
  onViewChange: (view: DiffView) => void
  location?: PRCodeLocation
  locationRequest?: number
  onAnchor?: (side: PRCodeLocation['side'], line: number) => void
  onAdd: (candidate: PRCandidate) => void
  onAddAi?: (question: ReviewQuestion) => void
  aiViewSyncId?: string | null
  onOpenProfile?: () => void
  decisions?: Record<string, CandidateDecision>
  onDecision?: (key: string, value: CandidateDecision) => void
  actions?: (readable: boolean) => ReactNode
  drafts?: ReactNode
  compactInspector?: boolean
  analyses?: SnapshotAnalysis[]
  selectedCommit?: string | null
  onOpenLocation?: (path: string, line: number) => void
}) {
  // 账户上下文用于给源码查询/行级证据查询的 queryKey 加上账户与 generation 隔离；
  // code 是代码滚动容器 ref，用于按行定位滚动；inspectorId 给侧栏 aria-controls 使用。
  const account = useReviewAccount()
  const code = useRef<HTMLDivElement>(null)
  // 代码视图：diff=显示 patch，base=基准源码，head=目标源码。
  const [codeView, setCodeView] = useState<'diff' | PRCodeLocation['side']>('diff')
  // requestedSources：用户手动切换到过 base/head 源码后，保持两侧源码查询常开，
  // 避免每次切回 diff 又丢失上下文；初始 false 时只在 diff 视图按需不请求。
  const [requestedSources, setRequestedSources] = useState(false)
  // 侧栏页签当前值：默认有 drafts 时打开问题草稿，否则打开规则命中。
  const [inspector, setInspector] = useState<'drafts' | 'checks' | 'line-evidence' | 'ai'>(drafts ? 'drafts' : 'checks')
  // AI 修复建议的目标范围（side/start/end）：由外部定位或“审查此文件改动”按钮设置；
  // aiAuto 是自动触发一次生成请求的 token 与范围；aiNotice 显示范围被截断/不可审查时的提示；
  // aiAutoToken 用于让 AiFixSuggestions 按 token 去重，只自动请求一次。
  const [aiTarget, setAiTarget] = useState<{ side: PRCodeLocation['side']; start: number; end: number }>({
    side: location?.side ?? 'head', start: location?.line ?? 1, end: location?.line ?? 1,
  })
  const [aiAuto, setAiAuto] = useState<{ token: number; startLine: number; endLine: number } | null>(null)
  const [aiNotice, setAiNotice] = useState<string | null>(null)
  const aiAutoToken = useRef(0)
  // 桌面/移动侧栏是否展开（compactInspector 模式默认收起，靠按钮/行号点击展开）。
  const [inspectorOpen, setInspectorOpen] = useState(false)
  const inspectorId = useId()

  // openInspector：切换到指定页签并展开侧栏（点击行号锚点/候选/AI 按钮时调用）。
  function openInspector(panel: 'drafts' | 'checks' | 'line-evidence' | 'ai') {
    setInspector(panel)
    setInspectorOpen(true)
  }
  // openAi：打开 AI 修复建议页签，把目标行设为 start（end 默认同一行），清空之前自动请求与提示。
  function openAi(side: PRCodeLocation['side'], line: number, end = line) {
    setAiTarget({ side, start: line, end })
    setAiAuto(null)
    setAiNotice(null)
    openInspector('ai')
  }
  // reviewFileChanges：“AI 审查此文件改动”按钮：从固定 patch 解析目标侧新增/修改行号范围。
  // - 没有可审的新增行时提示无法审查并打开 AI 页签；
  // - 跨行数超过单次 500 行上限时：优先选择行级排序最高正分行附近（前后 20 行）作为聚焦窗口，
  //   若当前没有正分行则取前 500 行窗口，并提示用户可改起止行分段审查；
  // - 范围内则设置完整起点/终点，并递增 aiAutoToken 触发一次自动生成请求。
  function reviewFileChanges() {
    if (!onAddAi) return
    const lines = addedHeadLines(file.patch)
    if (!lines.length) {
      setAiAuto(null)
      setAiNotice(file.patch ? '固定 patch 中没有目标侧新增行，无法审查文件改动' : '没有固定 patch，无法审查文件改动')
      openInspector('ai')
      return
    }
    const start = Math.min(...lines), end = Math.max(...lines)
    const span = end - start + 1
    if (span > 500) {
      const top = [...(ranking?.data?.lines ?? [])]
        .filter(line => line.path === file.path && line.score > 0)
        .sort((left, right) => left.rank - right.rank)[0]
      if (top) {
        const startLine = Math.max(1, top.line - 20)
        const endLine = top.line + 20
        setAiTarget({ side: 'head', start: startLine, end: endLine })
        setAiNotice(`当前文件改动跨 ${span} 行，超过单次 500 行上限；已聚焦行级排序最高行附近（第 ${startLine}–${endLine} 行），可修改起止行审查其他部分`)
        aiAutoToken.current += 1
        setAiAuto({ token: aiAutoToken.current, startLine, endLine })
        openInspector('ai')
        return
      }
      const windowEnd = start + 499
      setAiTarget({ side: 'head', start, end: windowEnd })
      setAiAuto(null)
      setAiNotice(`当前文件改动跨 ${span} 行，超过单次 500 行上限；已把范围设为第 ${start}–${windowEnd} 行，可修改起止行分段审查其余改动`)
      openInspector('ai')
      return
    }
    setAiTarget({ side: 'head', start, end })
    setAiNotice(null)
    aiAutoToken.current += 1
    setAiAuto({ token: aiAutoToken.current, startLine: start, endLine: end })
    openInspector('ai')
  }
  // manualViewAt：记录用户手动切换 diff/base/head 时对应的 jumpKey，
  // 同一跳转键下不再自动把视图切回目标侧；selection 是组件内部点击定位的结果，
  // request 必须等于当前 locationRequest 才生效（外部再次发起定位时让位于外部 location）。
  const [manualViewAt, setManualViewAt] = useState<string>()
  const [selection, setSelection] = useState<{ location: PRCodeLocation; request: number }>()
  // 行级模型选择：rankingRunId 是用户在下拉框选中的分析运行 syncId；默认用 lineRuns[0]。
  // highlightRanking 控制是否在 Diff 中显示档位高亮；rankingFocus 记录从某提交内点击的档位行，
  // 用于打开行级证据面板并滚动聚焦对应行（fromCommit 绑定 selectedCommit，切提交后自动失效）。
  const [rankingRunId, setRankingRunId] = useState<string>()
  const [highlightRanking, setHighlightRanking] = useState(true)
  const [rankingFocus, setRankingFocus] = useState<{ line: number; fromCommit: string | null }>()
  // 找到当前快照所有可用模型分析：
  // modelRuns 要求 contextValid 且 hasModelEvidence；lineRuns 再排除只提供提交分的两类 schema。
  const modelRuns = analyses.filter(item => item.contextValid && item.hasModelEvidence)
  // 语义融合和 DeepJIT 消息版只提供提交分，行级接口不接受这两类分析。
  const lineRuns = modelRuns.filter(({ sync }) => {
    const schema = sync.featureSchemaVersion
    return schema !== 'codebert-semantic-pr-v1' && !schema?.startsWith('deepjit-message-')
  })
  // 选中的运行只有在仍属于 lineRuns 时才生效，否则回退到第一个行级运行；
  // usePRLineRanking 以快照、状态机 generation、分析运行 syncId 为 key 读取行级排序（无运行时禁用）。
  const activeRankingRunId = rankingRunId && lineRuns.some(item => item.sync.syncId === rankingRunId)
    ? rankingRunId : undefined
  const rankingRun = lineRuns.find(item => item.sync.syncId === activeRankingRunId) ?? lineRuns[0]
  const ranking = usePRLineRanking(source, rankingRun?.sync.syncId)
  // tierByLine 把行级排序结果中“当前文件”的行号映射到 {tier, rank, commitId,...}；
  // rankingFocus 仅在 fromCommit 仍等于当前选中提交时取对应档位行（避免切提交后焦点错位）。
  const tierByLine = useMemo(
    () => rankingLinesByFile(ranking.data, file.path),
    [ranking.data, file.path],
  )
  const focusedRankingLine = rankingFocus && rankingFocus.fromCommit === selectedCommit
    ? tierByLine.get(rankingFocus.line) : undefined
  // 以下是从行级排序数据派生的展示信息：
  // currentRankingFile：当前文件的状态/覆盖计数；bestPositiveLine：PR 内最高正分行；
  // currentFilePositiveLines：当前文件所有正分行（用于判断是否显示“当前文件无正分”提示）。
  const currentRankingFile = rankingFile(ranking.data, file.path)
  const bestPositiveLine = highestPositiveLine(ranking.data)
  const currentFilePositiveLines = positiveLinesByFile(ranking.data, file.path)
  // target：当前定位目标。外部 locationRequest 变化后以外部 location 为准；
  // 内部点击的 selection 只在它记录的 request 等于当前 locationRequest 时保留。
  const target = selection?.request === locationRequest ? selection.location : location
  // result 是 checks（usePRCandidateChecks）派生出的当前文件规则结果；
  // base/head 源码查询按需懒加载，queryKey 含账户/generation/snapshotId/path/侧别以便隔离与缓存。
  const result = checks.fileResult(file.path)
  const base = useQuery({
    queryKey: ['pr-code', account.account, account.generation, source.snapshotId, file.path, 'base'],
    queryFn: ({ signal }) => getPRContext(source, file.path, 'base', signal),
    enabled: requestedSources || codeView === 'base', retry: false,
  })
  const head = useQuery({
    queryKey: ['pr-code', account.account, account.generation, source.snapshotId, file.path, 'head'],
    queryFn: ({ signal }) => getPRContext(source, file.path, 'head', signal),
    enabled: requestedSources || codeView === 'head', retry: false,
  })
  // sourceContext 根据当前 codeView 取对应侧的查询；jumpKey 把 locationRequest/side/line 合成一次跳转标识。
  // 注意：diff 视图下的 sourceContext 取的是 head（用于 targetUnavailable 判断目标行是否超出范围）。
  const targetSide = target?.side, targetLine = target?.line
  const sourceContext = codeView === 'base' ? base : head
  const jumpKey = `${locationRequest}:${targetSide}:${targetLine}`
  // 定位滚动 effect：当目标行变化且不是用户手动固定在这个 jumpKey 的视图时，
  // 尝试在代码容器里查找 data-code-line="side:line" 的行；找到则居中滚动，
  // 找不到且当前 codeView 不是目标侧（例如在 diff 视图目标行未渲染、或源码尚未加载）时切到目标侧视图。
  // 依赖中的 base.data/head.data 使源码懒加载完成后能再次尝试滚动。
  useEffect(() => {
    const viewport = code.current
    if (!viewport || !targetSide || !targetLine || manualViewAt === jumpKey) return
    const row = viewport.querySelector<HTMLElement>(`[data-code-line="${targetSide}:${targetLine}"]`)
    if (row) {
      const { top, bottom } = viewport.getBoundingClientRect()
      const line = row.getBoundingClientRect()
      if (line.top < top + 32 || line.bottom > bottom) viewport.scrollTop += line.top - top - viewport.clientHeight / 2
    } else if (codeView !== targetSide) {
      setCodeView(targetSide)
    }
  }, [view, file.patch, targetSide, targetLine, jumpKey, selection, codeView, manualViewAt, base.data, head.data])

  // locate：点击某条规则候选行时，打开规则页签并把目标定位到该位置（selection.request 记当前 locationRequest）。
  function locate(location: PRCodeLocation) {
    openInspector('checks')
    setManualViewAt(undefined)
    setSelection({ location: { side: location.side, line: location.line }, request: locationRequest })
  }
  // selectCodeView：用户在 diff/base/head 间手动切换时，记住本次 jumpKey 防止自动定位再次把视图切走；
  // 一旦请求过 base/head 源码就把 requestedSources 置 true，之后保持源码查询可用；切换时滚动回顶部。
  function selectCodeView(value: string) {
    if (value !== 'diff' && value !== 'base' && value !== 'head') return
    setManualViewAt(jumpKey)
    setCodeView(value)
    if (value !== 'diff') setRequestedSources(true)
    if (code.current) code.current.scrollTop = 0
  }
  // locateEvidenceLine：从旧版行级证据面板点击某行时，切回 diff 视图并异步滚动到 head 侧该行。
  function locateEvidenceLine(line: number) {
    setManualViewAt(undefined)
    setCodeView('diff')
    window.setTimeout(() => {
      const row = code.current?.querySelector<HTMLElement>(`[data-code-line="head:${line}"]`)
      row?.scrollIntoView({ block: 'center' })
    }, 0)
  }
  // locateSavedEvidence：从已保存的行级模型证据定位到目标侧某行：
  // 若固定 patch 完整则用 diff 视图，否则切到 head 源码视图，并让目标行成为当前 selection。
  function locateSavedEvidence(line: number) {
    setManualViewAt(undefined)
    setCodeView(file.patchComplete ? 'diff' : 'head')
    setSelection({ location: { side: 'head', line }, request: locationRequest })
  }
  // focusRankingLine：点击 Diff 行号上的档位短标时打开行级排序页签，
  // 记录焦点行并把当前 selectedCommit 作为 fromCommit，只有仍在该提交内才聚焦（切换提交自动失效）。
  function focusRankingLine(line: number) {
    openInspector('line-evidence')
    setRankingFocus({ line, fromCommit: selectedCommit })
  }
  // selectRankingRun：行级证据面板选择另一个分析运行时切换 rankingRunId，并清空旧的焦点行。
  function selectRankingRun(runId: string) {
    setRankingRunId(runId)
    setRankingFocus(undefined)
  }
  // trialAttempt：识别 Java 试用分析 schema（如 jitline/jitfine/jitsmart/deepjit 的 java 变体），
  // 在没有行级结果时用于显示“Java 试用 · 等待分析结果/错误信息”而非误导为无数据。
  const trialAttempt = analyses.find(item => /^(jitline|jitfine|jitsmart|deepjit)-.*-java-v1$/.test(item.sync.featureSchemaVersion ?? ''))
  // readable：当前文件内容是否足以让用户标记“已阅读”——patch 完整，或 base/head 两侧源码都已完整加载。
  // analysisError：规则检查的当前错误；targetUnavailable：定位目标在源码/固定版本中不可用
  // （该侧文件 absent，或行号超过 min(10000,totalLines) 的可读取上限）。
  const readable = file.patchComplete || Boolean(base.data?.complete && head.data?.complete)
  const analysisError = checks.error(file.path)
  const targetUnavailable = target && targetSide === codeView && sourceContext.data &&
    (sourceContext.data.absent || target.line > Math.min(10000, sourceContext.data.totalLines))
  // markedLines：当前文件规则候选的 "side:line" 集合，供 renderMarker 在 Diff 行号旁渲染警示按钮。
  const markedLines = new Set(result.candidates.map(item => `${item.side}:${item.line}`))
  // renderMarker：若该侧该行有规则候选，渲染一个警示图标按钮；点击进入规则页签并定位该行。
  // aria-pressed 反映当前 target 是否正位于该行。
  function renderMarker(side: PRCodeLocation['side'], line: number) {
    if (!markedLines.has(`${side}:${line}`)) return null
    return <Button type="button" variant="ghost" size="icon-xs"
      className="size-5 shrink-0 bg-amber-soft text-amber-deep hover:bg-amber-soft hover:text-foreground"
      aria-label={`查看${codeSideLabels[side]}第 ${line} 行的可疑项`} aria-pressed={target?.side === side && target.line === line}
      onClick={() => locate({ side, line })}><TriangleAlert aria-hidden="true"/></Button>
  }

  // 主渲染结构说明（不在 JSX 内放注释）：
  // 外层 grid：侧栏展开且宽屏时两列（主代码区 + 340px 侧栏），否则单列。
  // 左列 <section aria-label="源码阅读区">：
  // - 文件头：文件路径、变更类型/增删行/重命名来源；按钮：行级排序/审查此文件改动(AI)/AI 修复建议/检查文件；
  // - 视图切换：Diff / 基准源码 / 目标源码；Diff 时再显示 统一/并排 切换；
  // - 行级排序信息条（仅存在 lineRuns 时）：高亮开关、模型名、读取状态/错误重试、
  //   档位图例与计数、当前文件已排名行数/正分行、PR 最高正分行提示与“打开其他文件最高分行”按钮；
  // - 文件未评分时显示 fileStatusText 说明；
  // - 代码滚动容器：diff 视图显示 patch 不完整提示 + CodeDiff（带 marker/tier 高亮）；
  //   base/head 视图显示 SourceContext 或读取错误重试/加载中提示；定位目标不可用时显示提示；
  // - 底部操作区：父组件 actions(readable)（标记已阅读/状态选择）+ compactInspector 的“规则与问题”收起按钮。
  // 右列 <aside id={inspectorId} aria-label="审查侧栏">：
  // - 页签栏（规则命中/行级排序/AI 建议/问题草稿，按 props 决定是否显示 AI/草稿）+ 关闭按钮；
  // - checks：规则错误提示、命中列表 ReviewCandidates 或空状态说明（reason/label/尚未检查）；
  // - drafts：渲染父组件传入的 drafts；
  // - ai：aiNotice 提示 + AiFixSuggestions（传入当前 aiTarget/aiAuto/回调）；
  // - line-evidence：有 lineRuns 用 PRModelLineEvidence，否则按 modelRuns/trialAttempt 显示说明，
  //   最后退回旧 PRLineEvidence。
  // 所有点击/加入操作都回调父组件，本组件不直接改工作单。
  return <div className={cn('grid min-h-0 min-w-0 flex-1', inspectorOpen && 'xl:grid-cols-[minmax(0,1fr)_340px]')}>
    <section className="flex min-h-0 min-w-0 flex-col" aria-label="源码阅读区">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-border-soft bg-card px-4 py-2.5">
        <div className="min-w-0">
          <code className="block truncate font-mono text-sm font-medium text-foreground" title={file.path}>{file.path}</code>
          <p className="text-xs text-foreground-3">{changeLabels[file.status] ?? file.status}
            {' · '}<span className="text-teal-deep">+{file.additions}</span>{' '}<span className="text-rose-deep">−{file.deletions}</span>
            {file.previousPath ? ` · 重命名自 ${file.previousPath}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button type="button" size="sm" variant={inspectorOpen && inspector === 'line-evidence' ? 'default' : 'outline'}
            onClick={() => openInspector('line-evidence')}>行级排序</Button>
          {onAddAi ? <Button type="button" size="sm" variant="outline" onClick={reviewFileChanges}><Sparkles aria-hidden="true"/>AI 审查此文件改动</Button> : null}
          {onAddAi ? <Button type="button" size="sm" variant={inspectorOpen && inspector === 'ai' ? 'default' : 'outline'}
            onClick={() => openAi(target?.side ?? 'head', target?.line ?? 1)}><Sparkles aria-hidden="true"/>AI 修复建议</Button> : null}
          <Button type="button" size="sm" onClick={() => { openInspector('checks'); checks.run(file.path) }} disabled={!checks.canCheck}>
            {result.label === '正在检查' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : <ScanLine aria-hidden="true"/>}
            检查文件
          </Button>
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-1.5 border-b border-border-soft bg-card px-3 py-1.5">
        <ToggleGroup type="single" size="sm" value={codeView} onValueChange={selectCodeView} aria-label="代码内容">
          <ToggleGroupItem value="diff">Diff</ToggleGroupItem>
          <ToggleGroupItem value="base">基准源码</ToggleGroupItem>
          <ToggleGroupItem value="head">目标源码</ToggleGroupItem>
        </ToggleGroup>
        {codeView === 'diff' ? <ToggleGroup type="single" size="sm" value={view}
          onValueChange={value => { if (value === 'unified' || value === 'split') onViewChange(value) }} aria-label="Diff 布局">
          <ToggleGroupItem value="unified">统一</ToggleGroupItem><ToggleGroupItem value="split">并排</ToggleGroupItem>
        </ToggleGroup> : null}
      </div>
      {rankingRun ? <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border-soft bg-card px-3 py-1.5 text-[11px]">
        {ranking.data ? <label className="inline-flex items-center gap-1.5 text-foreground-2">
          <Switch size="sm" checked={highlightRanking} onCheckedChange={next => setHighlightRanking(next === true)} aria-label="行级排序高亮"/>
          行级排序高亮
        </label> : null}
        {ranking.data ? <span className="text-foreground-3">{ranking.data.model.name} · 研究排序</span> : null}
        {ranking.isPending ? <span role="status" className="text-foreground-3">正在读取行级排序</span> : null}
        {ranking.error ? <span role="alert" className="inline-flex items-center gap-1.5 text-rose-deep">
          {errorMessage(ranking.error)}
          <Button type="button" size="xs" variant="outline" onClick={() => void ranking.refetch()}>重试</Button>
        </span> : null}
        {highlightRanking && ranking.data && ranking.data.population.scoredLines > 0 ? <ul aria-label="行级研究排序图例" className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {LINE_TIERS.map(tier => <li key={tier} className="inline-flex items-center gap-1 text-foreground-3">
            <span aria-hidden="true" className={cn('rounded-sm border px-1 font-mono text-[10px] leading-4',
              tier === 'top' && 'border-rose/40 bg-rose-soft text-rose-deep',
              tier === 'elevated' && 'border-amber/40 bg-amber-soft text-amber-deep',
              tier === 'baseline' && 'border-accent/30 bg-accent-soft text-accent')}>{TIER_SHORT[tier]}</span>
            <span title="行级研究排序档位，不是缺陷概率">{TIER_LABELS[tier]} <b className="font-medium tabular-nums text-foreground">{ranking.data.population[tier]}</b></span>
          </li>)}
          {ranking.data.population.allTied ? <li className="text-amber-deep">全部分数相同</li> : null}
        </ul> : null}
        {highlightRanking && ranking.data && currentRankingFile ? <span className="text-foreground-3">
          当前文件 {currentRankingFile.scoredLines} 行已排名{currentFilePositiveLines.length
            ? ` · ${currentFilePositiveLines.length} 行有正分`
            : currentRankingFile.scoredLines > 0 ? ' · 无正向贡献行' : ''}
          {currentRankingFile.scoredLines > 0 && !currentFilePositiveLines.length && bestPositiveLine
            ? ` · 本 PR 最高正分在 ${bestPositiveLine.path}:${bestPositiveLine.line}（${formatScoreNumber(bestPositiveLine.score)}）` : ''}
        </span> : null}
        {highlightRanking && ranking.data && currentRankingFile && currentRankingFile.scoredLines > 0
          && !currentFilePositiveLines.length && bestPositiveLine && bestPositiveLine.path !== file.path && onOpenLocation
          ? <Button type="button" size="xs" variant="outline" onClick={() => onOpenLocation(bestPositiveLine.path, bestPositiveLine.line)}>
            打开 {bestPositiveLine.path}:{bestPositiveLine.line}
          </Button> : null}
      </div> : null}
      {highlightRanking && ranking.data && currentRankingFile && currentRankingFile.status !== 'scored'
        ? <p className="border-b border-border-soft px-4 py-1.5 text-[11px] text-amber-deep">{fileStatusText(currentRankingFile)}</p>
        : null}
      <div ref={code} className="max-h-[min(64dvh,600px)] min-h-32 min-w-0 overflow-auto bg-card xl:max-h-none xl:min-h-0 xl:flex-1">
        {codeView === 'diff' ? <>
          {file.patchComplete ? null : <p className="border-b border-border-soft px-4 py-2 text-xs text-amber-deep">Diff 未完整提供，可切换到源码。</p>}
          <CodeDiff file={file} view={view} location={target} onAnchor={onAnchor ? (side, line) => { openInspector('drafts'); onAnchor(side, line) } : undefined} renderMarker={renderMarker}
            tierOf={highlightRanking && ranking.data ? (side, line) => side === 'head' ? tierByLine.get(line)?.tier : undefined : undefined}
            onTierClick={highlightRanking && ranking.data ? (_side, line) => focusRankingLine(line) : undefined}/>
        </> : sourceContext.data ? <SourceContext context={sourceContext.data} target={target}
          onAnchor={onAnchor ? (side, line) => { openInspector('drafts'); onAnchor(side, line) } : undefined} renderMarker={renderMarker}/>
          : sourceContext.error ? <div className="flex flex-wrap items-center gap-2 p-4">
            <p role="alert" className="text-xs text-rose-deep">{errorMessage(sourceContext.error)}</p>
            <Button type="button" size="sm" variant="outline" onClick={() => void sourceContext.refetch()}>重试读取源码</Button>
          </div> : <p role="status" className="p-4 text-sm text-foreground-3">正在读取源码</p>}
        {targetUnavailable ? <p role="alert" className="px-4 py-2 text-xs text-rose-deep">原位置超出此版本可读取的范围。</p> : null}
      </div>
      {actions || compactInspector ? <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-border-soft bg-card px-3 py-1.5">
        {actions?.(readable)}
        {compactInspector ? <Button type="button" size="sm" variant="outline"
          aria-expanded={inspectorOpen} aria-controls={inspectorId} onClick={() => setInspectorOpen(open => !open)}>
          {inspectorOpen ? '收起侧栏' : '规则与问题'}
        </Button> : null}
      </div> : null}
    </section>

    <aside id={inspectorId} className={cn('min-h-0 min-w-0 border-t border-border-soft bg-card xl:border-t-0 xl:border-l',
      !inspectorOpen && 'hidden')} aria-label="审查侧栏">
      <Tabs className="min-h-0 gap-0 xl:h-full" value={inspector} onValueChange={value => {
        if (value === 'drafts' || value === 'checks' || value === 'line-evidence' || value === 'ai') setInspector(value)
      }}>
        <div className="flex items-center justify-between border-b border-border-soft pr-2">
          <TabsList variant="line" aria-label="审查侧栏" className="min-w-0 flex-1 justify-start px-2">
            <TabsTrigger value="checks" className="flex-none">规则命中</TabsTrigger>
            <TabsTrigger value="line-evidence" className="flex-none">行级排序</TabsTrigger>
            {onAddAi ? <TabsTrigger value="ai" className="flex-none">AI 建议</TabsTrigger> : null}
            {drafts ? <TabsTrigger value="drafts" className="flex-none">问题草稿</TabsTrigger> : null}
          </TabsList>
          <Button type="button" variant="ghost" size="icon-xs" aria-label="关闭审查侧栏" onClick={() => setInspectorOpen(false)}>
            <X aria-hidden="true"/>
          </Button>
        </div>
        <TabsContent value="checks" className="min-h-0 overflow-auto">
          {analysisError ? <p className="px-4 py-3 text-xs text-rose-deep" role="alert">{errorMessage(analysisError)}</p> : null}
          {result.candidates.length ? <ReviewCandidates candidates={result.candidates} ruleSet={result.ruleSet} target={target} onLocate={locate}
            onAdd={candidate => { onAdd(candidate); if (drafts) openInspector('drafts') }}
            onAi={onAddAi ? openAi : undefined}
            decisionsByKey={decisions} onDecision={onDecision}/> :
            <p className="px-4 py-4 text-sm text-foreground-3" role="status">{result.reason ??
              (result.label === '无规则命中' ? '未发现当前规则命中' : result.label || '当前文件尚未检查')}</p>}
        </TabsContent>
        {drafts ? <TabsContent value="drafts" className="flex min-h-0 flex-col">{drafts}</TabsContent> : null}
        {onAddAi ? <TabsContent value="ai" className="min-h-0 overflow-auto">
          {aiNotice ? <p className="px-4 pt-3 text-xs text-rose-deep" role="alert">{aiNotice}</p> : null}
          <AiFixSuggestions source={source} file={file} side={aiTarget.side}
            startLine={aiTarget.start} endLine={aiTarget.end} viewSyncId={aiViewSyncId}
            autoRequest={aiAuto} onAutoRequestHandled={() => setAiAuto(null)}
            onRangeEdited={() => setAiNotice(null)}
            onAdd={onAddAi} onOpenProfile={onOpenProfile ?? (() => undefined)}/>
        </TabsContent> : null}
        <TabsContent value="line-evidence" className="min-h-0 overflow-auto">
          {lineRuns.length ? <PRModelLineEvidence source={source} path={file.path} runs={lineRuns}
            selectedCommit={focusedRankingLine?.commitId ?? selectedCommit}
            selectedRunId={rankingRun?.sync.syncId} onSelectRun={selectRankingRun}
            tierByLine={tierByLine} focusLine={focusedRankingLine?.line}
            ranking={ranking.data} onOpenLocation={onOpenLocation}
            onLocate={locateSavedEvidence} onAdd={onAdd}
            onAi={onAddAi ? line => openAi('head', line) : undefined}/> : modelRuns.length ? <p className="p-4 text-xs text-foreground-3" role="status">
            所选模型只保存提交级模型证据，不提供行级排序。
          </p> : trialAttempt ? <p className="p-4 text-xs text-foreground-3" role="status">
            Java 试用 · {trialAttempt.sync.error?.message ?? '等待分析结果'}
          </p> : <PRLineEvidence source={source} file={file} onLocate={locateEvidenceLine}/>}
        </TabsContent>
      </Tabs>
    </aside>
  </div>
}

// SourceContext：展示 getPRContext 读取到的 base/head 单侧完整源码（非 diff 视图）。
// content 按换行拆分并截断到 totalLines 行（防御服务端多返回内容）；
// 每一行带 data-code-line="{side}:{number}" 和 data-focused（当前定位目标行高亮），
// 行号处渲染规则命中 marker、以及可点击的锚定按钮（onAnchor 把该侧该行绑定为问题证据）。
// 顶部 sticky 标题显示基准/目标侧、文件是否 absent、行数/已加载行数（complete=false 时提示部分加载）。
// 无 onAnchor（只读场景）时行号仅显示不可点击文本。
// 渲染说明（不在 JSX 内放注释）：逐行 div 包含行号列（marker + 可点击行号按钮/文本）和代码列。
function SourceContext({ context, target, onAnchor, renderMarker }: {
  context: PRContext
  target?: PRCodeLocation
  onAnchor?: (side: PRCodeLocation['side'], line: number) => void
  renderMarker: (side: PRCodeLocation['side'], line: number) => ReactNode
}) {
  const { side, path, content, totalLines, absent, complete } = context
  const lines = content.split(/\r\n|[\n\r]/).slice(0, totalLines)
  return <section aria-label={`${codeSideLabels[side]}源码`} className="min-w-full">
    <h3 className="sticky top-0 z-10 border-b border-border-soft bg-sunken px-3 py-2 text-xs font-medium text-foreground-2">
      {codeSideLabels[side]}源码 · {absent ? '此侧无文件' : complete ? `${totalLines} 行` : `已加载 ${lines.length}/${totalLines} 行`}
    </h3>
    {lines.map((line, index) => {
      const number = index + 1, focused = target?.side === side && target.line === number ? 'true' : undefined
      return <div key={index} data-code-line={`${side}:${number}`} data-focused={focused}
        className="flex min-h-6 w-max min-w-full items-center gap-3 px-2 font-mono text-xs data-[focused=true]:bg-accent-soft">
        <span className="flex w-16 shrink-0 items-center justify-end gap-1 tabular-nums text-foreground-4">
          {renderMarker(side, number)}
          {onAnchor ? <Button type="button" size="xs" variant="ghost" data-focused={focused} aria-label={`关联 ${path}:${side}:${number}`}
            onClick={() => onAnchor(side, number)}>{number}</Button> : number}
        </span>
        <code className="whitespace-pre font-mono text-foreground-2">{line || ' '}</code>
      </div>
    })}
  </section>
}
