import { useEffect } from 'react'
import { ErrorBoundary } from '@/components/shared/ErrorBoundary'
import { LoadingNotice } from '@/components/shared/Feedback'
import { useRoute } from '@/app/navigation'
import { useUserSession } from '@/features/account/sessionClient'
import { HashRouterProvider } from '@/app/hashRouter'
import { LoginPage } from '@/features/account/pages/LoginPage'
import { usePaintedAfter } from '@/lib/contentPriority'
import { activateWebFont } from '@/lib/fontLoader'
import { WithQuery } from '@/app/WithQuery'
import { WorkspaceRoutes } from '@/app/WorkspaceRoutes'
import {
  AdminWorkspace, DocsPage, LandingPage, LineResearchPage, preloadRoutePage,
} from '@/app/routePages'

export default function App() {
  return <HashRouterProvider><Workspace/></HashRouterProvider>
}

function Workspace() {
  const { route, navigate } = useRoute()
  const { session, setSession, generation, verifying } = useUserSession()
  useEffect(() => { preloadRoutePage(route.name) }, [route.name])
  const fontReady = usePaintedAfter(route.name !== 'my-data' && route.name !== 'my-predictions')
  useEffect(() => { if (fontReady) activateWebFont() }, [fontReady])

  if (route.name === 'landing') {
    return <ErrorBoundary><WithQuery fallback={<LoadingNotice label="正在加载页面"/>}><LandingPage navigate={navigate} session={session}/></WithQuery></ErrorBoundary>
  }
  if (route.name === 'login') {
    return <ErrorBoundary><LoginPage route={route} session={session} navigate={navigate} onUser={setSession}/></ErrorBoundary>
  }
  if (route.name === 'docs') {
    return <ErrorBoundary><WithQuery fallback={<LoadingNotice label="正在加载文档"/>}><DocsPage route={route} navigate={navigate}/></WithQuery></ErrorBoundary>
  }
  // 研究预览是公开的独立页面，不属于用户工作区，也不参与项目分析。
  if (route.name === 'research-line') {
    return <ErrorBoundary><WithQuery fallback={<LoadingNotice label="正在加载页面"/>}><LineResearchPage navigate={navigate}/></WithQuery></ErrorBoundary>
  }
  // 管理工作区是独立外壳：管理员会话由管理工作区自行校验，未登录时返回登录页。
  if (route.name === 'admin' || route.name === 'report') {
    return <ErrorBoundary><WithQuery fallback={<LoadingNotice label="正在加载页面"/>}><AdminWorkspace route={route} navigate={navigate}/></WithQuery></ErrorBoundary>
  }
  const routesWithoutQuery = route.name === 'my-data' || route.name === 'my-predictions'
  if (routesWithoutQuery) {
    return <ErrorBoundary><WorkspaceRoutes route={route} navigate={navigate} session={session} setSession={setSession} generation={generation} verifying={verifying}/></ErrorBoundary>
  }
  return <ErrorBoundary><WithQuery fallback={<div className="workspace-boot"><LoadingNotice label="正在加载页面"/></div>}><WorkspaceRoutes route={route} navigate={navigate} session={session} setSession={setSession} generation={generation} verifying={verifying}/></WithQuery></ErrorBoundary>
}
