import {
  Activity, ArrowRight, Bell, CheckCheck, ChevronRight, CircleAlert, GitBranch,
  GitPullRequest, RefreshCw, ShieldCheck,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Button } from '@/components/ui/button'
import { useEffect, useState } from 'react'

import { EmptyState, FailureNotice, LoadingNotice } from '@/components/shared/Feedback'
import { displayTime } from '@/lib/domain'
import { projectEvents, type EventPage, type ProjectEvent } from '@/features/projects/projectActivityClient'
import { useReviewAccount } from '@/features/reviews/reviewAccount'
import { markServerReminderReads, readServerReminderReads } from '@/features/reviews/reviewSync'
import { analysisRoute, linkTo, repositoryRoute, type Route } from '@/app/navigation'

export const EVENT_READ_KEY = 'jit:project-events:read:v1'
const READ_EVENT = 'jit:event-read'
const PAGE_SIZE = 20

type EventTone = 'accent' | 'teal' | 'amber' | 'rose'
interface EventMeta { label: string; icon: LucideIcon; tone: EventTone }
const EVENT_META: Record<string, EventMeta> = {
  'pr-discovered': { label: '发现 PR', icon: GitPullRequest, tone: 'accent' },
  'pr-updated': { label: 'PR 更新', icon: GitPullRequest, tone: 'accent' },
  'pr-open': { label: 'PR 重新打开', icon: GitPullRequest, tone: 'teal' },
  'pr-closed': { label: 'PR 已关闭', icon: GitPullRequest, tone: 'amber' },
  'pr-merged': { label: 'PR 已合并', icon: GitPullRequest, tone: 'teal' },
  'pr-initial-summary': { label: '初次接入', icon: GitPullRequest, tone: 'accent' },
  'pr-analysis-ready': { label: 'PR 分析完成', icon: ShieldCheck, tone: 'teal' },
  'pr-analysis-failed': { label: 'PR 分析失败', icon: CircleAlert, tone: 'rose' },
  'branch-updated': { label: '分支更新', icon: GitBranch, tone: 'amber' },
  'analysis-completed': { label: '分析完成', icon: Activity, tone: 'teal' },
  'analysis-failed': { label: '分析失败', icon: CircleAlert, tone: 'rose' },
}
const TONE_CLASS: Record<EventTone, string> = {
  accent: 'bg-accent-soft text-accent',
  teal: 'bg-teal-soft text-teal-deep',
  amber: 'bg-amber-soft text-amber-deep',
  rose: 'bg-rose-soft text-rose-deep',
}
function eventMeta(kind: string): EventMeta {
  return EVENT_META[kind] ?? { label: kind, icon: Bell, tone: 'accent' }
}

function EventGlyph({ kind, size = 'md' }: { kind: string; size?: 'sm' | 'md' }) {
  const meta = eventMeta(kind)
  return <span aria-hidden="true" className={`grid shrink-0 place-items-center rounded-lg ${TONE_CLASS[meta.tone]} ${size === 'sm' ? 'size-7' : 'size-9'}`}>
    <meta.icon size={size === 'sm' ? 14 : 16} strokeWidth={1.75}/>
  </span>
}

function dayKey(value: string): string {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return value
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
function dayLabel(key: string): string {
  const today = dayKey(new Date().toISOString())
  const date = new Date(`${key}T00:00:00`)
  if (!Number.isFinite(date.getTime())) return key
  const yesterday = new Date()
  yesterday.setDate(yesterday.getDate() - 1)
  if (key === today) return '今天'
  if (key === dayKey(yesterday.toISOString())) return '昨天'
  return new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }).format(date)
}
function grouped(events: ProjectEvent[]): { key: string; events: ProjectEvent[] }[] {
  const groups: { key: string; events: ProjectEvent[] }[] = []
  for (const event of events) {
    const key = dayKey(event.createdAt)
    const last = groups[groups.length - 1]
    if (last?.key === key) last.events.push(event)
    else groups.push({ key, events: [event] })
  }
  return groups
}

