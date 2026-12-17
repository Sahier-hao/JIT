import { ApiError } from '@/lib/apiContract'
import { useDatasetImportJobs } from '@/features/datasets/datasetImportClient'
import { useEffect, useMemo } from 'react'

export interface DatasetImportJobsState {
  loaded: boolean
  latestImported?: string
  latestImportedVersions: string[]
  backendTooOld: boolean
}

/** 在首屏关键内容绘制后再读取导入任务状态，避免导入任务查询进入首屏依赖图。 */
export function DatasetImportJobsWatcher({ account, onChange }: {
  account: string | null
  onChange: (state: DatasetImportJobsState) => void
}) {
  const importJobs = useDatasetImportJobs(account)
  const completed = importJobs.data?.find(task => task.status === 'completed')
  const latestImported = completed?.taskId
  const latestImportedVersions = useMemo(() => completed
    ? Array.from(new Set([
      ...(completed.preferredVersion ? [completed.preferredVersion] : []),
      ...completed.versions.map(item => item.version),
    ]))
    : [], [completed])
  const backendTooOld = importJobs.error instanceof ApiError && [404, 405].includes(importJobs.error.status)
  const loaded = Boolean(importJobs.data) || Boolean(importJobs.error)
  useEffect(() => {
    onChange({ loaded, latestImported, latestImportedVersions, backendTooOld })
  }, [loaded, latestImported, latestImportedVersions, backendTooOld, onChange])
  return null
}
