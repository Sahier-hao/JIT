import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from '@/components/ui/table'
import { Button } from '@/components/ui/button'
import { DatePicker } from '@/components/ui/date-picker'
import { Input } from '@/components/ui/input'
import { SlidersHorizontal } from 'lucide-react'
import { NativeSelect } from '@/components/ui/native-select'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import type { ECharts } from 'echarts/core'
import { EChartCanvas, chartTooltip, escapeHtml, useChartColors, type ChartColors, type ChartOption } from '@/components/shared/EChartCanvas'

import { FailureNotice, LoadingNotice } from '@/components/shared/Feedback'
import { ApiError } from '@/lib/apiContract'
import { createTrendView, getTrendView, trendCommits, trendGroups, type TrendBucket, type TrendCommit, type TrendGroup, type TrendPartitionCounts, type TrendPartitionCoverage, type TrendView } from '@/features/projects/projectActivityClient'
import { analysisRoute, repositoryRoute, type Route } from '@/app/navigation'
import { useModelName } from '@/features/models/modelClient'
import { displayTime } from '@/lib/domain'

const number = (v: number | null) => v == null ? '未知' : v.toLocaleString()
const percent = (v: number | null) => v == null ? '不展示' : `${(v * 100).toFixed(1)}%`
const score = (v: number | null) => v == null ? '—' : v.toFixed(2)
const GRAIN_LABELS: Record<TrendView['grain'], string> = { day: '按日', week: '按周', month: '按月' }
const PARTITION_LABELS = { train: '训练', validation: '验证', test: '测试', recentUnseen: '近期未训练', unknown: '分区未知' } as const
const COMMIT_PARTITION_LABELS = { train: '训练', validation: '验证', test: '测试', 'recent-unseen': '近期，未参与训练', unknown: '分区未知' } as const
export function partitionCountsText(counts: TrendPartitionCounts | null): string {
  if (!counts) return '未提供'
  return (Object.keys(PARTITION_LABELS) as Array<keyof typeof PARTITION_LABELS>)
    .filter(key => counts[key] > 0).map(key => `${PARTITION_LABELS[key]} ${counts[key]}`).join(' · ') || '无提交'
}
export function rateReason(reason: string | null): string { return reason ? ({ insufficient_sample: '已评分样本不足 20', small_sample: '已评分样本不足 20', no_scored_commits: '无已评分提交', uncovered: '未覆盖', no_commits: '无提交', insufficientSample: '已评分样本不足 20', noScoredCommits: '无已评分提交' }[reason] ?? reason) : '比例不可用' }
export function coverageLabel(value: unknown): string { if (value == null) return '未知覆盖'; if (typeof value === 'string') return ({ complete: '完整覆盖', partial: '部分覆盖', unknown: '未知覆盖', uncovered: '未覆盖', observed: '仅已保存观测' }[value] ?? value); return JSON.stringify(value) }
export function ProjectTrends({ repositoryId, viewId, currentSyncId, navigate }: { repositoryId: string; viewId?: string; currentSyncId?: string; navigate: (r: Route, replace?: boolean) => void }) {
  const [groups, setGroups] = useState<TrendGroup[]>([]), [limitations, setLimitations] = useState<string[]>([]), [groupId, setGroupId] = useState(''), [sourceId, setSourceId] = useState('')
  const [start, setStart] = useState(''), [end, setEnd] = useState(''), [grain, setGrain] = useState<TrendView['grain']>('week')
  const [view, setView] = useState<TrendView | null>(null), [error, setError] = useState<unknown>(null), [groupsError, setGroupsError] = useState<unknown>(null), [busy, setBusy] = useState(false), [attempt, setAttempt] = useState(0)
  const [bucket, setBucket] = useState<TrendBucket | null>(null), lock = useRef(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [groupsReady, setGroupsReady] = useState(false), [preparing, setPreparing] = useState(false)
  const auto = useRef(''), alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  useEffect(() => { const controller = new AbortController(); setGroupsReady(false); trendGroups(repositoryId, controller.signal).then(v => { if (!controller.signal.aborted) { setGroups(v.groups); setLimitations(v.limitations); setGroupsError(null); setGroupsReady(true) } }).catch(e => { if (!controller.signal.aborted) { setGroupsError(e); setGroupsReady(true) } }); return () => controller.abort() }, [repositoryId, attempt])
  useEffect(() => {
    // 进入趋势视图且地址没有 viewId 时，按当前口径自动准备默认固定视图；相同来源与查询由服务端复用同一视图。
    if (viewId || !groupsReady || groupsError || !groups.length || auto.current === repositoryId) return
    auto.current = repositoryId
    const preferred = groups.find(group => group.sourceSyncIds.includes(currentSyncId ?? '')) ?? groups[0]
    setGroupId(preferred.groupId ?? ''); setSourceId('')
    setPreparing(true); setError(null)
    createTrendView(repositoryId, { ...(preferred.groupId ? { groupId: preferred.groupId } : {}), grain: 'week' })
      .then(next => { if (alive.current) { setView(next); navigate(repositoryRoute(repositoryId, 'trends', next.viewId), true) } })
      .catch(e => { if (alive.current) setError(e) })
      .finally(() => { if (alive.current) setPreparing(false) })
  }, [viewId, groupsReady, groupsError, groups, currentSyncId, repositoryId, navigate])
  useEffect(() => {
    if (!viewId) { setView(null); return }
    const controller = new AbortController(); setBusy(true); setError(null); setBucket(null); setView(null)
    getTrendView(repositoryId, viewId, controller.signal).then(v => { if (controller.signal.aborted) return; setView(v); setGroupId(v.group.groupId ?? ''); setStart(v.start.slice(0, 10)); setEnd(v.end.slice(0, 10)); setGrain(v.grain); setSourceId(v.mode === 'single' ? v.sourceSyncIds[0] ?? '' : '') }).catch(e => { if (!controller.signal.aborted) setError(e) }).finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [repositoryId, viewId, attempt])
  async function generate() {
    if (lock.current) return
    lock.current = true; setBusy(true); setError(null)
    try {
      const next = await createTrendView(repositoryId, { ...(sourceId ? { sourceSyncId: sourceId } : { groupId }), ...(start ? { start } : {}), ...(end ? { end } : {}), grain })
      setView(next); setBucket(null); setFiltersOpen(false); navigate(repositoryRoute(repositoryId, 'trends', next.viewId))
    } catch (e) { setError(e) } finally { lock.current = false; setBusy(false) }
  }
  const selected = groups.find(g => g.groupId === groupId) ?? (view?.group.groupId === groupId ? view.group : null)
  const modelName = useModelName(view?.group.modelId)
  const conflict = error instanceof ApiError && error.code === 'TREND_SOURCE_CONFLICT'
  const pendingFilters = view && (start !== view.start.slice(0, 10) || end !== view.end.slice(0, 10) || grain !== view.grain || groupId !== (view.group.groupId ?? '') || sourceId !== (view.mode === 'single' ? view.sourceSyncIds[0] ?? '' : ''))
  const sparse = Boolean(view && view.summary.scoredCount != null && view.summary.scoredCount < view.minSample)
  const rateUnavailable = Boolean(view && view.buckets.length > 0 && view.buckets.every(bucket => bucket.highRate == null))
  return <section className="project-trends grid gap-3"><header className="flex flex-wrap items-start justify-between gap-3 border-b border-border-soft pb-3">
    <div className="grid gap-0.5">
      <h2 className="text-base font-semibold text-foreground">风险趋势</h2>
      {view
        ? <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-foreground-3">
          <span>{view.group.branch ?? '未登记分支'}</span><span aria-hidden="true" className="text-foreground-4">·</span>
          <span>{modelName ?? view.group.modelId ?? '未登记模型'}</span><span aria-hidden="true" className="text-foreground-4">·</span>
          <span>{GRAIN_LABELS[view.grain]}</span><span aria-hidden="true" className="text-foreground-4">·</span>
          <span>查询窗口 {view.start.slice(0, 10)} — {view.end.slice(0, 10)}</span><span aria-hidden="true" className="text-foreground-4">·</span>
          <span>{view.sourceSyncIds.length} 次分析</span>
        </p>
        : <p className="text-xs text-foreground-3">按时间查看已评分提交的风险分变化，不是缺陷率。</p>}
    </div>
    {view ? <div className="flex flex-wrap items-center gap-2">
      {view.hasNewSources && !filtersOpen && !pendingFilters ? <Button size="sm" variant='default' onClick={() => void generate()} type="button">生成新的固定视图</Button> : null}
      <Button size="sm" variant="ghost" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(open => !open)} type="button"><SlidersHorizontal aria-hidden="true" size={14}/>{filtersOpen ? '收起筛选' : '统计范围'}</Button>
    </div> : null}
  </header>
    {filtersOpen || (!view && groups.length) ? <><form className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); void generate() }}><div className="grid gap-1"><span className="text-xs text-foreground-3">开始日期</span><DatePicker className="w-40" ariaLabel="趋势开始日期" placeholder="选择日期" value={start} max={end || undefined} onChange={setStart}/></div><div className="grid gap-1"><span className="text-xs text-foreground-3">结束日期（不含）</span><DatePicker className="w-40" ariaLabel="趋势结束日期（不含）" placeholder="选择日期" value={end} min={start || undefined} onChange={setEnd}/></div><label className="grid gap-1"><span className="text-xs text-foreground-3">聚合</span><NativeSelect aria-label="趋势聚合粒度" value={grain} onChange={e => setGrain(e.target.value as TrendView['grain'])}><option value="day">按日</option><option value="week">按周</option><option value="month">按月</option></NativeSelect></label><label className="grid gap-1"><span className="text-xs text-foreground-3">分支与模型</span><NativeSelect aria-label="趋势分析口径" value={groupId} onChange={e => { setGroupId(e.target.value); setSourceId('') }}><option value="">请选择分支与模型</option>{view && view.group.groupId && !groups.some(g => g.groupId === view.group.groupId) ? <option value={view.group.groupId}>原视图：{view.group.branch} / {view.group.modelId}</option> : null}{groups.map(g => <option key={g.groupId ?? g.sourceSyncIds.join(',')} value={g.groupId ?? ''}>{g.branch} / {g.modelId} / 运行 {g.runId?.slice(0, 8) ?? '未登记'} / {g.featureSchemaVersion} / {g.distributionRule}</option>)}</NativeSelect></label><label className="grid gap-1"><span className="text-xs text-foreground-3">来源范围</span><NativeSelect aria-label="趋势来源范围" value={sourceId} onChange={e => setSourceId(e.target.value)}><option value="">合并同口径分析（按 SHA 去重）</option>{selected?.sourceSyncIds.map(id => <option key={id} value={id}>仅单次分析 {id}</option>)}</NativeSelect></label><details className="rounded-sm border border-border-soft"><summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-2">手动指定分析</summary><label className="grid gap-1 p-2.5"><span className="text-xs text-foreground-3">单次固定分析（可选）</span><Input aria-label="单次固定分析标识" value={sourceId} onChange={e => setSourceId(e.target.value.trim())} placeholder="粘贴原 syncId，单独查看旧来源"/></label></details><Button type="submit" variant='default' disabled={busy || preparing || (!groupId && !sourceId) || Boolean(start && end && start >= end)}>{busy ? '正在读取…' : preparing ? '正在准备…' : view ? '生成新的固定视图' : '生成固定趋势'}</Button></form>
    {pendingFilters ? <p className="text-xs text-amber-deep" role="status">筛选尚未应用。图表和数据表仍属于原固定视图；生成新的固定视图后才采用这些条件。</p> : null}
    </> : null}
    {sourceId && selected && !selected.sourceSyncIds.includes(sourceId) ? <p className="text-xs text-amber-deep" role="status">手动指定的分析不在当前口径列表中；生成固定视图时只读取该分析。<Button size="sm" variant="link" onClick={() => setSourceId('')} type="button">清除手动指定</Button></p> : null}
    {groupsError ? <FailureNotice error={groupsError} onRetry={() => setAttempt(v => v + 1)}/> : null}
    {error ? <FailureNotice error={error} onRetry={() => viewId ? setAttempt(v => v + 1) : void generate()}/> : null}
    {conflict ? <div role="alert" className="rounded-sm border border-rose/30 bg-rose-soft p-2.5 text-xs text-rose-deep"><p>同 SHA 的保存观测存在冲突，未自动选另一组或丢弃样本。请在“来源范围”明确选择一次分析后重新生成。</p>{error.details.some(detail => detail.commitId) ? <ul>{error.details.filter(detail => detail.commitId).map(detail => <li key={`${detail.commitId}:${detail.sourceSyncIds?.join(',')}`}><code>{detail.commitId}</code> · 冲突来源 {detail.sourceSyncIds?.join('、')} · 字段 {detail.conflictingFields?.join('、')}</li>)}</ul> : null}</div> : null}
    {busy && !view ? <LoadingNotice label="正在准备固定趋势来源"/> : null}
    {preparing && !view ? <LoadingNotice label="正在按当前口径准备默认固定视图"/> : null}
    {!view && !busy && !preparing && !error && groupsReady && !groupsError && groups.length ? <p className="py-6 text-center text-xs text-foreground-3">暂未生成趋势视图。核对统计范围后可手动生成，地址可用于返回同一份来源。</p> : null}
    {!view && !busy && !preparing && groupsReady && !groupsError && !groups.length ? <section className="grid gap-2 rounded-sm border border-border-soft p-3" aria-label="趋势来源不足">
      <strong className="text-sm font-semibold text-foreground">这个项目还没有可拼接的趋势来源</strong>
      <p className="text-xs leading-body text-foreground-3">只有分支用途且冻结口径完整的成功分析才计入趋势；当前分析结果不受影响，可在「分析结果」继续查看。</p>
      {limitations.length ? <ul className="grid gap-1 text-xs text-foreground-4">{limitations.map((value, index) => <li key={index}>{value}</li>)}</ul> : null}
    </section> : null}
    {view ? <div className="grid gap-3" aria-busy={busy}>
      {view.hasNewSources ? <p className="rounded-sm border border-amber/30 bg-amber-soft p-2.5 text-xs text-amber-deep" role="status"><strong>有新的分支分析来源，当前视图保持不变。</strong></p> : null}
      {sparse ? <p className="rounded-sm border border-amber/30 bg-amber-soft px-3 py-2 text-xs text-amber-deep" role="status">
        已评分提交 {number(view.summary.scoredCount)} 条，少于最小样本 {view.minSample}；以下趋势只能作为个别记录，不足以判断风险升降。
      </p> : null}
      <dl className="grid border-y border-border-soft sm:grid-cols-2 lg:grid-cols-4">
        <div className="grid gap-0.5 border-b border-border-soft px-3 py-2 lg:border-b-0 lg:border-r"><dt className="text-xs text-foreground-3">已分析提交</dt><dd className="text-2xl font-semibold tabular-nums text-foreground">{number(view.summary.commitCount)}</dd><small className="text-[11px] text-foreground-4">按 SHA 去重</small></div>
        <div className="grid gap-0.5 border-b border-border-soft px-3 py-2 lg:border-b-0 lg:border-r"><dt className="text-xs text-foreground-3">平均风险分</dt><dd className="text-2xl font-semibold tabular-nums text-foreground">{score(view.summary.riskMean)}</dd><small className="text-[11px] text-foreground-4">0–1 模型估计</small></div>
        <div className="grid gap-0.5 border-b border-border-soft px-3 py-2 sm:border-b-0 sm:border-r"><dt className="text-xs text-foreground-3">高分提交</dt><dd className="text-2xl font-semibold tabular-nums text-foreground">{number(view.summary.highCount)}</dd><small className="text-[11px] text-foreground-4">已评分 {number(view.summary.scoredCount)} / 未评分 {number(view.summary.unknownCount)}</small></div>
        <div className="grid gap-0.5 px-3 py-2"><dt className="text-xs text-foreground-3">高分占比</dt><dd className="text-2xl font-semibold tabular-nums text-foreground">{percent(view.summary.highRate)}</dd><small className="text-[11px] text-foreground-4">{view.summary.highRate == null ? rateReason(view.summary.rateReason) : '占已评分提交'}</small></div>
      </dl>
      <PartitionCoverage coverage={view.partitionCoverage}/>
      {view.buckets.length ? <p className="text-xs text-foreground-3">{view.buckets.filter(b => (b.scoredCount ?? 0) > 0).length} / {view.buckets.length} 个时间段有已评分提交；其余时间段未覆盖，按未知处理，不画成 0。</p> : null}
      {view.buckets.length ? <div className={rateUnavailable ? 'grid gap-3' : 'grid gap-3 lg:grid-cols-2'}><TrendPlot key={`risk:${view.viewId}`} buckets={view.buckets} kind="risk" coverage={view.partitionCoverage} onBucket={setBucket}/>{rateUnavailable
        ? <section className="rounded-sm border border-border-soft bg-card px-3 py-2" aria-label="高分提交占比不可用">
          <h3 className="text-sm font-semibold text-foreground">{PLOT_TITLES.rate}</h3>
          <p className="mt-1 text-xs text-foreground-3">已评分提交不足 {view.minSample} 条，按样本规则不展示比例；逐周数据仍可查看每个时间段的已评分提交数。</p>
        </section>
        : <TrendPlot key={`rate:${view.viewId}`} buckets={view.buckets} kind="rate" coverage={view.partitionCoverage} onBucket={setBucket}/>}</div> : <p className="py-6 text-center text-xs text-foreground-3">此固定范围没有可展示的时间桶；未推断为零。</p>}
      <details className="rounded-sm border border-border-soft"><summary className="cursor-pointer px-3 py-2 text-sm font-medium text-foreground-2">逐周数据（{view.buckets.length} 行）</summary><div className="overflow-x-auto"><Table className="admin-table w-full border-collapse text-xs [&_th]:border-b [&_th]:border-border-soft [&_th]:px-2 [&_th]:py-1.5 [&_th]:text-left [&_th]:font-medium [&_th]:text-foreground-3 [&_td]:border-b [&_td]:border-border-soft [&_td]:px-2 [&_td]:py-1.5 [&_td]:tabular-nums"><caption className="px-2 py-1.5 text-left text-xs text-foreground-3">趋势等价数据表：风险分为模型估计，高分占比不是缺陷率；分区计数只表示模型训练成员覆盖</caption><TableHeader><TableRow><TableHead scope="col">时间段（结束不含）</TableHead><TableHead scope="col">已分析</TableHead><TableHead scope="col">已评分</TableHead><TableHead scope="col">未评分</TableHead><TableHead scope="col">高分</TableHead><TableHead scope="col">高分占比</TableHead><TableHead scope="col">平均风险分</TableHead><TableHead scope="col">训练分区覆盖</TableHead><TableHead scope="col">覆盖 / 比例说明</TableHead><TableHead scope="col">固定来源下钻</TableHead></TableRow></TableHeader><TableBody>{view.buckets.map(b => <TableRow key={b.start}><TableHead scope="row">{b.start.slice(0, 10)} 至 {b.end.slice(0, 10)}</TableHead><TableCell>{number(b.commitCount)}</TableCell><TableCell>{number(b.scoredCount)}</TableCell><TableCell>{number(b.unknownCount)}</TableCell><TableCell>{number(b.highCount)}</TableCell><TableCell>{percent(b.highRate)}</TableCell><TableCell>{score(b.riskMean)}</TableCell><TableCell>{partitionCountsText(b.partitions)}</TableCell><TableCell>{coverageLabel(b.coverage)}{b.highRate == null ? `；${rateReason(b.rateReason)}` : ''}</TableCell><TableCell><Button type="button" onClick={() => setBucket(b)} variant="outline">查看提交</Button></TableCell></TableRow>)}</TableBody></Table></div></details>
      {bucket ? <TrendDrilldown key={`${view.viewId}:${bucket.start}`} repositoryId={repositoryId} view={view} bucket={bucket} navigate={navigate} onClose={() => setBucket(null)}/> : null}
      <details className="rounded-sm border border-border-soft"><summary className="cursor-pointer px-3 py-2 text-sm font-medium text-foreground-2">数据来源（{view.sourceSyncIds.length} 次分析）</summary><dl className="grid gap-1 border-t border-border-soft p-3 text-sm [&>div]:grid [&>div]:grid-cols-[120px_minmax(0,1fr)] [&>div]:gap-2 [&>div]:border-t [&>div]:border-border-soft [&>div]:py-1.5 [&_dt]:text-xs [&_dt]:text-foreground-3 [&_dd]:m-0 [&_dd]:break-all"><div><dt>分支 / 固定模型</dt><dd>{view.group.branch} / {view.group.modelId ?? '未登记'}</dd></div><div><dt>训练运行</dt><dd>{view.group.runId ?? '未登记'}</dd></div><div><dt>特征 schema / 分档</dt><dd>{view.group.featureSchemaVersion} / {view.group.distributionRule}</dd></div><div><dt>固定视图</dt><dd>{view.viewId}</dd></div><div><dt>视图建立</dt><dd>{displayTime(view.createdAt)}</dd></div></dl><ul className="grid gap-1 border-t border-border-soft p-3">{view.sourceSyncIds.map(id => <li key={id}><Button type="button" variant="link" size="sm" onClick={() => navigate(analysisRoute(repositoryId, id))}>打开原分析 {id}</Button></li>)}</ul></details>
    </div> : null}
    <details className="rounded-sm border border-border-soft [&_p]:px-3 [&_p]:py-1 [&_p]:text-xs [&_p]:leading-body [&_p]:text-foreground-3">
      <summary className="cursor-pointer px-3 py-2 text-sm font-medium text-foreground-2">数据说明</summary>
      <p>仅使用本项目已保存的分支分析。体量与高分提交占比分开呈现，不是实际缺陷率，也不代表完整仓库历史。</p>
      <p>日期留空默认为最近 90 天、按周。统一 UTC+08:00，按提交作者时间分桶，区间左闭右开。不同模型、训练运行、schema 或分档规则不混合。</p>
      {view ? <p>原视图范围 {view.start} 至 {view.end}（不含），时区 {view.timezone}；最小已评分样本 {view.minSample}。采集上限或缺口不能按 0 处理；变基 / 强推后仍仅代表保存观测。</p> : null}
      {limitations.map((v, i) => <p key={i}>{v}</p>)}
      {view?.limitations.map((v, i) => <p key={i}>{v}</p>)}
    </details>
  </section>
}
const PLOT_TITLES = { risk: '平均模型风险分', rate: '高分提交占已评分提交比例' } as const

