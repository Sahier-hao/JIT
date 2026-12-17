import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { DatasetRowsTable } from '@/features/datasets/mydata/DatasetRowsTable'
import { datasetTitle } from '@/features/datasets/mydata/format'
import type { UserDataset } from '@/features/account/userClient'

/** 数据明细对话框：仅在用户打开时加载，行表格与对话框运行时延后到交互阶段。 */
export function DatasetRowsDialog({ dataset, onClose }: { dataset: UserDataset; onClose: () => void }) {
  return <Dialog open onOpenChange={open => { if (!open) onClose() }}>
    <DialogContent aria-describedby={undefined} className="max-h-[92dvh] grid-rows-[auto_minmax(0,1fr)] gap-0 overflow-hidden p-0"
      style={{ width: 'min(96vw, 1240px)', maxWidth: 'none' }}>
      <DialogHeader className="border-b border-border-soft px-5 py-4 pr-12">
        <DialogTitle className="text-base">数据明细</DialogTitle>
        <p className="mt-1 min-w-0 truncate text-xs text-foreground-3" title={dataset.version}>
          {datasetTitle(dataset)} · <code className="font-mono text-[11px]">{dataset.version}</code>
        </p>
      </DialogHeader>
      <div className="min-h-0 overflow-hidden p-5"><DatasetRowsTable version={dataset.version} expanded/></div>
    </DialogContent>
  </Dialog>
}
