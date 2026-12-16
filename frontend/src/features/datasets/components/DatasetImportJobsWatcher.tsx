import { ApiError } from '@/lib/apiContract'
import { useDatasetImportJobs } from '@/features/datasets/datasetImportClient'
import { useEffect } from 'react'

export interface DatasetImportJobsState {
  loaded: boolean
  latestImported?: string
  backendTooOld: boolean
}

/** 在首屏关键内容绘制后再读取导入任务状态，避免导入任务查询进入首屏依赖图。 */
export function DatasetImportJobsWatcher({ account, onChange }: {
  account: string | null
  onChange: (state: DatasetImportJobsState) => void
}) {
  const importJobs = useDatasetImportJobs(account)
  const latestImported = importJobs.data?.find(task => task.status === 'completed')?.taskId
  const backendTooOld = importJobs.error instanceof ApiError && [404, 405].includes(importJobs.error.status)
  const loaded = Boolean(importJobs.data) || Boolean(importJobs.error)
  useEffect(() => {
    onChange({ loaded, latestImported, backendTooOld })
  }, [loaded, latestImported, backendTooOld, onChange])
  return null
}