function PartitionCoverage({ coverage }: { coverage: TrendPartitionCoverage }) {
  if (coverage.status !== 'verified') {
    const title = coverage.status === 'external' ? '外部模型，无本项目切分标签' : '训练分区未知'
    const detail = coverage.reason && coverage.reason !== title
      ? coverage.reason
      : coverage.status === 'external'
        ? '分数来自外部模型，不标注训练、验证或测试成员，也不改变提交排序。'
        : '缺少可核对的模型运行、数据版本或成员谱系，不从日期或模型名称猜测。'
    return <section className="grid gap-2 rounded-sm border border-border-soft p-3" aria-label="训练分区覆盖">
      <strong className="text-sm font-semibold text-foreground">{title}</strong>
      <p className="text-xs leading-body text-foreground-3">{detail}</p>
    </section>
  }
  const rows = [
    ['train', '训练'], ['validation', '验证'], ['test', '测试'],
  ] as const
  return <section className="grid gap-2 rounded-sm border border-border-soft p-3" aria-label="训练分区覆盖">
    <div className="flex flex-wrap items-baseline justify-between gap-2"><strong className="text-sm font-semibold text-foreground">训练分区覆盖</strong><span className="text-xs text-foreground-3">{coverage.preset} · {coverage.timezone}</span></div>
    <ul className="grid gap-1.5 text-xs sm:grid-cols-2">
      {rows.map(([key, label]) => {
        const part = coverage.partitions[key] ?? {}
        return <li key={key} className="grid grid-cols-[10px_minmax(0,1fr)] gap-x-2 text-xs" data-partition={key}><i className="mt-1.5 size-1.5 rounded-full bg-strong" aria-hidden="true"/><span className="font-medium text-foreground-2">{label}</span><small className="col-start-2 text-foreground-3">{typeof part.start === 'string' ? displayTime(part.start) : '开始未知'} — {typeof part.end === 'string' ? displayTime(part.end) : '结束未知'} · {typeof part.records === 'number' ? part.records : '未知'} 条</small></li>
      })}
      <li className="grid grid-cols-[10px_minmax(0,1fr)] gap-x-2 text-xs" data-partition="recent-unseen"><i className="mt-1.5 size-1.5 rounded-full bg-strong" aria-hidden="true"/><span className="font-medium text-foreground-2">近期未训练</span><small className="col-start-2 text-foreground-3">{coverage.recentUnseenFrom ? `${displayTime(coverage.recentUnseenFrom)} 之后` : '未记录训练截止时间'} · 不属于测试分区</small></li>
    </ul>
    <p className="text-xs leading-body text-foreground-3">这些是训练运行的真实成员覆盖，不改变风险分数，也不是新的缺陷概率。边界来自冻结切分策略。</p>
  </section>
}

