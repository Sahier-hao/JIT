import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { LoaderCircle, Sparkles } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useReviewAccount } from '@/features/reviews/reviewAccount'
import {
  createAiRequest, listAiRequests, readAiContext,
  type AiReviewRequest, type AiSuggestionRisk,
} from '@/features/reviews/aiSuggestions'
import {
  aiSuggestionQuestion, type ReviewQuestion,
} from '@/features/reviews/prReview'
import type { PRFile, PRSnapshot } from '@/features/reviews/prReviewClient'
import { displayTime } from '@/lib/domain'

const RISK_LABELS: Record<AiSuggestionRisk, string> = {
  high: '高风险', medium: '中风险', low: '低风险',
}

function lineRange(start: number, end: number): string {
  return start === end ? String(start) : `${start}–${end}`
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'AI 建议暂时不可用'
}

function RequestCard({ source, file, request, onAdd }: {
  source: PRSnapshot
  file: PRFile
  request: AiReviewRequest
  onAdd: (question: ReviewQuestion) => void
}) {
  return <article className="grid gap-2 rounded-sm border border-border-soft bg-card p-3">
    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-foreground-3">
      <span className="font-medium text-foreground">{request.label}</span>
      <span>{request.status === 'running' ? '正在生成' : request.status === 'failed' ? '生成失败' : displayTime(request.completedAt ?? request.createdAt)}</span>
    </div>
    <p className="flex flex-wrap items-center gap-2 text-[11px] text-foreground-3">
      <span>{request.templateVersion}</span>
      <span>目标行 {lineRange(request.startLine, request.endLine)}</span>
      {request.input.snippet ? <span>输入行 {lineRange(request.input.snippet.startLine, request.input.snippet.endLine)}</span> : null}
      {request.input.snippet?.truncated ? <span className="text-amber-deep">输入截断，仅基于该片段</span> : null}
      {request.usage.totalTokens != null ? <span>tokens {request.usage.totalTokens}</span> : null}
      {request.isOldVersion ? <span className="rounded-sm bg-amber-soft px-1.5 py-0.5 text-amber-deep">基于旧版本</span> : null}
      {request.droppedCount > 0 ? <span className="text-amber-deep">丢弃 {request.droppedCount} 条未通过校验的建议</span> : null}
    </p>
    {request.errorCode ? <p className="text-xs text-rose-deep" role="alert">{request.errorMessage ?? request.errorCode}</p> : null}
    {request.status === 'running' ? <p className="text-xs text-foreground-3" role="status">DeepSeek 正在生成建议…</p> : null}
    {request.status === 'completed' && !request.suggestions.length
      ? <p className="text-xs text-foreground-3">
        {request.droppedCount > 0
          ? `DeepSeek 返回了 ${request.droppedCount} 条建议，但行号不在输入范围内，已丢弃；请调整起止行后重试。`
          : 'DeepSeek 没有给出具体修改建议：可能认为该片段没有需要修复的问题，或输入被截断/范围过大；可以缩小到具体函数或几行后重试。'}
      </p> : null}
    {request.suggestions.map((item, index) => <section key={`${request.requestId}:${index}`} className="grid gap-1.5 rounded-sm bg-sunken p-2.5 text-xs leading-relaxed">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 font-medium text-foreground">
          <span className={item.risk === 'high' ? 'text-rose-deep' : item.risk === 'medium' ? 'text-amber-deep' : 'text-foreground-3'}>{RISK_LABELS[item.risk]}</span>
          第 {item.line} 行
        </span>
        <Button size="xs" type="button" variant="outline"
          onClick={() => onAdd(aiSuggestionQuestion(source, file, item, request, index))}>加入问题草稿</Button>
      </div>
      <p className="whitespace-pre-wrap break-words text-foreground-2">{item.problem}</p>
      <p className="whitespace-pre-wrap break-words text-foreground-2">{item.suggestion}</p>
      {item.patch ? <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-sm border border-border-soft bg-card p-2 font-mono text-[11px]">{item.patch}</pre> : null}
    </section>)}
  </article>
}

export function AiFixSuggestions({ source, file, side, startLine, endLine, viewSyncId, onAdd, onOpenProfile, autoRequest, onAutoRequestHandled, onRangeEdited }: {
  source: PRSnapshot
  file: PRFile
  side: 'base' | 'head'
  startLine: number
  endLine: number
  viewSyncId?: string | null
  onAdd: (question: ReviewQuestion) => void
  onOpenProfile: () => void
  autoRequest?: { token: number; startLine: number; endLine: number } | null
  onAutoRequestHandled?: () => void
  onRangeEdited?: () => void
}) {
  const account = useReviewAccount()
  const identity = `${account.account ?? 'anonymous'}:${account.generation}`
  const [rangeStart, setRangeStart] = useState(startLine)
  const [rangeEnd, setRangeEnd] = useState(endLine)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [started, setStarted] = useState('')
  const handledAutoToken = useRef(0)

  useEffect(() => {
    setRangeStart(startLine)
    setRangeEnd(endLine)
    setError(null)
    setStarted('')
  }, [identity, source.snapshotId, file.path, startLine, endLine])

  const context = useQuery({
    queryKey: ['ai-context', identity, source.snapshotId],
    queryFn: ({ signal }) => readAiContext(source.snapshotId, signal),
    enabled: Boolean(account.account),
    retry: false,
  })
  const requests = useQuery({
    queryKey: ['ai-requests', identity, source.snapshotId, file.path],
    queryFn: ({ signal }) => listAiRequests(source.snapshotId, file.path, signal),
    enabled: Boolean(account.account),
    retry: false,
    refetchInterval: query => query.state.data?.requests.some(item => item.status === 'running') ? 1500 : false,
  })

  const availability = context.data?.availability
  const running = busy || Boolean(requests.data?.requests.some(item => item.status === 'running'))
  const latest = requests.data?.requests[0]
  const previous = requests.data?.requests.slice(1) ?? []
  const rangeOrderInvalid = !Number.isInteger(rangeStart) || !Number.isInteger(rangeEnd)
    || rangeStart < 1 || rangeEnd < rangeStart
  const rangeTooLong = Number.isInteger(rangeStart) && Number.isInteger(rangeEnd)
    && rangeEnd - rangeStart >= 500
  const rangeInvalid = rangeOrderInvalid || rangeTooLong
  const listFailed = requests.isError
  const cannotGenerate = running || rangeInvalid || listFailed || requests.isPending || context.isError

  async function generate(start = rangeStart, end = rangeEnd) {
    const validRange = Number.isInteger(start) && Number.isInteger(end)
      && start >= 1 && end >= start && end - start < 500
    if (!account.account || !availability?.eligible || running || listFailed || requests.isPending || context.isError || !validRange) return
    setBusy(true)
    setError(null)
    try {
      const result = await createAiRequest({
        snapshotId: source.snapshotId, path: file.path, side,
        startLine: start, endLine: end,
        viewSyncId: viewSyncId || null,
      })
      setStarted(result.request.requestId)
      await requests.refetch()
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    const request = autoRequest
    if (!account.account || !request || !availability?.eligible) return
    if (handledAutoToken.current === request.token) return
    if (context.isError || requests.isPending || listFailed || running) return
    const { startLine: start, endLine: end } = request
    const validRange = Number.isInteger(start) && Number.isInteger(end)
      && start >= 1 && end >= start && end - start < 500
    if (!validRange) return
    handledAutoToken.current = request.token
    onAutoRequestHandled?.()
    void generate(start, end)
    // 仅在显式点击文件审查后触发一次；资格或列表状态变化时由 token 去重。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRequest, account.account, availability?.eligible, context.isError, requests.isPending, listFailed, running])

  if (!account.account) {
    return <p className="p-4 text-xs text-foreground-3" role="status">登录后可生成 AI 修复建议。</p>
  }

  return <section className="grid gap-3 p-4" aria-label="AI 修复建议">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-foreground"><Sparkles aria-hidden="true" size={15}/>AI 修复建议</h3>
      {context.isPending ? <span className="text-xs text-foreground-3" role="status">正在读取接入状态</span> : null}
    </div>
    {context.error ? <div className="grid gap-2 text-xs" role="alert">
      <p className="text-rose-deep">{errorText(context.error)}</p>
      <Button size="xs" variant="outline" className="justify-self-start" type="button" onClick={() => void context.refetch()}>重试</Button>
    </div> : null}
    {availability && !availability.eligible ? <div className="grid gap-2 rounded-sm border border-border-soft bg-card p-3 text-xs">
      <p className="text-foreground-2">{availability.reason ?? '当前不能生成 AI 建议'}</p>
      <div className="flex flex-wrap gap-2">
        {availability.reasonCode?.startsWith('DEEPSEEK_') ? <Button size="xs" type="button" variant="outline" onClick={onOpenProfile}>去个人中心接入</Button> : null}
        <Button size="xs" type="button" variant="ghost" onClick={() => void context.refetch()}>重新检查</Button>
      </div>
    </div> : null}
    {availability?.eligible ? <>
      <p className="text-xs text-foreground-3">{availability.notice}</p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-foreground-3">起始行
          <Input className="h-8 w-20" aria-label="AI 建议起始行" type="number" min={1} value={rangeStart}
            onChange={event => { setRangeStart(Number(event.target.value)); onRangeEdited?.() }}/>
        </label>
        <label className="grid gap-1 text-xs text-foreground-3">结束行
          <Input className="h-8 w-20" aria-label="AI 建议结束行" type="number" min={1} value={rangeEnd}
            onChange={event => { setRangeEnd(Number(event.target.value)); onRangeEdited?.() }}/>
        </label>
        <Button size="sm" type="button" disabled={cannotGenerate} onClick={() => void generate()}>
          {running ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}
          {latest ? '重新生成' : '生成建议'}
        </Button>
        {rangeTooLong ? <span className="text-xs text-rose-deep" role="alert">一次最多选择 500 行</span>
          : rangeOrderInvalid ? <span className="text-xs text-rose-deep" role="alert">起始行须为正整数，结束行不能小于起始行</span> : null}
      </div>
    </> : null}
    {error ? <p className="text-xs text-rose-deep" role="alert">{errorText(error)}</p> : null}
    {started && latest?.requestId !== started ? <p className="text-xs text-foreground-3" role="status">已提交新的生成请求，正在读取结果…</p> : null}
    {requests.error ? <div className="grid gap-2 text-xs" role="alert">
      <p className="text-rose-deep">{errorText(requests.error)}</p>
      <Button size="xs" variant="outline" className="justify-self-start" type="button"
        disabled={requests.isFetching} onClick={() => void requests.refetch()}>重试读取建议</Button>
    </div> : null}
    {latest ? <RequestCard source={source} file={file} request={latest} onAdd={onAdd}/> : null}
    {!latest && !requests.isPending && !listFailed && availability?.eligible ? <p className="text-xs text-foreground-3">尚无已保存建议。</p> : null}
    {previous.length ? <details className="rounded-sm border border-border-soft bg-card">
      <summary className="cursor-pointer px-3 py-2 text-xs text-foreground-2">历史生成 {previous.length}</summary>
      <div className="grid gap-2 border-t border-border-soft p-2">
        {previous.map(item => <RequestCard key={item.requestId} source={source} file={file} request={item} onAdd={onAdd}/>)}
      </div>
    </details> : null}
  </section>
}
