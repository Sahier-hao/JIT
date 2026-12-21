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

// 最外层提供地址和导航方法。Workspace 放在它里面，才能通过 useRoute 读到当前页面。
export default function App() {
  return <HashRouterProvider><Workspace/></HashRouterProvider>
}

function Workspace() {
  const { route, navigate } = useRoute()
  // session 表示当前是谁，verifying 表示还在向服务端确认。
  // 同一账号退出再登录，用户名可能不变，generation 让下游能区分前后两次会话。
  const { session, setSession, generation, verifying } = useUserSession()
  useEffect(() => { preloadRoutePage(route.name) }, [route.name])
  const fontReady = usePaintedAfter(route.name !== 'my-data' && route.name !== 'my-predictions')
  useEffect(() => { if (fontReady) activateWebFont() }, [fontReady])

  // 先处理可以直接访问的地址。需要登录的页面再交给 WorkspaceRoutes。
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
  // 这里判断是否立即加载查询库。跳过外层提供器的页面仍然可以自己发 HTTP 请求。
  const routesWithoutQuery = route.name === 'my-data' || route.name === 'my-predictions'
  if (routesWithoutQuery) {
    return <ErrorBoundary><WorkspaceRoutes route={route} navigate={navigate} session={session} setSession={setSession} generation={generation} verifying={verifying}/></ErrorBoundary>
  }
  return <ErrorBoundary><WithQuery fallback={<div className="workspace-boot"><LoadingNotice label="正在加载页面"/></div>}><WorkspaceRoutes route={route} navigate={navigate} session={session} setSession={setSession} generation={generation} verifying={verifying}/></WithQuery></ErrorBoundary>
}
