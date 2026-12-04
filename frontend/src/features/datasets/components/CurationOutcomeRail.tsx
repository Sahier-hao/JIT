import { Button } from '@/components/ui/button'
import { ArrowDown, LoaderCircle } from 'lucide-react'
import type { UserCurationPreview } from '@/features/account/userClient'
import { EXCLUSION_LABELS, numberText } from '@/features/datasets/mydata/format'

function Delta({ before, after }: { before: number | null; after: number }) {
  if (before == null || before <= after) return null
  return <span className="rounded-md bg-rose-soft px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-rose-deep">
    −{numberText(before - after)}
  </span>
}

/** 右侧结果栏：预览前后的行数、正例与排除原因，以及预览/生成两个动作。 */
export function CurationOutcomeRail({ preview, stale, busy, error, canPreview, canDerive, onPreview, onDerive }: {
  preview: UserCurationPreview | null
  stale: boolean
  busy: 'preview' | 'derive' | ''
  error: string
  canPreview: boolean
  canDerive: boolean
  onPreview: () => void
  onDerive: () => void
}) {
  const beforeRows = preview?.beforeStats?.includedRows ?? preview?.stats.rawRows ?? null
  const afterRows = preview?.stats.includedRows ?? null
  const beforePositive = preview?.beforeStats?.positiveLabels ?? null
  const afterPositive = preview?.stats.positiveLabels ?? null
  const excluded = Object.entries(preview?.stats.excluded ?? {})
    .filter((entry): entry is [string, number] => typeof entry[1] === 'number' && entry[1] > 0)
    .sort((left, right) => right[1] - left[1])

  return <aside className="grid gap-3 min-[1180px]:sticky min-[1180px]:top-4">
    <section className="overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm" aria-labelledby="curation-outcome">
      <header className="flex items-center justify-between gap-2 border-b border-border-soft px-4 py-3">
        <h2 id="curation-outcome" className="text-sm font-semibold text-foreground">清洗结果</h2>
        {preview
          ? <code className="max-w-[8rem] truncate text-[10px] text-foreground-4" title={preview.recipeSha256}>{preview.recipeSha256.slice(0, 8)}</code>
          : <span className="text-[11px] text-foreground-4">未预览</span>}
      </header>

      <div className="grid gap-4 p-4">
        {preview && afterRows != null
          ? <>
            <div className="grid gap-1">
              <span className="text-[11px] font-medium tracking-wide text-foreground-4">保留行数</span>
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <strong className="text-[26px] font-semibold leading-none tabular-nums tracking-tight text-foreground">{numberText(afterRows)}</strong>
                {beforeRows != null ? <span className="text-xs tabular-nums text-foreground-4">/ {numberText(beforeRows)}</span> : null}
                <Delta before={beforeRows} after={afterRows}/>
              </div>
            </div>

            <div className="grid gap-2 border-t border-border-soft pt-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="text-foreground-4">正例</span>
                <span className="tabular-nums text-foreground-3">
                  {beforePositive != null ? <>{numberText(beforePositive)}<span aria-hidden="true" className="px-1 text-foreground-4">→</span></> : null}
                  <strong className="font-semibold text-foreground">{numberText(afterPositive)}</strong>
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-foreground-4">负例</span>
                <span className="tabular-nums text-foreground-3">
                  {beforeRows != null && beforePositive != null
                    ? <>{numberText(beforeRows - beforePositive)}<span aria-hidden="true" className="px-1 text-foreground-4">→</span></>
                    : null}
                  <strong className="font-semibold text-foreground">{numberText((afterRows ?? 0) - (afterPositive ?? 0))}</strong>
                </span>
              </div>
            </div>

            {excluded.length ? <div className="grid gap-1.5 border-t border-border-soft pt-3">
              <span className="text-[11px] font-medium tracking-wide text-foreground-4">排除原因</span>
              <div className="flex flex-wrap gap-1.5">
                {excluded.map(([reason, count]) => <span key={reason} className="rounded-md bg-sunken px-2 py-1 text-[11px] text-foreground-2">
                  {EXCLUSION_LABELS[reason] ?? reason} <span className="tabular-nums text-foreground-4">{numberText(count)}</span>
                </span>)}
              </div>
            </div> : null}
          </>
          : <p className="text-xs leading-relaxed text-foreground-3">预览后显示保留行数、正例变化与排除原因。</p>}

        {stale ? <p className="rounded-lg bg-amber-soft/70 px-3 py-2 text-xs leading-snug text-amber-deep">操作已变化，请重新预览。</p> : null}
        {error ? <p role="alert" className="text-xs leading-snug text-rose">{error}</p> : null}

        <div className="grid gap-2 border-t border-border-soft pt-3">
          <Button type="button" variant="outline" onClick={onPreview} disabled={!canPreview}>
            {busy === 'preview' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : <ArrowDown aria-hidden="true"/>}预览结果
          </Button>
          <Button type="button" onClick={onDerive} disabled={!canDerive}>
            {busy === 'derive' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}生成新版本
          </Button>
        </div>
      </div>
    </section>
  </aside>
}
