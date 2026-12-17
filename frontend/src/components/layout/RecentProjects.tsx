import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { repositoryRoute, type Route } from '@/app/navigation'
import { useRepositories } from '@/features/projects/repositoryWorkspace'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

/** 侧栏最近项目：延迟到首屏关键内容之后加载并取数，避免项目列表与仓库契约进入首屏依赖图。 */
export function RecentProjects({ route, navigate }: { route: Route; navigate: (route: Route) => void }) {
  const { account, generation } = useReviewAccount()
  const repositories = useRepositories(true, { account, generation })
  if (!repositories.items.length) return null
  return <div className="mt-5 hidden min-h-0 flex-1 overflow-y-auto sm:block">
    <div className="flex items-center gap-2.5 px-2.5 pb-2 pt-3">
      <span className="font-display text-xs font-semibold tracking-[.04em] text-foreground">最近项目</span>
      <span aria-hidden="true" className="h-px min-w-2 flex-1 bg-border-soft"/>
    </div>
    {repositories.items.map(repo => {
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
  </div>
}
