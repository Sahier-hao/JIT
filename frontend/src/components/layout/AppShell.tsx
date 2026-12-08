import { type LucideIcon, BookOpenText, ChartNoAxesCombined, ClipboardCheck, CodeXml, Database, Folder, ScanSearch, Sparkles, TrendingUp, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { WorkspaceNavigation } from '@/components/layout/WorkspaceNavigation'
import { BrandLogo } from '@/components/shared/BrandLogo'
import type { ReactNode } from 'react'

import { linkTo, repositoryRoute, type Route } from '@/app/navigation'
import { projectsNavActive } from '@/components/layout/navActive'
import type { RepositoryView } from '@/features/projects/repositoryWorkspace'
import type { UserSession } from '@/features/account/userClient'
import { NotificationEntry } from '@/features/projects/components/ProjectActivity'
import { AppearanceControl } from '@/components/layout/AppearanceControl'
import { ActiveJobsIndicator } from '@/components/layout/ActiveJobsIndicator'
import { useActiveUserJobs } from '@/features/account/activeJobs'
import { UserAccount } from '@/features/account/components/UserAccount'
import { cn } from '@/lib/utils'

const NAV: { label: string; items: { label: string; icon: LucideIcon; route: Route }[] }[] = [
  { label: '审查', items: [
    { label: '项目', icon: Folder, route: { name: 'repositories' } },
    { label: '我的审查', icon: ClipboardCheck, route: { name: 'my-reviews' } },
    { label: 'IDE 插件', icon: CodeXml, route: { name: 'ide-plugin' } },
  ] },
  { label: '数据', items: [
    { label: '我的数据', icon: Database, route: { name: 'my-data' } },
    { label: '数据清洗', icon: Sparkles, route: { name: 'my-data-clean' } },
  ] },
  { label: '模型', items: [
    { label: '我的训练', icon: TrendingUp, route: { name: 'my-training' } },
    { label: '算法库', icon: BookOpenText, route: { name: 'algorithms' } },
    { label: '我的模型', icon: SlidersHorizontal, route: { name: 'my-models' } },
  ] },
  { label: '评估与预测', items: [
    { label: '模型评估', icon: ChartNoAxesCombined, route: { name: 'model-evaluation' } },
    { label: '缺陷预测', icon: ScanSearch, route: { name: 'my-predictions' } },
  ] },
]

export function AppShell({ route, navigate, repositories, session, onSession, children }: { route: Route; navigate: (route: Route) => void; repositories: RepositoryView[]; session: UserSession | null; onSession: (session: UserSession) => void; children: ReactNode }) {
  const activeJobs = useActiveUserJobs(session?.username ?? null)
  const label = route.name === 'notifications' ? '站内提醒' : route.name === 'my-reviews' ? '我的审查'
    : route.name === 'my-data' ? '我的数据' : route.name === 'my-data-clean' ? '数据清洗' : route.name === 'my-training' ? '我的训练'
    : route.name === 'algorithms' ? '算法库' : route.name === 'ide-plugin' ? 'IDE 插件' : route.name === 'my-models' ? '我的模型' : route.name === 'profile' ? '个人中心' : route.name === 'pr-work' ? 'PR 审查'
    : route.name === 'my-predictions' ? '缺陷预测' : route.name === 'my-evaluation' ? '预测评估'
    : route.name === 'model-evaluation' ? '模型评估'
    : route.name === 'sources' ? '新建项目' : route.name === 'analysis' ? '提交明细'
    : route.name === 'comparison' ? '分析对比' : '项目'
  const projectsActive = projectsNavActive(route)
  const primaryNav = <nav className="grid gap-4" aria-label="主导航">
    {NAV.map((group, index) => <div key={group.label} className="grid gap-0.5" role="group" aria-label={group.label}>
      <div className={cn('flex items-center gap-2.5 px-2.5 pb-1.5', index === 0 ? 'pt-0' : 'pt-3')}>
        <span className="font-display text-xs font-semibold tracking-[.04em] text-foreground">{group.label}</span>
        <span aria-hidden="true" className="h-px min-w-2 flex-1 bg-border-soft"/>
      </div>
      {group.items.map(item => {
        const active = item.route.name === 'repositories' ? projectsActive
          : route.name === item.route.name || (item.route.name === 'my-reviews' && route.name === 'pr-work' && !route.repositoryId)
        return <Button variant="ghost" size="sm" asChild key={item.label}
          className={cn('relative flex h-8 min-w-0 justify-start gap-2.5 rounded-md px-2.5 text-[13px] text-foreground-2',
            'before:absolute before:inset-y-1.5 before:left-0 before:w-[3px] before:rounded-full before:bg-accent before:opacity-0 before:transition-opacity',
            'hover:bg-hover hover:text-foreground aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent',
            'aria-[current=page]:before:opacity-100 aria-[current=page]:hover:bg-accent-soft')}>
          <a {...linkTo(item.route, navigate)} aria-current={active ? 'page' : undefined}>
            <item.icon aria-hidden="true" size={15} strokeWidth={1.75} className={active ? 'text-accent' : 'text-foreground-3'}/>{item.label}
          </a>
        </Button>
      })}
    </div>)}
  </nav>
  return <div className="min-h-screen bg-background lg:grid lg:grid-cols-[244px_minmax(0,1fr)]" data-route={route.name}>
    <a className="sr-only z-[100] rounded-sm border border-border bg-card px-3.5 py-2.5 text-sm text-foreground focus:not-sr-only focus:fixed focus:left-2.5 focus:top-2.5"
      href="#product-main" onClick={event => { event.preventDefault(); document.getElementById('product-main')?.focus() }}>跳到主要内容</a>
    <aside className="hidden lg:sticky lg:top-0 lg:block lg:h-dvh lg:self-start lg:p-3">
      <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-border-soft bg-card shadow-sm">
        <div className="flex h-full flex-col px-3 py-4">
          <Button variant="ghost" type="button" className="h-auto flex justify-start items-center gap-3 border-0 border-b border-border-soft bg-transparent px-2 pb-3.5 text-left" onClick={() => navigate({ name: 'repositories' })}>
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground"><BrandLogo aria-hidden="true" focusable="false" strokeWidth={1.5} size={18}/></span>
            <span className="flex flex-col leading-none"><span className="font-display text-xl font-bold tracking-tight text-foreground">JIT</span><span className="mt-1 font-mono text-[10px] font-medium tracking-[.13em] text-foreground-4">REVIEW</span></span>
          </Button>

          <div className="mt-4">{primaryNav}</div>

          {repositories.length ? <div className="mt-5 hidden min-h-0 flex-1 overflow-y-auto sm:block">
            <div className="flex items-center gap-2.5 px-2.5 pb-2 pt-3">
              <span className="font-display text-xs font-semibold tracking-[.04em] text-foreground">最近项目</span>
              <span aria-hidden="true" className="h-px min-w-2 flex-1 bg-border-soft"/>
            </div>
            {repositories.map(repo => {
              const active = 'repositoryId' in route && route.repositoryId === repo.repositoryId
              return <Button variant="ghost"
                key={repo.repositoryId}
                type="button"
                aria-label={repo.displayName}
                aria-current={active ? 'page' : undefined}
                onClick={() => navigate(repositoryRoute(repo.repositoryId))}
                className={cn('flex h-8 w-full items-center justify-start gap-2.5 rounded-md border-0 bg-transparent px-2.5 text-left text-[13px] text-foreground-2',
                  'hover:bg-hover hover:text-foreground aria-[current=page]:bg-sunken aria-[current=page]:font-medium aria-[current=page]:text-foreground')}
              ><span aria-hidden="true" className={cn('grid size-5 shrink-0 place-items-center rounded-[5px] font-display text-[10px] font-semibold',
                active ? 'bg-accent-soft text-accent' : 'bg-soft text-foreground-3')}>{repo.displayName.slice(0, 1).toUpperCase()}</span><span className="truncate">{repo.displayName}</span></Button>
            })}
          </div> : null}
        </div>
      </div>
    </aside>

    <div className="min-w-0">
      <header className="sticky top-0 z-30 flex min-h-12 min-w-0 items-center justify-between gap-2 border-b border-border-soft bg-card px-3 py-1.5 sm:min-h-14 sm:px-6">
        <WorkspaceNavigation label={label}>{primaryNav}</WorkspaceNavigation>
        <span className="hidden min-w-0 truncate text-xs font-medium text-foreground-3 lg:inline">工作空间 <span className="opacity-60">/</span> <b className="font-medium text-foreground">{label}</b></span>
        <div className="ml-auto flex min-w-0 items-center gap-1 sm:gap-2">
          <Button variant="ghost" size="sm" asChild aria-label="打开产品文档">
            <a href="#/docs" target="_blank" rel="noopener noreferrer"><BookOpenText aria-hidden="true" size={16}/><span className="hidden sm:inline">文档</span></a>
          </Button>
          <ActiveJobsIndicator jobs={activeJobs} navigate={navigate}/><UserAccount session={session} onChange={onSession} navigate={navigate} route={route}/><NotificationEntry key={session?.username} navigate={navigate}/><AppearanceControl/>
        </div>
      </header>
      <main id="product-main" tabIndex={-1} className="mx-auto w-full max-w-[1440px] px-page-x py-6 pb-14 outline-none max-[640px]:px-page-x-narrow">{children}</main>
    </div>
  </div>
}
