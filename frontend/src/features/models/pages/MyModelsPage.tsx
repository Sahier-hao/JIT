import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { CopyIdentifier } from '@/components/shared/CopyIdentifier'
import { Button } from '@/components/ui/button'
import { useEffect, useState } from 'react'
import { ApiError } from '@/lib/apiContract'
import { userModels, useUserRevision, type UserModel } from '@/features/account/userClient'
import { EmptyState, FailureNotice } from '@/components/shared/Feedback'
import { CardListSkeleton } from '@/components/shared/Skeletons'

import { ModelCardDialog } from '@/features/models/components/ModelCardDialog'
import { repositoryModelStatus } from '@/features/models/modelCompatibility'
import { MODEL_TASK_LABELS, modelLanguageText, modelLifecycleLabel } from '@/features/models/modelUsage'
import { trainingMethodName } from '@/features/training/trainingPresentation'
import type { Route } from '@/app/navigation'

function isResearchModel(model: UserModel): boolean {
  return model.research || model.usage?.kind === 'admin-preinstalled'
    || (model.prPredictionSupported === true && model.repositoryPredictionSupported === false)
}

function paramsText(parameters: Record<string, unknown> | null): string {
  if (!parameters) return '默认参数'
  return Object.entries(parameters).filter(([key]) => !['threads', 'seed', 'solver', 'tol', 'regularization', 'class_weight'].includes(key))
    .map(([key, value]) => `${key}=${Array.isArray(value) ? `[${value.join(',')}]` : value}`).join(' · ')
}

function modelInterfaceLanguagesText(model: UserModel): string {
  return modelLanguageText(model.modelInterface?.languages) || '未声明'
}

function ModelRow({ model, openCard, navigate }: {
  model: UserModel
  openCard: (id: string) => void
  navigate: (route: Route) => void
}) {
  const compatibility = repositoryModelStatus(model)
  const prOnly = model.prPredictionSupported && model.repositoryPredictionSupported === false
  const research = isResearchModel(model)
  const canRetrain = model.mine && model.usage?.trainable !== false
    && ['kamei14-git-v1', 'kamei14-2013-v1'].includes(model.featureSchemaVersion)
  const usageTone = model.usage?.kind === 'trainable' ? 'bg-teal-soft text-teal-deep'
    : model.usage?.kind === 'admin-preinstalled' ? 'bg-accent-soft text-accent'
      : 'bg-amber-soft text-amber-deep'
  return <article className="grid gap-1.5 rounded-xl border border-border-soft bg-card p-card">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <strong className="text-sm font-medium text-foreground">{model.name}</strong>
      <span className="text-xs text-foreground-3">{prOnly ? model.featureSchemaVersion : <><Button size="sm" variant="link" className="h-auto p-0 text-xs font-normal" onClick={() => navigate({ name: 'algorithms', method: model.method })} type="button">{trainingMethodName(model.method)}</Button> · {model.featureSchemaVersion}</>}</span>
    </div>
    {!prOnly ? <code className="break-all font-mono text-[11px] text-foreground-3">{paramsText(model.parameters)}</code> : null}
    <div className="flex flex-wrap items-center gap-2">
      <span className={model.state === 'ready' ? 'rounded-sm bg-teal-soft px-1.5 py-0.5 text-[11px] text-teal-deep' : 'rounded-sm bg-rose-soft px-1.5 py-0.5 text-[11px] text-rose-deep'}>{model.state === 'ready' ? '已校验' : '不可用'}</span>
      {model.usage ? <span className={`rounded-sm px-1.5 py-0.5 text-[11px] ${usageTone}`} title={model.usage.reason ?? undefined}>{model.usage.label}</span> : null}
      {research ? <span className="rounded-sm bg-accent-soft px-1.5 py-0.5 text-[11px] text-accent">{model.mine ? '我的研究模型' : '研究模型'}</span> : null}
      {research ? <span className="rounded-sm bg-soft px-1.5 py-0.5 text-[11px] text-foreground-3">{modelLifecycleLabel(model.lifecycleState)}</span> : null}
      <span className="rounded-sm bg-soft px-1.5 py-0.5 text-[11px] text-foreground-3">{model.enabled ? '已启用' : '已停用'}</span>
      <span className={compatibility.supported ? 'rounded-sm bg-teal-soft px-1.5 py-0.5 text-[11px] text-teal-deep' : 'rounded-sm bg-amber-soft px-1.5 py-0.5 text-[11px] text-amber-deep'}>{compatibility.label}</span>
      {!model.mine ? <span className="rounded-sm bg-accent-soft px-1.5 py-0.5 text-[11px] text-accent">管理员开放</span>
        : model.shared ? <span className="rounded-sm bg-accent-soft px-1.5 py-0.5 text-[11px] text-accent">已开放</span> : null}
      <Button size="sm" variant="ghost" onClick={() => openCard(model.modelId)} type="button">查看模型详情</Button>
      {research && model.enabled && model.state === 'ready' ? <Button size="sm" variant="outline" onClick={() => navigate({ name: 'repositories' })} type="button">去 PR 使用</Button> : null}
      {canRetrain ? <Button size="sm" variant="outline" onClick={() => navigate({ name: 'my-training', schema: 'kamei14-git-v2' })} type="button">用 v2 口径重训</Button> : null}
    </div>
    {research ? <p className="text-xs leading-body text-foreground-3">
      覆盖语言 {modelInterfaceLanguagesText(model)} · 任务 {model.modelInterface?.tasks.length ? model.modelInterface.tasks.map(task => MODEL_TASK_LABELS[task] ?? task).join('、') : '未声明'} · 在项目 PR 审查中选择使用
    </p> : null}
    {compatibility.reason ? <p className="text-xs leading-body text-foreground-3">{compatibility.reason}</p> : null}
    {model.mine && model.datasetVersion ? <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 border-t border-border-soft pt-1.5">
      <CopyIdentifier value={model.datasetVersion} label="训练数据版本"/>
      <Button size="sm" variant="link" className="h-auto p-0 text-xs" onClick={() => navigate({ name: 'my-data', datasetVersion: model.datasetVersion! })} type="button">打开训练数据</Button>
    </div> : null}
  </article>
}

