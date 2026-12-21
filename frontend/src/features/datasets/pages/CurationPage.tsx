// “数据清洗”页面的实际入口组件（路由 #/my-data/clean?version=...&recipe=...）。
// 页面职责：
//   1. 读取当前账户可清洗的数据版本（userDatasets('usable')），加载失败可点击“重新读取”；
//   2. 把 URL 中的 version / recipe 交给 useCurationEditor，还原要清洗的版本与预填规则；
//   3. 左侧展示版本摘要与规则步骤，右侧展示预览 / 生成结果栏；
//   4. 生成新版本后展示“已生成新版本”卡片，并用 splitPreview 检查该版本能否进入训练（训练准入），
//      再通过按钮把用户送到“我的数据 / 我的训练 / 我的预测”，形成跨页流转。
// 输入：路由参数 version（数据版本）与 recipe（Base64URL 编码的清洗配方）、navigate、onLoginRequired。
// 输出：界面与导航动作；生成新版本后本页会重新拉取数据集列表，让新版本立即出现在“我的数据”。
// 状态与指标：
//   - 加载中 / 加载失败 / 没有可清洗版本 各有独立提示，不把失败误显示为空数据；
//   - editor.outcome 存在表示清洗已派生出新版本（不可变，原版本仍保留）；
//   - derivedTrain.available 表示训练准入结果，为 false 时禁用“去训练”并展示原因；
//   - preview / derive 的错误来自 editor.error，401 统一交给 onLoginRequired 重新登录。
// 阅读建议：先看 useCurationEditor 返回的状态字段，再看本页如何把它们映射为卡片、步骤和按钮。
import { useEffect, useState } from 'react'
import { CheckCircle2 } from 'lucide-react'
import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { EmptyState } from '@/components/shared/Feedback'
import { CardListSkeleton } from '@/components/shared/Skeletons'
import { ApiError } from '@/lib/apiContract'
import { userDatasets, splitPreview, type UserDataset, type UserSplitPreview } from '@/features/account/userClient'
import { DatasetMetric } from '@/features/datasets/DatasetPresentation'
import { CurationOutcomeRail } from '@/features/datasets/components/CurationOutcomeRail'
import { CurationPreviewPanel } from '@/features/datasets/components/CurationPreviewPanel'
import { CurationSteps } from '@/features/datasets/components/CurationSteps'
import { useCurationEditor, type CurationOutcome } from '@/features/datasets/curationEditor'
import { DEFAULT_PRESET, datasetTitle, numberText, ratioText, usageLabel } from '@/features/datasets/mydata/format'
import type { Route } from '@/app/navigation'

/** 版本号很长时只保留尾部短标识，避免下拉框在窄屏被截成看不出差异的前缀。 */
function versionOption(item: UserDataset): string {
  const tail = item.version.length > 24 ? `…${item.version.slice(-12)}` : item.version
  return `${item.dataset} · ${tail}`
}

// 版本摘要卡片：显示当前要清洗的数据版本、可清洗行数、原始行数、正例数与入模字段数，
// 多个版本可选时在右上角提供版本下拉框。
function DatasetSummary({ dataset, options, version, onVersion }: {
  dataset: UserDataset
  options: UserDataset[]
  version: string
  onVersion: (version: string) => void
}) {
  const includedRows = typeof dataset.quality.includedRows === 'number' ? dataset.quality.includedRows : null
  const positiveLabels = typeof dataset.quality.positiveLabels === 'number' ? dataset.quality.positiveLabels : null
  return <section className="overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm">
    <div className="flex flex-wrap items-start justify-between gap-4 px-5 py-4">
      <div className="min-w-0">
        <h2 className="text-lg font-semibold tracking-tight text-foreground [overflow-wrap:anywhere]">{datasetTitle(dataset)}</h2>
        <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-foreground-3">
          <code className="break-all font-mono text-[11px] text-foreground-3">{dataset.version}</code>
          <span aria-hidden="true" className="text-foreground-4">·</span>
          <span>{usageLabel(dataset.usage, dataset)}</span>
          <span aria-hidden="true" className="text-foreground-4">·</span>
          <code className="font-mono text-[11px]">{dataset.schema}</code>
        </div>
      </div>
      {options.length > 1 ? <Select value={version} onValueChange={onVersion}>
        <SelectTrigger aria-label="清洗数据版本" className="h-9 w-[min(100%,18rem)] text-sm"><SelectValue/></SelectTrigger>
        <SelectContent>{options.map(item => <SelectItem key={item.version} value={item.version}>{versionOption(item)}</SelectItem>)}</SelectContent>
      </Select> : null}
    </div>
    <dl className="grid grid-cols-2 divide-x divide-y divide-border-soft border-t border-border-soft sm:grid-cols-4 sm:divide-y-0">
      <DatasetMetric label="可清洗行数" value={numberText(includedRows)} note={typeof dataset.quality.rawRows === 'number' ? `原始 ${numberText(dataset.quality.rawRows)}` : null}/>
      <DatasetMetric label="正例" value={numberText(positiveLabels)} note={ratioText(positiveLabels, includedRows)}/>
      <DatasetMetric label="入模字段" value={String(dataset.featureFields.length)}/>
      <DatasetMetric label="原始行数" value={numberText(typeof dataset.quality.rawRows === 'number' ? dataset.quality.rawRows : null)}
        note={includedRows ? ratioText(includedRows, typeof dataset.quality.rawRows === 'number' ? dataset.quality.rawRows : null) : null}/>
    </dl>
  </section>
}