function plotValue(bucket: TrendBucket, kind: 'risk' | 'rate'): number | null {
  return kind === 'risk' ? bucket.riskMean : bucket.highRate
}

function plotTooltip(bucket: TrendBucket, kind: 'risk' | 'rate'): string {
  const range = `<strong>${escapeHtml(bucket.start.slice(0, 10))} 至 ${escapeHtml(bucket.end.slice(0, 10))}（不含）</strong>`
  const partition = `；训练分区：${escapeHtml(partitionCountsText(bucket.partitions))}`
  if (kind === 'risk') return `${range}<br/>平均风险 ${score(bucket.riskMean)}；${number(bucket.commitCount)} 个已分析提交；已评分 ${number(bucket.scoredCount)} / 未评分 ${number(bucket.unknownCount)}；${escapeHtml(coverageLabel(bucket.coverage))}${partition}`
  const missing = bucket.highRate == null ? `：${escapeHtml(rateReason(bucket.rateReason))}` : ''
  return `${range}<br/>${percent(bucket.highRate)} 高分占比${missing}；已评分 ${number(bucket.scoredCount)} / 未评分 ${number(bucket.unknownCount)}；${escapeHtml(coverageLabel(bucket.coverage))}${partition}`
}

export function trendOption(buckets: TrendBucket[], kind: 'risk' | 'rate', colors: ChartColors, coverage?: TrendPartitionCoverage): ChartOption {
  const values = buckets.map(bucket => plotValue(bucket, kind)).filter((value): value is number => value != null)
  // 固定 0–1 会让常见的小比例挤在底部；仍从 0 起，只把上限收到数据上方的整齐刻度。
  const axisMax = Math.max(0.25, Math.ceil((values.length ? Math.max(...values) : 0) / 0.25) * 0.25)
  // 没有已评分提交的连续区间不画成 0，而是铺一层浅色底并标注，避免被误读成"风险很低"。
  const missing: Array<[number, number]> = []
  let edge: number | null = null
  buckets.forEach((bucket, index) => {
    if (plotValue(bucket, kind) == null) { if (edge == null) edge = index }
    else if (edge != null) { missing.push([edge, index - 1]); edge = null }
  })
  if (edge != null) missing.push([edge, buckets.length - 1])
  const boundaries = coverage?.status === 'verified' ? [
    ...coverage.boundaries.map((boundary, index) => ({
      time: boundary.time.slice(0, 10),
      label: index === 0 ? '验证开始' : '测试开始',
    })),
    ...(coverage.recentUnseenFrom ? [{
      time: coverage.recentUnseenFrom.slice(0, 10), label: '近期未训练开始',
    }] : []),
  ].map(boundary => {
    const index = buckets.findIndex(bucket => boundary.time >= bucket.start.slice(0, 10)
      && boundary.time < bucket.end.slice(0, 10))
    return { ...boundary, index }
  }).filter(boundary => boundary.index >= 0) : []
  return {
    animationDuration: 360,
    grid: { left: 46, right: 18, top: 16, bottom: 30 },
    tooltip: {
      ...chartTooltip(colors),
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params]
        const first = list[0] as { dataIndex?: unknown } | undefined
        const bucket = buckets[typeof first?.dataIndex === 'number' ? first.dataIndex : 0]
        return bucket ? plotTooltip(bucket, kind) : ''
      },
    },
    xAxis: {
      type: 'category', data: buckets.map(bucket => bucket.start.slice(5, 10)), boundaryGap: false,
      axisLine: { lineStyle: { color: colors.axis } }, axisTick: { show: false },
      axisLabel: { color: colors.text, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: 'value', min: 0, max: axisMax, splitNumber: 5,
      axisLabel: { color: colors.text, fontSize: 11, formatter: (value: number) => kind === 'risk' ? value.toFixed(2) : `${Math.round(value * 100)}%` },
      splitLine: { lineStyle: { color: colors.grid, width: 1 } },
      axisLine: { show: false }, axisTick: { show: false },
    },
    series: [{
      name: PLOT_TITLES[kind], type: 'line', data: buckets.map(bucket => plotValue(bucket, kind)),
      connectNulls: false, showSymbol: buckets.length <= 40, symbol: 'circle', symbolSize: 8,
      lineStyle: { width: 2, color: colors.series, cap: 'round', join: 'round' },
      itemStyle: { color: colors.series, borderColor: colors.surface, borderWidth: 2 },
      areaStyle: { color: colors.series, opacity: 0.08 },
      emphasis: { focus: 'series' },
      ...(boundaries.length ? {
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: colors.axis, type: 'dashed' as const, width: 1 },
          label: { color: colors.text, fontSize: 10 },
          data: boundaries.map(boundary => ({
            xAxis: boundary.index,
            name: boundary.label,
            label: { formatter: boundary.label, position: 'insideEndTop' as const },
          })),
        },
      } : {}),
      ...(missing.length ? {
        markArea: {
          silent: true,
          itemStyle: { color: colors.axis, opacity: 0.22 },
          label: { show: true, position: 'insideTop' as const, distance: 6, color: colors.text, fontSize: 11, formatter: kind === 'risk' ? '无已评分提交' : '比例不可用' },
          data: missing.map(([from, to]) => [{ xAxis: from }, { xAxis: to }]),
        },
      } : {}),
    }],
  }
}