export function MyModelsPage({ navigate, onLoginRequired }: {
  navigate: (route: Route) => void
  onLoginRequired: () => void
}) {
  const [models, setModels] = useState<UserModel[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [revision, setRevision] = useState(0)
  const [cardId, setCardId] = useState('')
  const userRevision = useUserRevision()
  useEffect(() => {
    const controller = new AbortController()
    setError(null)
    userModels(controller.signal).then(value => { if (!controller.signal.aborted) setModels(value) })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(failure)
      })
    return () => controller.abort()
  }, [onLoginRequired, userRevision, revision])
  if (models === null) return <section className="grid gap-4">
    <WorkspacePageHeader title="模型库"/>
    {error ? <FailureNotice error={error} onRetry={() => setRevision(value => value + 1)}/>
      : <CardListSkeleton label="正在读取我的模型" rows={3}/>}
  </section>
  const mine = models.filter(model => model.mine)
  const research = models.filter(model => !model.mine && model.shared && isResearchModel(model))
  const shared = models.filter(model => !model.mine && model.shared && !isResearchModel(model))
  const meta = [mine.length ? `${mine.length} 个我的模型` : null,
    research.length ? `${research.length} 个研究模型` : null,
    shared.length ? `${shared.length} 个管理员开放` : null]
    .filter(Boolean).join(' · ') || '没有可选模型'
  return <section className="mx-auto grid w-full max-w-[68rem] gap-5">
    <WorkspacePageHeader title="模型库" meta={meta}/>
    {!models.length ? <EmptyState title="还没有自己的模型" description="完成训练后，登记结果即可在这里查看；管理员开放的模型也会出现在这里。">
      <Button variant='default' onClick={() => navigate({ name: 'my-training' })} type="button">去训练</Button>
    </EmptyState> : <>
      {mine.length ? <section className="grid gap-2" aria-label="我的模型">
        <h2 className="text-sm font-semibold text-foreground">我的模型 <span className="font-normal text-foreground-3">{mine.length}</span></h2>
        {mine.map(model => <ModelRow key={model.modelId} model={model} openCard={setCardId} navigate={navigate}/>)}
      </section> : null}
      {research.length ? <section className="grid gap-2" aria-label="研究模型">
        <h2 className="text-sm font-semibold text-foreground">研究模型 <span className="font-normal text-foreground-3">{research.length}</span></h2>
        {research.map(model => <ModelRow key={model.modelId} model={model} openCard={setCardId} navigate={navigate}/>)}
      </section> : null}
      {shared.length ? <section className="grid gap-2" aria-label="管理员开放的模型">
        <h2 className="text-sm font-semibold text-foreground">管理员开放 <span className="font-normal text-foreground-3">{shared.length}</span></h2>
        {shared.map(model => <ModelRow key={model.modelId} model={model} openCard={setCardId} navigate={navigate}/>)}
      </section> : null}
    </>}
    <ModelCardDialog modelId={cardId} open={Boolean(cardId)} onOpenChange={open => { if (!open) setCardId('') }}/>
  </section>
}
