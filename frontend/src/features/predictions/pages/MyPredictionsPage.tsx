import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/light-tabs'
import { LoadingNotice } from '@/components/shared/Feedback'
import { ApiError } from '@/lib/apiContract'
import { activateWebFont } from '@/lib/fontLoader'
import { cn } from '@/lib/utils'
import { Download, RefreshCw, ShieldAlert } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { Route } from '@/app/navigation'
import { markCriticalContentReady, usePaintedAfter } from '@/lib/contentPriority'
import { WithQuery } from '@/app/WithQuery'
import type { UserDataset } from '@/features/account/datasetClient'
import { formatDate } from '@/features/admin/adminContracts'
import {
  parsePredictionRecords, predictionBatchOverview, predictionBatches,
  type PredictionBatch, type PredictionBatchDetail, type PredictionBatchOverview, type PredictionBatchPage, type PredictionRecord,
} from '@/features/predictions/predictionClient'
import { thresholdMetrics } from '@/features/predictions/thresholdMetrics'
import { PAGE_SIZE, PARTITION_LABEL, countText, errorMessage } from '@/features/predictions/predictionText'

const PredictionExplanationOverlay = lazy(() => import('@/features/predictions/components/PredictionExplanationOverlay').then(module => ({ default: module.PredictionExplanationOverlay })))
const BatchPredictionSetup = lazy(() => import('@/features/predictions/components/PredictionSetup').then(module => ({ default: module.BatchPredictionSetup })))
const SinglePredictionSetup = lazy(() => import('@/features/predictions/components/PredictionSetup').then(module => ({ default: module.SinglePredictionSetup })))
const loadPredictionResultsTable = () => import('@/features/predictions/components/PredictionResultsTable')
const PredictionResultsTable = lazy(() => loadPredictionResultsTable().then(module => ({ default: module.PredictionResultsTable })))


export function MyPredictionsPage({ batchId, initialDatasetVersion, navigate, onLoginRequired }: {
  batchId?: string
  initialDatasetVersion?: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
}) {
  const [datasets, setDatasets] = useState<UserDataset[] | null>(null)
  const [batches, setBatches] = useState<PredictionBatch[] | null>(null)
  const [tab, setTab] = useState<'single' | 'batch'>('batch')
  const [error, setError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [revision, setRevision] = useState(0)
  const [readyBatch, setReadyBatch] = useState<string | null>(null)
  const [paintedBatch, setPaintedBatch] = useState<string | null>(null)
  const listPainted = usePaintedAfter(!batchId)
  const markBatchReady = useCallback(() => setReadyBatch(batchId ?? null), [batchId])
  const markBatchPainted = useCallback(() => setPaintedBatch(batchId ?? null), [batchId])

  useEffect(() => {
    if (batchId || !listPainted) return
    markCriticalContentReady('my-predictions')
    activateWebFont()
  }, [listPainted, batchId])

  const historyAllowed = !batchId || paintedBatch === batchId
  useEffect(() => {
    if (!historyAllowed) return
    const controller = new AbortController()
    setHistoryError('')
    predictionBatches(controller.signal).then((items) => {
      if (!controller.signal.aborted) setBatches(items)
    }).catch((failure) => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setHistoryError(errorMessage(failure, '预测记录读取失败'))
    })
    return () => controller.abort()
  }, [historyAllowed, onLoginRequired, revision])

  useEffect(() => {
    if (batchId) return
    const controller = new AbortController()
    setError('')
    void import('@/features/account/datasetClient')
      .then(module => module.userDatasets('usable', controller.signal))
      .then(({ datasets: items }) => {
        if (!controller.signal.aborted) setDatasets(items)
      })
      .catch((failure) => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(errorMessage(failure, '预测数据读取失败'))
      })
    return () => controller.abort()
  }, [batchId, onLoginRequired, revision])

  function created(batch: PredictionBatch) {
    navigate({ name: 'my-predictions', batchId: batch.batchId })
    setRevision(value => value + 1)
  }

  return <section className="grid min-h-[calc(100vh-5rem)] min-w-0 gap-4 lg:grid-cols-[minmax(0,1fr)_290px]">
    <div className="grid min-w-0 content-start gap-4">
      <WorkspacePageHeader
        title="缺陷预测"
        meta="使用已登记模型为提交打分。分数是模型估计，不是已确认缺陷。"
        actions={batchId
          ? <Button variant="outline" size="sm" type="button" onClick={() => navigate({ name: 'my-predictions' })}>新建预测</Button>
          : undefined}
      />
      {error ? <div className="flex flex-wrap items-center gap-2 rounded-lg border border-rose/20 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert">
        <span>{error}</span>
        <Button size="sm" variant="outline" type="button" onClick={() => setRevision(value => value + 1)}>重试</Button>
      </div> : null}
      {batchId ? <PredictionDetail key={batchId} batchId={batchId} navigate={navigate} onLoginRequired={onLoginRequired} onReady={markBatchReady} onHeroPainted={markBatchPainted} />
        : <Tabs value={tab} onValueChange={value => setTab(value as 'single' | 'batch')}>
          <TabsList variant="line" aria-label="预测方式">
            <TabsTrigger value="batch">批量预测</TabsTrigger>
            <TabsTrigger value="single">单条预测</TabsTrigger>
          </TabsList>
          <TabsContent value="batch">
            <WithQuery fallback={<LoadingNotice label="正在加载预测设置"/>}>
              <BatchPredictionSetup
                datasets={datasets}
                initialDatasetVersion={initialDatasetVersion ?? ''}
                navigate={navigate}
                onLoginRequired={onLoginRequired}
                onCreated={created}
              />
            </WithQuery>
          </TabsContent>
          <TabsContent value="single">
            <WithQuery fallback={<LoadingNotice label="正在加载预测设置"/>}>
              <SinglePredictionSetup
                datasets={datasets}
                initialDatasetVersion={initialDatasetVersion ?? ''}
                navigate={navigate}
                onLoginRequired={onLoginRequired}
                onCreated={created}
              />
            </WithQuery>
          </TabsContent>
        </Tabs>}
    </div>
    {(!batchId || readyBatch === batchId) ? <PredictionHistory
      batches={batches}
      activeBatchId={batchId}
      loading={batches === null && !historyError}
      error={historyError}
      onRefresh={() => setRevision(value => value + 1)}
      onOpen={id => navigate({ name: 'my-predictions', batchId: id })}
    /> : null}
  </section>
}

