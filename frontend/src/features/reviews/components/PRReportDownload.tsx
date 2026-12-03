import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import { FailureNotice } from '@/components/shared/Feedback'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { saveDownload } from '@/lib/apiClient'

export function PRReportDownload({ snapshotId, syncId }: { snapshotId: string; syncId: string }) {
  const active = useRef<AbortController | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>(null)
  useEffect(() => () => active.current?.abort(), [])

  async function download(kind: 'report' | 'bundle') {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    setPending(true)
    setError(null)
    try {
      await saveDownload(`/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/analyses/${encodeURIComponent(syncId)}/export/${kind}`, controller.signal)
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure)
    } finally {
      active.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <>
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button type="button" size="sm" variant="outline" disabled={pending}>
          <Download aria-hidden="true"/>{pending ? '正在下载' : '下载分析'}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={() => void download('report')}>VS Code 报告</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => void download('bundle')}>CLI 分析包</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    {error ? <div className="w-full" role="alert"><FailureNotice error={error}/></div> : null}
  </>
}
