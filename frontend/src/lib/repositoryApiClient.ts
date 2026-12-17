import { apiRequest, type ApiRequest } from '@/lib/apiClient'
import { parseSync, parseSyncPage, parseSyncCommitPage, syncBody, type SyncCommitPage, type SyncPage, type SyncView, type SyncStrategy } from '@/features/projects/repositoryContract'

export type { ApiRequest }

export interface SyncForm {
  modelId?: string
  algorithm?: string
  repositoryUrl: string
  branch: string
  /** 留空表示全部历史；服务端不再按固定 90 天截断。 */
  since?: string
  until?: string
  commitLimit?: string
  strategy: SyncStrategy
  splitPreset?: string
  maturityPolicy?: 'mature-only' | 'include-immature'
}

export function createRepositorySync(
  form: SyncForm,
  signal?: AbortSignal,
): Promise<SyncView> {
  return apiRequest({ path: '/api/v1/repository-syncs', method: 'POST', signal, body: syncBody(form) })
    .then(parseSync)
}

export function fetchRepositorySyncs(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<SyncPage> {
  return apiRequest({
    path: `/api/v1/repository-syncs?limit=${limit}&offset=${offset}`,
    method: 'GET',
    signal,
  }).then(parseSyncPage)
}

export function fetchRepositorySync(syncId: string, signal?: AbortSignal): Promise<SyncView> {
  return apiRequest({
    path: `/api/v1/repository-syncs/${encodeURIComponent(syncId)}`,
    method: 'GET',
    signal,
  }).then(parseSync)
}

/** 一页最多 200 条；工作台首屏只取一页，并在界面上如实给出"已显示/共多少"。 */
export function fetchRepositorySyncCommits(
  syncId: string,
  limit = 200,
  offset = 0,
  signal?: AbortSignal,
): Promise<SyncCommitPage> {
  return apiRequest({
    path: `/api/v1/repository-syncs/${encodeURIComponent(syncId)}/commits?limit=${limit}&offset=${offset}`,
    method: 'GET',
    signal,
  }).then(parseSyncCommitPage)
}
