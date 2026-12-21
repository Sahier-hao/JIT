import { CopyIdentifier } from '@/components/shared/CopyIdentifier'
import { Button } from '@/components/ui/button'
import {
  AlertTriangle, CheckCircle2, Clock3, Gauge, Table2, Trash2,
} from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { DatasetMetric as HeroMetric } from '@/features/datasets/DatasetPresentation'
import type { UserDataset, UserSplitPreview } from '@/features/account/userClient'
import type { CurationRule } from '@/features/datasets/curationContract'
import {
  asRow, numeric, numberText, datasetTitle, ratioText, usageLabel,
} from '@/features/datasets/mydata/format'

const DatasetRowsDialog = lazy(() => import('@/features/datasets/mydata/DatasetRowsDialog').then(module => ({ default: module.DatasetRowsDialog })))
const DatasetMetadata = lazy(() => import('@/features/datasets/mydata/DatasetMetadata').then(module => ({ default: module.DatasetMetadata })))
const DatasetQualityPanel = lazy(() => import('@/features/datasets/mydata/DatasetQualityPanel').then(module => ({ default: module.DatasetQualityPanel })))
const SzzFlowPanel = lazy(() => import('@/features/datasets/mydata/SzzFlowPanel').then(module => ({ default: module.SzzFlowPanel })))

const REBUILD_REASON_CODES = new Set([
  'LABEL_OBSERVATION_UNKNOWN',
  'LABEL_STATUS_MISSING',
  'LABEL_STATUS_INVALID',
  'LABEL_EVIDENCE_TRUNCATED',
])

export function datasetNeedsRebuild(preview: Pick<UserSplitPreview, 'available' | 'reason'> | null): boolean {
  return preview !== null && !preview.available
    && REBUILD_REASON_CODES.has(preview.reason?.code ?? '')
}

