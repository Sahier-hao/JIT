import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/light-tabs'
import { LoadingNotice } from '@/components/shared/Feedback'
import { ApiError } from '@/lib/apiContract'
import { cn } from '@/lib/utils'
import { Download, RefreshCw, ShieldAlert } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { Route } from '@/app/navigation'
import { markCriticalContentReady, useAfterFirstPaint, useCriticalContentReady } from '@/lib/contentPriority'
import { useLcpSettled } from '@/lib/lcp'
import { WithQuery } from '@/app/WithQuery'
import type { UserDataset } from '@/features/account/datasetClient'
import { formatDate } from '@/features/admin/adminContracts'
import {
  predictionBatch, predictionBatches,
  type PredictionBatch, type PredictionBatchDetail, type PredictionRecord,
} from '@/features/predictions/predictionClient'
import { thresholdMetrics } from '@/features/predictions/thresholdMetrics'
import { PAGE_SIZE, PARTITION_LABEL, countText, errorMessage } from '@/features/predictions/predictionText'

const PredictionExplanationOverlay = lazy(() => import('@/features/predictions/components/PredictionExplanationOverlay').then(module => ({ default: module.PredictionExplanationOverlay })))
const BatchPredictionSetup = lazy(() => import('@/features/predictions/components/PredictionSetup').then(module => ({ default: module.BatchPredictionSetup })))
const SinglePredictionSetup = lazy(() => import('@/features/predictions/components/PredictionSetup').then(module => ({ default: module.SinglePredictionSetup })))
const PredictionResultsTable = lazy(() => import('@/features/predictions/components/PredictionResultsTable').then(module => ({ default: module.PredictionResultsTable })))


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
  const [detailReady, setDetailReady] = useState(false)
  const markDetailReady = useCallback(() => setDetailReady(true), [])
  const historyReady = useCriticalContentReady('my-predictions', Boolean(batchId))
  const afterPaint = useAfterFirstPaint()

  useEffect(() => {
    if (!batchId && afterPaint) markCriticalContentReady('my-predictions')
    if (!batchId) setDetailReady(false)
  }, [afterPaint, batchId])

  useEffect(() => { setDetailReady(false) }, [batchId])

  useEffect(() => {
    if (!historyReady) return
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
  }, [historyReady, onLoginRequired, revision])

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
      {batchId ? <PredictionDetail batchId={batchId} navigate={navigate} onLoginRequired={onLoginRequired} onTableReady={markDetailReady} />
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
    {(!batchId || detailReady) ? <PredictionHistory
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

function PredictionDetail({ batchId, navigate, onLoginRequired, onTableReady }: {
  batchId: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
  onTableReady?: () => void
}) {
  const [detail, setDetail] = useState<PredictionBatchDetail | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [tick, setTick] = useState(50)
  const [tickBatchId, setTickBatchId] = useState('')
  const [sort, setSort] = useState<'risk' | 'time'>('risk')
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [activeExplanation, setActiveExplanation] = useState<PredictionRecord | null>(null)
  const [fullReady, setFullReady] = useState(false)
  const afterPaint = useAfterFirstPaint()
  const lcpSettled = useLcpSettled()
  const loadedDetail = useRef<PredictionBatchDetail | null>(null)
  const tableReady = fullReady && lcpSettled

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    const keepHero = lcpSettled && !fullReady && loadedDetail.current?.batchId === batchId
    if (!keepHero) setDetail(null)
    predictionBatch(batchId, { limit: lcpSettled ? PAGE_SIZE : 1, offset, sort, search }, controller.signal)
      .then(value => {
        if (controller.signal.aborted) return
        loadedDetail.current = value
        setDetail(value)
        if (lcpSettled) setFullReady(true)
      })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(errorMessage(failure, '预测结果读取失败'))
      })
    return () => controller.abort()
  }, [attempt, batchId, offset, onLoginRequired, search, sort, lcpSettled])

  useEffect(() => { setOffset(0); setSearch(''); setSearchInput(''); setActiveExplanation(null); setFullReady(false); loadedDetail.current = null }, [batchId])


  useEffect(() => {
    if (afterPaint && detail) markCriticalContentReady('my-predictions')
  }, [afterPaint, detail])

  useEffect(() => {
    if (afterPaint && error) markCriticalContentReady('my-predictions')
  }, [afterPaint, error])

  useEffect(() => {
    if (detail && detail.batchId !== tickBatchId) {
      setTick(Math.round(detail.threshold * 100))
      setTickBatchId(detail.batchId)
    }
  }, [detail, tickBatchId])

  if (error) return <div className="rounded-lg border border-rose/20 bg-rose-soft px-3 py-2 text-xs text-rose-deep" role="alert">
    {error} <Button size="sm" variant="outline" type="button" onClick={() => setAttempt(value => value + 1)}>重试读取</Button>
  </div>
  if (detail === null) return <LoadingNotice label="正在读取预测结果"/>

  const calibration = detail.model.calibration
  const scoreLabel = calibration
    ? ['校准后概率', calibration.methodLabel].filter(Boolean).join(' · ')
    : '模型分数（未校准）'
  const metrics = thresholdMetrics(detail.thresholdPreview, tick)
  const evaluationRoute: Route | null = detail.evaluationEligible ? {
    name: 'my-evaluation',
    batchId: detail.batchId,
    modelId: detail.model.modelId,
    ...(detail.datasetVersion ? { datasetVersion: detail.datasetVersion } : {}),
    ...(detail.partition ? { partition: detail.partition } : {}),
    ...(detail.splitPreset ? { splitPreset: detail.splitPreset } : {}),
  } : null
  return <>
    <section className="overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm">
      <div className="grid gap-3 px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline">{detail.mode === 'single' ? '单条预测' : '批量预测'}</Badge>
              <span className="text-xs text-foreground-3">{detail.source.label}</span>
            </div>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]">{detail.dataset}</h2>
            {detail.datasetVersion ? <code className="mt-1 block break-all font-mono text-[11px] text-foreground-4">{detail.datasetVersion}</code> : null}
          </div>
          <div className="text-right text-xs text-foreground-3">
            <strong className="block text-sm text-foreground">{detail.model.name}</strong>
            <span>{detail.model.method ?? '方法未提供'}</span>
            <span className="mt-1 block">{formatDate(detail.createdAt)}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-foreground-4">
          <span>schema <code className="font-mono">{detail.model.featureSchemaVersion}</code></span>
          <span>运行 <code className="font-mono">{detail.model.runId?.slice(0, 12) ?? '未提供'}</code></span>
          {detail.partition ? <span>分区 {PARTITION_LABEL[detail.partition]}</span> : null}
          {detail.splitPreset ? <span>预设 {detail.splitPreset}</span> : null}
          {detail.memberSha256 ? <span>成员 {detail.memberSha256.slice(0, 16)}</span> : null}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" asChild>
            <a href={`/api/v1/user/prediction-batches/${encodeURIComponent(detail.batchId)}/export`} download>
              <Download aria-hidden="true"/>导出 CSV
            </a>
          </Button>
          {evaluationRoute ? <Button size="sm" type="button" onClick={() => navigate(evaluationRoute)}>去评估</Button> : null}
        </div>
        {!detail.evaluationEligible ? <p className="rounded-lg bg-sunken px-3 py-2 text-xs text-foreground-3">{detail.evaluationReason}；可直接查看或导出。</p> : null}
      </div>
      <dl className="grid grid-cols-2 divide-x divide-y divide-border-soft border-t border-border-soft sm:grid-cols-4 sm:divide-y-0">
        <MetricCell label="预测记录" value={countText(detail.counts.records)}/>
        <MetricCell label="可用真实标签" value={countText(detail.counts.labeledAvailable)}/>
        <MetricCell label="当前阈值告警" value={countText(metrics.flagged)}/>
        <MetricCell label="无标签记录" value={countText(detail.counts.unavailable)}/>
      </dl>
    </section>

    {tableReady ? <Suspense fallback={null}>
      <PredictionResultsTable
        detail={detail}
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
        onReady={onTableReady}
      />
      <section className="rounded-xl border border-amber/20 bg-amber-soft p-4">
        <div className="flex items-center gap-2 text-xs font-semibold text-amber-deep"><ShieldAlert aria-hidden="true" size={15}/>结果边界</div>
        <ul className="mt-2 grid gap-1.5 text-xs leading-5 text-amber-deep/90">
          {detail.limitations.map(item => <li key={item} className="flex gap-2"><span className="mt-2 size-1 shrink-0 rounded-full bg-amber"/><span>{item}</span></li>)}
        </ul>
      </section>
    </Suspense> : null}

    {activeExplanation ? <Suspense fallback={null}>
      <PredictionExplanationOverlay batchId={detail.batchId} record={activeExplanation} scoreLabel={scoreLabel} onClose={() => setActiveExplanation(null)}/>
    </Suspense> : null}
  </>
}

function MetricCell({ label, value }: { label: string; value: string }) {
  return <div className="px-4 py-3"><dt className="text-[10px] text-foreground-4">{label}</dt><dd className="mt-1 text-base font-semibold tabular-nums text-foreground">{value}</dd></div>
}
