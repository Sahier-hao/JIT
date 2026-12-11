import { AlertTriangle, ChevronLeft, ChevronRight, ListChecks, RefreshCw, ShieldCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { FailureNotice, LoadingNotice } from '@/components/shared/Feedback'
import {
  fetchDatasetSzz, fetchProjectDatasetSzz, rangeText, type SzzDefectItem, type SzzDefectTypes,
  type SzzEvidence, type SzzFlow, type SzzFlowStep, type SzzMethod, type SzzSignal,
} from '@/features/datasets/szzFlowClient'

const METHOD_TONE = 'bg-accent-soft text-accent'
const STATE_CLASS: Record<SzzFlowStep['state'], string> = {
  observed: 'border-teal/30 bg-teal-soft text-teal-deep',
  empty: 'border-amber/30 bg-amber-soft text-amber-deep',
  truncated: 'border-rose/30 bg-rose-soft text-rose-deep',
  missing: 'border-border-soft bg-soft text-foreground-3',
}
const SOURCE_LABELS: Record<string, string> = {
  issue: 'issue 类型确认',
  issueRef: 'issue/PR 引用',
  keyword: '关键词',
}
const TYPE_SIGNAL_LABELS: Record<string, string> = {
  'issue-label': 'issue 标签',
  'issue-title': 'issue 标题',
  'commit-message': '提交说明',
}
const CONFIDENCE_LABELS: Record<string, string> = {
  high: '高', medium: '中', low: '低', none: '无',
}

function stamp(value: string | null | undefined): string {
  return value ? value.slice(0, 10) : '—'
}
function short(value: string | null | undefined, length = 10): string {
  return value ? value.slice(0, length) : '—'
}
function num(stats: Record<string, unknown>, key: string): number {
  const value = stats[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : 0
}
function windowText(flow: SzzFlow): string {
  const sample = flow.windows.sampleWindow
  if (!sample) return '未记录样本窗'
  if (!sample.since && !sample.until) return '未限定（按仓库历史）'
  const start = sample.since ? stamp(sample.since) : sample.startEpoch ? new Date(sample.startEpoch * 1000).toISOString().slice(0, 10) : '?'
  const end = sample.until ? stamp(sample.until) : sample.endEpoch ? new Date(sample.endEpoch * 1000).toISOString().slice(0, 10) : '?'
  return `${start} — ${end}`
}

function Stat({ label, value, tone = 'text-foreground' }: { label: string; value: string | number; tone?: string }) {
  return <div className="grid gap-0.5 rounded-lg border border-border-soft bg-card px-3 py-2.5">
    <span className="text-[11px] text-foreground-4">{label}</span>
    <strong className={`text-lg font-semibold tabular-nums ${tone}`}>{value}</strong>
  </div>
}

function StepRow({ step, index }: { step: SzzFlowStep; index: number }) {
  return <li className="grid grid-cols-[auto_minmax(0,1fr)] gap-3">
    <div className="flex flex-col items-center">
      <span className={`grid size-7 shrink-0 place-items-center rounded-full border text-[11px] font-semibold tabular-nums ${STATE_CLASS[step.state]}`}>{index + 1}</span>
    </div>
    <div className="grid min-w-0 gap-1 pb-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="text-sm font-medium text-foreground">{step.title}</h4>
        <span className="text-xs tabular-nums text-foreground-3">{step.value == null ? '未记录' : `${step.value}${step.unit ?? ''}`}</span>
      </div>
      <p className="text-xs leading-5 text-foreground-3">{step.detail}</p>
    </div>
  </li>
}

function MethodCard({ method, current }: { method: SzzMethod; current: boolean }) {
  return <article className={`grid content-start gap-2 rounded-lg border p-3 ${current ? 'border-accent/35 bg-accent-soft/30' : 'border-border-soft bg-card'}`}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-sm font-semibold text-foreground">{method.title}</h4>
      <span className={`rounded-sm px-1.5 py-0.5 text-[11px] ${current ? METHOD_TONE : 'bg-soft text-foreground-3'}`}>{current ? '本次运行' : method.rule}</span>
    </div>
    <p className="text-xs leading-5 text-foreground-3">{method.summary}</p>
    <ol className="grid gap-1 text-[11px] leading-5 text-foreground-2">
      {method.steps.map((step, index) => <li key={step} className="flex gap-1.5"><span className="tabular-nums text-foreground-4">{index + 1}.</span><span>{step}</span></li>)}
    </ol>
    <div className="border-t border-border-soft pt-2">
      <p className="text-[11px] font-medium text-foreground-3">与其他方法的差异</p>
      <ul className="mt-1 grid gap-1 text-[11px] leading-5 text-foreground-3">
        {method.differences.map(item => <li key={item}>· {item}</li>)}
      </ul>
    </div>
  </article>
}

function EvidenceRow({ item, taxonomy }: { item: SzzEvidence; taxonomy: { key: string; label: string }[] }) {
  const type = item.defectTypePrimary
    ? taxonomy.find(entry => entry.key === item.defectTypePrimary)?.label ?? item.defectTypePrimary
    : null
  return <tr className="border-t border-border-soft align-top">
    <td className="px-3 py-2"><code className="font-mono text-[11px]" title={item.introducedCommit ?? undefined}>{short(item.introducedCommit)}</code></td>
    <td className="px-3 py-2"><code className="font-mono text-[11px]" title={item.fixCommit ?? undefined}>{short(item.fixCommit)}</code></td>
    <td className="px-3 py-2 text-xs [overflow-wrap:anywhere]">{item.path ?? '—'}{item.oldPath ? <span className="block text-[11px] text-foreground-4">旧路径 {item.oldPath}</span> : null}</td>
    <td className="px-3 py-2 text-xs tabular-nums">{rangeText(item.lineRanges)}</td>
    <td className="px-3 py-2 text-xs tabular-nums text-foreground-3">{rangeText(item.parentRanges)}</td>
    <td className="px-3 py-2 text-xs">{type ?? '未记录'}{type ? <span className="block text-[11px] text-foreground-4">置信 {CONFIDENCE_LABELS[item.defectTypeConfidence ?? ''] ?? item.defectTypeConfidence ?? '未记录'}</span> : null}</td>
    <td className="px-3 py-2 text-xs">{SOURCE_LABELS[item.fixSource ?? ''] ?? item.fixSource ?? '未记录'}{item.issueRefs.length ? <span className="block text-[11px] text-foreground-4">#{item.issueRefs.join('、#')}</span> : null}</td>
  </tr>
}

function SignalRow({ item }: { item: SzzSignal }) {
  return <li className="grid gap-1 border-t border-border-soft py-2 text-xs first:border-t-0">
    <div className="flex flex-wrap items-center gap-2">
      <code className="font-mono text-[11px]" title={item.fixCommit ?? undefined}>{short(item.fixCommit)}</code>
      <span className="rounded-sm bg-soft px-1.5 py-0.5 text-[11px] text-foreground-3">{SOURCE_LABELS[item.source ?? ''] ?? item.source ?? '未记录'}</span>
      {item.metadataStatus === 'missing' ? <span className="rounded-sm bg-amber-soft px-1.5 py-0.5 text-[11px] text-amber-deep">元数据缺失</span> : null}
    </div>
    {item.issues.length ? <ul className="grid gap-0.5 text-[11px] text-foreground-3">{item.issues.map(issue => <li key={`${issue.number}-${issue.title}`}>
      {issue.kind ?? 'issue'} #{issue.number ?? '—'} · {issue.title ?? '未提供标题'}{issue.labels.length ? ` · ${issue.labels.join('、')}` : ''}
    </li>)}</ul> : <p className="text-[11px] text-foreground-4">没有可用的 issue/PR 快照。</p>}
  </li>
}

function typeLabel(data: SzzDefectTypes, key: string | null): string {
  return data.taxonomy.find(item => item.key === key)?.label ?? key ?? '未分类'
}

function DefectItemCard({ item, data }: { item: SzzDefectItem; data: SzzDefectTypes }) {
  const signals = item.signals.slice(0, 6)
  return <li className="grid gap-1.5 rounded-lg border border-border-soft bg-card px-3 py-2.5">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <code className="font-mono text-[11px]" title={item.fixCommit ?? undefined}>{short(item.fixCommit)}</code>
      <span className="text-xs text-foreground-2">{typeLabel(data, item.primary)} · 置信 {CONFIDENCE_LABELS[item.confidence] ?? item.confidence}</span>
    </div>
    <p className="text-xs leading-5 text-foreground [overflow-wrap:anywhere]">{item.subject ?? '未记录标题'}</p>
    {item.types.length > 1 ? <p className="text-[11px] text-foreground-4">全部命中：{item.types.map(key => typeLabel(data, key)).join('、')}</p> : null}
    {signals.length ? <ul className="grid gap-0.5 text-[11px] leading-5 text-foreground-3">
      {signals.map((signal, index) => <li key={`${signal.type}-${signal.word}-${index}`}>
        {TYPE_SIGNAL_LABELS[signal.source ?? ''] ?? signal.source ?? '未记录'}
        {signal.word ? ` · ${signal.word}` : ''}
        {signal.issue != null ? ` · #${signal.issue}` : ''}
      </li>)}
      {item.signals.length > signals.length ? <li className="text-foreground-4">另有 {item.signals.length - signals.length} 条命中</li> : null}
    </ul> : <p className="text-[11px] text-foreground-4">{item.primary === 'unclassified' ? '没有命中任何类型关键词' : '未记录命中词'}</p>}
  </li>
}

function DefectTypeSection({ data, selected, onSelect, onPage }: {
  data: SzzDefectTypes
  selected: string | null
  onSelect: (key: string | null) => void
  onPage: (offset: number) => void
}) {
  if (!data.available) return <div className="grid gap-2 rounded-lg border border-border-soft bg-card p-3">
    <h3 className="text-xs font-medium text-foreground-2">缺陷类型</h3>
    <p className="text-xs leading-5 text-foreground-3">{data.reason?.message ?? '这个版本没有缺陷类型记录。'}</p>
  </div>
  const pages = Math.max(1, Math.ceil(data.items.total / data.items.limit))
  return <section className="grid gap-3" aria-label="缺陷类型分布">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="text-xs font-medium text-foreground-2">缺陷类型</h3>
      <span className="text-[11px] text-foreground-4">
        {data.rule} · {data.source === 'csv' ? '记录' : '修复提交'} {data.total} · 已分类 {data.classified} · 未分类 {data.unclassified}
        {data.source === 'csv' ? ' · 来自 CSV 列' : ''}
      </span>
    </div>
    <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-5">
      <button type="button" onClick={() => onSelect(null)}
        className={`rounded-lg border px-2.5 py-2 text-left text-xs ${selected === null ? 'border-accent/40 bg-accent-soft/40 text-accent' : 'border-border-soft bg-card text-foreground-2'}`}>
        <span className="block text-[11px] text-foreground-4">全部类型</span>
        <strong className="font-semibold tabular-nums">{data.total}</strong>
      </button>
      {data.taxonomy.map(item => <button type="button" key={item.key} onClick={() => onSelect(item.key)}
        className={`rounded-lg border px-2.5 py-2 text-left text-xs ${selected === item.key ? 'border-accent/40 bg-accent-soft/40 text-accent' : 'border-border-soft bg-card text-foreground-2'}`}>
        <span className="block text-[11px] text-foreground-4">{item.label}</span>
        <strong className="font-semibold tabular-nums">{data.counts[item.key] ?? 0}</strong>
      </button>)}
    </div>
    {data.source !== 'csv' ? <>
      <ul className="grid gap-2" aria-label="修复提交类型记录">
        {data.items.items.map(item => <DefectItemCard key={item.fixCommit ?? `${item.subject}-${item.fixTime}`} item={item} data={data}/>)}
      </ul>
      {!data.items.items.length ? <p className="rounded-lg bg-sunken px-3 py-2 text-xs text-foreground-3">这个类型没有已保存的修复提交记录。</p> : null}
      {data.items.total > data.items.limit ? <nav className="flex flex-wrap items-center justify-between gap-2 text-xs text-foreground-3" aria-label="缺陷类型分页">
        <span>第 {data.items.offset / data.items.limit + 1} / {pages} 页</span>
        <div className="flex gap-2">
          <Button type="button" size="sm" variant="outline" disabled={data.items.offset === 0} onClick={() => onPage(Math.max(0, data.items.offset - data.items.limit))}><ChevronLeft aria-hidden="true"/>上一页</Button>
          <Button type="button" size="sm" variant="outline" disabled={data.items.offset + data.items.limit >= data.items.total} onClick={() => onPage(data.items.offset + data.items.limit)}>下一页<ChevronRight aria-hidden="true"/></Button>
        </div>
      </nav> : null}
    </> : null}
  </section>
}

export function SzzFlowPanel({ version, repositoryId, syncId }: {
  version: string
  repositoryId?: string
  syncId?: string
}) {
  const [flow, setFlow] = useState<SzzFlow | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [revision, setRevision] = useState(0)
  const [offset, setOffset] = useState(0)
  const [defectType, setDefectType] = useState<string | null>(null)
  const [typeOffset, setTypeOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const limit = 10
  const typeLimit = 20
  useEffect(() => { setOffset(0); setDefectType(null); setTypeOffset(0) }, [version])
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    const request = repositoryId && syncId
      ? fetchProjectDatasetSzz(repositoryId, syncId, offset, limit, controller.signal, defectType, typeOffset, typeLimit)
      : fetchDatasetSzz(version, offset, limit, controller.signal, defectType, typeOffset, typeLimit)
    request
      .then(value => { if (!controller.signal.aborted) setFlow(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(failure) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [version, repositoryId, syncId, offset, limit, typeLimit, defectType, typeOffset, revision])
  if (error) return <section className="grid gap-3 rounded-xl border border-border-soft bg-card p-4 shadow-sm" aria-label="SZZ 标签流程">
    <h2 className="text-sm font-semibold text-foreground">SZZ 标签流程</h2>
    <FailureNotice error={error} onRetry={() => setRevision(value => value + 1)}/>
  </section>
  if (flow === null) return <section className="grid gap-3 rounded-xl border border-border-soft bg-card p-4 shadow-sm" aria-label="SZZ 标签流程">
    <h2 className="text-sm font-semibold text-foreground">SZZ 标签流程</h2>
    <LoadingNotice label="正在读取 SZZ 流程与证据"/>
  </section>
  const method = flow.flow.current
  const pages = Math.max(1, Math.ceil(flow.evidence.total / limit))
  return <section className="grid min-w-0 gap-4 rounded-xl border border-border-soft bg-card p-4 shadow-sm sm:p-5" aria-label="SZZ 标签流程">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground"><ListChecks aria-hidden="true" className="text-accent" size={16}/>SZZ 标签流程</h2>
        <p className="mt-1 text-xs leading-5 text-foreground-3">{method ? method.summary : flow.reason?.message ?? '这个版本没有可还原的 SZZ 运行记录。'}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {flow.rule ? <span className="rounded-sm bg-accent-soft px-2 py-1 font-mono text-[11px] text-accent">{flow.rule}</span> : null}
        <Button type="button" size="sm" variant="ghost" disabled={loading} onClick={() => setRevision(value => value + 1)}><RefreshCw aria-hidden="true"/>刷新</Button>
      </div>
    </header>

    {flow.reason ? <div className="flex items-start gap-2 rounded-lg border border-amber/20 bg-amber-soft px-3 py-2 text-xs leading-5 text-amber-deep" role="status">
      <AlertTriangle aria-hidden="true" className="mt-0.5 shrink-0" size={14}/>
      <span>{flow.reason.message}</span>
    </div> : null}

    {flow.available ? <>
      <dl className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
        <div><dt className="text-foreground-4">固定 revision</dt><dd className="mt-0.5 font-mono text-[11px] text-foreground-2" title={flow.windows.revision ?? undefined}>{short(flow.windows.revision, 12)}</dd></div>
        <div><dt className="text-foreground-4">样本窗</dt><dd className="mt-0.5 text-foreground-2">{windowText(flow)}</dd></div>
        <div><dt className="text-foreground-4">观察截止</dt><dd className="mt-0.5 text-foreground-2">{stamp(flow.windows.observedThroughIso)}</dd></div>
        <div><dt className="text-foreground-4">成熟期</dt><dd className="mt-0.5 text-foreground-2">{flow.windows.maturityDays == null ? '未记录' : `${flow.windows.maturityDays} 天`}</dd></div>
      </dl>

      <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label="修复提交" value={num(flow.stats, 'fixCommits')}/>
        <Stat label="正例提交" value={flow.labelCounts.positive ?? 0} tone="text-teal-deep"/>
        <Stat label="证据对" value={num(flow.stats, 'evidencePairs')}/>
        <Stat label="未解析区间" value={num(flow.stats, 'unresolvedRanges')} tone={num(flow.stats, 'unresolvedRanges') ? 'text-rose-deep' : 'text-foreground'}/>
        <Stat label="窗口外证据" value={num(flow.stats, 'outsideWindow')} tone={num(flow.stats, 'outsideWindow') ? 'text-amber-deep' : 'text-foreground'}/>
        <Stat label="预算截断" value={flow.stats.truncated === true ? '是' : '否'} tone={flow.stats.truncated === true ? 'text-rose-deep' : 'text-foreground'}/>
      </div>

      <ol className="grid gap-0 rounded-lg border border-border-soft bg-sunken/40 p-3" aria-label="SZZ 流程步骤">
        {flow.flow.steps.map((step, index) => <StepRow key={step.id} step={step} index={index}/>)}
      </ol>

      {flow.gaps.length ? <div className="grid gap-2">
        <h3 className="text-xs font-medium text-foreground-2">缺失与截断</h3>
        <ul className="grid gap-2">
          {flow.gaps.map(gap => <li key={gap.code} className="flex items-start gap-2 rounded-lg border border-border-soft bg-card px-3 py-2 text-xs leading-5">
            <AlertTriangle aria-hidden="true" className="mt-0.5 shrink-0 text-amber-deep" size={13}/>
            <span><strong className="font-medium text-foreground-2">{gap.label}{gap.count != null ? ` · ${gap.count}` : ''}</strong><span className="block text-foreground-3">{gap.message}</span></span>
          </li>)}
        </ul>
      </div> : null}

      <div className="grid gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-xs font-medium text-foreground-2">引入与修复证据</h3>
          <span className="text-[11px] text-foreground-4">共 {flow.evidence.total} 条{flow.evidence.source === 'file' ? ' · 已校验证据文件' : ''}</span>
        </div>
        {flow.evidence.items.length ? <div className="overflow-x-auto rounded-lg border border-border-soft">
          <table className="w-full min-w-[640px] text-left">
            <thead className="bg-sunken text-[11px] text-foreground-3"><tr>
              <th className="px-3 py-2 font-medium">引入提交</th><th className="px-3 py-2 font-medium">修复提交</th>
              <th className="px-3 py-2 font-medium">文件</th><th className="px-3 py-2 font-medium">引入行区间</th>
              <th className="px-3 py-2 font-medium">修复侧行区间</th><th className="px-3 py-2 font-medium">缺陷类型</th>
              <th className="px-3 py-2 font-medium">修复来源</th>
            </tr></thead>
            <tbody>{flow.evidence.items.map((item, index) => <EvidenceRow key={`${item.fixCommit}-${item.path}-${index}`} item={item} taxonomy={flow.defectTypes.taxonomy}/>)}</tbody>
          </table>
        </div> : <p className="rounded-lg bg-sunken px-3 py-2 text-xs text-foreground-3">这次运行没有可展示的引入提交证据；不会用推断补齐。</p>}
        {flow.evidence.total > limit ? <nav className="flex flex-wrap items-center justify-between gap-2 text-xs text-foreground-3" aria-label="SZZ 证据分页">
          <span>第 {offset / limit + 1} / {pages} 页</span>
          <div className="flex gap-2">
            <Button type="button" size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(value => Math.max(0, value - limit))}><ChevronLeft aria-hidden="true"/>上一页</Button>
            <Button type="button" size="sm" variant="outline" disabled={offset + limit >= flow.evidence.total} onClick={() => setOffset(value => value + limit)}>下一页<ChevronRight aria-hidden="true"/></Button>
          </div>
        </nav> : null}
      </div>

      {flow.signals.items.length ? <details className="rounded-lg border border-border-soft bg-card px-3 py-2">
        <summary className="cursor-pointer text-xs font-medium text-foreground-2">修复信号与 issue 元数据（{flow.signals.total}）</summary>
        <ul className="mt-1">{flow.signals.items.map((item, index) => <SignalRow key={`${item.fixCommit}-${index}`} item={item}/>)}</ul>
      </details> : null}
    </> : null}

    <div className="border-t border-border-soft pt-3">
      <DefectTypeSection data={flow.defectTypes} selected={defectType}
        onSelect={key => { setDefectType(key); setTypeOffset(0) }}
        onPage={setTypeOffset}/>
    </div>

    <div className="grid gap-2 border-t border-border-soft pt-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs font-medium text-foreground-2">方法口径对照</h3>
        <span className="text-[11px] text-foreground-4">{flow.comparisons.length ? '同来源、同 revision、同样本窗的运行' : '只有一种运行记录；以下只比较流程差异'}</span>
      </div>
      <div className="grid gap-2 md:grid-cols-3">
        {flow.flow.methods.map(item => <MethodCard key={item.mode} method={item} current={item.mode === flow.mode}/>)}
      </div>
      {flow.comparisons.length ? <div className="overflow-x-auto rounded-lg border border-border-soft">
        <table className="w-full min-w-[620px] text-left text-xs">
          <thead className="bg-sunken text-[11px] text-foreground-3"><tr>
            <th className="px-3 py-2 font-medium">运行</th><th className="px-3 py-2 font-medium">规则</th>
            <th className="px-3 py-2 font-medium text-right">修复提交</th><th className="px-3 py-2 font-medium text-right">正例</th>
            <th className="px-3 py-2 font-medium text-right">证据对</th><th className="px-3 py-2 font-medium text-right">未解析</th>
            <th className="px-3 py-2 font-medium">截断</th>
          </tr></thead>
          <tbody>{flow.comparisons.map(item => <tr key={item.version} className="border-t border-border-soft">
            <td className="px-3 py-2"><code className="font-mono text-[11px]">{short(item.version, 24)}</code>{item.mode === flow.mode ? <span className={`ml-2 rounded-sm px-1.5 py-0.5 text-[11px] ${METHOD_TONE}`}>本次</span> : null}</td>
            <td className="px-3 py-2 font-mono text-[11px]">{item.rule}</td>
            <td className="px-3 py-2 text-right tabular-nums">{item.stats.fixCommits}</td>
            <td className="px-3 py-2 text-right tabular-nums">{item.labelCounts.positive ?? 0}</td>
            <td className="px-3 py-2 text-right tabular-nums">{item.stats.evidencePairs}</td>
            <td className="px-3 py-2 text-right tabular-nums">{item.stats.unresolvedRanges}</td>
            <td className="px-3 py-2">{item.stats.truncated ? '是' : '否'}</td>
          </tr>)}</tbody>
        </table>
      </div> : null}
    </div>

    <p className="flex items-start gap-2 rounded-lg bg-sunken px-3 py-2 text-[11px] leading-5 text-foreground-3">
      <ShieldCheck aria-hidden="true" className="mt-0.5 shrink-0" size={13}/>
      标签来自历史修复回溯，未命中不等于已证实无缺陷；证据只读展示，不重新运行 SZZ。{flow.mode === 'simple' ? ' 简化 SZZ 只提供文件级证据，没有行号。' : ''}
    </p>
  </section>
}
