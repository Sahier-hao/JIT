import { useCallback, type MouseEvent } from 'react'
import { routeFromLocation } from '@/app/routeTable'
import { useHashRouter } from '@/app/hashRouter'

export type Route =
  | { name: 'landing' }
  | { name: 'login'; role?: 'user' | 'admin'; next?: string }
  | { name: 'docs'; slug?: string; section?: string }
  | { name: 'my-reviews' }
  | { name: 'my-data'; view?: 'builds' | 'imports'; datasetVersion?: string; taskId?: string; buildProjectId?: string }
  | { name: 'my-data-clean'; version?: string; recipe?: string }
  | { name: 'my-training'; experimentId?: string; datasetVersion?: string; historyDatasetVersion?: string; method?: string; schema?: string }
  | { name: 'algorithms'; method?: string }
  | { name: 'ide-plugin' }
  | { name: 'my-models' }
  | { name: 'my-predictions'; batchId?: string; datasetVersion?: string }
  | { name: 'model-evaluation'; source?: 'training' | 'prediction'; experimentId?: string; taskId?: string; modelId?: string; batchId?: string }
  | {
      name: 'my-evaluation'
      source?: 'training' | 'prediction'
      experimentId?: string
      taskId?: string
      batchId?: string
      modelId?: string
      datasetVersion?: string
      partition?: 'train' | 'validation' | 'test'
      splitPreset?: string
    }
  | { name: 'profile' }
  | { name: 'research-line' }
  | { name: 'pr-work'; owner: string; repositoryName: string; number: number; repositoryId?: string; snapshotId?: string; mode?: 'preview' }
  | { name: 'notifications' }
  | { name: 'repositories' }
  | { name: 'sources' }
  | { name: 'repository'; repositoryId: string; tab?: 'overview' | 'prs' | 'trends' | 'analyses'; viewId?: string; buildTaskId?: string }
  | { name: 'analysis'; repositoryId: string; viewSyncId: string; view: 'commits' | 'plan'; commitId?: string }
  | { name: 'comparison'; repositoryId: string; baseSyncId: string; targetSyncId: string }
  | { name: 'report'; runId?: string; view: 'overview' | 'commits' | 'trends' }
  | {
      name: 'admin'
      view: 'models' | 'datasets' | 'training' | 'training-experiment' | 'evaluation' | 'comparisons' | 'experiments' | 'experiment-runs'
      resourceId?: string
      selectedModelId?: string
      version?: string
      models?: string[]
      registrationState?: 'registered' | 'unregistered'
      compatibility?: 'repository-analysis' | 'offline-only' | 'input-unsupported' | 'schema-incompatible'
      artifactState?: 'complete' | 'invalid' | 'failed'
      offset?: number
      focusCandidateId?: string
    }
  | { name: 'legacy-sync'; syncId: string; view: 'commits' | 'plan' }
  | { name: 'retired'; hash: string }
  | { name: 'unknown'; hash: string }

/**
 * 外层地址是 `#/projects`、`#/projects/new`、`#/projects/:id`，提交明细沿用分析身份
 * `#/projects/:id/analyses/:syncId/(commits|plan)`。旧的 `#/repositories/...` 与
 * `#/connect` 继续可解析，已有书签不会断。
 */
// repositoryId 定位项目，viewSyncId 固定某次分析。再传 commitId 就能打开这次分析中的某条提交。
export function analysisRoute(repositoryId: string, viewSyncId: string, options: { commitId?: string; view?: 'commits' | 'plan' } = {}): Route {
  return { name: 'analysis', repositoryId, viewSyncId, view: options.view ?? 'commits', ...(options.commitId ? { commitId: options.commitId } : {}) }
}

export function repositoryRoute(repositoryId: string, tab?: 'overview' | 'prs' | 'trends' | 'analyses', viewId?: string): Route {
  return { name: 'repository', repositoryId, ...(tab ? { tab } : {}), ...(tab === 'trends' && viewId ? { viewId } : {}) }
}

