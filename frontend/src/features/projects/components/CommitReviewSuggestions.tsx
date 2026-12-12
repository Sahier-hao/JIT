import { useEffect, useRef, useState } from 'react'

import { unitLabel } from '@/features/projects/repositoryExplanation'
import { FailureNotice } from '@/components/shared/Feedback'
import {
  requestReviewSuggestions,
  type DefectTypeSummary,
  type ReviewSuggestions,
  type SuggestionContext,
} from '@/features/projects/reviewSuggestions'

function DefectTypes({ summary }: { summary: DefectTypeSummary }) {
  const heading = summary.scope === 'file' ? '该文件历史修复类型' : '该提交历史修复类型'
  return <section className="grid gap-1.5" aria-label={heading}>
    <h4 className="text-xs font-medium text-foreground-2">{heading}</h4>
    {summary.status === 'available' ? <ul className="flex flex-wrap gap-1.5">
      {summary.types.map(item => <li key={item.type}
        className="rounded-sm bg-soft px-2 py-0.5 text-xs text-foreground-2">
        {item.label} × {item.count} · {item.confidenceLabel}
      </li>)}
    </ul> : summary.status === 'file-not-covered'
      ? <p className="text-xs text-foreground-3">该文件没有类型记录</p>
      : summary.status === 'no-type-info'
        ? <p className="text-xs text-foreground-3">无类型信息</p>
        : <p className="text-xs text-foreground-3">无历史修复证据</p>}
  </section>
}

export function CommitReviewSuggestions({ context, method, path, status, onRetry }: {
  context: Omit<SuggestionContext, 'method' | 'path'>
  method?: string | null
  path?: string | null
  status: 'supported' | 'not-generated' | 'not-supported'
  onRetry?: () => void
}) {
  const key = JSON.stringify([context, method, path])
  const [state, setState] = useState<{ key: string; result: ReviewSuggestions | null }>({ key: '', result: null })
  const [error, setError] = useState<unknown>(null)
  const [attempt, setAttempt] = useState(0)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => {
    controller.current?.abort()
    if (status !== 'supported' || !method) {
      setState({ key, result: null })
      setError(null)
      return
    }
    const current = new AbortController()
    controller.current = current
    setError(null)
    requestReviewSuggestions({ ...context, method, path }, current.signal)
      .then(value => { if (!current.signal.aborted) setState({ key, result: value }) })
      .catch(failure => {
        if (current.signal.aborted) return
        setState({ key, result: null })
        setError(failure)
      })
    return () => current.abort()
    // context 由固定分析身份组成；序列化后比较避免父组件重渲染重复请求。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, status, attempt])
  const result = state.key === key ? state.result : null
  const loading = status === 'supported' && state.key !== key
  if (status !== 'supported') return null
  return <section className="grid gap-2.5 rounded-md border border-border-soft p-3" aria-label="基于模型解释的模板建议">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="text-sm font-semibold text-foreground">基于模型解释的模板建议</h3>
      {result ? <span className="break-all text-xs text-foreground-3">{result.templateVersion}</span> : null}
    </div>
    {loading && !error ? <p className="text-xs text-foreground-3" role="status">正在读取模板建议…</p> : null}
    {error ? <FailureNotice error={error} onRetry={() => { setAttempt(value => value + 1); onRetry?.() }}/> : null}
    {!loading && !error && result ? <>
      {result.suggestions.length ? result.suggestions.map(item => <article key={item.suggestionId}
        className="grid gap-1.5 rounded-sm bg-sunken p-2.5 text-xs leading-relaxed">
        <h4 className="text-sm font-semibold text-foreground">{item.title}</h4>
        <p className="break-words text-foreground-3">{item.explanationMethod} · {result.explanation.unit && unitLabel(result.explanation.unit)}</p>
        <p className="text-foreground-2">{item.rationale}</p>
      </article>) : <p className="text-xs text-foreground-3" role="status">
        {result.explanation.reason ?? '本次没有可用的模板建议。'}
      </p>}
      <DefectTypes summary={result.defectTypes}/>
      {result.defectTypes.status === 'available'
        ? <p className="text-xs text-foreground-3">类型由 SZZ 修复证据推断，未经人工确认。</p> : null}
    </> : null}
  </section>
}