// 派生结果卡片：清洗生成新版本后展示新版本号与来源版本，并给出后续入口。
// trainPreview 为训练准入预览：只有 available === true 才允许“去训练”，否则显示原因并禁用按钮。
function DerivedCard({ outcome, trainPreview, navigate, onContinue }: {
  outcome: CurationOutcome
  trainPreview: UserSplitPreview | null
  navigate: (route: Route) => void
  onContinue: () => void
}) {
  const trainable = trainPreview === null ? null : trainPreview.available
  const reason = trainPreview?.reason?.message ?? null
  return <section className="overflow-hidden rounded-xl border border-teal/25 bg-card shadow-sm">
    <div className="flex flex-wrap items-start gap-4 p-5">
      <span aria-hidden="true" className="grid size-10 shrink-0 place-items-center rounded-full bg-teal-soft text-teal-deep">
        <CheckCircle2 size={20}/>
      </span>
      <div className="min-w-0 flex-1">
        <h2 className="text-base font-semibold text-foreground">已生成新版本</h2>
        <div className="mt-1.5 grid gap-1 text-xs text-foreground-3">
          <span className="break-all"><span className="text-foreground-4">新版本 </span><code className="font-mono text-foreground-2">{outcome.version}</code></span>
          <span className="break-all"><span className="text-foreground-4">来源 </span><code className="font-mono text-foreground-2">{outcome.sourceVersion}</code>，原版本仍保留在「我的数据」。</span>
        </div>
        {trainable === false && reason ? <p className="mt-2 rounded-lg bg-amber-soft/60 px-3 py-2 text-[11px] leading-snug text-amber-deep">{reason}</p> : null}
      </div>
    </div>
    <div className="flex flex-wrap items-center gap-2 border-t border-border-soft bg-sunken/40 px-5 py-3">
      <Button type="button" onClick={() => navigate({ name: 'my-data', datasetVersion: outcome.version })}>查看新版本</Button>
      <Button type="button" variant="outline" disabled={trainable === false}
        title={trainable === false ? reason ?? '该版本未通过训练准入' : undefined}
        onClick={() => navigate({ name: 'my-training', datasetVersion: outcome.version })}>去训练</Button>
      <Button type="button" variant="outline" onClick={() => navigate({ name: 'my-predictions', datasetVersion: outcome.version })}>去预测</Button>
      <Button type="button" variant="ghost" onClick={onContinue}>继续清洗</Button>
    </div>
  </section>
}

