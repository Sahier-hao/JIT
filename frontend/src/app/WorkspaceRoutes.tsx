import { Button } from '@/components/ui/button'
import { EmptyState, LoadingNotice } from '@/components/shared/Feedback'
import { ErrorBoundary } from '@/components/shared/ErrorBoundary'
import { lazy, Suspense, useEffect, useState } from 'react'
import { AppShell } from '@/components/layout/AppShell'
import { hashFor, useRoute, type Route } from '@/app/navigation'
import type { UserSession } from '@/features/account/sessionClient'
import { ReviewAccountProvider, type ReviewAccountStatus } from '@/features/reviews/reviewAccount'
import type { ReviewDraft } from '@/features/reviews/ReviewWorkbench'
import { requestLogin } from '@/features/account/components/UserAccount'
import { LoginPage } from '@/features/account/pages/LoginPage'
import { useCriticalContentReady } from '@/lib/contentPriority'
import {
  AlgorithmLibraryPage, AnalysisComparison, CurationPage, FixedPRSnapshot, ModelEvaluationPage,
  MyDataPage, MyEvaluationPage, MyModelsPage, MyPredictionsPage, MyTrainingPage, PersonalWorks,
  ProjectEvents, ProjectPage, ProjectsPage, PullRequestWork, ReviewWorkbench, VSCodePluginPage,
} from '@/app/routePages'

const LegacySync = lazy(() => import('@/app/LegacySync').then(module => ({ default: module.LegacySync })))

const DEFERRED_ROUTES = new Set<string>(['my-data', 'my-predictions'])

/**
 * 登录后的工作区外壳：拆到独立分块，公共入口与登录页无需下载应用壳、
 * 下拉菜单、通知与个人中心等仅工作区使用的代码。
 */