/** 单个数据版本的可读详情：来源、质量、标签、文件谱系与训练准入。 */
export function DatasetDetail({ dataset, belowDataset, preview, previewError, busy, actions }: {
  dataset: UserDataset
  belowDataset?: UserDataset | null
  preview: UserSplitPreview | null
  previewError: string
  busy: boolean
  actions: {
    onTrain: () => void
    onHistory?: () => void
    onPredict: () => void
    onExport: () => void
    onCuration: () => void
    onCleanWithRecipe: (rules: CurationRule[]) => void
    onDelete: () => void
    onRebuild: (repositoryUrl: string, branch: string) => void
  }
}) {
  const quality = dataset.quality ?? {}
  const missingFields = asRow(quality.featureMissing) ?? {}
  const rawRows = numeric(quality.rawRows)
  const includedRows = numeric(quality.includedRows)
  const positiveLabels = numeric(quality.positiveLabels)
  const fieldCount = dataset.fieldCount ?? (Object.keys(missingFields).length || null)
  const sourceUrl = typeof dataset.source.url === 'string' ? dataset.source.url : ''
  const sourceUpload = typeof dataset.source.upload === 'string' ? dataset.source.upload : ''
  const branch = typeof dataset.source.branch === 'string' ? dataset.source.branch : ''
  const curationSource = typeof dataset.curation?.sourceVersion === 'string' ? dataset.curation.sourceVersion : ''
  const needsRebuild = datasetNeedsRebuild(preview)
  const inclusionRatio = ratioText(includedRows, rawRows)
  const [rowsOpen, setRowsOpen] = useState(false)

  return <>
    <section className="overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm">
      <div className="grid gap-4 px-4 py-4 sm:px-5 sm:py-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-2xl [overflow-wrap:anywhere] font-semibold tracking-tight text-foreground">{datasetTitle(dataset)}</h2>
            <CopyIdentifier value={dataset.version} label="数据版本"/>
            {(sourceUrl || sourceUpload) ? <p className="mt-1 max-w-[44rem] truncate text-xs text-foreground-3" title={sourceUrl || sourceUpload}>
              <span className="text-foreground-4">来源 </span>{sourceUrl || sourceUpload}
            </p> : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full border border-border-soft bg-card/80 px-2.5 py-1 text-[11px] text-foreground-2">{usageLabel(dataset.usage, dataset)}</span>
            <span className="rounded-full border border-border-soft bg-card/80 px-2.5 py-1 text-[11px] text-foreground-2">{dataset.mine ? '我的数据' : '共享数据'}</span>
            {preview == null
              ? <span className="inline-flex items-center gap-1 rounded-full bg-soft px-2.5 py-1 text-[11px] text-foreground-3"><Clock3 aria-hidden="true" size={12}/>检查训练准入</span>
              : preview.available
                ? <span className="inline-flex items-center gap-1 rounded-full bg-teal-soft px-2.5 py-1 text-[11px] font-medium text-teal-deep"><CheckCircle2 aria-hidden="true" size={12}/>可用于训练</span>
                : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={actions.onTrain} disabled={!preview?.available} type="button">用于训练</Button>
          {actions.onHistory ? <Button size="sm" onClick={actions.onHistory} variant="outline" type="button">查看训练记录</Button> : null}
          <Button size="sm" onClick={() => setRowsOpen(true)} variant="outline" type="button"><Table2 aria-hidden="true" size={14}/>数据明细</Button>
          <Button size="sm" onClick={actions.onPredict} variant="outline" type="button"><Gauge aria-hidden="true" size={14}/>缺陷预测</Button>
          <Button size="sm" onClick={actions.onExport} variant="outline" type="button">导出</Button>
          {dataset.mine ? <Button size="sm" variant="outline" onClick={actions.onCuration} type="button">清洗数据</Button> : null}
          {dataset.mine ? <Button size="sm" variant="ghost" className="ml-auto text-rose-deep hover:bg-rose-soft hover:text-rose-deep" onClick={actions.onDelete} disabled={busy} type="button" aria-label="删除数据版本"><Trash2 aria-hidden="true" size={15}/>删除</Button> : null}
        </div>
      </div>
      <dl className="grid grid-cols-2 divide-x divide-y divide-border-soft border-t border-border-soft sm:grid-cols-4 sm:divide-y-0">
        <HeroMetric label="原始行数" value={numberText(rawRows)}/>
        <HeroMetric label="纳入行数" value={numberText(includedRows)} note={inclusionRatio}/>
        <HeroMetric label="正例" value={numberText(positiveLabels)} note={ratioText(positiveLabels, includedRows)}/>
        <HeroMetric label="入模字段" value={fieldCount == null ? '未提供' : String(fieldCount)}/>
      </dl>
      {previewError ? <div className="border-t border-rose/20 bg-rose-soft px-5 py-3 text-xs text-rose-deep" role="alert">{previewError}</div>
        : preview && !preview.available ? <div className="flex items-start gap-2 border-t border-rose/20 bg-rose-soft px-5 py-3 text-xs text-rose-deep" role="status"><AlertTriangle aria-hidden="true" className="mt-0.5 shrink-0" size={14}/><div className="min-w-0"><span>{preview.reason?.message ?? '训练准入未通过'}</span>{needsRebuild && /^https?:\/\//.test(sourceUrl) ? <div className="mt-2"><Button size="sm" variant="outline" type="button" onClick={() => actions.onRebuild(sourceUrl, branch || 'HEAD')}>重新构建</Button></div> : null}</div></div> : null}
    </section>

    {belowDataset ? <>
      <Suspense fallback={null}>
        <DatasetMetadata dataset={belowDataset}/>
      </Suspense>

      <Suspense fallback={null}>
        <DatasetQualityPanel version={belowDataset.version} sourceVersion={curationSource || null}
          onClean={actions.onCleanWithRecipe}/>
        <SzzFlowPanel version={belowDataset.version}/>
      </Suspense>
    </> : null}

    {rowsOpen ? <Suspense fallback={null}><DatasetRowsDialog dataset={dataset} onClose={() => setRowsOpen(false)}/></Suspense> : null}
  </>
}
