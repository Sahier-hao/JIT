import { Button } from '@/components/ui/button'
import { useRepository } from '@/features/projects/repositoryWorkspace'
import { RepositoryDatasetBuildDialog } from '@/features/datasets/components/RepositoryDatasetBuildDialog'

/** 从项目入口打开构建对话框时读取项目默认分支；仅在打开构建对话框后加载仓库读取模块。 */
export function ProjectBuildDialog({ projectId, initialTaskId, initialRepositoryUrl, initialBranch, onOpenChange, onCompleted, onRetried, onLoginRequired, onCancelSeed }: {
  projectId: string
  initialTaskId?: string
  initialRepositoryUrl?: string
  initialBranch?: string
  onOpenChange: (open: boolean) => void
  onCompleted: (datasetVersion: string) => void
  onRetried: (taskId: string) => void
  onLoginRequired: () => void
  onCancelSeed: () => void
}) {
  const seed = useRepository(initialTaskId ? '' : projectId)
  if (!initialTaskId && !seed.repository) {
    return <div className="flex flex-wrap items-center gap-2 text-sm text-foreground-3">
      {seed.state === 'error' ? <>
        <p role="alert">项目读取失败。{seed.error}</p>
        <Button type="button" variant="outline" size="sm" onClick={seed.retry}>重试读取项目</Button>
      </> : <p role="status">正在读取项目仓库…</p>}
      <Button type="button" variant="ghost" size="sm" onClick={onCancelSeed}>取消预填</Button>
    </div>
  }
  return <RepositoryDatasetBuildDialog
    key={initialTaskId ?? projectId}
    open
    initialTaskId={initialTaskId}
    projectId={projectId}
    onOpenChange={onOpenChange}
    onCompleted={onCompleted}
    onRetried={onRetried}
    onLoginRequired={onLoginRequired}
    initialRepositoryUrl={seed.repository?.url ?? initialRepositoryUrl}
    initialBranch={seed.repository ? seed.repository.defaultBranch ?? 'HEAD' : initialBranch}
  />
}