// 这里接收解析后的页面和会话。读某个功能时先找 route.name，再跟进对应组件。
export function WorkspaceRoutes({ route, navigate, session, setSession, generation, verifying }: {
  route: Route
  navigate: (route: Route, replace?: boolean) => void
  session: UserSession | null
  setSession: (session: UserSession) => void
  generation: number
  verifying: boolean
}) {
  const backgroundReady = useCriticalContentReady(route.name, DEFERRED_ROUTES.has(route.name))
  const account = session?.authenticated ? session.username : null
  const accountStatus: ReviewAccountStatus = session === null || verifying ? 'verifying' : session.status
  const accountValue = { status: accountStatus, account, generation }
  const [drafts] = useState(() => new Map<string, ReviewDraft>())
  // 同一项目有多次分析。把账号、项目和任务一起作为身份，避免沿用上一份结果的页面状态。
  const stateKey = route.name === 'analysis' ? `${account ?? ''}:${route.repositoryId}:${route.viewSyncId}` : ''

  // 会话还没有返回时先等待，否则已经登录的人刷新时也会短暂看到登录框。
  if (session === null) return <div className="workspace-boot"><LoadingNotice label="正在确认登录状态"/></div>
  if (!session.authenticated) {
    return <ErrorBoundary><Suspense fallback={<LoadingNotice label="正在加载页面"/>}>
      <LoginPage route={{ name: 'login', role: 'user', next: hashFor(route) }} session={session} navigate={navigate} onUser={setSession}/>
    </Suspense></ErrorBoundary>
  }
  // 兼容旧链接。原来挂在项目下的数据构建任务现在交给“我的数据”显示，跳转时保留项目和任务编号。
  if (route.name === 'repository' && route.buildTaskId) {
    const target: Route = { name: 'my-data', view: 'builds', buildProjectId: route.repositoryId, taskId: route.buildTaskId }
    return <RedirectRoute target={target}/>
  }
  let content
  if (route.name === 'my-reviews') content = <PersonalWorks key={`${account ?? ''}:reviews`} navigate={navigate}/>
  else if (route.name === 'pr-work') content = route.snapshotId ? <FixedPRSnapshot key={`${account ?? ''}:${route.repositoryId ?? ''}:${route.snapshotId}`} owner={route.owner} repositoryName={route.repositoryName} number={route.number} repositoryId={route.repositoryId} snapshotId={route.snapshotId} navigate={navigate}/> : <PullRequestWork key={`${account ?? ''}:${route.repositoryId ?? ''}:${route.owner}/${route.repositoryName}/${route.number}`} owner={route.owner} repositoryName={route.repositoryName} number={route.number} repositoryId={route.repositoryId} preview={route.mode === 'preview'} navigate={navigate}/>
  else if (route.name === 'notifications') content = <ProjectEvents key={account} navigate={navigate}/>
  else if (route.name === 'my-data') content = <MyDataPage key={account} account={session.username} navigate={navigate} onLoginRequired={requestLogin}
    initialDatasetVersion={route.datasetVersion} initialTab={route.view === 'builds' ? 'builds' : undefined} initialTaskId={route.view !== 'imports' ? route.taskId : undefined}
    importHistory={route.view === 'imports'} importTaskId={route.view === 'imports' ? route.taskId : undefined} buildProjectId={route.buildProjectId}/>
  else if (route.name === 'my-training') content = <MyTrainingPage key={`${account}:${route.experimentId ?? 'list'}:${route.datasetVersion ?? ''}:${route.method ?? ''}:${route.schema ?? ''}`} account={account} experimentId={route.experimentId} initialDatasetVersion={route.datasetVersion} initialMethod={route.method} initialSchema={route.schema} historyDatasetVersion={route.historyDatasetVersion} navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'my-data-clean') content = <CurationPage key={`${route.version ?? ''}:${route.recipe ?? ''}`} version={route.version} recipe={route.recipe} navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'algorithms') content = <AlgorithmLibraryPage method={route.method} navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'ide-plugin') content = <VSCodePluginPage/>
  else if (route.name === 'my-models') content = <MyModelsPage navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'my-predictions') content = <MyPredictionsPage key={`${route.batchId ?? 'new'}:${route.datasetVersion ?? ''}`} batchId={route.batchId} initialDatasetVersion={route.datasetVersion} navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'model-evaluation') content = <ModelEvaluationPage key={`${route.source ?? 'none'}:${route.experimentId ?? ''}:${route.taskId ?? ''}:${route.batchId ?? ''}`} source={route.source} experimentId={route.experimentId} taskId={route.taskId} modelId={route.modelId} batchId={route.batchId} navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'my-evaluation') content = <MyEvaluationPage key={`${route.batchId ?? 'none'}:${route.modelId ?? ''}:${route.partition ?? ''}`} route={route} navigate={navigate} onLoginRequired={requestLogin}/>
  else if (route.name === 'profile') content = <ProjectsPage navigate={navigate}/>
  else if (route.name === 'sources') content = <ProjectsPage navigate={navigate} createOpen/>
  else if (route.name === 'repository') content = <ProjectPage key={`${account ?? ''}:${route.repositoryId}`} repositoryId={route.repositoryId} tab={route.tab} viewId={route.viewId} navigate={navigate}/>
  else if (route.name === 'comparison') content = <AnalysisComparison key={`${route.repositoryId}:${route.baseSyncId}:${route.targetSyncId}`} repositoryId={route.repositoryId} baseSyncId={route.baseSyncId} targetSyncId={route.targetSyncId} navigate={navigate}/>
  else if (route.name === 'analysis') content = <ReviewWorkbench key={stateKey} repositoryId={route.repositoryId} viewSyncId={route.viewSyncId} commitId={route.commitId} stateKey={stateKey} drafts={drafts} navigate={navigate}/>
  else if (route.name === 'legacy-sync') content = <LegacySync key={route.syncId} route={route} navigate={navigate}/>
  else if (route.name === 'retired' || route.name === 'unknown') content = <EmptyState title={route.name === 'retired' ? '这个入口已移除' : '没有找到这个页面'} description={route.name === 'retired' ? '独立工具页面已撤下。请从项目开始分析；已保存的数据仍然保留。' : '请核对地址，或返回项目继续。'}><Button variant='default' onClick={() => navigate({ name: 'repositories' })} type="button">返回项目</Button></EmptyState>
  else content = <ProjectsPage navigate={navigate}/>
  return <ReviewAccountProvider key={account} value={accountValue}><AppShell route={route} navigate={navigate} session={session} onSession={setSession} backgroundReady={backgroundReady}><ErrorBoundary><Suspense fallback={<LoadingNotice label="正在加载页面"/>}>{content}</Suspense></ErrorBoundary></AppShell></ReviewAccountProvider>
}

function RedirectRoute({ target }: { target: Route }) {
  const { navigate } = useRoute()
  useEffect(() => { navigate(target, true) }, [navigate, target])
  return null
}
