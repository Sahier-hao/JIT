import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { ArrowDown, ArrowUp, CalendarDays, CopyX, Plus, Rows3, SlidersHorizontal, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'
import type { UserDataset } from '@/features/account/userClient'
import { CurationRuleEditor } from '@/features/datasets/components/CurationRuleEditor'
import {
  CURATION_OPERATIONS, operationLabel, ruleSummary,
  type CurationOperationId, type CurationRuleInput, type CurationStepDraft,
} from '@/features/datasets/curationEditor'

const OPERATION_ICONS: Record<CurationOperationId, typeof SlidersHorizontal> = {
  'quantile-range': SlidersHorizontal,
  'keep-range': Rows3,
  'keep-date': CalendarDays,
  'drop-missing': CopyX,
  'drop-duplicates': CopyX,
  'min-value': ArrowDown,
  'max-value': ArrowUp,
}

function IconButton({ label, disabled, onClick, className, children }: {
  label: string
  disabled?: boolean
  onClick: () => void
  className?: string
  children: ReactNode
}) {
  return <Tooltip><TooltipTrigger asChild>
    <Button type="button" variant="ghost" size="icon-sm" aria-label={label} disabled={disabled} onClick={onClick} className={className}>
      {children}
    </Button>
  </TooltipTrigger><TooltipContent>{label}</TooltipContent></Tooltip>
}

function AddOperationMenu({ dataset, onAdd, trigger }: {
  dataset: UserDataset
  onAdd: (operation: CurationOperationId) => void
  trigger: ReactNode
}) {
  return <DropdownMenu>
    <DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="w-64">
      <DropdownMenuLabel className="text-[11px] font-medium text-foreground-4">添加清洗操作</DropdownMenuLabel>
      {CURATION_OPERATIONS.map(operation => {
        const Icon = OPERATION_ICONS[operation.id]
        const needsField = operation.id !== 'drop-duplicates' && operation.id !== 'keep-date'
        return <DropdownMenuItem key={operation.id} className="items-start gap-2.5 py-2"
          aria-label={operation.label}
          disabled={needsField && !dataset.featureFields.length}
          onSelect={() => onAdd(operation.id)}>
          <Icon aria-hidden="true" className="mt-0.5 text-foreground-3" size={15}/>
          <span className="grid gap-0.5">
            <span className="text-sm text-foreground">{operation.label}</span>
            <span className="text-[11px] leading-snug text-foreground-3">{operation.summary}</span>
          </span>
        </DropdownMenuItem>
      })}
    </DropdownMenuContent>
  </DropdownMenu>
}

/** 清洗操作序列：按顺序执行，可调整顺序、删除或继续添加。 */
export function CurationSteps({ dataset, steps, busy, onAdd, onChange, onMove, onRemove }: {
  dataset: UserDataset
  steps: CurationStepDraft[]
  busy?: boolean
  onAdd: (operation: CurationOperationId) => void
  onChange: (key: string, rule: CurationRuleInput) => void
  onMove: (index: number, direction: -1 | 1) => void
  onRemove: (key: string) => void
}) {
  return <TooltipProvider delayDuration={200}><section className="grid gap-3" aria-labelledby="curation-operations">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-baseline gap-2">
        <h2 id="curation-operations" className="text-sm font-semibold text-foreground">操作序列</h2>
        <span className="text-[11px] tabular-nums text-foreground-4">{steps.length} 步 · 按顺序执行</span>
      </div>
      <AddOperationMenu dataset={dataset} onAdd={onAdd}
        trigger={<Button type="button" variant="outline" size="sm" disabled={busy}><Plus aria-hidden="true"/>添加操作</Button>}/>
    </div>

    {steps.length ? <div className="grid gap-3">{steps.map((step, index) => <article key={step.key}
      className="grid gap-3 rounded-xl border border-border-soft bg-card p-4 shadow-sm transition-colors focus-within:border-border-strong hover:border-border-strong">
      <header className="flex min-w-0 items-start gap-3">
        <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft text-[11px] font-semibold tabular-nums text-accent">{index + 1}</span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-semibold text-foreground">{operationLabel(step.rule.id)}</h3>
          <p className="mt-0.5 truncate text-xs text-foreground-3">{ruleSummary(step.rule)}</p>
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
          <IconButton label="上移" disabled={index === 0 || Boolean(busy)} onClick={() => onMove(index, -1)}>
            <ArrowUp aria-hidden="true" size={15}/>
          </IconButton>
          <IconButton label="下移" disabled={index === steps.length - 1 || Boolean(busy)} onClick={() => onMove(index, 1)}>
            <ArrowDown aria-hidden="true" size={15}/>
          </IconButton>
          <IconButton label="删除操作" disabled={Boolean(busy)} onClick={() => onRemove(step.key)} className="hover:text-rose">
            <Trash2 aria-hidden="true" size={15}/>
          </IconButton>
        </div>
      </header>
      <CurationRuleEditor rule={step.rule} dataset={dataset} onChange={rule => onChange(step.key, rule)}/>
    </article>)}</div>
      : <div className="grid justify-items-start gap-3 rounded-xl border border-dashed border-border-strong bg-sunken/40 p-6">
        <div>
          <p className="text-sm font-medium text-foreground">还没有清洗操作</p>
          <p className="mt-1 text-xs text-foreground-3">添加操作后先预览，再生成新版本。</p>
        </div>
        <AddOperationMenu dataset={dataset} onAdd={onAdd}
          trigger={<Button type="button" variant="outline" size="sm" disabled={busy}><Plus aria-hidden="true"/>添加第一个操作</Button>}/>
      </div>}
  </section></TooltipProvider>
}