function readEventIds(account: string | null): Set<string> {
  if (!account) return new Set()
  const raw = JSON.parse(localStorage.getItem(`${EVENT_READ_KEY}:${encodeURIComponent(account)}`) ?? '[]')
  if (!Array.isArray(raw) || !raw.every(value => typeof value === 'string')) throw new Error('提醒已读记录不可读，原数据未修改')
  return new Set(raw)
}

export function eventRoute(event: ProjectEvent): Route {
  if (event.snapshotId && event.owner && event.name && event.number) return { name: 'pr-work', repositoryId: event.repositoryId, owner: event.owner, repositoryName: event.name, number: event.number, snapshotId: event.snapshotId }
  if (event.syncId) return analysisRoute(event.repositoryId, event.syncId)
  return repositoryRoute(event.repositoryId, event.number ? 'prs' : 'overview')
}

function useEventReadState(enabled = true) {
  const account = useReviewAccount().account
  const [read, setRead] = useState<Set<string> | null>(null)
  const [readError, setReadError] = useState('')
  useEffect(() => {
    let cancelled = false
    function sync() {
      try { setRead(readEventIds(account)); setReadError('') }
      catch (error) { setReadError(error instanceof Error ? error.message : '已读状态读取失败') }
    }
    sync()
    if (account && enabled) readServerReminderReads().then(ids => {
      if (cancelled || !ids.length) return
      setRead(current => new Set([...(current ?? []), ...ids]))
    }).catch(() => { /* 本地已读状态仍可用，下次打开重试 */ })
    window.addEventListener('storage', sync)
    window.addEventListener(READ_EVENT, sync)
    return () => {
      cancelled = true
      window.removeEventListener('storage', sync)
      window.removeEventListener(READ_EVENT, sync)
    }
  }, [account, enabled])

  function mark(ids: string[]) {
    try {
      const next = readEventIds(account)
      for (const id of ids) next.add(id)
      if (account) localStorage.setItem(`${EVENT_READ_KEY}:${encodeURIComponent(account)}`, JSON.stringify([...next]))
      if (account) void markServerReminderReads(ids).catch(() => { /* 本地记录保留，下次打开重试 */ })
      window.dispatchEvent(new Event(READ_EVENT))
    } catch (error) {
      setReadError(error instanceof Error ? error.message : '已读状态未保存')
    }
  }
  return { read, readError, mark }
}

