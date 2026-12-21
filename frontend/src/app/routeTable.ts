import type { Route } from '@/app/navigation'

type Params = Record<string, string | undefined>
type Build = (params: Params, query: URLSearchParams) => Route

interface RouteObject {
  path?: string
  handle?: { build?: Build }
}

const build = (parameters: Build) => ({ build: parameters })

function text(value: string | null | undefined): string | undefined {
  return value ? value : undefined
}

function loginRoute(query: URLSearchParams): Route {
  const role = query.get('role') === 'admin' ? 'admin' as const : query.get('role') === 'user' ? 'user' as const : undefined
  const next = text(query.get('next'))
  return { name: 'login', ...(role ? { role } : {}), ...(next ? { next } : {}) }
}

function myDataRoute(query: URLSearchParams): Route {
  const requested = query.get('view')
  const view = requested === 'builds' || requested === 'imports' ? requested : undefined
  const taskId = text(query.get('taskId'))
  const buildProjectId = text(query.get('buildProjectId'))
  const datasetVersion = text(query.get('datasetVersion'))
  return { name: 'my-data', ...(view ? { view } : {}), ...(taskId ? { taskId } : {}), ...(buildProjectId ? { buildProjectId } : {}), ...(datasetVersion ? { datasetVersion } : {}) }
}

function prWorkRoute(params: Params, query: URLSearchParams): Route {
  const snapshotId = text(query.get('snapshotId'))
  const mode = query.get('mode') === 'preview' ? 'preview' as const : undefined
  return {
    name: 'pr-work',
    ...(params.repositoryId ? { repositoryId: params.repositoryId } : {}),
    owner: params.owner ?? '',
    repositoryName: params.repositoryName ?? '',
    number: Number(params.number),
    ...(snapshotId ? { snapshotId } : {}),
    ...(mode ? { mode } : {}),
  }
}

function repositoryRoot(params: Params, query: URLSearchParams): Route {
  const buildTaskId = text(query.get('buildTaskId'))
  return { name: 'repository', repositoryId: params.repositoryId ?? '', ...(buildTaskId ? { buildTaskId } : {}) }
}

function adminComparisons(query: URLSearchParams): Route {
  const models = (query.get('models') ?? '').split(',').map(value => value.trim()).filter(Boolean)
  return { name: 'admin', view: 'comparisons', ...(models.length ? { models } : {}) }
}

function adminModels(query: URLSearchParams): Route {
  const selectedModelId = text(query.get('selected'))
  return { name: 'admin', view: 'models', ...(selectedModelId ? { selectedModelId } : {}) }
}

function docsRoute(params: Params, query: URLSearchParams): Route {
  const section = text(query.get('section'))
  return { name: 'docs', ...(params.slug ? { slug: params.slug } : {}), ...(section ? { section } : {}) }
}

function adminExperimentRuns(params: Params, query: URLSearchParams): Route {
  const offset = Number(query.get('offset'))
  return {
    name: 'admin', view: 'experiment-runs',
    ...(params.candidateId ? { resourceId: params.candidateId } : {}),
    ...(!params.candidateId && query.get('focus') ? { focusCandidateId: query.get('focus')! } : {}),
    ...(['registered', 'unregistered'].includes(query.get('registrationState') ?? '')
      ? { registrationState: query.get('registrationState') as 'registered' | 'unregistered' } : {}),
    ...(['repository-analysis', 'offline-only', 'input-unsupported', 'schema-incompatible'].includes(query.get('compatibility') ?? '')
      ? { compatibility: query.get('compatibility') as 'repository-analysis' | 'offline-only' | 'input-unsupported' | 'schema-incompatible' } : {}),
    ...(['complete', 'invalid', 'failed'].includes(query.get('artifactState') ?? '')
      ? { artifactState: query.get('artifactState') as 'complete' | 'invalid' | 'failed' } : {}),
    ...(Number.isFinite(offset) && offset > 0 ? { offset: Math.floor(offset) } : {}),
  }
}

