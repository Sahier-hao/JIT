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
  const account = useReviewAccount()
  const code = useRef<HTMLDivElement>(null)
  const [codeView, setCodeView] = useState<'diff' | PRCodeLocation['side']>('diff')
  const [requestedSources, setRequestedSources] = useState(false)
  const [inspector, setInspector] = useState<'drafts' | 'checks' | 'line-evidence' | 'ai'>(drafts ? 'drafts' : 'checks')
  const [aiTarget, setAiTarget] = useState<{ side: PRCodeLocation['side']; start: number; end: number }>({
    side: location?.side ?? 'head', start: location?.line ?? 1, end: location?.line ?? 1,
  })
  const [aiAuto, setAiAuto] = useState<{ token: number; startLine: number; endLine: number } | null>(null)
  const [aiNotice, setAiNotice] = useState<string | null>(null)
  const aiAutoToken = useRef(0)
  const [inspectorOpen, setInspectorOpen] = useState(false)
  const inspectorId = useId()

  function openInspector(panel: 'drafts' | 'checks' | 'line-evidence' | 'ai') {
    setInspector(panel)
    setInspectorOpen(true)
  }
  function openAi(side: PRCodeLocation['side'], line: number, end = line) {
    setAiTarget({ side, start: line, end })
    setAiAuto(null)
    setAiNotice(null)
    openInspector('ai')
  }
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
  const [manualViewAt, setManualViewAt] = useState<string>()
  const [selection, setSelection] = useState<{ location: PRCodeLocation; request: number }>()
  const [rankingRunId, setRankingRunId] = useState<string>()
  const [highlightRanking, setHighlightRanking] = useState(true)
  const [rankingFocus, setRankingFocus] = useState<{ line: number; fromCommit: string | null }>()
  const modelRuns = analyses.filter(item => item.contextValid && item.hasModelEvidence)
  // 语义融合和 DeepJIT 消息版只提供提交分，行级接口不接受这两类分析。
  const lineRuns = modelRuns.filter(({ sync }) => {
    const schema = sync.featureSchemaVersion
    return schema !== 'codebert-semantic-pr-v1' && !schema?.startsWith('deepjit-message-')
  })
  const activeRankingRunId = rankingRunId && lineRuns.some(item => item.sync.syncId === rankingRunId)
    ? rankingRunId : undefined
  const rankingRun = lineRuns.find(item => item.sync.syncId === activeRankingRunId) ?? lineRuns[0]
  const ranking = usePRLineRanking(source, rankingRun?.sync.syncId)
  const tierByLine = useMemo(
    () => rankingLinesByFile(ranking.data, file.path),
    [ranking.data, file.path],
  )
  const focusedRankingLine = rankingFocus && rankingFocus.fromCommit === selectedCommit
    ? tierByLine.get(rankingFocus.line) : undefined
  const currentRankingFile = rankingFile(ranking.data, file.path)
  const bestPositiveLine = highestPositiveLine(ranking.data)
  const currentFilePositiveLines = positiveLinesByFile(ranking.data, file.path)
  const target = selection?.request === locationRequest ? selection.location : location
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
  const targetSide = target?.side, targetLine = target?.line
  const sourceContext = codeView === 'base' ? base : head
  const jumpKey = `${locationRequest}:${targetSide}:${targetLine}`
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

  function locate(location: PRCodeLocation) {
    openInspector('checks')
    setManualViewAt(undefined)
    setSelection({ location: { side: location.side, line: location.line }, request: locationRequest })
  }
  function selectCodeView(value: string) {
    if (value !== 'diff' && value !== 'base' && value !== 'head') return
    setManualViewAt(jumpKey)
    setCodeView(value)
    if (value !== 'diff') setRequestedSources(true)
    if (code.current) code.current.scrollTop = 0
  }
  function locateEvidenceLine(line: number) {
    setManualViewAt(undefined)
    setCodeView('diff')
    window.setTimeout(() => {
      const row = code.current?.querySelector<HTMLElement>(`[data-code-line="head:${line}"]`)
      row?.scrollIntoView({ block: 'center' })
    }, 0)
  }
  function locateSavedEvidence(line: number) {
    setManualViewAt(undefined)
    setCodeView(file.patchComplete ? 'diff' : 'head')
    setSelection({ location: { side: 'head', line }, request: locationRequest })
  }
  function focusRankingLine(line: number) {
    openInspector('line-evidence')
    setRankingFocus({ line, fromCommit: selectedCommit })
  }
  function selectRankingRun(runId: string) {
    setRankingRunId(runId)
    setRankingFocus(undefined)
  }
  const trialAttempt = analyses.find(item => /^(jitline|jitfine|jitsmart|deepjit)-.*-java-v1$/.test(item.sync.featureSchemaVersion ?? ''))
  const readable = file.patchComplete || Boolean(base.data?.complete && head.data?.complete)
  const analysisError = checks.error(file.path)
  const targetUnavailable = target && targetSide === codeView && sourceContext.data &&
    (sourceContext.data.absent || target.line > Math.min(10000, sourceContext.data.totalLines))
  const markedLines = new Set(result.candidates.map(item => `${item.side}:${item.line}`))
  function renderMarker(side: PRCodeLocation['side'], line: number) {
    if (!markedLines.has(`${side}:${line}`)) return null
    return <Button type="button" variant="ghost" size="icon-xs"
      className="size-5 shrink-0 bg-amber-soft text-amber-deep hover:bg-amber-soft hover:text-foreground"
      aria-label={`查看${codeSideLabels[side]}第 ${line} 行的可疑项`} aria-pressed={target?.side === side && target.line === line}
      onClick={() => locate({ side, line })}><TriangleAlert aria-hidden="true"/></Button>
  }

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
