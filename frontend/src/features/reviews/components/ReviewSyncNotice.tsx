import { Button } from '@/components/ui/button'
import { RefreshCw } from 'lucide-react'

import { useReviewSync } from '@/features/reviews/reviewSync'

const preview = (value: string) => value.length > 160 ? `${value.slice(0, 160)}…` : value

export function ReviewSyncNotice({ account }: { account: string | null }) {
  const { state, refresh, resolve } = useReviewSync(account)
  if (!account) return null
  if (!state.conflicts.length && state.status === 'idle') return null
  return <section className="grid gap-2 rounded-lg border border-border-soft bg-sunken p-3 text-xs" aria-label="工作单同步">
    <div className="flex flex-wrap items-center gap-2">
      <span className={state.status === 'error' || state.status === 'conflict' ? 'text-rose-deep' : 'text-foreground-2'}>
        {state.status === 'syncing' ? '正在同步工作单'
          : state.status === 'offline' ? '网络不可用，草稿保留在本机，恢复后自动同步'
            : state.status === 'error' ? `同步失败：${state.error}`
              : state.status === 'conflict' ? `${state.conflicts.length} 个工作单存在服务端与本机差异`
                : `${state.pending} 个工作单等待同步`}
      </span>
      <Button size="sm" variant="outline" type="button" onClick={() => void refresh()} disabled={state.status === 'syncing'}>
        <RefreshCw aria-hidden="true" focusable="false" strokeWidth={1.5}/>重试同步
      </Button>
    </div>
    {state.conflicts.map(conflict => <div key={conflict.key} className="grid gap-2 rounded-sm border border-border-soft bg-card p-2">
      <code className="font-mono text-[11px] text-foreground-3">{conflict.key}</code>
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="grid gap-1">
          <span className="font-medium text-foreground-2">本机草稿 · {conflict.local.savedAt ? new Date(conflict.local.savedAt).toLocaleString('zh-CN') : '未记录时间'}</span>
          <p className="whitespace-pre-wrap text-foreground-3">{preview(conflict.local.rounds[conflict.local.viewedSnapshotId]?.scratch ?? '') || '无个人笔记'}</p>
        </div>
        <div className="grid gap-1">
          <span className="font-medium text-foreground-2">服务端版本 · {new Date(conflict.server.savedAt).toLocaleString('zh-CN')}</span>
          <p className="whitespace-pre-wrap text-foreground-3">{preview(conflict.server.work.rounds[conflict.server.work.viewedSnapshotId]?.scratch ?? '') || '无个人笔记'}</p>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" type="button" onClick={() => void resolve(conflict.key, 'local')}>保留本机并覆盖服务端</Button>
        <Button size="sm" variant="outline" type="button" onClick={() => void resolve(conflict.key, 'server')}>使用服务端版本</Button>
      </div>
    </div>)}
  </section>
}
