import { type LucideIcon, Bell, BookOpenText, ChartNoAxesCombined, ClipboardCheck, CodeXml, Database, Folder, Menu, Palette, ScanSearch, Sparkles, TrendingUp, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { BrandLogo } from '@/components/shared/BrandLogo'
import { lazy, Suspense, type ReactNode } from 'react'

import { linkTo, type Route } from '@/app/navigation'
import { projectsNavActive } from '@/components/layout/navActive'
import type { UserSession } from '@/features/account/sessionClient'
import { UserAccount } from '@/features/account/components/UserAccount'
import { WithQuery } from '@/app/WithQuery'
import { cn } from '@/lib/utils'

// 顶栏通知、外观偏好、活跃任务、移动导航、账户菜单与最近项目在首屏关键内容之后加载。
const NotificationEntry = lazy(() => import('@/features/projects/components/ProjectActivity').then(module => ({ default: module.NotificationEntry })))
const AppearanceControl = lazy(() => import('@/components/layout/AppearanceControl').then(module => ({ default: module.AppearanceControl })))
const ActiveJobsSlot = lazy(() => import('@/components/layout/ActiveJobsSlot').then(module => ({ default: module.ActiveJobsSlot })))
const WorkspaceNavigation = lazy(() => import('@/components/layout/WorkspaceNavigation').then(module => ({ default: module.WorkspaceNavigation })))
const RecentProjects = lazy(() => import('@/components/layout/RecentProjects').then(module => ({ default: module.RecentProjects })))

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

export function AppShell({ route, navigate, session, onSession, backgroundReady = true, children }: { route: Route; navigate: (route: Route) => void; session: UserSession | null; onSession: (session: UserSession) => void; backgroundReady?: boolean; children: ReactNode }) {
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
  return <div className="min-h-screen bg-background lg:grid lg:grid-cols-[244px_minmax(0,1fr)]" data-route={route.name}>    <a className="sr-only z-[100] rounded-sm border border-border bg-card px-3.5 py-2.5 text-sm text-foreground focus:not-sr-only focus:fixed focus:left-2.5 focus:top-2.5"
      href="#product-main" onClick={event => { event.preventDefault(); document.getElementById('product-main')?.focus() }}>跳到主要内容</a>
    <aside className="hidden lg:sticky lg:top-0 lg:block lg:h-dvh lg:self-start lg:p-3">
      {backgroundReady ? <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-border-soft bg-card shadow-sm">
        <div className="flex h-full flex-col px-3 py-4">
          <Button variant="ghost" type="button" className="h-auto flex justify-start items-center gap-3 border-0 border-b border-border-soft bg-transparent px-2 pb-3.5 text-left" onClick={() => navigate({ name: 'repositories' })}>
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground"><BrandLogo aria-hidden="true" focusable="false" strokeWidth={1.5} size={18}/></span>
            <span className="flex flex-col leading-none"><span className="font-display text-xl font-bold tracking-tight text-foreground">JIT</span><span className="mt-1 font-mono text-[10px] font-medium tracking-[.13em] text-foreground-4">REVIEW</span></span>
          </Button>

          <div className="mt-4">{primaryNav}</div>

          {backgroundReady ? <WithQuery><RecentProjects route={route} navigate={navigate}/></WithQuery> : null}
        </div>
      </div> : null}
    </aside>

    <div className="min-w-0">
      <header className="sticky top-0 z-30 flex min-h-12 min-w-0 items-center justify-between gap-2 border-b border-border-soft bg-card px-3 py-1.5 sm:min-h-14 sm:px-6">
        <NavigationSlot label={label} ready={backgroundReady}>{primaryNav}</NavigationSlot>
        <span className="hidden min-w-0 truncate text-xs font-medium text-foreground-3 lg:inline">工作空间 <span className="opacity-60">/</span> <b className="font-medium text-foreground">{label}</b></span>
        <div className="ml-auto flex min-w-0 items-center gap-1 sm:gap-2">
          <Button variant="ghost" size="sm" asChild aria-label="打开产品文档">
            <a href="#/docs" target="_blank" rel="noopener noreferrer"><BookOpenText aria-hidden="true" size={16}/><span className="hidden sm:inline">文档</span></a>
          </Button>
          <ActiveJobsSlotSlot account={session?.username ?? null} navigate={navigate} ready={backgroundReady}/><UserAccount session={session} onChange={onSession} navigate={navigate} route={route} ready={backgroundReady}/><NotificationSlot key={session?.username} navigate={navigate} ready={backgroundReady}/><AppearanceSlot ready={backgroundReady}/>
        </div>
      </header>
      <main id="product-main" tabIndex={-1} className="mx-auto w-full max-w-[1440px] px-page-x py-6 pb-14 outline-none max-[640px]:px-page-x-narrow">{children}</main>
    </div>
  </div>
}

function ActiveJobsSlotSlot({ account, navigate, ready }: { account: string | null; navigate: (route: Route) => void; ready: boolean }) {
  if (!ready) return null
  return <WithQuery><ActiveJobsSlot account={account} navigate={navigate}/></WithQuery>
}

function NavigationPlaceholder({ label }: { label: string }) {
  return <div className="min-w-0 lg:hidden">
    <Button type="button" variant="ghost" size="sm" disabled
      className="min-w-0 max-w-full justify-start gap-1.5 px-1.5 disabled:opacity-100" aria-label="打开工作区导航">
      <Menu aria-hidden="true"/><span className="truncate">{label}</span>
    </Button>
  </div>
}

function NavigationSlot({ label, ready, children }: { label: string; ready: boolean; children: ReactNode }) {
  if (!ready) return <NavigationPlaceholder label={label}/>
  return <Suspense fallback={<NavigationPlaceholder label={label}/>}><WorkspaceNavigation label={label}>{children}</WorkspaceNavigation></Suspense>
}

function NotificationSlot({ navigate, ready }: { navigate: (route: Route) => void; ready: boolean }) {
  if (!ready) return <Button variant="ghost" size="sm" className="relative gap-1.5 px-2 disabled:opacity-100" aria-label="站内提醒" type="button" disabled>
    <Bell className="size-4 text-foreground-3" aria-hidden="true"/>
    <span className="hidden lg:inline">站内提醒</span>
  </Button>
  return <Suspense fallback={<Button variant="ghost" size="sm" className="relative gap-1.5 px-2 disabled:opacity-100" aria-label="站内提醒" type="button" disabled>
    <Bell className="size-4 text-foreground-3" aria-hidden="true"/>
    <span className="hidden lg:inline">站内提醒</span>
  </Button>}><NotificationEntry navigate={navigate} ready/></Suspense>
}

function AppearanceSlot({ ready }: { ready: boolean }) {
  if (!ready) return <Button aria-expanded={false} aria-label="外观偏好" title="外观偏好" variant="ghost" size="icon-sm" type="button" disabled className="disabled:opacity-100">
    <Palette aria-hidden="true" focusable="false" strokeWidth={1.5} size={18}/>
  </Button>
  return <Suspense fallback={<Button aria-expanded={false} aria-label="外观偏好" title="外观偏好" variant="ghost" size="icon-sm" type="button" disabled className="disabled:opacity-100">
    <Palette aria-hidden="true" focusable="false" strokeWidth={1.5} size={18}/>
  </Button>}><AppearanceControl/></Suspense>
}