// 从地址到页面。例如 #/login?role=user 中，路径决定页面，问号后面的参数补充登录身份。
// 先按斜杠拆分再解码，才能识别藏在单个参数中的路径分隔符。
export function parseHash(hash: string): Route {
  try {
    const [rawPath, query = ''] = hash.replace(/^#/, '').split('?')
    const params = new URLSearchParams(query)
    const snapshotId = params.get('snapshotId') || undefined
    const mode = params.get('mode') === 'preview' ? 'preview' as const : undefined
    const path = rawPath.replace(/\/+$/, '')
    const parts = path.replace(/^\//, '').split('/').map(decodeURIComponent)
    if (parts.some(part => part.includes('/') || part.includes('\\'))) return { name: 'unknown', hash }
    if (!path || path === '/') return { name: 'landing' }
    if (path === '/login') {
      const role = params.get('role') === 'admin' ? 'admin' as const : params.get('role') === 'user' ? 'user' as const : undefined
      const next = params.get('next') || undefined
      return { name: 'login', ...(role ? { role } : {}), ...(next ? { next } : {}) }
    }
    if (path === '/welcome') return { name: 'landing' }
    if (path === '/docs') return { name: 'docs' }
    if (parts[0] === 'docs' && parts.length === 2 && /^[A-Za-z0-9_-]+$/.test(parts[1])) {
      return { name: 'docs', slug: parts[1], ...(params.get('section') ? { section: params.get('section')! } : {}) }
    }
    if (path === '/reviews') return { name: 'my-reviews' }
    if (path === '/my-data') return {
      name: 'my-data',
      ...(params.get('view') === 'builds' ? { view: 'builds' as const } : {}),
      ...(params.get('view') === 'imports' ? { view: 'imports' as const } : {}),
      ...(params.get('taskId') ? { taskId: params.get('taskId')! } : {}),
      ...(params.get('buildProjectId') ? { buildProjectId: params.get('buildProjectId')! } : {}),
      ...(params.get('datasetVersion') ? { datasetVersion: params.get('datasetVersion')! } : {}),
    }
    if (path === '/my-data/clean') return {
      name: 'my-data-clean',
      ...(params.get('version') ? { version: params.get('version')! } : {}),
      ...(params.get('recipe') ? { recipe: params.get('recipe')! } : {}),
    }
    if (path === '/my-training') return {
      name: 'my-training',
      ...(params.get('datasetVersion') ? { datasetVersion: params.get('datasetVersion')! } : {}),
      ...(params.get('method') ? { method: params.get('method')! } : {}),
      ...(params.get('historyDatasetVersion') ? { historyDatasetVersion: params.get('historyDatasetVersion')! } : {}),
      ...(params.get('schema') ? { schema: params.get('schema')! } : {}),
    }
    if (parts[0] === 'my-training' && parts.length === 2) {
      const historyDatasetVersion = params.get('historyDatasetVersion')
      return { name: 'my-training', experimentId: parts[1], ...(historyDatasetVersion ? { historyDatasetVersion } : {}) }
    }
    if (parts[0] === 'algorithms' && [1, 2].includes(parts.length)) {
      const method = parts[1] || params.get('method') || undefined
      return { name: 'algorithms', ...(method ? { method } : {}) }
    }
    if (path === '/plugins/vscode') return { name: 'ide-plugin' }
    if (path === '/my-models') return { name: 'my-models' }
    if (path === '/my-predictions' || path === '/defect-predictions') return {
      name: 'my-predictions',
      ...(params.get('datasetVersion') ? { datasetVersion: params.get('datasetVersion') as string } : {}),
    }
    if (parts[0] === 'my-predictions' && parts.length === 2) return { name: 'my-predictions', batchId: parts[1] }
    if (path === '/model-evaluation') {
      const source = params.get('source')
      return {
        name: 'model-evaluation',
        ...(source === 'training' || source === 'prediction' ? { source } : {}),
        ...(params.get('experimentId') ? { experimentId: params.get('experimentId')! } : {}),
        ...(params.get('taskId') ? { taskId: params.get('taskId')! } : {}),
        ...(params.get('modelId') ? { modelId: params.get('modelId')! } : {}),
        ...(params.get('batchId') ? { batchId: params.get('batchId')! } : {}),
      }
    }
    if ((parts[0] === 'my-predictions' || parts[0] === 'defect-predictions') && parts.length === 2) {
      return { name: 'my-predictions', batchId: parts[1] }
    }
    if (path === '/my-evaluation') {
      const partition = params.get('partition')
      const source = params.get('source')
      return {
        name: 'my-evaluation',
        ...(source === 'training' || source === 'prediction' ? { source } : {}),
        ...(params.get('experimentId') ? { experimentId: params.get('experimentId')! } : {}),
        ...(params.get('taskId') ? { taskId: params.get('taskId')! } : {}),
        ...(params.get('batchId') ? { batchId: params.get('batchId')! } : {}),
        ...(params.get('modelId') ? { modelId: params.get('modelId')! } : {}),
        ...(params.get('datasetVersion') ? { datasetVersion: params.get('datasetVersion')! } : {}),
        ...(partition === 'train' || partition === 'validation' || partition === 'test'
          ? { partition } : {}),
        ...(params.get('splitPreset') ? { splitPreset: params.get('splitPreset')! } : {}),
      }
    }
    if (path === '/profile') return { name: 'profile' }
    if (path === '/research/line-model') return { name: 'research-line' }
    if (path === '/notifications') return { name: 'notifications' }
    if (parts[0] === 'reviews' && parts.length === 4 && /^[A-Za-z0-9_.-]+$/.test(parts[1]) && /^[A-Za-z0-9_.-]+$/.test(parts[2]) && /^[1-9]\d*$/.test(parts[3])) return { name: 'pr-work', owner: parts[1], repositoryName: parts[2], number: Number(parts[3]), ...(snapshotId ? { snapshotId } : {}), ...(mode ? { mode } : {}) }
    if (['/projects', '/repositories'].includes(path)) return { name: 'repositories' }
    if (['/projects/new', '/connect', '/sources'].includes(path)) return { name: 'sources' }
    const comparisonModels = (params.get('models') ?? '').split(',').map(value => value.trim()).filter(Boolean)
    if (path === '/admin' || path === '/admin/models') {
      const selectedModelId = params.get('selected')
      return { name: 'admin', view: 'models', ...(selectedModelId ? { selectedModelId } : {}) }
    }
    if (path === '/admin/evaluation') return { name: 'admin', view: 'evaluation' }
    if (parts[0] === 'admin' && parts[1] === 'models' && parts.length === 3) return { name: 'admin', view: 'models', resourceId: parts[2] }
    if (path === '/admin/datasets') return { name: 'admin', view: 'datasets' }
    if (parts[0] === 'admin' && parts[1] === 'datasets' && [3, 4].includes(parts.length)) return { name: 'admin', view: 'datasets', resourceId: parts[2], ...(parts[3] ? { version: parts[3] } : {}) }
    if (path === '/admin/training') return { name: 'admin', view: 'training' }
    if (parts[0] === 'admin' && parts[1] === 'training' && parts.length === 3) return { name: 'admin', view: 'training', resourceId: parts[2] }
    if (parts[0] === 'admin' && parts[1] === 'training-experiment' && parts.length === 3) return { name: 'admin', view: 'training-experiment', resourceId: parts[2] }
    if (path === '/admin/comparisons') return { name: 'admin', view: 'comparisons', ...(comparisonModels.length ? { models: comparisonModels } : {}) }
    if (parts[0] === 'admin' && parts[1] === 'experiment-runs' && [2, 3].includes(parts.length)) return {
      name: 'admin', view: 'experiment-runs',
      ...(parts[2] ? { resourceId: parts[2] } : {}),
      ...(!parts[2] && params.get('focus') ? { focusCandidateId: params.get('focus')! } : {}),
      ...(['registered', 'unregistered'].includes(params.get('registrationState') ?? '')
        ? { registrationState: params.get('registrationState') as 'registered' | 'unregistered' } : {}),
      ...(['repository-analysis', 'offline-only', 'input-unsupported', 'schema-incompatible'].includes(params.get('compatibility') ?? '')
        ? { compatibility: params.get('compatibility') as 'repository-analysis' | 'offline-only' | 'input-unsupported' | 'schema-incompatible' } : {}),
      ...(['complete', 'invalid', 'failed'].includes(params.get('artifactState') ?? '')
        ? { artifactState: params.get('artifactState') as 'complete' | 'invalid' | 'failed' } : {}),
      ...(Number(params.get('offset')) > 0 ? { offset: Math.floor(Number(params.get('offset'))) } : {}),
    }
    if (path === '/admin/experiments') return { name: 'admin', view: 'experiments' }
    if (parts[0] === 'admin' && parts[1] === 'experiments' && parts.length === 3) return { name: 'admin', view: 'experiments', resourceId: parts[2] }
    if (path === '/admin/reports') return { name: 'report', view: 'overview' }
    if (parts[0] === 'admin' && parts[1] === 'reports' && parts.length === 4 && ['overview', 'commits', 'trends'].includes(parts[3])) return { name: 'report', runId: parts[2], view: parts[3] as 'overview' | 'commits' | 'trends' }
    if (['/reports', '/validation', '/trends'].includes(path)) return { name: 'report', view: path === '/trends' ? 'trends' : 'overview' }
    const projectRoot = parts[0] === 'projects' || parts[0] === 'repositories'
    if (projectRoot && parts[2] === 'prs' && parts.length === 6 && /^[A-Za-z0-9_.-]+$/.test(parts[3]) && /^[A-Za-z0-9_.-]+$/.test(parts[4]) && /^[1-9]\d*$/.test(parts[5])) return { name: 'pr-work', repositoryId: parts[1], owner: parts[3], repositoryName: parts[4], number: Number(parts[5]), ...(snapshotId ? { snapshotId } : {}), ...(mode ? { mode } : {}) }
    if (projectRoot && parts.length === 3 && ['overview', 'prs', 'trends', 'analyses'].includes(parts[2])) return { name: 'repository', repositoryId: parts[1], tab: parts[2] as 'overview' | 'prs' | 'trends' | 'analyses' }
    if (projectRoot && parts.length === 4 && parts[2] === 'trends') return { name: 'repository', repositoryId: parts[1], tab: 'trends', viewId: parts[3] }
    if (projectRoot && parts.length === 2) return { name: 'repository', repositoryId: parts[1], ...(params.get('buildTaskId') ? { buildTaskId: params.get('buildTaskId') as string } : {}) }
    if (projectRoot && parts[2] === 'compare' && parts.length === 5) return { name: 'comparison', repositoryId: parts[1], baseSyncId: parts[3], targetSyncId: parts[4] }
    if (projectRoot && parts[2] === 'analyses' && (parts[4] === 'commits' || parts[4] === 'plan') && [5, 6].includes(parts.length)) return { name: 'analysis', repositoryId: parts[1], viewSyncId: parts[3], view: parts[4], ...(parts[5] ? { commitId: parts[5] } : {}) }
    if (parts[0] === 'legacy' && parts[1] === 'sync' && parts.length === 4 && ['commits', 'plan'].includes(parts[3])) return { name: 'legacy-sync', syncId: parts[2], view: parts[3] as 'commits' | 'plan' }
    if ((parts[0] === 'reports' && parts.length === 3) || (parts[0] === 'lab' && parts[1] === 'history' && parts.length === 4)) {
      const [runId, view] = parts[0] === 'reports' ? parts.slice(1) : parts.slice(2)
      if (['overview', 'commits', 'trends'].includes(view)) return { name: 'report', runId, view: view as 'overview' | 'commits' | 'trends' }
    }
    if (/^\/(?:lab\/(?:models|predict|results|demo)|models|predict|predictions|settings|shortlist)(?:\/|$)/.test(path)) return { name: 'retired', hash }
    return { name: 'unknown', hash }
  } catch { return { name: 'unknown', hash } }
}
// 从页面到地址。新增路由也要检查反方向的解析，否则按钮点得开，刷新后却可能回不到原处。
export function hashFor(route: Route): string {
  switch (route.name) {
    case 'landing': return '#/'
    case 'login': {
      const params = new URLSearchParams()
      if (route.role) params.set('role', route.role)
      if (route.next) params.set('next', route.next)
      return params.size ? `#/login?${params}` : '#/login'
    }
    case 'docs': {
      const path = route.slug ? `#/docs/${encodeURIComponent(route.slug)}` : '#/docs'
      if (!route.section) return path
      const params = new URLSearchParams({ section: route.section })
      return `${path}?${params}`
    }
    case 'my-reviews': return '#/reviews'
    case 'my-data': {
      const params = new URLSearchParams()
      if (route.view) params.set('view', route.view)
      if (route.taskId) params.set('taskId', route.taskId)
      if (route.buildProjectId) params.set('buildProjectId', route.buildProjectId)
      if (route.datasetVersion) params.set('datasetVersion', route.datasetVersion)
      return params.size ? `#/my-data?${params}` : '#/my-data'
    }
    case 'my-data-clean': {
      const params = new URLSearchParams()
      if (route.version) params.set('version', route.version)
      if (route.recipe) params.set('recipe', route.recipe)
      return params.size ? `#/my-data/clean?${params}` : '#/my-data/clean'
    }
    case 'my-training': {
      const path = route.experimentId ? `#/my-training/${encodeURIComponent(route.experimentId)}` : '#/my-training'
      const params = new URLSearchParams()
      if (!route.experimentId && route.datasetVersion) params.set('datasetVersion', route.datasetVersion)
      if (!route.experimentId && route.method) params.set('method', route.method)
      if (!route.experimentId && route.schema) params.set('schema', route.schema)
      if (route.historyDatasetVersion) params.set('historyDatasetVersion', route.historyDatasetVersion)
      return params.size ? `${path}?${params}` : path
    }
    case 'algorithms': return route.method ? `#/algorithms/${encodeURIComponent(route.method)}` : '#/algorithms'
    case 'ide-plugin': return '#/plugins/vscode'
    case 'my-models': return '#/my-models'
    case 'my-predictions': {
      if (route.batchId) return `#/my-predictions/${encodeURIComponent(route.batchId)}`
      return route.datasetVersion
        ? `#/my-predictions?datasetVersion=${encodeURIComponent(route.datasetVersion)}`
        : '#/my-predictions'
    }
    case 'model-evaluation': {
      const params = new URLSearchParams()
      if (route.source) params.set('source', route.source)
      if (route.experimentId) params.set('experimentId', route.experimentId)
      if (route.taskId) params.set('taskId', route.taskId)
      if (route.modelId) params.set('modelId', route.modelId)
      if (route.batchId) params.set('batchId', route.batchId)
      return params.size ? `#/model-evaluation?${params}` : '#/model-evaluation'
    }
    case 'my-evaluation': {
      const params = new URLSearchParams()
      if (route.source) params.set('source', route.source)
      if (route.experimentId) params.set('experimentId', route.experimentId)
      if (route.taskId) params.set('taskId', route.taskId)
      if (route.batchId) params.set('batchId', route.batchId)
      if (route.modelId) params.set('modelId', route.modelId)
      if (route.datasetVersion) params.set('datasetVersion', route.datasetVersion)
      if (route.partition) params.set('partition', route.partition)
      if (route.splitPreset) params.set('splitPreset', route.splitPreset)
      return params.size ? `#/my-evaluation?${params}` : '#/my-evaluation'
    }
    case 'profile': return '#/profile'
    case 'research-line': return '#/research/line-model'
    case 'pr-work': {
      const base = `${route.repositoryId ? `#/projects/${encodeURIComponent(route.repositoryId)}/prs` : '#/reviews'}/${encodeURIComponent(route.owner)}/${encodeURIComponent(route.repositoryName)}/${route.number}`
      const query = new URLSearchParams()
      if (route.snapshotId) query.set('snapshotId', route.snapshotId)
      if (route.mode) query.set('mode', route.mode)
      return query.size ? `${base}?${query}` : base
    }
    case 'notifications': return '#/notifications'
    case 'repositories': return '#/projects'
    case 'sources': return '#/projects/new'
    case 'repository': {
      const base = `#/projects/${encodeURIComponent(route.repositoryId)}${route.tab ? `/${route.tab}${route.tab === 'trends' && route.viewId ? `/${encodeURIComponent(route.viewId)}` : ''}` : ''}`
      return route.buildTaskId ? `${base}?buildTaskId=${encodeURIComponent(route.buildTaskId)}` : base
    }
    case 'comparison': return `#/projects/${encodeURIComponent(route.repositoryId)}/compare/${encodeURIComponent(route.baseSyncId)}/${encodeURIComponent(route.targetSyncId)}`
    case 'analysis': return `#/projects/${encodeURIComponent(route.repositoryId)}/analyses/${encodeURIComponent(route.viewSyncId)}/${route.view}${route.commitId ? '/'+encodeURIComponent(route.commitId) : ''}`
    case 'report': return route.runId ? `#/admin/reports/${encodeURIComponent(route.runId)}/${route.view}` : '#/admin/reports'
    case 'admin': {
      const base = `#/admin/${route.view}`
      if (route.view === 'models' && route.resourceId) return `${base}/${encodeURIComponent(route.resourceId)}`
      if (route.view === 'models' && route.selectedModelId) return `${base}?selected=${encodeURIComponent(route.selectedModelId)}`
      if (route.view === 'datasets' && route.resourceId) return `${base}/${encodeURIComponent(route.resourceId)}${route.version ? `/${encodeURIComponent(route.version)}` : ''}`
      if (route.view === 'training' && route.resourceId) return `${base}/${encodeURIComponent(route.resourceId)}`
      if (route.view === 'training-experiment' && route.resourceId) return `${base}/${encodeURIComponent(route.resourceId)}`
      if (route.view === 'experiments' && route.resourceId) return `${base}/${encodeURIComponent(route.resourceId)}`
      if (route.view === 'comparisons' && route.models?.length) return `${base}?models=${encodeURIComponent(route.models.join(','))}`
      if (route.view === 'experiment-runs') {
        const params = new URLSearchParams()
        if (route.registrationState) params.set('registrationState', route.registrationState)
        if (route.compatibility) params.set('compatibility', route.compatibility)
        if (route.artifactState) params.set('artifactState', route.artifactState)
        if (route.offset) params.set('offset', String(route.offset))
        if (!route.resourceId && route.focusCandidateId) params.set('focus', route.focusCandidateId)
        const path = route.resourceId ? `${base}/${encodeURIComponent(route.resourceId)}` : base
        return params.size ? `${path}?${params}` : path
      }
      return base
    }
    case 'legacy-sync': return `#/legacy/sync/${encodeURIComponent(route.syncId)}/${route.view}`
    default: return route.hash
  }
}

/** 保留链接复制、修饰键和新标签页行为，普通点击使用工作区导航。 */
export function linkTo(route: Route, navigate: (route: Route) => void) {
  return {
    href: hashFor(route),
    onClick(event: MouseEvent<HTMLAnchorElement>) {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      navigate(route)
    },
  }
}
export function useRoute() {
  const { location, navigate } = useHashRouter()
  // 规范路径由结构化 route table 匹配；兼容别名、退役与未知地址回退到 parseHash。
  const route = routeFromLocation(location) ?? parseHash(`#${location.pathname}${location.search}`)
  const go = useCallback((next: Route, replace = false) => {
    navigate(hashFor(next).replace(/^#/, ''), { replace })
  }, [navigate])
  return { route, navigate: go }
}
