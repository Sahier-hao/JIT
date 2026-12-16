import { AlertDialog, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { LoaderCircle } from 'lucide-react'

/** 删除数据版本确认框：仅在用户触发删除时加载，首屏不携带对话框运行时。 */
export function DatasetDeleteDialog({ busy, onCancel, onConfirm }: {
  busy: boolean
  onCancel: () => void
  onConfirm: () => void
}) {
  return <AlertDialog open onOpenChange={open => { if (!open) onCancel() }}>
    <AlertDialogContent className="max-h-[90vh] overflow-auto" style={{ width: 'min(92vw, 460px)', maxWidth: 'none' }}>
      <AlertDialogHeader><AlertDialogTitle>删除这个数据版本？</AlertDialogTitle><AlertDialogDescription>会删除该版本的登记、提交特征和文件，无法恢复；被模型或分析引用的版本会被拒绝。</AlertDialogDescription></AlertDialogHeader>
      <AlertDialogFooter><Button onClick={onCancel} variant="outline" type="button">取消</Button><Button variant="destructive" onClick={onConfirm} disabled={busy} type="button">{busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}确认删除</Button></AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
}