function PredictionHistory({ batches, activeBatchId, loading, error, onRefresh, onOpen }: {
  batches: PredictionBatch[] | null
  activeBatchId?: string
  loading: boolean
  error: string
  onRefresh: () => void
  onOpen: (batchId: string) => void
}) {
  return <aside className="min-w-0 rounded-xl border border-border-soft bg-card shadow-sm">
    <div className="flex items-center justify-between border-b border-border-soft px-4 py-3">
      <h2 className="text-sm font-semibold text-foreground">预测记录</h2>
      <Button size="icon" variant="ghost" type="button" onClick={onRefresh} aria-label="刷新预测记录">
        <RefreshCw aria-hidden="true" size={15}/>
      </Button>
    </div>
    <div className="max-h-[68vh] overflow-y-auto p-2">
      {error ? <p className="px-2 py-2 text-xs text-rose-deep" role="alert">{error}</p> : null}
      {loading ? <LoadingNotice label="正在读取预测记录" prefix={false}/>
        : batches && batches.length === 0 ? <p className="px-2 py-8 text-center text-xs text-foreground-3">还没有预测记录。</p>
          : <div className="grid gap-1">{batches?.map(item => <Button key={item.batchId} variant="ghost" type="button"
            aria-current={item.batchId === activeBatchId ? 'page' : undefined}
            className={cn('flex h-auto w-full min-w-0 flex-col items-stretch gap-0 rounded-lg border px-3 py-2.5 text-left transition-colors',
              item.batchId === activeBatchId ? 'border-accent/35 bg-accent-soft' : 'border-transparent hover:bg-sunken')}
            onClick={() => onOpen(item.batchId)}>
            <span className="flex items-center justify-between gap-2">
              <strong className="truncate text-xs text-foreground">{item.dataset}</strong>
              <span className="shrink-0 text-[10px] tabular-nums text-foreground-4">{formatDate(item.createdAt)}</span>
            </span>
            <span className="mt-1 flex items-center gap-2 text-[10px] text-foreground-4">
              <Badge variant="outline">{item.mode === 'single' ? '单条' : '批量'}</Badge>
              <span className="truncate">{item.source.label}</span>
            </span>
            <span className="mt-1 block truncate text-[11px] text-foreground-3">{item.model.name}</span>
            <span className="mt-1 flex items-center gap-2 text-[10px] text-foreground-4">
              <span>{countText(item.counts.records)} 条</span>
              <span>阈值 {item.threshold.toFixed(2)}</span>
            </span>
          </Button>)}</div>}
    </div>
  </aside>
}