// 页面入口组件：自身的数据状态只有“数据集列表 + 读取错误 + 派生后的训练准入结果”，
// 其余编辑状态全部委托给 useCurationEditor。
/** 独立的数据清洗页：选版本、配规则、看逐步效果，生成不可变新版本后再交给训练或预测。 */
export function CurationPage({ version, recipe, navigate, onLoginRequired }: {
  version?: string
  recipe?: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
}) {
  const [datasets, setDatasets] = useState<UserDataset[] | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [derivedTrain, setDerivedTrain] = useState<UserSplitPreview | null>(null)
  const editor = useCurationEditor({
    datasets: datasets ?? [], initialVersion: version, initialRecipe: recipe, onLoginRequired,
  })

  // 进入页面（或点击重新读取 attempt 变化）时加载可清洗的数据版本；卸载或重试时用 AbortController 取消旧请求。
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    userDatasets('usable', controller.signal)
      .then(({ datasets: value }) => { if (!controller.signal.aborted) setDatasets(value) })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(failure instanceof Error ? failure.message : '数据版本读取失败')
      })
    return () => controller.abort()
  }, [attempt, onLoginRequired])

  // 生成新版本成功后刷新数据版本列表，这样“我的数据”和新版本下拉框中能立刻看到它。
  useEffect(() => {
    if (editor.outcome) setAttempt(value => value + 1)
  }, [editor.outcome])

  // 拿到新版本后异步检查训练准入；失败时把 derivedTrain 置空（卡片不阻塞显示，但“去训练”保持可用直到确认不可训练）。
  useEffect(() => {
    if (!editor.outcome) { setDerivedTrain(null); return }
    const controller = new AbortController()
    splitPreview(editor.outcome.version, DEFAULT_PRESET, controller.signal)
      .then(value => { if (!controller.signal.aborted) setDerivedTrain(value) })
      .catch(() => { if (!controller.signal.aborted) setDerivedTrain(null) })
    return () => controller.abort()
  }, [editor.outcome])

  // 从编辑器取出渲染需要的字段：preview 与 stale 决定是否展示“清洗预览”以及是否提示“操作已变化，请重新预览”。
  const { dataset, steps, preview, stale } = editor

  // 以下按状态分支渲染：读取失败 / 读取中 / 无可清洗版本 / 已生成新版本 / 规则编辑与预览。
  return <section className="mx-auto grid w-full max-w-[76rem] min-w-0 gap-6 @container">
    <WorkspacePageHeader title="清洗与预处理"
      meta={datasets ? `${datasets.length} 个可清洗版本` : undefined}
      actions={<Button variant="ghost" onClick={() => navigate({ name: 'my-data' })} type="button">返回我的数据</Button>}/>

    {error ? <EmptyState title="数据版本读取失败" description={error}>
      <Button variant="outline" onClick={() => setAttempt(value => value + 1)} type="button">重新读取</Button>
    </EmptyState> : null}

    {!datasets && !error ? <section className="grid gap-4" aria-label="清洗页"><CardListSkeleton label="正在读取可清洗的数据版本" rows={2}/></section> : null}

    {datasets && datasets.length === 0 ? <EmptyState title="还没有可清洗的数据版本" description="先导入或构建一个数据版本，再回到这里清洗。">
      <Button variant="default" onClick={() => navigate({ name: 'my-data' })} type="button">打开我的数据</Button>
    </EmptyState> : null}

    {editor.outcome ? <DerivedCard outcome={editor.outcome} trainPreview={derivedTrain} navigate={navigate} onContinue={() => {
      editor.clearOutcome()
      editor.reset()
    }}/> : null}

    {datasets && datasets.length > 0 && dataset && !editor.outcome
      ? <div role="region" aria-label="清洗与预处理" className="grid gap-5">
        <DatasetSummary dataset={dataset} options={datasets} version={editor.version} onVersion={editor.setVersion}/>
        <div className="grid gap-5 @[960px]:grid-cols-[minmax(0,1fr)_minmax(0,19rem)] @[960px]:items-start">
          <div className="grid min-w-0 gap-5">
            {editor.prefilledCount > 0 ? <p className="rounded-lg bg-accent-soft/50 px-3 py-2 text-xs text-foreground-2" role="status">
              已从质量评价预填 {editor.prefilledCount} 条清洗规则，先预览再生成。
            </p> : null}
            <CurationSteps dataset={dataset} steps={steps} busy={Boolean(editor.busy)}
              onAdd={editor.addStep} onChange={editor.updateStep} onMove={editor.moveStep} onRemove={editor.removeStep}/>
            {preview && !stale ? <section className="grid gap-4 rounded-xl border border-border-soft bg-card p-5 shadow-sm" aria-label="逐步结果">
              <h2 className="text-sm font-semibold text-foreground">清洗预览</h2>
              <CurationPreviewPanel key={preview.recipeSha256} preview={preview} seamless summary={false}/>
            </section> : null}
          </div>
          <CurationOutcomeRail preview={preview} stale={stale} busy={editor.busy} error={editor.error}
            canPreview={editor.canPreview} canDerive={editor.canDerive}
            onPreview={() => void editor.runPreview()} onDerive={() => void editor.derive()}/>
        </div>
      </div> : null}
  </section>
}
