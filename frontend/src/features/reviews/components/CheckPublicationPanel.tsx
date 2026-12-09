import { AlertDialog, AlertDialogContent } from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { RefreshCw } from 'lucide-react'

import { useEffect, useState } from 'react'

import { displayTime } from '@/lib/domain'
import { getCheckPublication, updateCheckPublication, type CheckPublication } from '@/features/projects/projectActivityClient'

const statusLabel: Record<string, string> = {
  pending: '等待发布或重试',
  completed: '最近发布成功',
  failed: '发布失败',
  stopped: '发布已停止',
}
const message = (error: unknown) => error instanceof Error ? error.message : '操作失败，请重试'

/** 项目 GitHub Check 发布：只对所有者显示开关，开启前必须确认公开提示。 */
export function CheckPublicationPanel({ repositoryId }: { repositoryId: string }) {
  const [value, setValue] = useState<CheckPublication | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    getCheckPublication(repositoryId, controller.signal)
      .then(next => { if (!controller.signal.aborted) setValue(next) })
      .catch(failure => { if (!controller.signal.aborted) { setError(message(failure)) } })
    return () => controller.abort()
  }, [repositoryId, attempt])

  async function change(enabled: boolean) {
    setBusy(true); setError('')
    try {
      setValue(await updateCheckPublication(repositoryId, enabled, enabled))
      setConfirm(false)
    } catch (failure) {
      setConfirm(false)
      setError(message(failure))
    } finally {
      setBusy(false)
    }
  }

  if (!value) return error ? <p role="alert" className="text-xs text-rose">{error}</p> : null
  const publication = value.lastPublication
  return <section className="grid gap-2 rounded-sm border border-border-soft p-2.5" aria-label="GitHub Check 发布">
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="text-sm font-medium text-foreground">GitHub Check 发布</h3>
      <Badge variant="secondary">{value.enabled ? '已开启' : '未开启'}</Badge>
      {value.enabled && value.githubLogin ? <span className="text-xs text-foreground-3">GitHub：{value.githubLogin}</span> : null}
      <Button size="sm" variant="ghost" type="button" className="ml-auto" onClick={() => setAttempt(attempt + 1)} aria-label="刷新 Check 发布状态">
        <RefreshCw aria-hidden="true" focusable="false" strokeWidth={1.5}/>刷新
      </Button>
    </div>
    {value.canManage ? <div className="flex flex-wrap items-center gap-2">
      {value.enabled
        ? <Button size="sm" variant="outline" disabled={busy} type="button" onClick={() => void change(false)}>关闭 Check 发布</Button>
        : <Button size="sm" variant="default" disabled={busy} type="button" onClick={() => setConfirm(true)}>开启 Check 发布</Button>}
    </div> : value.reason ? <p className="text-xs text-foreground-3">{value.reason}</p> : null}
    {publication ? <p className={publication.status === 'failed' || publication.status === 'stopped' ? 'text-xs text-rose' : 'text-xs text-foreground-3'}>
      {statusLabel[publication.status] ?? publication.status}
      {publication.errorMessage ? `：${publication.errorMessage}` : ''}
      {publication.updatedAt ? ` · ${displayTime(publication.updatedAt)}` : ''}
    </p> : null}
    {error ? <p role="alert" className="text-xs text-rose">{error}</p> : null}
    {confirm ? <AlertDialog open onOpenChange={open => { if (!open) setConfirm(false); }}>
      <AlertDialogContent aria-label="确认 GitHub Check 发布" aria-describedby={undefined}>
        <strong className="text-sm font-semibold text-foreground">模型名称和分数将公开显示在 GitHub</strong>
        <p className="text-xs leading-body text-foreground-2">只在后台自动分析完成时发布中立 Check，不影响合并；手动单条和批量分析不会发布。</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="default" disabled={busy} type="button" onClick={() => void change(true)}>确认开启</Button>
          <Button variant="outline" disabled={busy} type="button" onClick={() => setConfirm(false)}>取消</Button>
        </div>
      </AlertDialogContent>
    </AlertDialog> : null}
  </section>
}
