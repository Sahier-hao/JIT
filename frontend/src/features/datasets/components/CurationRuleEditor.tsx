import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { DatePicker } from '@/components/ui/date-picker'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Check, ChevronDown, X } from 'lucide-react'
import { useState } from 'react'
import type { UserDataset } from '@/features/account/userClient'
import type { CurationRuleInput } from '@/features/datasets/curationEditor'

function FieldShell({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="grid min-w-0 gap-1.5">
    <span className="text-[11px] font-medium tracking-wide text-foreground-4">{label}</span>
    {children}
  </label>
}

function MissingFieldsPicker({ dataset, fields, onChange }: {
  dataset: UserDataset
  fields: string[]
  onChange: (fields: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const toggle = (field: string) => onChange(fields.includes(field)
    ? fields.filter(item => item !== field)
    : [...fields, field])
  return <div className="grid gap-1.5 sm:max-w-[22rem]">
    <span className="text-[11px] font-medium tracking-wide text-foreground-4">字段</span>
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button type="button" variant="outline" className="h-9 justify-between gap-2 text-sm font-normal" disabled={!dataset.featureFields.length}>
          <span className={fields.length ? 'truncate text-foreground' : 'text-foreground-3'}>
            {fields.length ? fields.join('、') : '选择字段'}
          </span>
          <ChevronDown aria-hidden="true" className="text-foreground-4" size={15}/>
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[min(88vw,360px)] p-1.5">
        <div className="max-h-64 overflow-auto">
          {dataset.featureFields.map(field => <label key={field} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-sunken">
            <Checkbox checked={fields.includes(field)} onCheckedChange={() => toggle(field)}/>
            <code className="font-mono text-[11px]">{field}</code>
          </label>)}
        </div>
        <div className="mt-1.5 flex justify-end border-t border-border-soft pt-1.5">
          <Button size="sm" type="button" onClick={() => setOpen(false)}><Check aria-hidden="true" size={14}/>完成</Button>
        </div>
      </PopoverContent>
    </Popover>
    {fields.length ? <div className="flex flex-wrap gap-1.5">{fields.map(field => <span key={field} className="inline-flex items-center gap-1 rounded-md bg-soft px-2 py-1 font-mono text-[11px] text-foreground-2">
      {field}
      <Button type="button" variant="ghost" size="icon-xs" className="text-foreground-4 hover:text-rose" aria-label={`移除字段 ${field}`} onClick={() => toggle(field)}><X aria-hidden="true" size={12}/></Button>
    </span>)}</div> : null}
  </div>
}

/** 一条清洗规则的参数编辑区；规则类型由步骤决定，切换类型请删除后重新添加。 */
export function CurationRuleEditor({ rule, dataset, onChange }: {
  rule: CurationRuleInput
  dataset: UserDataset
  onChange: (rule: CurationRuleInput) => void
}) {
  if (rule.id === 'drop-duplicates') {
    return <p className="text-xs leading-relaxed text-foreground-3">按提交 ID 去重，保留首次出现的记录。</p>
  }
  if (rule.id === 'drop-missing') {
    return <MissingFieldsPicker dataset={dataset} fields={rule.fields ?? []} onChange={fields => onChange({ ...rule, fields })}/>
  }
  if (rule.id === 'keep-date') {
    return <div className="grid gap-3 sm:max-w-[24rem] sm:grid-cols-2">
      <FieldShell label="开始日期">
        <DatePicker ariaLabel="开始日期" placeholder="选择日期" size="sm" value={rule.start ?? ''} max={rule.end}
          onChange={value => onChange({ ...rule, start: value || undefined })}/>
      </FieldShell>
      <FieldShell label="结束日期">
        <DatePicker ariaLabel="结束日期" placeholder="选择日期" size="sm" value={rule.end ?? ''} min={rule.start}
          onChange={value => onChange({ ...rule, end: value || undefined })}/>
      </FieldShell>
    </div>
  }
  if (rule.id === 'quantile-range') {
    return <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
      <FieldShell label="特征">
        <Select value={rule.field ?? ''} onValueChange={field => onChange({ ...rule, field })}>
          <SelectTrigger aria-label="分位区间特征"><SelectValue/></SelectTrigger>
          <SelectContent>{dataset.featureFields.map(field => <SelectItem key={field} value={field}>{field}</SelectItem>)}</SelectContent>
        </Select>
      </FieldShell>
      <FieldShell label="下分位 %">
        <Input aria-label="下分位百分比" type="number" min={0} max={99} step={1}
          value={rule.lower == null ? '' : rule.lower * 100}
          onChange={event => onChange({ ...rule, lower: Number(event.target.value) / 100 })}/>
      </FieldShell>
      <FieldShell label="上分位 %">
        <Input aria-label="上分位百分比" type="number" min={1} max={100} step={1}
          value={rule.upper == null ? '' : rule.upper * 100}
          onChange={event => onChange({ ...rule, upper: Number(event.target.value) / 100 })}/>
      </FieldShell>
    </div>
  }
  if (rule.id === 'min-value' || rule.id === 'max-value') {
    return <div className="grid gap-3 sm:max-w-[24rem] sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <FieldShell label="特征">
        <Select value={rule.field ?? ''} onValueChange={field => onChange({ ...rule, field })}>
          <SelectTrigger aria-label="数值边界特征"><SelectValue/></SelectTrigger>
          <SelectContent>{dataset.featureFields.map(field => <SelectItem key={field} value={field}>{field}</SelectItem>)}</SelectContent>
        </Select>
      </FieldShell>
      <FieldShell label={rule.id === 'min-value' ? '下限' : '上限'}>
        <Input aria-label={rule.id === 'min-value' ? '数值下限' : '数值上限'} type="number"
          value={rule.value ?? ''}
          onChange={event => onChange({ ...rule, value: event.target.value === '' ? undefined : Number(event.target.value) })}/>
      </FieldShell>
    </div>
  }
  return <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
    <FieldShell label="特征">
      <Select value={rule.field ?? ''} onValueChange={field => onChange({ ...rule, field })}>
        <SelectTrigger aria-label="数值区间特征"><SelectValue/></SelectTrigger>
        <SelectContent>{dataset.featureFields.map(field => <SelectItem key={field} value={field}>{field}</SelectItem>)}</SelectContent>
      </Select>
    </FieldShell>
    <FieldShell label="最小值">
      <Input aria-label="数值区间最小值" type="number" value={rule.min ?? ''}
        onChange={event => onChange({ ...rule, min: event.target.value === '' ? undefined : Number(event.target.value) })}/>
    </FieldShell>
    <FieldShell label="最大值">
      <Input aria-label="数值区间最大值" type="number" value={rule.max ?? ''}
        onChange={event => onChange({ ...rule, max: event.target.value === '' ? undefined : Number(event.target.value) })}/>
    </FieldShell>
  </div>
}
