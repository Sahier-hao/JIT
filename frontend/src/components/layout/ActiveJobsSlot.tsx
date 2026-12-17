import { ActiveJobsIndicator } from '@/components/layout/ActiveJobsIndicator'
import { useActiveUserJobs } from '@/features/account/activeJobs'
import type { Route } from '@/app/navigation'

/** 顶栏活跃任务入口：只在需要时加载并轮询，避免首屏一起请求后台任务。 */
export function ActiveJobsSlot({ account, navigate }: { account: string | null; navigate: (route: Route) => void }) {
  const jobs = useActiveUserJobs(account)
  return <ActiveJobsIndicator jobs={jobs} navigate={navigate}/>
}
