import { lazy } from 'react'

/**
 * 路由级页面拆包。入口只保留路由解析与公共能力，各工作台页面按路由懒加载；
 * `preloadRoutePage` 让当前地址对应的页面分块在应用启动时并行下载，
 * 不必等登录状态校验完成后再串行请求。
 */
const loaders = {
  LandingPage: () => import('@/features/account/pages/LandingPage'),
  DocsPage: () => import('@/features/docs/pages/DocsPage'),
  LineResearchPage: () => import('@/features/research/pages/LineResearchPage'),
  ProjectsPage: () => import('@/features/projects/pages/ProjectsPage'),
  PersonalWorks: () => import('@/features/reviews/components/PersonalWorks'),
  ProjectPage: () => import('@/features/projects/pages/ProjectPage'),
  ReviewWorkbench: () => import('@/features/reviews/ReviewWorkbench'),
  AnalysisComparison: () => import('@/features/research/pages/AnalysisComparison'),
  PullRequestJourney: () => import('@/features/reviews/pages/PullRequestJourney'),
  ProjectActivity: () => import('@/features/projects/components/ProjectActivity'),
  MyDataPage: () => import('@/features/datasets/pages/MyDataPage'),
  MyTrainingPage: () => import('@/features/training/pages/MyTrainingPage'),
  CurationPage: () => import('@/features/datasets/pages/CurationPage'),
  AlgorithmLibraryPage: () => import('@/features/training/pages/AlgorithmLibraryPage'),
  MyModelsPage: () => import('@/features/models/pages/MyModelsPage'),
  MyPredictionsPage: () => import('@/features/predictions/pages/MyPredictionsPage'),
  ModelEvaluationPage: () => import('@/features/evaluation/pages/ModelEvaluationPage'),
  MyEvaluationPage: () => import('@/features/predictions/pages/MyEvaluationPage'),
  VSCodePluginPage: () => import('@/features/plugins/pages/VSCodePluginPage'),
  AdminWorkspace: () => import('@/features/admin/AdminWorkspace'),
} as const

export type RoutePageKey = keyof typeof loaders

export const LandingPage = lazy(() => loaders.LandingPage().then(module => ({ default: module.LandingPage })))
export const DocsPage = lazy(() => loaders.DocsPage().then(module => ({ default: module.DocsPage })))
export const LineResearchPage = lazy(() => loaders.LineResearchPage().then(module => ({ default: module.LineResearchPage })))
export const ProjectsPage = lazy(() => loaders.ProjectsPage().then(module => ({ default: module.ProjectsPage })))
export const PersonalWorks = lazy(() => loaders.PersonalWorks().then(module => ({ default: module.PersonalWorks })))
export const ProjectPage = lazy(() => loaders.ProjectPage().then(module => ({ default: module.ProjectPage })))
export const ReviewWorkbench = lazy(() => loaders.ReviewWorkbench().then(module => ({ default: module.ReviewWorkbench })))
export const AnalysisComparison = lazy(() => loaders.AnalysisComparison().then(module => ({ default: module.AnalysisComparison })))
export const PullRequestWork = lazy(() => loaders.PullRequestJourney().then(module => ({ default: module.PullRequestWork })))
export const FixedPRSnapshot = lazy(() => loaders.PullRequestJourney().then(module => ({ default: module.FixedPRSnapshot })))
export const ProjectEvents = lazy(() => loaders.ProjectActivity().then(module => ({ default: module.ProjectEvents })))
export const MyDataPage = lazy(() => loaders.MyDataPage().then(module => ({ default: module.MyDataPage })))
export const MyTrainingPage = lazy(() => loaders.MyTrainingPage().then(module => ({ default: module.MyTrainingPage })))
export const CurationPage = lazy(() => loaders.CurationPage().then(module => ({ default: module.CurationPage })))
export const AlgorithmLibraryPage = lazy(() => loaders.AlgorithmLibraryPage().then(module => ({ default: module.AlgorithmLibraryPage })))
export const MyModelsPage = lazy(() => loaders.MyModelsPage().then(module => ({ default: module.MyModelsPage })))
export const MyPredictionsPage = lazy(() => loaders.MyPredictionsPage().then(module => ({ default: module.MyPredictionsPage })))
export const ModelEvaluationPage = lazy(() => loaders.ModelEvaluationPage().then(module => ({ default: module.ModelEvaluationPage })))
export const MyEvaluationPage = lazy(() => loaders.MyEvaluationPage().then(module => ({ default: module.MyEvaluationPage })))
export const VSCodePluginPage = lazy(() => loaders.VSCodePluginPage().then(module => ({ default: module.VSCodePluginPage })))
export const AdminWorkspace = lazy(() => loaders.AdminWorkspace().then(module => ({ default: module.AdminWorkspace })))

const preloadByRoute: Partial<Record<string, RoutePageKey>> = {
  landing: 'LandingPage',
  docs: 'DocsPage',
  'research-line': 'LineResearchPage',
  repositories: 'ProjectsPage',
  sources: 'ProjectsPage',
  profile: 'ProjectsPage',
  'my-reviews': 'PersonalWorks',
  repository: 'ProjectPage',
  analysis: 'ReviewWorkbench',
  comparison: 'AnalysisComparison',
  'pr-work': 'PullRequestJourney',
  notifications: 'ProjectActivity',
  'my-data': 'MyDataPage',
  'my-training': 'MyTrainingPage',
  'my-data-clean': 'CurationPage',
  algorithms: 'AlgorithmLibraryPage',
  'my-models': 'MyModelsPage',
  'my-predictions': 'MyPredictionsPage',
  'model-evaluation': 'ModelEvaluationPage',
  'my-evaluation': 'MyEvaluationPage',
  'ide-plugin': 'VSCodePluginPage',
}

export function preloadRoutePage(routeName: string): void {
  const key = preloadByRoute[routeName]
  if (!key) return
  void loaders[key]().catch(() => {
    // 预加载失败时由 React.lazy 的实际渲染再次请求并呈现错误边界。
  })
}
