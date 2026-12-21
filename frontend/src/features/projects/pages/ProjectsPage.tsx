import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { AlertDialog, AlertDialogContent, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'

import { Button } from '@/components/ui/button'
import { LoaderCircle, Plus, Folder, ArrowRight, Settings } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'

import { useEffect, useState } from 'react'



import { EmptyState, LoadingNotice } from '@/components/shared/Feedback'

import { repositoryRoute, type Route } from '@/app/navigation'
import { deleteRepository, renameRepository } from '@/features/projects/projectClient'
import { projectStatus, type ProjectTone } from '@/features/projects/projectStatus'
import { useRepositories, type RepositoryView } from '@/features/projects/repositoryWorkspace'
import { displayTime } from '@/lib/domain'
import { ACTIVE_STATUSES } from '@/features/projects/repositoryContract'
import { NewProjectDialog } from '@/features/projects/components/NewProjectDialog'

import { cn } from '@/lib/utils'

// 项目状态圆点的颜色映射：运行中=蓝、已有成功结果/健康=青、失败=红、等待/无结果=灰。
const TONE_DOT: Record<ProjectTone, string> = {
  active: 'bg-blue',
  ok: 'bg-teal',
  alert: 'bg-rose',
  muted: 'bg-foreground-4',
}

// 项目列表页：展示仓库项目卡片，并承载新建项目对话框、重命名与删除操作。
// 数据来自 useRepositories（React Query）；本组件只维护菜单、编辑、确认框和提交中的局部 UI 状态。
// createOpen 为 true 时（地址 #/projects/new 对应的路由），页面挂载后自动打开“新建项目”对话框。
export function ProjectsPage({ navigate, createOpen = false }: { navigate: (route: Route, replace?: boolean) => void; createOpen?: boolean }) {
  // 项目列表及加载/错误/重试能力由 Hook 统一提供；重命名、删除后也通过它刷新。
  const repositories = useRepositories()
  // menuFor 记录当前展开“管理项目”菜单的项目 id；空字符串表示没有菜单打开。
  const [menuFor, setMenuFor] = useState('')
  // renamingId 是正在重命名的项目 id；draft 是该行输入框中的临时显示名。
  const [renamingId, setRenamingId] = useState('')
  const [draft, setDraft] = useState('')
  // confirmingId 是正在确认删除的项目 id；非空时展示二次确认对话框。
  const [confirmingId, setConfirmingId] = useState('')
  // busy 表示重命名或删除请求进行中，防止重复提交；editorError 展示对应操作的失败原因。
  const [busy, setBusy] = useState(false)
  const [editorError, setEditorError] = useState('')
  // 新建项目对话框是否打开；直接从 #/projects/new 进入时由 createOpen 初始化为 true。
  const [creating, setCreating] = useState(Boolean(createOpen))
  // 地址栏入口 createOpen 变化时同步弹窗开关（例如从“新建”路由后退回项目列表）。
  useEffect(() => { setCreating(Boolean(createOpen)) }, [createOpen])

  // 以下汇总仅用于列表顶部的统计文案：总提交数、高风险数和正在分析的项目数。
  const items = repositories.items
  const commits = items.reduce((sum, item) => sum + item.commitCount, 0)
  const high = items.reduce((sum, item) => sum + item.distribution.high, 0)
  // latestSync 是项目最近一次同步作业；状态属于 ACTIVE_STATUSES 时计为“正在分析”。
  const running = items.filter(item => {
    const job = item.latestSync
    return job != null && (ACTIVE_STATUSES as readonly string[]).includes(job.status)
  }).length

  // 统一的列表刷新入口：调用 useRepositories 暴露的 retry 重新拉取项目列表。
  function reload() {
    repositories.retry()
  }

  // 打开某一行的重命名表单：先关闭菜单与删除确认，清空旧错误，并用当前显示名填充草稿。
  function startRename(repo: RepositoryView) {
    setMenuFor('')
    setConfirmingId('')
    setEditorError('')
    setDraft(repo.displayName)
    setRenamingId(repo.repositoryId)
  }

  // 打开删除确认对话框：先关闭重命名编辑与菜单状态，避免两个编辑区同时出现。
  function startDelete(repo: RepositoryView) {
    setMenuFor('')
    setRenamingId('')
    setEditorError('')
    setConfirmingId(repo.repositoryId)
  }

  // 提交重命名：成功后收起编辑状态并刷新列表；失败时保留表单并显示服务端原因。
  async function saveName(repositoryId: string) {
    // busy 为真时忽略重复触发，防止同一个项目的保存请求被并发提交。
    if (busy) return
    setBusy(true)
    setEditorError('')
    try {
      // 请求层只提交显示名（trim 后），地址、标识与历史分析都不变。
      await renameRepository(repositoryId, draft)
      // 成功后退出编辑态并让列表重新取数，展示新的显示名。
      setRenamingId('')
      reload()
    } catch (failure) {
      // 保留编辑框并把错误信息显示在表单内，方便用户修改后重试。
      setEditorError(failure instanceof Error ? failure.message : '重命名失败')
    } finally {
      setBusy(false)
    }
  }

  // 确认删除项目：成功则关闭确认框并刷新列表；失败则保留对话框显示错误。
  async function removeProject(repositoryId: string) {
    // 与重命名共用 busy 锁，避免同一时刻发起两个修改请求。
    if (busy) return
    setBusy(true)
    setEditorError('')
    try {
      // 删除是硬删除：项目及其分析记录、提交数据都会被移除，仓库本身不受影响。
      await deleteRepository(repositoryId)
      // 成功后收起确认框并刷新列表（该项目会从列表中消失）。
      setConfirmingId('')
      reload()
    } catch (failure) {
      // 服务端拒绝（例如仍有进行中的分析）时在确认框内展示原因。
      setEditorError(failure instanceof Error ? failure.message : '删除失败')
    } finally {
      setBusy(false)
    }
  }

  // 以下是页面渲染：顶部“新建项目”按钮、加载/错误/空状态、项目卡片，
  // 以及每张卡片内的重命名表单与删除确认框；新建项目使用统一的对话框组件。
  return <section className="grid gap-4">
    <WorkspacePageHeader title="项目" actions={<>
      <Button variant="default" onClick={() => setCreating(true)} type="button"><Plus aria-hidden="true" size={15}/>新建项目</Button>
    </>}/>

      {repositories.state === 'loading' && !items.length ? <LoadingNotice label="正在读取项目"/> : repositories.state === 'error' ? <EmptyState title="项目读取失败" description={repositories.error} tone="alert"><Button onClick={repositories.retry} variant="outline" type="button">重新加载</Button></EmptyState> : items.length ? <>
        <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs text-foreground-3">
          <span className="text-sm font-medium text-foreground-2">全部项目</span>
          <span>{items.length} 个项目 · {commits.toLocaleString()} 个已分析提交{high ? ` · ${high.toLocaleString()} 个高风险` : ''}{running ? ` · ${running} 个正在分析` : ''}</span>
        </div>
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,18rem),1fr))] gap-4">{items.map(repo => {
          const job = repo.latestSync
          const status = projectStatus(repo, job)
          const editing = renamingId === repo.repositoryId
          const confirming = confirmingId === repo.repositoryId
          return <article className={cn('relative min-w-0 rounded-xl border bg-card p-card hover:border-foreground-4', editing || confirming ? 'border-accent' : 'border-border-soft')} key={repo.repositoryId}>
            <Button variant="ghost" type="button" className="h-auto min-w-0 block w-full whitespace-normal border-0 bg-transparent text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" onClick={() => navigate(repositoryRoute(repo.repositoryId))} aria-label={`打开项目 ${repo.displayName}`}>
              <div className="flex items-center justify-between gap-2 pr-10">
                <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent"><Folder aria-hidden="true" focusable="false" strokeWidth={1.5} size={20}/></span>
                <span className="inline-flex items-center gap-1.5 text-xs text-foreground-3"><span className={cn('size-1.5 rounded-full', TONE_DOT[status.tone])}/>{status.label}</span>
              </div>
              <h2 className="mt-3 truncate text-base font-semibold text-foreground">{repo.displayName}</h2>
              <p className="mt-1 truncate text-xs text-foreground-3">{repo.url}</p>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-foreground-3">
                <span><b className="text-sm font-semibold text-foreground">{repo.commitCount.toLocaleString()}</b> 个已分析提交</span>
                {repo.viewSyncId ? <span><b className="text-sm font-semibold text-foreground">{repo.distribution.high.toLocaleString()}</b> 个高风险</span> : null}
              </div>
              <div className="mt-4 flex items-center justify-between border-t border-border-soft pt-3 text-xs text-foreground-2"><span>打开项目</span><ArrowRight aria-hidden="true" focusable="false" strokeWidth={1.5} size={14}/></div>
              <small className="mt-2 block text-xs text-foreground-4">最近请求 · {repo.latestSyncAt ? displayTime(repo.latestSyncAt) : '尚未分析'}</small>
            </Button>
            <div className="absolute right-2 top-2">
              <DropdownMenu modal={false} open={menuFor === repo.repositoryId} onOpenChange={open => setMenuFor(open ? repo.repositoryId : '')}><DropdownMenuTrigger asChild><Button aria-label={`管理项目 ${repo.displayName}`} title={`管理项目 ${repo.displayName}`} variant="ghost" size="icon-sm" type="button">{<Settings aria-hidden="true" focusable="false" strokeWidth={1.5} size={16}/>}</Button></DropdownMenuTrigger><DropdownMenuContent align="end">{([{ key: 'rename', label: '重命名' }, { key: 'delete', label: '删除项目', danger: true }]).map(item => <DropdownMenuItem key={item.key} disabled={'disabled' in item && item.disabled === true} variant={'danger' in item && item.danger ? 'destructive' : 'default'} onSelect={() => (key => { if (key === 'rename') startRename(repo); else startDelete(repo) })(item.key)}>{item.label}</DropdownMenuItem>)}</DropdownMenuContent></DropdownMenu>
            </div>
            {editing ? <form className="mt-4 grid gap-2.5 border-t border-border-soft pt-4" onSubmit={event => { event.preventDefault(); void saveName(repo.repositoryId) }}>
              <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">项目显示名</span><Input aria-label="项目显示名" value={draft} maxLength={80} autoFocus onChange={event => setDraft(event.target.value)}/></label>
              {editorError ? <p className="text-xs text-rose" role="alert">{editorError}</p> : null}
              <div className="flex flex-wrap gap-2">
                <Button variant='default' type="submit" disabled={Boolean(busy)}>{busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}{busy ? '正在保存…' : '保存名称'}</Button>
                <Button onClick={() => setRenamingId('')} variant="outline" type="button">取消</Button>
              </div>
            </form> : null}
            {confirming ? <AlertDialog open onOpenChange={open => { if (!open) setConfirmingId(''); }}><AlertDialogContent aria-label="确认删除项目" aria-describedby={undefined}>
              <AlertDialogHeader><AlertDialogTitle className="text-sm font-semibold text-rose-deep">删除「{repo.displayName}」？</AlertDialogTitle></AlertDialogHeader>
              <p className="text-xs leading-body text-foreground-2">项目、全部分析记录与提交数据会被删除，无法恢复。仓库本身不受影响。</p>
              {editorError ? <p className="text-xs text-rose" role="alert">{editorError}</p> : null}
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => void removeProject(repo.repositoryId)} variant="destructive" disabled={Boolean(busy)} type="button">{busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}{busy ? '正在删除…' : '确认删除'}</Button>
                <Button onClick={() => setConfirmingId('')} variant="outline" type="button">取消</Button>
              </div>
            </AlertDialogContent></AlertDialog> : null}
          </article>
        })}</div>
      </> : <EmptyState title="还没有项目" description="通过「新建项目」登记一个公开仓库，开始查看分支和 PR。"/>}

    <NewProjectDialog open={creating} onOpenChange={next => { setCreating(next); if (!next && createOpen) navigate({ name: 'repositories' }, true) }} navigate={navigate}/>
  </section>
}