function useEventPage(offset: number, enabled = true) {
  const [page, setPage] = useState<EventPage | null>(null)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const refresh = () => setRevision(value => value + 1)
    const timer = window.setInterval(() => { if (!document.hidden) refresh() }, 60000)
    window.addEventListener('focus', refresh)
    return () => { window.clearInterval(timer); window.removeEventListener('focus', refresh) }
  }, [])

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    projectEvents(undefined, offset, controller.signal)
      .then(value => { if (!controller.signal.aborted) setPage(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(failure) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [offset, revision, enabled])

  return { page, loading, error, refresh: () => setRevision(value => value + 1) }
}

function eventActionLabel(event: ProjectEvent): string {
  return event.snapshotId || event.syncId ? '查看固定来源' : '查看项目'
}

export function NotificationEntry({ navigate, ready = true }: { navigate: (r: Route) => void; ready?: boolean }) {
  const [open, setOpen] = useState(false)
  const active = ready || open
  const { read, readError, mark } = useEventReadState(active)
  const { page, loading, error, refresh } = useEventPage(0, active)
  const unread = read && !readError ? page?.events.filter(event => !read.has(event.eventId)).length ?? 0 : 0
  function go(route: Route) {
    setOpen(false)
    navigate(route)
  }
  return <Popover open={open} onOpenChange={setOpen}>
    <PopoverTrigger asChild>
      <Button variant="ghost" size="sm" className="relative gap-1.5 px-2" aria-label="站内提醒" aria-description={unread > 0 ? `最近提醒中 ${unread} 条未读` : undefined} type="button">
        <Bell className="size-4 text-foreground-3" aria-hidden="true"/>
        <span className="hidden lg:inline">站内提醒</span>
        {unread > 0 ? <span className="min-w-4 rounded-full bg-rose-soft px-1 text-center text-[11px] font-semibold tabular-nums text-rose-deep" title={`最近提醒中 ${unread} 条未读`}>{unread}</span> : null}
      </Button>
    </PopoverTrigger>
    <PopoverContent align="end" sideOffset={9} aria-label="最近提醒" className="flex max-h-(--radix-popover-content-available-height) w-[min(24rem,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-xl p-0">
      <div className="flex items-center justify-between gap-3 border-b border-border-soft px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold">最近提醒</h2>
          <p className="mt-0.5 text-[11px] text-foreground-4">只显示最近 5 条</p>
        </div>
        {unread > 0 ? <span className="rounded-full bg-rose-soft px-2 py-0.5 text-[11px] font-medium tabular-nums text-rose-deep">{unread} 条未读</span> : null}
      </div>
      <div className="min-h-0 overflow-y-auto overscroll-contain">
        {readError ? <p role="alert" className="px-4 py-2 text-xs text-rose-deep">{readError}</p> : null}
        {error ? <div className="p-3"><FailureNotice error={error} onRetry={refresh}/></div> : null}
        {loading && !page ? <div className="p-3"><LoadingNotice label="正在读取提醒"/></div> : null}
        {page && !page.events.length ? <div className="grid place-items-center gap-2 px-4 py-8 text-center">
          <Bell aria-hidden="true" className="text-foreground-4" size={20}/>
          <p className="text-sm text-foreground-3">暂无提醒</p>
        </div> : null}
        <ul className="divide-y divide-border-soft">{page?.events.slice(0, 5).map(event => {
          const isUnread = read !== null && !readError && !read.has(event.eventId)
          const meta = eventMeta(event.kind)
          return <li key={event.eventId}>
            <Button variant="ghost" type="button" onClick={() => { if (isUnread) mark([event.eventId]); go(eventRoute(event)) }}
              className="grid h-auto w-full grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-2.5 rounded-none px-4 py-3 text-left hover:bg-hover focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent">
              <EventGlyph kind={event.kind} size="sm"/>
              <span className="min-w-0">
                <span className="flex min-w-0 items-center gap-1.5 text-[11px] text-foreground-3">
                  {isUnread ? <span className="size-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true"/> : null}
                  <span className="shrink-0">{meta.label}</span>
                  <span aria-hidden="true" className="text-foreground-4">·</span>
                  <time dateTime={event.createdAt} className="truncate tabular-nums text-foreground-4">{displayTime(event.createdAt)}</time>
                </span>
                <span className={`mt-0.5 block text-sm [overflow-wrap:anywhere] ${isUnread ? 'font-semibold text-foreground' : 'font-medium text-foreground-2'}`}>{isUnread ? <span className="sr-only">未读 · </span> : null}{event.title}</span>
                <span className="mt-0.5 line-clamp-2 block text-xs leading-5 text-foreground-3">{event.message}</span>
              </span>
              <ChevronRight size={15} className="mt-1 text-foreground-4" aria-hidden="true"/>
            </Button>
          </li>
        })}</ul>
      </div>
      <div className="border-t border-border-soft p-2">
        <Button variant="ghost" size="sm" asChild className="w-full justify-between text-accent">
          <a {...linkTo({ name: 'notifications' }, go)}>查看全部提醒<ArrowRight aria-hidden="true"/></a>
        </Button>
      </div>
    </PopoverContent>
  </Popover>
}

export function ProjectEvents({ navigate }: { navigate: (r: Route) => void }) {
  const [offset, setOffset] = useState(0)
  const { read, readError, mark } = useEventReadState()
  const { page, loading, error, refresh } = useEventPage(offset)
  const unread = read && !readError && page ? page.events.filter(event => !read.has(event.eventId)) : []
  return <section className="mx-auto grid w-full max-w-[56rem] gap-4" aria-label="站内提醒">
    <WorkspacePageHeader title="站内提醒"
      meta={page ? `共 ${page.total} 条${!readError && read ? ` · 本页 ${unread.length} 条未读` : ''}` : undefined}
      actions={<>
        <Button type="button" size="sm" variant="ghost" disabled={loading} onClick={refresh}><RefreshCw aria-hidden="true"/>刷新动态</Button>
        {page?.events.length ? <Button type="button" size="sm" variant="outline" disabled={loading || page.offset !== offset || !unread.length} onClick={() => mark(unread.map(event => event.eventId))}><CheckCheck aria-hidden="true"/>本页标为已读</Button> : null}
      </>}/>
    {readError ? <p role="alert" className="rounded-lg bg-rose-soft px-3 py-2 text-sm text-rose-deep">{readError}</p> : null}
    {error ? <FailureNotice error={error} onRetry={refresh}/> : null}
    {loading && !page ? <LoadingNotice label="正在读取项目动态"/> : null}
    {page?.offset === offset && page.events.length ? <div aria-busy={loading} className="grid gap-5">
      {grouped(page.events).map(group => <section key={group.key} className="grid gap-2" aria-label={dayLabel(group.key)}>
        <h2 className="sticky top-16 z-10 flex items-center gap-2 bg-background/95 px-1 py-1 text-xs font-medium text-foreground-3 backdrop-blur">
          <span>{dayLabel(group.key)}</span>
          <span aria-hidden="true" className="h-px min-w-2 flex-1 bg-border-soft"/>
          <span className="tabular-nums text-foreground-4">{group.events.length} 条</span>
        </h2>
        <ul className="divide-y divide-border-soft overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm">
          {group.events.map(event => {
            const isUnread = read !== null && !readError && !read.has(event.eventId)
            const meta = eventMeta(event.kind)
            return <li key={event.eventId} className={`grid min-w-0 gap-3 px-4 py-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:px-5 ${isUnread ? 'bg-accent-soft/25' : ''}`}>
              <div className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] gap-3">
                <EventGlyph kind={event.kind}/>
                <div className="grid min-w-0 gap-1 [overflow-wrap:anywhere]">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-foreground-3">
                    {isUnread ? <span className="inline-flex items-center gap-1.5 font-medium text-accent"><span className="size-1.5 rounded-full bg-accent" aria-hidden="true"/>未读</span> : null}
                    <span className={`inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[11px] ${TONE_CLASS[meta.tone]}`}>{meta.label}</span>
                    <time dateTime={event.createdAt} className="tabular-nums text-foreground-4">{displayTime(event.createdAt)}</time>
                  </div>
                  <h3 className="text-sm font-semibold text-foreground">{event.title}</h3>
                  <p className="text-sm leading-body text-foreground-3">{event.message}</p>
                  {event.modelId || event.snapshotId ? <p className="flex flex-wrap gap-x-2 gap-y-1 text-[11px] text-foreground-4">
                    {event.modelId ? <span title={event.modelId}>模型 <code className="font-mono">{event.modelId.slice(0, 12)}</code></span> : null}
                    {event.snapshotId ? <span>固定版本 <code className="font-mono">{event.snapshotId.slice(0, 12)}</code></span> : null}
                  </p> : null}
                </div>
              </div>
              <div className="flex flex-wrap gap-2 pl-12 sm:justify-end sm:pl-0">
                {isUnread ? <Button type="button" size="sm" variant="ghost" onClick={() => mark([event.eventId])}>标为已读</Button> : null}
                <Button type="button" size="sm" variant="outline" onClick={() => { if (isUnread) mark([event.eventId]); navigate(eventRoute(event)) }}>
                  {eventActionLabel(event)}<ChevronRight aria-hidden="true"/>
                </Button>
              </div>
            </li>
          })}
        </ul>
      </section>)}
    </div> : !loading && page?.offset === offset ? <EmptyState title="暂无提醒"/> : null}
    {page && (page.total > PAGE_SIZE || offset > 0) ? <nav className="flex flex-wrap items-center justify-between gap-2 text-xs text-foreground-3" aria-label="动态分页">
      <span>第 {offset / PAGE_SIZE + 1} 页 · 每页 {PAGE_SIZE} 条</span>
      <div className="flex gap-2">
        <Button disabled={loading || offset === 0} onClick={() => setOffset(value => value - PAGE_SIZE)} variant="outline" size="sm" type="button">上一页</Button>
        <Button disabled={loading || offset + PAGE_SIZE >= page.total} onClick={() => setOffset(value => value + PAGE_SIZE)} variant="outline" size="sm" type="button">下一页</Button>
      </div>
    </nav> : null}
  </section>
}
