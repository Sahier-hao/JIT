import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getRepositoryOverview, type RepositoryOverviewLanguage } from '@/features/projects/repositoryOverviewClient'
import { dominantRepositoryLanguage, type RepositoryLanguage } from '@/features/models/modelRecommendation'

export interface RepositoryLanguagesState {
  languages: RepositoryOverviewLanguage[]
  /** 仓库主导语言；概览尚未返回、失败或没有已知语言时为 null（视为未知，不阻塞、不报错）。 */
  dominant: RepositoryLanguage | null
  /** 概览请求是否已有结果（成功或失败）；失败同样按未知处理。 */
  loaded: boolean
}

/**
 * 轻量获取仓库主导语言，供模型推荐使用。
 * 请求失败静默视为未知：不展示错误、不阻塞模型选择。
 */
export function useRepositoryLanguages(repositoryId: string | null | undefined, enabled = true): RepositoryLanguagesState {
  const query = useQuery({
    queryKey: ['repository-languages', repositoryId],
    queryFn: ({ signal }) => getRepositoryOverview(repositoryId as string, false, signal),
    enabled: Boolean(repositoryId) && enabled,
    staleTime: 5 * 60_000,
    retry: false,
  })
  const languages = useMemo(() => query.data?.languages ?? [], [query.data])
  const dominant = useMemo(() => dominantRepositoryLanguage(languages), [languages])
  return { languages, dominant, loaded: query.isSuccess || query.isError }
}