function PredictionDetail({ batchId, navigate, onLoginRequired, onReady, onHeroPainted }: {
  batchId: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
  onReady?: () => void
  onHeroPainted?: () => void
}) {
  const [result, setResult] = useState<{ queryId: string; overview: PredictionBatchOverview; detail: PredictionBatchDetail | null } | null>(null)
  const [failure, setFailure] = useState<{ queryId: string; message: string } | null>(null)
  const [pendingId, setPendingId] = useState<string | null>(null)
  const requestSeq = useRef(0)
  const [attempt, setAttempt] = useState(0)
  const [tick, setTick] = useState(50)
  const [tickBatchId, setTickBatchId] = useState('')
  const [sort, setSort] = useState<'risk' | 'time'>('risk')
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [activeExplanation, setActiveExplanation] = useState<PredictionRecord | null>(null)
  const normalizedSearch = search.trim()
  const queryId = JSON.stringify([batchId, offset, sort, normalizedSearch])
  const currentResult = result?.queryId === queryId && pendingId === null ? result : null
  const overview = result?.overview.batchId === batchId ? result.overview : null
  const detail = currentResult?.detail ?? null
  const error = failure?.queryId === queryId ? failure.message : ''
  const primarySettled = overview !== null || error !== ''
  const contentPainted = usePaintedAfter(primarySettled)

  // 完整结果请求随页面立即开始；结果表分块与逐行解析在首屏批次摘要实际绘制后再执行。
  useEffect(() => {
    if (!contentPainted || !currentResult || currentResult.detail) return
    void loadPredictionResultsTable().catch(() => {
      // 预加载失败不影响后续 Suspense 渲染时再次加载并呈现错误边界。
    })
    try {
      const parsed = parsePredictionRecords(currentResult.overview.rawRecords)
      setResult(current => current === currentResult
        ? { ...currentResult, detail: { ...currentResult.overview, records: parsed } }
        : current)
    } catch (parseFailure) {
      setFailure({ queryId: currentResult.queryId, message: errorMessage(parseFailure, '预测结果读取失败') })
    }
  }, [contentPainted, currentResult])

  useEffect(() => {
    const controller = new AbortController()
    const requestId = ++requestSeq.current
    setPendingId(queryId)
    setFailure(null)
    setActiveExplanation(null)
    const requested = { batchId, offset, sort, search: normalizedSearch }
    predictionBatchOverview(batchId, { limit: PAGE_SIZE, offset, sort, search: normalizedSearch }, controller.signal)
      .then(value => {
        if (controller.signal.aborted || requestSeq.current !== requestId) return
        if (value.batchId !== requested.batchId || value.limit !== PAGE_SIZE
          || value.offset !== requested.offset || value.sort !== requested.sort
          || (value.search ?? '') !== requested.search) {
          throw new Error('预测结果与当前查询不一致，未展示结果')
        }
        setResult({ queryId, overview: value, detail: null })
        setPendingId(null)
      })
      .catch(requestFailure => {
        if (controller.signal.aborted || requestSeq.current !== requestId) return
        setPendingId(null)
        if (requestFailure instanceof ApiError && requestFailure.status === 401) {
          onLoginRequired()
          return
        }
        setFailure({ queryId, message: errorMessage(requestFailure, '预测结果读取失败') })
      })
    return () => controller.abort()
  }, [attempt, batchId, normalizedSearch, offset, onLoginRequired, queryId, sort])

  useEffect(() => {
    if (!contentPainted) return
    markCriticalContentReady('my-predictions')
    activateWebFont()
    onHeroPainted?.()
  }, [contentPainted, onHeroPainted])

  useEffect(() => {
    if (error) onReady?.()
  }, [error, onReady])

  useEffect(() => {
    if (overview && overview.batchId !== tickBatchId) {
      setTick(Math.round(overview.threshold * 100))
      setTickBatchId(overview.batchId)
    }
  }, [overview, tickBatchId])

  if (error) return <div className="rounded-lg border border-rose/20 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert">
    {error} <Button size="sm" variant="outline" type="button" onClick={() => { setFailure(null); setPendingId(queryId); setAttempt(value => value + 1) }}>重试读取</Button>
  </div>
  if (overview === null) return <LoadingNotice label="正在读取预测结果"/>

  const calibration = overview.model.calibration
  const scoreLabel = calibration
    ? ['校准后概率', calibration.methodLabel].filter(Boolean).join(' · ')
    : '模型分数（未校准）'
  const metrics = thresholdMetrics(overview.thresholdPreview, tick)
  const evaluationRoute: Route | null = overview.evaluationEligible ? {
    name: 'my-evaluation',
    batchId: overview.batchId,
    modelId: overview.model.modelId,
    ...(overview.datasetVersion ? { datasetVersion: overview.datasetVersion } : {}),
    ...(overview.partition ? { partition: overview.partition } : {}),
    ...(overview.splitPreset ? { splitPreset: overview.splitPreset } : {}),
  } : null
  const tableDetail: PredictionBatchDetail = {
    ...withoutRawRecords(overview),
    records: detail?.records ?? [],
    limit: PAGE_SIZE,
    offset,
    sort,
    search: normalizedSearch || null,
  }
  return <>
    <section className="overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm">
      <div className="grid gap-3 px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline">{overview.mode === 'single' ? '单条预测' : '批量预测'}</Badge>
              <span className="text-xs text-foreground-3">{overview.source.label}</span>
            </div>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]">{overview.dataset}</h2>
            {overview.datasetVersion ? <code className="mt-1 block break-all font-mono text-[11px] text-foreground-4">{overview.datasetVersion}</code> : null}
          </div>
          <div className="text-right text-xs text-foreground-3">
            <strong className="block text-sm text-foreground">{overview.model.name}</strong>
            <span>{overview.model.method ?? '方法未提供'}</span>
            <span className="mt-1 block">{formatDate(overview.createdAt)}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-foreground-4">
          <span>schema <code className="font-mono">{overview.model.featureSchemaVersion}</code></span>
          <span>运行 <code className="font-mono">{overview.model.runId?.slice(0, 12) ?? '未提供'}</code></span>
          {overview.partition ? <span>分区 {PARTITION_LABEL[overview.partition]}</span> : null}
          {overview.splitPreset ? <span>预设 {overview.splitPreset}</span> : null}
          {overview.memberSha256 ? <span>成员 {overview.memberSha256.slice(0, 16)}</span> : null}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" asChild>
            <a href={`/api/v1/user/prediction-batches/${encodeURIComponent(overview.batchId)}/export`} download>
              <Download aria-hidden="true"/>导出 CSV
            </a>
          </Button>
          {evaluationRoute ? <Button size="sm" type="button" onClick={() => navigate(evaluationRoute)}>去评估</Button> : null}
        </div>
        {!overview.evaluationEligible ? <p className="rounded-lg bg-sunken px-3 py-2 text-xs text-foreground-3">{overview.evaluationReason}；可直接查看或导出。</p> : null}
      </div>
      <dl className="grid grid-cols-2 divide-x divide-y divide-border-soft border-t border-border-soft sm:grid-cols-4 sm:divide-y-0">
        <MetricCell label="预测记录" value={countText(overview.counts.records)}/>
        <MetricCell label="可用真实标签" value={countText(overview.counts.labeledAvailable)}/>
        <MetricCell label="当前阈值告警" value={countText(metrics.flagged)}/>
        <MetricCell label="无标签记录" value={countText(overview.counts.unavailable)}/>
      </dl>
    </section>

    {contentPainted ? <Suspense fallback={null}>
      <PredictionResultsTable
        detail={tableDetail}
        loading={detail === null}
        scoreLabel={scoreLabel}
        tick={tick}
        onTickChange={setTick}
        sort={sort}
        onSortChange={setSort}
        searchInput={searchInput}
        onSearchInputChange={setSearchInput}
        onSearch={setSearch}
        offset={offset}
        onOffsetChange={setOffset}
        onExplain={setActiveExplanation}
        onReady={onReady}
      />
      {detail ? <section className="rounded-xl border border-amber/20 bg-amber-soft p-4">
        <div className="flex items-center gap-2 text-xs font-semibold text-amber-deep"><ShieldAlert aria-hidden="true" size={15}/>结果边界</div>
        <ul className="mt-2 grid gap-1.5 text-xs leading-5 text-amber-deep/90">
          {detail.limitations.map(item => <li key={item} className="flex gap-2"><span className="mt-2 size-1 shrink-0 rounded-full bg-amber"/><span>{item}</span></li>)}
        </ul>
      </section> : null}
    </Suspense> : null}

    {activeExplanation ? <Suspense fallback={null}>
      <PredictionExplanationOverlay batchId={overview.batchId} record={activeExplanation} scoreLabel={scoreLabel} onClose={() => setActiveExplanation(null)}/>
    </Suspense> : null}
  </>
}

function withoutRawRecords({ rawRecords, ...page }: PredictionBatchOverview): PredictionBatchPage {
  void rawRecords
  return page
}

function MetricCell({ label, value }: { label: string; value: string }) {
  return <div className="px-4 py-3"><dt className="text-[10px] text-foreground-4">{label}</dt><dd className="mt-1 text-base font-semibold tabular-nums text-foreground">{value}</dd></div>
}
