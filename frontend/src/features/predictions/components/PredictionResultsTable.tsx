import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import { Slider } from '@/components/ui/slider'
import { LoadingNotice } from '@/components/shared/Feedback'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { useEffect } from 'react'
import { formatDate } from '@/features/admin/adminContracts'
import type { PredictionBatchDetail, PredictionRecord } from '@/features/predictions/predictionClient'
import { LABEL_STATUS, PAGE_SIZE, countText, scoreText } from '@/features/predictions/predictionText'

/** 结果表区块：完整结果数据与当前分页行就绪后直接渲染。 */
export function PredictionResultsTable({
  detail, loading = false, scoreLabel, tick, onTickChange, sort, onSortChange,
  searchInput, onSearchInputChange, onSearch, offset, onOffsetChange, onExplain, onReady,
}: {
  detail: PredictionBatchDetail
  loading?: boolean
  scoreLabel: string
  tick: number
  onTickChange: (value: number) => void
  sort: 'risk' | 'time'
  onSortChange: (value: 'risk' | 'time') => void
  searchInput: string
  onSearchInputChange: (value: string) => void
  onSearch: (value: string) => void
  offset: number
  onOffsetChange: (value: number) => void
  onExplain: (record: PredictionRecord) => void
  onReady?: () => void
}) {
  const total = detail.counts.records
  useEffect(() => { if (!loading) onReady?.() }, [loading, onReady])
  return <>
    <section className="grid gap-3 rounded-xl border border-border-soft bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">结果表</h2>
          <p className="mt-0.5 text-[11px] text-foreground-4">分类按当前阈值实时重算，不重新调用模型。</p>
        </div>
        <output className="rounded-lg bg-sunken px-3 py-1.5 text-sm font-semibold tabular-nums">阈值 {(tick / 100).toFixed(2)}</output>
      </div>
      <Slider label="分类阈值" value={[tick]} onValueChange={values => onTickChange(values[0])}/>
      <div className="flex flex-wrap items-center gap-2">
        <form className="flex items-center gap-2" onSubmit={event => { event.preventDefault(); onOffsetChange(0); onSearch(searchInput.trim()) }}>
          <Input aria-label="搜索预测记录" value={searchInput} onChange={event => onSearchInputChange(event.target.value)} placeholder="搜索样本或提交标识"/>
          <Button size="sm" variant="outline" type="submit"><Search aria-hidden="true"/>搜索</Button>
        </form>
        <label className="ml-auto flex items-center gap-2 text-xs text-foreground-3">
          排序
          <NativeSelect aria-label="预测结果排序" size="sm" value={sort}
            onChange={event => { onSortChange(event.target.value as 'risk' | 'time'); onOffsetChange(0) }}>
            <option value="risk">{scoreLabel}</option>
            <option value="time">时间</option>
          </NativeSelect>
        </label>
      </div>
      {loading ? <LoadingNotice label="正在读取预测结果" prefix={false}/>
        : detail.records.length === 0 ? <p className="py-8 text-center text-xs text-foreground-4">没有匹配的记录。</p>
        : <Table>
          <TableHeader><TableRow>
            <TableHead>样本 / 提交</TableHead>
            <TableHead>{scoreLabel}</TableHead>
            <TableHead>当前阈值分类</TableHead>
            <TableHead>真实标签</TableHead>
            <TableHead>时间 / 来源</TableHead>
            <TableHead className="text-right">特征归因</TableHead>
          </TableRow></TableHeader>
          <TableBody>{detail.records.map(record => {
            const flagged = record.risk >= tick / 100
            return <TableRow key={record.predictionId}>
              <TableCell><code className="font-mono text-xs">{record.recordId}</code></TableCell>
              <TableCell className="font-semibold tabular-nums">{scoreText(record.risk)}</TableCell>
              <TableCell><span className={cn('rounded-full px-2 py-0.5 text-xs', flagged ? 'bg-rose-soft text-rose-deep' : 'bg-sunken text-foreground-3')}>
                {flagged ? '达到阈值' : '未达到阈值'}
              </span></TableCell>
              <TableCell className="text-xs">{record.label === null
                ? <span className="text-foreground-4">无标签 · {LABEL_STATUS[record.labelStatus] ?? record.labelStatus}</span>
                : <span>{record.label} · {LABEL_STATUS[record.labelStatus] ?? record.labelStatus}</span>}</TableCell>
              <TableCell className="text-xs text-foreground-3">{record.authorTime ? formatDate(record.authorTime) : '时间未提供'}<span className="mt-0.5 block text-foreground-4">{detail.source.label}</span></TableCell>
              <TableCell className="text-right">
                <Button size="sm" variant="ghost" type="button" onClick={() => onExplain(record)}>
                  {record.explanations.length ? `查看解释（${record.explanations.length}）` : '生成解释'}
                </Button>
              </TableCell>
            </TableRow>
          })}</TableBody>
        </Table>}
      {total > PAGE_SIZE ? <div className="flex items-center justify-between gap-2 text-xs text-foreground-3">
        <span>{loading ? '正在读取当前页' : `${offset + 1}–${Math.min(offset + detail.records.length, total)} / ${countText(total)}`}</span>
        <div className="flex gap-1">
          <Button size="sm" variant="outline" type="button" disabled={offset === 0} onClick={() => onOffsetChange(Math.max(0, offset - PAGE_SIZE))}><ChevronLeft aria-hidden="true"/></Button>
          <Button size="sm" variant="outline" type="button" disabled={offset + PAGE_SIZE >= total} onClick={() => onOffsetChange(offset + PAGE_SIZE)}><ChevronRight aria-hidden="true"/></Button>
        </div>
      </div> : null}
    </section>
  </>
}
