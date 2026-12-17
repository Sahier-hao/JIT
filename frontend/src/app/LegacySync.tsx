import { Button } from '@/components/ui/button'
import { EmptyState, LoadingNotice } from '@/components/shared/Feedback'
import { analysisRoute, type Route } from '@/app/navigation'
import { apiRequest } from '@/lib/apiClient'
import { parseSync } from '@/features/projects/repositoryContract'
import { useEffect, useState } from 'react'

export function LegacySync({ route, navigate }: { route: Extract<Route, { name: 'legacy-sync' }>; navigate: (route: Route, replace?: boolean) => void }) {
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    apiRequest({ path: `/api/v1/repository-syncs/${encodeURIComponent(route.syncId)}`, method: 'GET', signal: controller.signal }).then(parseSync).then(job => {
      if (controller.signal.aborted) return
      if (job.syncId !== route.syncId || !job.repositoryId || job.status !== 'completed') throw new Error('该作业尚无成功分析结果。')
      navigate(analysisRoute(job.repositoryId, job.syncId, { view: route.view }), true)
    }).catch(error => { if (!controller.signal.aborted) setError(error instanceof Error ? error.message : '分析读取失败') })
    return () => controller.abort()
  }, [route, navigate])
  return error ? <EmptyState title="分析不可用" description={error}><Button variant="ghost" onClick={() => navigate({ name: 'repositories' })}>返回项目</Button></EmptyState> : <LoadingNotice label="正在读取原分析"/>
}
