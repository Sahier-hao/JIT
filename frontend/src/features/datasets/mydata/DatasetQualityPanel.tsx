import { useEffect, useState } from 'react'
import {
  AlertTriangle, CheckCircle2, ChevronDown, CircleHelp, ExternalLink, LoaderCircle, RefreshCw,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { ApiError } from '@/lib/apiContract'
import type { CurationRule } from '@/features/datasets/curationContract'
import type {
  QualityCheck, QualityDimension, QualityReport, QualityStatus,
} from '@/features/datasets/qualityContract'
import { userDatasetQualityReport } from '@/features/account/userClient'
import { fetchAdminDatasetQuality } from '@/features/admin/adminContracts/datasets'

const STATUS_META: Record<QualityStatus, { label: string; icon: LucideIcon; chip: string; iconClass: string }> = {
  pass: { label: '通过', icon: CheckCircle2, chip: 'bg-teal-soft text-teal-deep', iconClass: 'text-teal-deep' },
  attention: { label: '注意', icon: AlertTriangle, chip: 'bg-amber-soft text-amber-deep', iconClass: 'text-amber-deep' },
  problem: { label: '问题', icon: AlertTriangle, chip: 'bg-rose-soft text-rose-deep', iconClass: 'text-rose-deep' },
  not_recorded: { label: '未记录', icon: CircleHelp, chip: 'bg-soft text-foreground-3', iconClass: 'text-foreground-3' },
}
const STATUS_ORDER: Record<QualityStatus, number> = {
  problem: 0, attention: 1, pass: 2, not_recorded: 3,
}

export function qualityStatusLabel(status: QualityStatus): string {
  return STATUS_META[status].label
}

function percent(value: number | null): string | null {
  return value == null ? null : `${(value * 100).toFixed(1)}%`
}

function metricText(check: QualityCheck): string {
  if (check.status === 'not_recorded') return '未记录'
  if (check.ratio == null || check.total == null) return '—'
  return `${check.hits ?? 0} / ${check.total} · ${percent(check.ratio)}`
}

function thresholdText(check: QualityCheck): string | null {
  const thresholds = check.thresholds
  if (!thresholds) return null
  const pass = percent(thresholds.passAt)
  const attention = percent(thresholds.attentionAt)
  if (thresholds.attentionAt <= thresholds.passAt) return `通过 ${pass}；超出即为问题`
  return `通过 ≤ ${pass}；注意 ≤ ${attention}；更高为问题`
}

function StatusChip({ status }: { status: QualityStatus }) {
  const meta = STATUS_META[status]
  const Icon = meta.icon
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${meta.chip}`}>
    <Icon aria-hidden="true" size={12}/>{meta.label}
  </span>
}

function CheckRow({ check, comparison, onClean }: {
  check: QualityCheck
  comparison?: { deltaHits: number | null; sourceStatus: QualityStatus | null }
  onClean?: (rules: CurationRule[]) => void
}) {
  const meta = STATUS_META[check.status]
  const Icon = meta.icon
  const threshold = thresholdText(check)
  const delta = comparison?.deltaHits
  return <details className="group border-t border-border-soft first:border-t-0">
    <summary className="flex cursor-pointer list-none items-start gap-2.5 px-4 py-2.5 marker:content-none hover:bg-sunken/50">
      <Icon aria-hidden="true" className={`mt-0.5 shrink-0 ${meta.iconClass}`} size={14}/>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className="text-sm text-foreground">{check.title}</span>
          {check.status === 'not_recorded' ? <span className="text-[11px] text-foreground-3">未记录</span> : null}
        </span>
        <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-foreground-3">
          <span className="tabular-nums">{metricText(check)}</span>
          {delta != null && delta !== 0 ? <span className={delta > 0 ? 'text-rose-deep' : 'text-teal-deep'}>
            较来源 {delta > 0 ? '+' : ''}{delta}
          </span> : null}
          {comparison?.sourceStatus && comparison.sourceStatus !== check.status
            ? <span>来源 {STATUS_META[comparison.sourceStatus].label}</span> : null}
        </span>
      </span>
      <ChevronDown aria-hidden="true" className="mt-0.5 shrink-0 text-foreground-4 group-open:rotate-180" size={14}/>
    </summary>
    <div className="grid gap-2 px-4 pb-3 pl-[2.35rem] text-xs leading-relaxed text-foreground-2">
      <p>{check.description}</p>
      {threshold ? <p className="text-foreground-3">阈值：{threshold}</p> : null}
      {check.note ? <p className="text-foreground-3">{check.note}</p> : null}
      {check.examples.length ? <ul className="grid gap-1">
        {check.examples.map(item => <li key={`${check.id}-${item.commitId}`} className="flex min-w-0 flex-wrap items-baseline gap-x-2">
          <code className="shrink-0 rounded bg-soft px-1.5 py-0.5 font-mono text-[11px] text-foreground-2" title={item.commitId}>
            {item.commitId.length > 12 ? item.commitId.slice(0, 12) : item.commitId}
          </code>
          <span className="min-w-0 text-foreground-3 [overflow-wrap:anywhere]">{item.detail}</span>
        </li>)}
      </ul> : null}
      {check.references.length ? <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-foreground-3">
        <span>来源</span>
        {check.references.map(reference => reference.url
          ? <a key={reference.title} className="inline-flex items-center gap-1 text-accent hover:underline"
              href={reference.url} target="_blank" rel="noreferrer">{reference.title}
              <ExternalLink aria-hidden="true" size={11}/></a>
          : <span key={reference.title}>{reference.title}</span>)}
      </p> : null}
      {onClean && check.cleaningRules?.length
        ? <div><Button type="button" size="sm" variant="outline"
            onClick={() => onClean(check.cleaningRules ?? [])}>用此规则预览清洗</Button></div>
        : null}
    </div>
  </details>
}

function DimensionCard({ dimension, comparison, onClean }: {
  dimension: QualityDimension
  comparison: QualityCheckComparisonMap
  onClean?: (rules: CurationRule[]) => void
}) {
  const [showPassed, setShowPassed] = useState(false)
  const open = dimension.checks
    .filter(check => check.status === 'problem' || check.status === 'attention')
    .sort((left, right) => STATUS_ORDER[left.status] - STATUS_ORDER[right.status])
  const passed = dimension.checks.filter(check => check.status === 'pass')
  const missing = dimension.checks.filter(check => check.status === 'not_recorded')
  return <article className="min-w-0 overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm">
    <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border-soft px-4 py-3">
      <h3 className="text-sm font-semibold text-foreground">{dimension.title}</h3>
      <div className="flex items-center gap-2 text-[11px] text-foreground-3">
        <span className="tabular-nums">问题 {dimension.summary.problem} · 注意 {dimension.summary.attention} · 通过 {dimension.summary.pass}</span>
        <StatusChip status={dimension.status}/>
      </div>
    </header>
    <div>
      {open.length ? open.map(check => <CheckRow key={check.id} check={check}
        comparison={comparison[check.id]} onClean={onClean}/>)
        : <p className="px-4 py-3 text-xs text-teal-deep">未发现需要注意的检查项</p>}
      {missing.length ? <div className="border-t border-border-soft px-4 py-2.5">
        <p className="text-[11px] text-foreground-3">未记录：{missing.map(check => check.title).join('、')}</p>
      </div> : null}
      {passed.length ? <div className="border-t border-border-soft px-4 py-2">
        <button type="button" className="text-[11px] text-foreground-3 hover:text-foreground"
          onClick={() => setShowPassed(value => !value)}>
          {showPassed ? '收起通过项' : `其余 ${passed.length} 项通过`}
        </button>
        {showPassed ? <div className="mt-2 grid gap-1">{passed.map(check =>
          <div key={check.id} className="flex items-center justify-between gap-2 text-[11px] text-foreground-3">
            <span>{check.title}</span><span className="tabular-nums">{metricText(check)}</span>
          </div>)}</div> : null}
      </div> : null}
    </div>
  </article>
}

type QualityCheckComparisonMap = Record<string, { deltaHits: number | null; sourceStatus: QualityStatus | null }>

function comparisonMap(report: QualityReport): QualityCheckComparisonMap {
  const map: QualityCheckComparisonMap = {}
  for (const item of report.comparison?.checks ?? []) {
    map[item.id] = { deltaHits: item.deltaHits, sourceStatus: item.sourceStatus }
  }
  return map
}

export function DatasetQualityPanel({ version, sourceVersion, scope = 'user', onClean, onUnauthorized }: {
  version: string
  sourceVersion?: string | null
  scope?: 'user' | 'admin'
  onClean?: (rules: CurationRule[]) => void
  onUnauthorized?: () => void
}) {
  const [report, setReport] = useState<QualityReport | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    setReport(null)
    const load = scope === 'admin' ? fetchAdminDatasetQuality : userDatasetQualityReport
    load(version, undefined, controller.signal)
      .then(value => { if (!controller.signal.aborted) setReport(value) })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onUnauthorized?.()
        else setError(failure instanceof Error ? failure.message : '质量评价读取失败')
      })
    return () => controller.abort()
  }, [version, scope, attempt, onUnauthorized])

  const [comparing, setComparing] = useState(false)
  const compareSource = sourceVersion ?? report?.source.curationSourceVersion ?? null

  async function toggleComparison() {
    if (!compareSource) return
    if (report?.comparison?.available) {
      setComparing(true)
      try {
        const load = scope === 'admin' ? fetchAdminDatasetQuality : userDatasetQualityReport
        setReport(await load(version, undefined))
        setComparing(false)
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : '质量评价读取失败')
        setComparing(false)
      }
      return
    }
    setComparing(true)
    setError('')
    try {
      const load = scope === 'admin' ? fetchAdminDatasetQuality : userDatasetQualityReport
      setReport(await load(version, compareSource))
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onUnauthorized?.()
      else setError(failure instanceof Error ? failure.message : '来源版本对比失败')
    } finally {
      setComparing(false)
    }
  }

  const totals = report
    ? report.dimensions.flatMap(dimension => dimension.checks)
      .reduce((counts, check) => {
        counts[check.status] += 1
        return counts
      }, { pass: 0, attention: 0, problem: 0, not_recorded: 0 } as Record<QualityStatus, number>)
    : null

  return <section className="grid min-w-0 gap-3" aria-label="质量评价">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-foreground">质量评价</h2>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-foreground-3">
          <code className="font-mono">dataset-quality-v1</code>
          {report ? <>
            <span>·</span><span className="tabular-nums">原始 {report.source.rawRows} · 纳入 {report.source.includedRows}</span>
            <span>·</span><span className="font-mono" title={report.manifestSha256}>清单 {report.manifestSha256.slice(0, 12)}</span>
          </> : null}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {totals ? <>
          <StatusChip status="problem"/><span className="text-[11px] tabular-nums text-foreground-3">{totals.problem}</span>
          <StatusChip status="attention"/><span className="text-[11px] tabular-nums text-foreground-3">{totals.attention}</span>
          <StatusChip status="pass"/><span className="text-[11px] tabular-nums text-foreground-3">{totals.pass}</span>
        </> : null}
        {compareSource && report ? <Button type="button" size="sm" variant="outline" disabled={comparing}
          onClick={() => void toggleComparison()}>
          {comparing ? <LoaderCircle className="animate-spin" aria-hidden="true" size={13}/> : <RefreshCw aria-hidden="true" size={13}/>}
          {report.comparison?.available ? '隐藏来源对比' : '对比来源版本'}
        </Button> : null}
      </div>
    </div>

    {error ? <div className="flex flex-wrap items-center gap-2 rounded-xl border border-rose/25 bg-rose-soft px-4 py-3 text-xs text-rose-deep" role="alert">
      <span>{error}</span>
      <Button type="button" size="sm" variant="outline" onClick={() => setAttempt(value => value + 1)}>重新读取</Button>
    </div> : null}

    {!report && !error ? <div className="flex items-center gap-2 rounded-xl border border-border-soft bg-card px-4 py-6 text-xs text-foreground-3" role="status">
      <LoaderCircle className="animate-spin" aria-hidden="true" size={14}/>正在生成质量评价
    </div> : null}

    {report ? <>
      {report.comparison && !report.comparison.available && report.comparison.reason
        ? <p className="rounded-lg bg-amber-soft/60 px-3 py-2 text-[11px] text-amber-deep" role="status">
          对比不可用：{report.comparison.reason}
        </p> : null}
      <div className="grid min-w-0 gap-3 xl:grid-cols-3">
        {report.dimensions.map(dimension => <DimensionCard key={dimension.id} dimension={dimension}
          comparison={comparisonMap(report)} onClean={onClean}/>)}
      </div>
      {report.limitations.length ? <details className="rounded-xl border border-border-soft bg-card px-4 py-2 text-[11px] text-foreground-3">
        <summary className="cursor-pointer marker:content-none">未记录与限制（{report.limitations.length}）</summary>
        <ul className="mt-2 grid gap-1">{report.limitations.map(item => <li key={item}>{item}</li>)}</ul>
      </details> : null}
    </> : null}
  </section>
}