function reportRoute(params: Params): Route {
  const view = params.view === 'commits' || params.view === 'trends' ? params.view : 'overview'
  return { name: 'report', runId: params.runId, view }
}

/**
 * Canonical path table. The router matches these paths; legacy aliases and
 * unknown/retired addresses fall through to `parseHash` so bookmarks keep working.
 */
export const ROUTES: RouteObject[] = [
  { path: '/', handle: build(() => ({ name: 'landing' })) },
  { path: '/welcome', handle: build(() => ({ name: 'landing' })) },
  { path: '/login', handle: build((_params, query) => loginRoute(query)) },
  { path: '/docs', handle: build(docsRoute) },
  { path: '/docs/:slug', handle: build(docsRoute) },
  { path: '/reviews', handle: build(() => ({ name: 'my-reviews' })) },
  { path: '/reviews/:owner/:repositoryName/:number', handle: build(prWorkRoute) },
  { path: '/my-data', handle: build((_params, query) => myDataRoute(query)) },
  { path: '/my-data/clean', handle: build((_params, query) => {
    const version = text(query.get('version'))
    const recipe = text(query.get('recipe'))
    return { name: 'my-data-clean', ...(version ? { version } : {}), ...(recipe ? { recipe } : {}) }
  }) },
  { path: '/my-training', handle: build((_params, query) => {
    const datasetVersion = text(query.get('datasetVersion'))
    const method = text(query.get('method'))
    const historyDatasetVersion = text(query.get('historyDatasetVersion'))
    return {
      name: 'my-training',
      ...(datasetVersion ? { datasetVersion } : {}),
      ...(method ? { method } : {}),
      ...(historyDatasetVersion ? { historyDatasetVersion } : {}),
    }
  }) },
  { path: '/my-training/:experimentId', handle: build((params, query) => {
    const historyDatasetVersion = text(query.get('historyDatasetVersion'))
    return { name: 'my-training', experimentId: params.experimentId, ...(historyDatasetVersion ? { historyDatasetVersion } : {}) }
  }) },
  { path: '/algorithms', handle: build((_params, query) => {
    const method = text(query.get('method'))
    return { name: 'algorithms', ...(method ? { method } : {}) }
  }) },
  { path: '/algorithms/:method', handle: build(params => ({ name: 'algorithms', method: params.method ?? '' })) },
  { path: '/plugins/vscode', handle: build(() => ({ name: 'ide-plugin' })) },
  { path: '/my-models', handle: build(() => ({ name: 'my-models' })) },
  { path: '/my-predictions', handle: build((_params, query) => {
    const datasetVersion = text(query.get('datasetVersion'))
    return { name: 'my-predictions', ...(datasetVersion ? { datasetVersion } : {}) }
  }) },
  { path: '/my-predictions/:batchId', handle: build(params => ({ name: 'my-predictions', batchId: params.batchId })) },
  { path: '/model-evaluation', handle: build((_params, query) => {
    const source = text(query.get('source'))
    return {
      name: 'model-evaluation',
      ...(source === 'training' || source === 'prediction' ? { source } : {}),
      ...(text(query.get('experimentId')) ? { experimentId: text(query.get('experimentId')) } : {}),
      ...(text(query.get('taskId')) ? { taskId: text(query.get('taskId')) } : {}),
      ...(text(query.get('modelId')) ? { modelId: text(query.get('modelId')) } : {}),
      ...(text(query.get('batchId')) ? { batchId: text(query.get('batchId')) } : {}),
    }
  }) },
  { path: '/defect-predictions', handle: build((_params, query) => {
    const datasetVersion = text(query.get('datasetVersion'))
    return { name: 'my-predictions', ...(datasetVersion ? { datasetVersion } : {}) }
  }) },
  { path: '/defect-predictions/:batchId', handle: build(params => ({ name: 'my-predictions', batchId: params.batchId })) },
  { path: '/my-evaluation', handle: build((_params, query) => {
    const partition = query.get('partition')
    return {
      name: 'my-evaluation',
      ...(text(query.get('source')) === 'training' || text(query.get('source')) === 'prediction'
        ? { source: text(query.get('source')) as 'training' | 'prediction' } : {}),
      ...(text(query.get('experimentId')) ? { experimentId: text(query.get('experimentId')) } : {}),
      ...(text(query.get('taskId')) ? { taskId: text(query.get('taskId')) } : {}),
      ...(text(query.get('batchId')) ? { batchId: text(query.get('batchId')) } : {}),
      ...(text(query.get('modelId')) ? { modelId: text(query.get('modelId')) } : {}),
      ...(text(query.get('datasetVersion')) ? { datasetVersion: text(query.get('datasetVersion')) } : {}),
      ...(partition === 'train' || partition === 'validation' || partition === 'test'
        ? { partition } : {}),
      ...(text(query.get('splitPreset')) ? { splitPreset: text(query.get('splitPreset')) } : {}),
    }
  }) },
  { path: '/profile', handle: build(() => ({ name: 'profile' })) },
  { path: '/research/line-model', handle: build(() => ({ name: 'research-line' })) },
  { path: '/notifications', handle: build(() => ({ name: 'notifications' })) },
  { path: '/projects', handle: build(() => ({ name: 'repositories' })) },
  { path: '/projects/new', handle: build(() => ({ name: 'sources' })) },
  { path: '/projects/:repositoryId', handle: build(repositoryRoot) },
  { path: '/projects/:repositoryId/overview', handle: build(params => ({ name: 'repository', repositoryId: params.repositoryId ?? '', tab: 'overview' })) },
  { path: '/projects/:repositoryId/prs', handle: build(params => ({ name: 'repository', repositoryId: params.repositoryId ?? '', tab: 'prs' })) },
  { path: '/projects/:repositoryId/analyses', handle: build(params => ({ name: 'repository', repositoryId: params.repositoryId ?? '', tab: 'analyses' })) },
  { path: '/projects/:repositoryId/trends', handle: build(params => ({ name: 'repository', repositoryId: params.repositoryId ?? '', tab: 'trends' })) },
  { path: '/projects/:repositoryId/trends/:viewId', handle: build(params => ({ name: 'repository', repositoryId: params.repositoryId ?? '', tab: 'trends', viewId: params.viewId })) },
  { path: '/projects/:repositoryId/compare/:baseSyncId/:targetSyncId', handle: build(params => ({
    name: 'comparison', repositoryId: params.repositoryId ?? '', baseSyncId: params.baseSyncId ?? '', targetSyncId: params.targetSyncId ?? '',
  })) },
  { path: '/projects/:repositoryId/analyses/:viewSyncId/commits', handle: build(params => ({
    name: 'analysis', repositoryId: params.repositoryId ?? '', viewSyncId: params.viewSyncId ?? '', view: 'commits',
  })) },
  { path: '/projects/:repositoryId/analyses/:viewSyncId/commits/:commitId', handle: build(params => ({
    name: 'analysis', repositoryId: params.repositoryId ?? '', viewSyncId: params.viewSyncId ?? '', view: 'commits', commitId: params.commitId ?? '',
  })) },
  { path: '/projects/:repositoryId/analyses/:viewSyncId/plan', handle: build(params => ({
    name: 'analysis', repositoryId: params.repositoryId ?? '', viewSyncId: params.viewSyncId ?? '', view: 'plan',
  })) },
  { path: '/projects/:repositoryId/analyses/:viewSyncId/plan/:commitId', handle: build(params => ({
    name: 'analysis', repositoryId: params.repositoryId ?? '', viewSyncId: params.viewSyncId ?? '', view: 'plan', commitId: params.commitId ?? '',
  })) },
  { path: '/projects/:repositoryId/prs/:owner/:repositoryName/:number', handle: build(prWorkRoute) },
  { path: '/legacy/sync/:syncId/:view', handle: build(params => ({
    name: 'legacy-sync', syncId: params.syncId ?? '', view: params.view === 'plan' ? 'plan' : 'commits',
  })) },
  { path: '/admin', handle: build((_, query) => adminModels(query)) },
  { path: '/admin/models', handle: build((_, query) => adminModels(query)) },
  { path: '/admin/models/:modelId', handle: build(params => ({ name: 'admin', view: 'models', resourceId: params.modelId })) },
  { path: '/admin/datasets', handle: build(() => ({ name: 'admin', view: 'datasets' })) },
  { path: '/admin/datasets/:name', handle: build(params => ({ name: 'admin', view: 'datasets', resourceId: params.name })) },
  { path: '/admin/datasets/:name/:version', handle: build(params => ({ name: 'admin', view: 'datasets', resourceId: params.name ?? '', version: params.version })) },
  { path: '/admin/training', handle: build(() => ({ name: 'admin', view: 'training' })) },
  { path: '/admin/training/:taskId', handle: build(params => ({ name: 'admin', view: 'training', resourceId: params.taskId })) },
  { path: '/admin/training-experiment/:experimentId', handle: build(params => ({ name: 'admin', view: 'training-experiment', resourceId: params.experimentId })) },
  { path: '/admin/evaluation', handle: build(() => ({ name: 'admin', view: 'evaluation' })) },
  { path: '/admin/comparisons', handle: build((_params, query) => adminComparisons(query)) },
  { path: '/admin/experiments', handle: build(() => ({ name: 'admin', view: 'experiments' })) },
  { path: '/admin/experiments/:reportId', handle: build(params => ({ name: 'admin', view: 'experiments', resourceId: params.reportId })) },
  { path: '/admin/experiment-runs', handle: build((_params, query) => adminExperimentRuns({}, query)) },
  { path: '/admin/experiment-runs/:candidateId', handle: build(adminExperimentRuns) },
  { path: '/admin/reports', handle: build(() => ({ name: 'report', view: 'overview' })) },
  { path: '/admin/reports/:runId/:view', handle: build(reportRoute) },
  { path: '*', handle: build(() => ({ name: 'unknown', hash: '' })) },
]