function TrendPlot({ buckets, kind, coverage, onBucket }: { buckets: TrendBucket[]; kind: 'risk' | 'rate'; coverage: TrendPartitionCoverage; onBucket: (b: TrendBucket) => void }) {
  const colors = useChartColors()
  const chart = useRef<ECharts | null>(null)
  const [active, setActive] = useState<number | null>(null)
  const data = useRef({ buckets, onBucket })
  useEffect(() => { data.current = { buckets, onBucket } }, [buckets, onBucket])
  const option = useMemo(() => trendOption(buckets, kind, colors, coverage), [buckets, kind, colors, coverage])
  const title = PLOT_TITLES[kind]
  const current = active == null ? null : buckets[active]
  function show(index: number) {
    setActive(index)
    chart.current?.dispatchAction({ type: 'downplay', seriesIndex: 0 })
    chart.current?.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex: index })
    chart.current?.dispatchAction({ type: 'highlight', seriesIndex: 0, dataIndex: index })
  }
  function keys(event: KeyboardEvent<HTMLDivElement>) {
    const at = active ?? buckets.length - 1
    if (event.key === 'ArrowLeft') { event.preventDefault(); show(Math.max(0, at - 1)) }
    else if (event.key === 'ArrowRight') { event.preventDefault(); show(Math.min(buckets.length - 1, at + 1)) }
    else if (event.key === 'Home') { event.preventDefault(); show(0) }
    else if (event.key === 'End') { event.preventDefault(); show(buckets.length - 1) }
    else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (active != null) data.current.onBucket(buckets[active]) }
    else if (event.key === 'Escape') { setActive(null); chart.current?.dispatchAction({ type: 'downplay', seriesIndex: 0 }); chart.current?.dispatchAction({ type: 'hideTip' }) }
  }
  return <figure className="project-trend-figure grid min-w-0 gap-2 rounded-sm border border-border-soft p-3"><figcaption className="grid gap-0.5"><h3 className="text-sm font-semibold text-foreground">{title}</h3><p className="text-xs text-foreground-3">{kind === 'risk' ? '单轴折线图；按已评分提交取平均，空白表示该时间段没有已评分提交' : '单轴折线图；样本不足或无评分时断开，不画成 0'}</p></figcaption>
    <div className="trend-plot min-w-0 outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" tabIndex={0} role="group" aria-label={`${title}折线图，共 ${buckets.length} 个时间段；左右方向键选择时间段，回车查看提交`} onKeyDown={keys} onFocus={() => { if (active === null) show(buckets.length - 1) }} onBlur={() => { setActive(null); chart.current?.dispatchAction({ type: 'hideTip' }) }}>
      <EChartCanvas option={option} height={240} label={`${title}折线图`} onChart={instance => {
        chart.current = instance
        instance.on('click', params => {
          const index = Number(params.dataIndex)
          const latest = data.current
          if (Number.isInteger(index) && latest.buckets[index]) { setActive(index); latest.onBucket(latest.buckets[index]) }
        })
      }}/>
    </div>
    <div className="trend-tooltip grid min-h-10 gap-0.5 rounded-sm bg-soft px-2.5 py-1.5 text-xs text-foreground-3" role="status" aria-live="polite">{current ? <><strong className="text-foreground-2">{current.start.slice(0, 10)} 至 {current.end.slice(0, 10)}（不含）</strong><span>{kind === 'risk' ? `平均风险 ${score(current.riskMean)}；${number(current.commitCount)} 个已分析提交；已评分 ${number(current.scoredCount)} / 未评分 ${number(current.unknownCount)}；${coverageLabel(current.coverage)}` : `${percent(current.highRate)} 高分占比${current.highRate == null ? '：' + rateReason(current.rateReason) : ''}；已评分 ${number(current.scoredCount)} / 未评分 ${number(current.unknownCount)}；${coverageLabel(current.coverage)}`}</span></> : <span>悬停、聚焦或触碰曲线查看详情；聚焦后用左右方向键选择时间段、回车下钻，等价数据表提供所有数值和提交入口。</span>}</div>
  </figure>
}
function TrendDrilldown({ repositoryId, view, bucket, navigate, onClose }: { repositoryId: string; view: TrendView; bucket: TrendBucket; navigate: (r: Route) => void; onClose: () => void }) {
  const [items, setItems] = useState<TrendCommit[]>([]), [offset, setOffset] = useState(0), [total, setTotal] = useState(0), [busy, setBusy] = useState(true), [error, setError] = useState<unknown>(null), [attempt, setAttempt] = useState(0)
  useEffect(() => { const controller = new AbortController(); setBusy(true); setError(null); trendCommits(repositoryId, view, bucket, offset, controller.signal).then(p => { if (!controller.signal.aborted) { setItems(p.commits); setTotal(p.total) } }).catch(e => { if (!controller.signal.aborted) setError(e) }).finally(() => { if (!controller.signal.aborted) setBusy(false) }); return () => controller.abort() }, [repositoryId, view, bucket, offset, attempt])
  return <section className="trend-drilldown grid gap-2 rounded-sm border border-border-soft p-3" aria-label="趋势固定来源提交"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold text-foreground">{bucket.start.slice(0, 10)} 至 {bucket.end.slice(0, 10)} 的提交</h3><Button type="button" onClick={onClose} variant="outline">关闭提交下钻</Button></div>{error ? <FailureNotice error={error} onRetry={() => setAttempt(v => v + 1)}/> : busy ? <LoadingNotice label="读取固定视图提交"/> : <><p>共 {total} 条；打开结果保持每条提交的原 sourceSyncId。分区标签只来自固定模型运行的成员谱系。</p><ul className="grid gap-1">{items.map(c => <li key={c.commitId}><Button type="button" variant="link" size="sm" className="text-left" onClick={() => navigate(analysisRoute(repositoryId, c.sourceSyncId, { commitId: c.commitId }))}><code className="font-mono">{c.commitId.slice(0, 12)}</code>{c.subject ?? '无标题'}· {COMMIT_PARTITION_LABELS[c.partition]}· {c.risk == null ? '未评分' : c.risk.toFixed(4)}</Button></li>)}</ul></>}<nav className="flex flex-wrap items-center justify-between gap-2 text-xs text-foreground-3" aria-label="趋势提交分页"><Button disabled={busy || !offset} onClick={() => setOffset(v => v - 50)} variant="outline" type="button">上一页</Button><span>第 {offset / 50 + 1} 页</span><Button disabled={busy || offset + 50 >= total} onClick={() => setOffset(v => v + 50)} variant="outline" type="button">下一页</Button></nav></section>
}

