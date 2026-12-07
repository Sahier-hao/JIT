import { Button } from '@/components/ui/button'
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, LoaderCircle } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { ApiError } from '@/lib/apiContract'
import { cn } from '@/lib/utils'
import { datasetRows, type DatasetRowsPage } from '@/features/account/userClient'
import { numberText } from '@/features/datasets/mydata/format'

const PAGE_SIZE = 50
const NUMERIC = /^-?\d+(\.\d+)?$/

/** 只读数据明细：表头固定、横向滚动、按页读取，单元格截断并保留完整值。 */
export function DatasetRowsTable({ version, onLoginRequired, expanded = false }: {
  version: string
  onLoginRequired?: () => void
  expanded?: boolean
}) {
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<DatasetRowsPage | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setPage(null)
    setError('')
    datasetRows(version, offset, PAGE_SIZE, controller.signal)
      .then(result => { if (!controller.signal.aborted) setPage(result) })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired?.()
        else setError(failure instanceof Error ? failure.message : '数据明细读取失败')
      })
    return () => controller.abort()
  }, [version, offset, attempt, onLoginRequired])

  const total = page?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const current = Math.min(pages, Math.floor(offset / PAGE_SIZE) + 1)
  const numericColumns = useMemo(() => page
    ? page.columns.map((_, index) => page.rows.length > 0
      && page.rows.every(row => {
        const value = row[index]
        return value == null || value === '' || NUMERIC.test(String(value))
      }))
    : [], [page])

  function goTo(nextPage: number) {
    setOffset(Math.max(0, Math.min(pages - 1, nextPage - 1)) * PAGE_SIZE)
  }

  return <div className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs">
        <span className="font-medium text-foreground-2">{page ? `${numberText(page.total)} 行 · ${page.columns.length} 列` : '正在读取数据明细…'}</span>
        {page && page.rows.length
          ? <span className="tabular-nums text-foreground-4">第 {numberText(offset + 1)}–{numberText(offset + page.rows.length)} 行 · 只读，按行分页</span>
          : null}
      </div>
      <div className="flex items-center gap-1" role="group" aria-label="数据明细分页">
        <Button size="icon-sm" variant="outline" type="button" aria-label="第一页" title="第一页"
          disabled={current <= 1 || !page} onClick={() => goTo(1)}><ChevronsLeft aria-hidden="true"/></Button>
        <Button size="sm" variant="outline" type="button" disabled={current <= 1 || !page}
          onClick={() => goTo(current - 1)}><ChevronLeft aria-hidden="true"/>上一页</Button>
        <span className="min-w-20 text-center text-xs tabular-nums text-foreground-3">第 {current} / {pages} 页</span>
        <Button size="sm" variant="outline" type="button" disabled={current >= pages || !page}
          onClick={() => goTo(current + 1)}>下一页<ChevronRight aria-hidden="true"/></Button>
        <Button size="icon-sm" variant="outline" type="button" aria-label="最后一页" title="最后一页"
          disabled={current >= pages || !page} onClick={() => goTo(pages)}><ChevronsRight aria-hidden="true"/></Button>
      </div>
    </div>
    {error ? <p className="text-xs text-rose" role="alert">{error}
      <Button size="sm" variant="link" type="button" onClick={() => setAttempt(value => value + 1)}>重试</Button>
    </p> : !page ? <p className="flex items-center gap-2 py-8 text-xs text-foreground-3" role="status"><LoaderCircle className="animate-spin" aria-hidden="true" size={14}/>正在读取数据明细…</p>
      : <div className={cn('overflow-auto rounded-lg border border-border-soft', expanded ? 'max-h-[calc(92dvh-15rem)]' : 'max-h-[440px]')}>
        <table className="w-full min-w-max border-collapse text-left text-xs">
          <caption className="sr-only">{version} 的数据行，共 {page.total} 行</caption>
          <thead className="sticky top-0 z-10 bg-sunken text-foreground-3 shadow-[0_1px_0_var(--line)]">
            <tr>
              <th scope="col" className="w-12 whitespace-nowrap px-2 py-2 text-right font-normal tabular-nums text-foreground-4">#</th>
              {page.columns.map((column, index) => <th key={column} scope="col"
                className={cn('whitespace-nowrap px-2.5 py-2 font-medium', numericColumns[index] ? 'text-right' : 'text-left')}>{column}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-border-soft">
            {page.rows.length ? page.rows.map((row, index) => <tr key={`${offset + index}`}
              className={cn('transition-colors hover:bg-sunken/70', index % 2 === 1 ? 'bg-sunken/35' : null)}>
              <th scope="row" className="whitespace-nowrap px-2 py-1.5 text-right font-normal tabular-nums text-foreground-4">{offset + index + 1}</th>
              {page.columns.map((column, columnIndex) => {
                const value = row[columnIndex] ?? ''
                return <td key={column} title={value}
                  className={cn('max-w-[260px] truncate px-2.5 py-1.5 font-mono text-[11px] text-foreground-2',
                    numericColumns[columnIndex] ? 'text-right tabular-nums' : 'text-left')}>{value}</td>
              })}
            </tr>) : <tr><td colSpan={page.columns.length + 1} className="px-2 py-6 text-center text-xs text-foreground-3">这一页没有数据行。</td></tr>}
          </tbody>
        </table>
      </div>}
  </div>
}