function decodeParam(value: string): string | null {
  try {
    return decodeURIComponent(value)
  } catch {
    return null
  }
}

function matchPath(pattern: string, pathname: string): Params | null {
  if (pattern === '*') return null
  const patternParts = pattern === '/' ? [] : pattern.replace(/^\/+|\/+$/g, '').split('/')
  const pathParts = pathname === '/' ? [] : pathname.replace(/^\/+|\/+$/g, '').split('/')
  if (patternParts.length !== pathParts.length) return null
  const params: Params = {}
  for (let index = 0; index < patternParts.length; index += 1) {
    const expected = patternParts[index]
    const actual = pathParts[index]
    if (expected.startsWith(':')) {
      const decoded = decodeParam(actual)
      if (decoded === null) return null
      params[expected.slice(1)] = decoded
    } else if (expected.toLowerCase() !== actual.toLowerCase()) {
      return null
    }
  }
  return params
}

// 固定文字比占位参数更具体。例如 new 既可能是功能名，也可能被当成编号，优先选择固定文字。
function patternScore(pattern: string): number {
  return pattern.split('/').filter(Boolean).reduce((score, part) => score + (part.startsWith(':') ? 1 : 3), 0)
}

// 先从路径选出最匹配的规则，再把路径参数和查询参数组装成页面需要的 Route。
export function routeFromLocation(location: { pathname: string; search: string }): Route | null {
  let best: { score: number; route: RouteObject; params: Params } | null = null
  for (const candidate of ROUTES) {
    const pattern = candidate.path
    if (!pattern || pattern === '*') continue
    const params = matchPath(pattern, location.pathname)
    if (!params) continue
    const score = patternScore(pattern)
    if (!best || score > best.score) best = { score, route: candidate, params }
  }
  if (!best?.route.handle?.build) return null
  const route = best.route.handle.build(best.params, new URLSearchParams(location.search))
  // The catch-all is a marker: let `parseHash` classify retired and unknown addresses.
  return route.name === 'unknown' ? null : route
}
