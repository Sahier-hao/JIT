import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { CopyIdentifier } from '@/components/shared/CopyIdentifier'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Search } from 'lucide-react'
import { ApiError } from '@/lib/apiContract'
import { calibrateUserModel, userModels, useUserRevision, type UserModel } from '@/features/account/userClient'
import { calibrationMethodLabel } from '@/features/models/calibration'
import { EmptyState, FailureNotice, LoadingNotice } from '@/components/shared/Feedback'
import { CardListSkeleton } from '@/components/shared/Skeletons'
import { ModelCardDialog } from '@/features/models/components/ModelCardDialog'
import { fetchModelCard, type ModelCard } from '@/features/models/modelCardClient'
import { repositoryModelStatus } from '@/features/models/modelCompatibility'
import {
  MODEL_EXPLANATION_LABELS, MODEL_TASK_LABELS, modelLanguageText, modelLifecycleLabel,
} from '@/features/models/modelUsage'
import { trainingMethodName } from '@/features/training/trainingPresentation'
import type { Route } from '@/app/navigation'

type ModelTab = 'mine' | 'research' | 'shared'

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

function usageTone(model: UserModel): string {
  return model.usage?.kind === 'trainable' ? 'bg-teal-soft text-teal-deep'
    : model.usage?.kind === 'admin-preinstalled' ? 'bg-accent-soft text-accent'
      : 'bg-amber-soft text-amber-deep'
}

function Badge({ children, tone = 'bg-soft text-foreground-3' }: { children: React.ReactNode; tone?: string }) {
  return <span className={`rounded-sm px-1.5 py-0.5 text-[11px] ${tone}`}>{children}</span>
}

function tabFor(model: UserModel): ModelTab {
  if (model.mine) return 'mine'
  return isResearchModel(model) ? 'research' : 'shared'
}

function ModelListRow({ model, selected, onSelect }: {
  model: UserModel
  selected: boolean
  onSelect: () => void
}) {
  const compatibility = repositoryModelStatus(model)
  return <Button variant="ghost" type="button" onClick={onSelect} aria-current={selected ? 'true' : undefined}
    className={`relative grid h-auto w-full min-w-0 gap-1 rounded-md border px-2.5 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${selected ? 'border-accent/35 bg-accent-soft' : 'border-transparent hover:bg-sunken'}`}>
    <span className="flex min-w-0 items-baseline justify-between gap-2">
      <strong className="min-w-0 truncate text-sm font-medium text-foreground" title={model.name}>{model.name}</strong>
      <span className={model.state === 'ready' && model.enabled ? 'shrink-0 text-[10px] text-teal-deep' : 'shrink-0 text-[10px] text-rose-deep'}>
        {model.state === 'ready' ? (model.enabled ? '可用' : '已停用') : '不可用'}
      </span>
    </span>
    <span className="flex min-w-0 flex-wrap items-center gap-1.5 text-[11px] text-foreground-3">
      <span className="truncate">{trainingMethodName(model.method)}</span>
      <span aria-hidden="true">·</span>
      <span className="truncate font-mono text-[10px]">{model.featureSchemaVersion}</span>
      {isResearchModel(model) ? <Badge tone="bg-accent-soft text-accent">{model.lifecycleLabel || modelLifecycleLabel(model.lifecycleState)}</Badge> : null}
      {model.calibration ? <Badge tone="bg-teal-soft text-teal-deep">校准后概率</Badge> : null}
      {!model.mine && !isResearchModel(model) ? <Badge tone="bg-accent-soft text-accent">管理员开放</Badge> : null}
      {model.mine && model.shared ? <Badge>已开放</Badge> : null}
    </span>
    <span className="truncate text-[11px] text-foreground-4">{compatibility.label}</span>
  </Button>
}

function EvaluationBlock({ modelId }: { modelId: string }) {
  const [card, setCard] = useState<ModelCard | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setCard(null)
    setError(null)
    fetchModelCard(modelId, controller.signal)
      .then(value => { if (!controller.signal.aborted) setCard(value) })
      .catch(failure => { if (!controller.signal.aborted) setError(failure) })
    return () => controller.abort()
  }, [modelId, revision])
  if (error) return <FailureNotice error={error} onRetry={() => setRevision(value => value + 1)}/>
  if (card === null) return <LoadingNotice label="正在读取模型评价"/>
  const evaluation = card.evaluation
  if (!evaluation.available) return <p className="text-xs leading-5 text-foreground-3">{evaluation.reason || '这个模型还没有可用的评价记录。'}</p>
  const status = evaluation.status === 'approved' ? '已批准' : evaluation.status === 'rejected' ? '未通过' : evaluation.status || '已记录'
  return <div className="grid gap-2">
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone={evaluation.status === 'approved' ? 'bg-teal-soft text-teal-deep' : 'bg-amber-soft text-amber-deep'}>{status}</Badge>
      {evaluation.languages.length ? <span className="text-[11px] text-foreground-3">覆盖 {modelLanguageText(evaluation.languages)}</span> : null}
      {evaluation.generatedAt ? <span className="text-[11px] text-foreground-4">{evaluation.generatedAt.slice(0, 10)}</span> : null}
    </div>
    <p className="text-xs leading-5 text-foreground-2">{evaluation.summary || evaluation.reasons.join('；') || '评价已记录，未提供摘要。'}</p>
  </div>
}

function ModelDetail({ model, openCard, navigate, onCalibrate }: {
  model: UserModel
  openCard: () => void
  navigate: (route: Route) => void
  onCalibrate: () => void
}) {
  const compatibility = repositoryModelStatus(model)
  const research = isResearchModel(model)
  const calibration = model.calibration
  const eligibility = model.calibrationEligibility
  const canRetrain = model.mine && model.usage?.trainable !== false
    && ['kamei14-git-v1', 'kamei14-2013-v1'].includes(model.featureSchemaVersion)
  return <article className="grid min-w-0 content-start gap-4 rounded-xl border border-border-soft bg-card p-4 shadow-sm sm:p-5" aria-label="模型详情">
    <header className="grid gap-2">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-xl font-semibold tracking-tight text-foreground [overflow-wrap:anywhere]">{model.name}</h2>
          <CopyIdentifier value={model.modelId} label="模型 ID"/>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={openCard} type="button">查看完整详情</Button>
          {model.mine && !calibration ? <Button size="sm" variant="outline" onClick={onCalibrate} type="button"
            disabled={!eligibility?.available}
            title={eligibility?.reason ?? '生成校准派生模型'}>概率校准</Button> : null}
          {research && model.enabled && model.state === 'ready' ? <>
            {model.repositoryPredictionSupported ? <Button size="sm" onClick={() => navigate({ name: 'repositories' })} type="button">去项目分析</Button> : null}
            {model.prPredictionSupported ? <Button size="sm" variant={model.repositoryPredictionSupported ? 'outline' : 'default'} onClick={() => navigate({ name: 'repositories' })} type="button">去 PR 使用</Button> : null}
          </> : null}
          {canRetrain ? <Button size="sm" variant="outline" onClick={() => navigate({ name: 'my-training', schema: 'kamei14-git-v2' })} type="button">用 v2 口径重训</Button> : null}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {model.usage ? <Badge tone={usageTone(model)}>{model.usage.label}</Badge> : null}
        <Badge tone={model.state === 'ready' ? 'bg-teal-soft text-teal-deep' : 'bg-rose-soft text-rose-deep'}>{model.state === 'ready' ? '已校验' : '不可用'}</Badge>
        <Badge>{model.enabled ? '已启用' : '已停用'}</Badge>
        {research ? <Badge tone="bg-accent-soft text-accent">{model.mine ? '我的语义模型' : '语义模型'}</Badge> : null}
        {research ? <Badge>{modelLifecycleLabel(model.lifecycleState)}</Badge> : null}
        {calibration ? <Badge tone="bg-teal-soft text-teal-deep">校准后概率</Badge> : null}
        <Badge tone={compatibility.supported ? 'bg-teal-soft text-teal-deep' : 'bg-amber-soft text-amber-deep'}>{compatibility.label}</Badge>
        {!model.mine ? <Badge tone="bg-accent-soft text-accent">管理员开放</Badge> : model.shared ? <Badge tone="bg-accent-soft text-accent">已开放</Badge> : null}
      </div>
    </header>

    {compatibility.reason ? <p className="rounded-lg border border-amber/20 bg-amber-soft px-3 py-2 text-xs leading-5 text-amber-deep" role="status">{compatibility.reason}</p> : null}

    <dl className="grid gap-x-6 gap-y-3 border-t border-border-soft pt-3 text-sm sm:grid-cols-2">
      <div><dt className="text-xs text-foreground-4">用途</dt><dd className="mt-0.5 text-foreground-2">{model.usage?.reason || model.usage?.label || '未声明'}</dd></div>
      <div><dt className="text-xs text-foreground-4">方法</dt><dd className="mt-0.5 text-foreground-2"><Button size="sm" variant="link" className="h-auto p-0 text-sm font-normal" onClick={() => navigate({ name: 'algorithms', method: model.method })} type="button">{trainingMethodName(model.method)}</Button></dd></div>
      <div><dt className="text-xs text-foreground-4">特征口径</dt><dd className="mt-0.5 font-mono text-xs text-foreground-2 [overflow-wrap:anywhere]">{model.featureSchemaVersion}</dd></div>
      <div><dt className="text-xs text-foreground-4">参数</dt><dd className="mt-0.5 font-mono text-xs text-foreground-2 [overflow-wrap:anywhere]">{paramsText(model.parameters)}</dd></div>
      <div><dt className="text-xs text-foreground-4">覆盖语言</dt><dd className="mt-0.5 text-foreground-2">{modelInterfaceLanguagesText(model)}</dd></div>
      <div><dt className="text-xs text-foreground-4">任务</dt><dd className="mt-0.5 text-foreground-2">{model.modelInterface?.tasks.length ? model.modelInterface.tasks.map(task => MODEL_TASK_LABELS[task] ?? task).join('、') : '未声明'}</dd></div>
      <div><dt className="text-xs text-foreground-4">解释方式</dt><dd className="mt-0.5 text-foreground-2">{model.modelInterface?.explanationKind ? MODEL_EXPLANATION_LABELS[model.modelInterface.explanationKind] ?? model.modelInterface.explanationKind : '未声明'}</dd></div>
      <div><dt className="text-xs text-foreground-4">生命周期</dt><dd className="mt-0.5 text-foreground-2">{modelLifecycleLabel(model.lifecycleState)}</dd></div>
    </dl>

    {research ? <p className="rounded-lg bg-sunken px-3 py-2 text-xs leading-5 text-foreground-3">
      {model.repositoryPredictionSupported
        ? '语义模型可用于项目分支分析和 PR 审查；分数不是缺陷概率。'
        : '语义模型在项目 PR 审查中选择使用；行级排序分不是缺陷概率。'}
    </p> : null}

    {model.mine && !calibration && eligibility && !eligibility.available
      ? <p className="rounded-lg border border-amber/20 bg-amber-soft px-3 py-2 text-xs leading-5 text-amber-deep" role="status">{eligibility.reason}</p>
      : null}
    {calibration ? <section className="grid gap-2 rounded-lg border border-teal/20 bg-teal-soft px-3 py-2" aria-label="概率校准">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="bg-teal-soft text-teal-deep">{calibration.methodLabel ?? calibrationMethodLabel(calibration.method)}</Badge>
        <span className="text-xs text-foreground-3">父模型 {calibration.parentName ?? calibration.parentModelId?.slice(0, 8) ?? '未记录'}</span>
      </div>
      <p className="text-xs leading-5 text-foreground-2">校准器哈希 <code className="font-mono">{calibration.calibratorSha256?.slice(0, 16) ?? '未记录'}</code></p>
      <Button size="sm" variant="outline" className="justify-self-start" onClick={openCard} type="button">查看可靠性曲线与前后指标</Button>
    </section> : null}

    {model.mine && model.datasetVersion ? <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 border-t border-border-soft pt-3">
      <CopyIdentifier value={model.datasetVersion} label="训练数据版本"/>
      <Button size="sm" variant="link" className="h-auto p-0 text-xs" onClick={() => navigate({ name: 'my-data', datasetVersion: model.datasetVersion! })} type="button">打开训练数据</Button>
    </div> : null}

    <section className="grid gap-2 border-t border-border-soft pt-3" aria-label="模型评价">
      <h3 className="text-xs font-medium text-foreground-2">评价状态</h3>
      <EvaluationBlock modelId={model.modelId}/>
    </section>
  </article>
}

export function MyModelsPage({ navigate, onLoginRequired }: {
  navigate: (route: Route) => void
  onLoginRequired: () => void
}) {
  const [models, setModels] = useState<UserModel[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [revision, setRevision] = useState(0)
  const [tab, setTab] = useState<ModelTab>('mine')
  const [query, setQuery] = useState('')
  const [selectedId, setSelectedId] = useState('')
  const [cardId, setCardId] = useState('')
  const [calibrationTarget, setCalibrationTarget] = useState<UserModel | null>(null)
  const [calibrationBusy, setCalibrationBusy] = useState(false)
  const [calibrationError, setCalibrationError] = useState<unknown>(null)
  const [notice, setNotice] = useState('')
  const userRevision = useUserRevision()
  const initialized = useRef(false)
  useEffect(() => {
    const controller = new AbortController()
    setError(null)
    userModels(controller.signal).then(value => {
      if (controller.signal.aborted) return
      setModels(value)
      if (!initialized.current && value.length) {
        const initial = value.some(model => tabFor(model) === 'mine') ? 'mine'
          : value.some(model => tabFor(model) === 'research') ? 'research' : 'shared'
        setTab(initial)
        setSelectedId((initial === 'mine' ? value.find(model => tabFor(model) === 'mine')
          : initial === 'research' ? value.find(model => tabFor(model) === 'research')
            : value.find(model => tabFor(model) === 'shared'))?.modelId ?? '')
        initialized.current = true
      }
    })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(failure)
      })
    return () => controller.abort()
  }, [onLoginRequired, userRevision, revision])

  const groups = useMemo(() => {
    const mine = (models ?? []).filter(model => tabFor(model) === 'mine')
    const research = (models ?? []).filter(model => tabFor(model) === 'research')
    const shared = (models ?? []).filter(model => tabFor(model) === 'shared')
    return { mine, research, shared }
  }, [models])
  const pool = tab === 'mine' ? groups.mine : tab === 'research' ? groups.research : groups.shared
  const normalizedQuery = query.trim().toLowerCase()
  const visible = useMemo(() => pool.filter(model => !normalizedQuery
    || [model.name, model.method, model.featureSchemaVersion].some(value => value.toLowerCase().includes(normalizedQuery))), [normalizedQuery, pool])
  const selected = models?.find(model => model.modelId === selectedId)
    ?? visible[0] ?? pool[0] ?? null
  const meta = models ? [groups.mine.length ? `${groups.mine.length} 个我的模型` : null,
    groups.research.length ? `${groups.research.length} 个语义模型` : null,
    groups.shared.length ? `${groups.shared.length} 个管理员开放` : null].filter(Boolean).join(' · ') || '没有可选模型' : undefined

  function changeTab(next: ModelTab) {
    setTab(next)
    setQuery('')
    const nextPool = next === 'mine' ? groups.mine : next === 'research' ? groups.research : groups.shared
    setSelectedId(nextPool[0]?.modelId ?? '')
  }

  async function runCalibration() {
    if (!calibrationTarget) return
    setCalibrationBusy(true)
    setCalibrationError(null)
    try {
      const result = await calibrateUserModel(calibrationTarget.modelId)
      setNotice(result.created ? '已创建校准派生模型' : '已存在该校准派生模型')
      setCalibrationTarget(null)
      setRevision(value => value + 1)
      setSelectedId(result.modelId)
      setTab('mine')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setCalibrationError(failure)
    } finally {
      setCalibrationBusy(false)
    }
  }

  if (models === null) return <section className="grid gap-4">
    <WorkspacePageHeader title="模型库"/>
    {error ? <FailureNotice error={error} onRetry={() => setRevision(value => value + 1)}/>
      : <CardListSkeleton label="正在读取我的模型" rows={3}/>}
  </section>

  return <section className="mx-auto grid w-full max-w-[76rem] gap-5">
    <WorkspacePageHeader title="模型库" meta={meta}/>
    {notice ? <p className="rounded-lg border border-teal/20 bg-teal-soft px-3 py-2 text-xs text-teal-deep" role="status">{notice}</p> : null}
    {!models.length ? <EmptyState title="还没有自己的模型" description="完成训练后，登记结果即可在这里查看；管理员开放的模型也会出现在这里。">
      <Button variant='default' onClick={() => navigate({ name: 'my-training' })} type="button">去训练</Button>
    </EmptyState> : <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
      <aside className="min-w-0 lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)]">
        <div className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-border-soft bg-card shadow-sm lg:max-h-[calc(100dvh-6rem)]">
          <div className="grid gap-2 border-b border-border-soft p-2">
            <Tabs value={tab} onValueChange={value => changeTab(value as ModelTab)}>
              <TabsList className="grid w-full grid-cols-3" aria-label="模型分组">
                <TabsTrigger value="mine" className="text-xs">我的 <span className="ml-1 text-[11px] tabular-nums text-foreground-3">{groups.mine.length}</span></TabsTrigger>
                <TabsTrigger value="research" className="text-xs">语义模型 <span className="ml-1 text-[11px] tabular-nums text-foreground-3">{groups.research.length}</span></TabsTrigger>
                <TabsTrigger value="shared" className="text-xs">开放 <span className="ml-1 text-[11px] tabular-nums text-foreground-3">{groups.shared.length}</span></TabsTrigger>
              </TabsList>
            </Tabs>
            <div className="relative">
              <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-foreground-4" size={14}/>
              <Input value={query} onChange={event => setQuery(event.target.value)} className="h-8 pl-8 text-xs" placeholder="搜索模型" aria-label="搜索模型"/>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-auto overscroll-contain p-2" role="region"
            aria-label={tab === 'mine' ? '我的模型' : tab === 'research' ? '语义模型' : '管理员开放的模型'}>
            {visible.length ? visible.map(model => <ModelListRow key={model.modelId} model={model}
              selected={selected?.modelId === model.modelId} onSelect={() => setSelectedId(model.modelId)}/>)
              : <p className="px-3 py-6 text-center text-xs text-foreground-3">{pool.length ? '没有匹配的模型。' : tab === 'mine' ? '这个账号还没有自己的模型。' : tab === 'research' ? '当前没有可用的语义模型。' : '当前没有管理员开放的模型。'}</p>}
          </div>
        </div>
      </aside>
      {selected ? <ModelDetail model={selected} openCard={() => setCardId(selected.modelId)} navigate={navigate}
          onCalibrate={() => { setCalibrationError(null); setCalibrationTarget(selected) }}/>
        : <EmptyState title="选择一个模型"><p className="text-xs text-foreground-3">左侧切换分组并选择模型后，这里显示用途、版本、生命周期与评价状态。</p></EmptyState>}
    </div>}
    <Dialog open={Boolean(calibrationTarget)} onOpenChange={open => { if (!open && !calibrationBusy) { setCalibrationTarget(null); setCalibrationError(null) } }}>
      <DialogContent aria-describedby={undefined} className="max-w-lg">
        <DialogHeader><DialogTitle>概率校准</DialogTitle>
          <DialogDescription>在验证分区拟合 Platt 与 isotonic，按固定规则选择一个；测试分区只生成报告。</DialogDescription>
        </DialogHeader>
        {calibrationTarget ? <div className="grid gap-2 text-sm text-foreground-2">
          <p>{calibrationTarget.name}</p>
          <p className="text-xs text-foreground-3">验证 {calibrationTarget.calibrationEligibility?.validation?.records ?? '—'} 条 / 正例 {calibrationTarget.calibrationEligibility?.validation?.positives ?? '—'}
            · 测试 {calibrationTarget.calibrationEligibility?.test?.records ?? '—'} 条 / 正例 {calibrationTarget.calibrationEligibility?.test?.positives ?? '—'}</p>
          {calibrationError ? <FailureNotice error={calibrationError}/> : null}
        </div> : null}
        <DialogFooter>
          <Button variant="outline" onClick={() => { setCalibrationTarget(null); setCalibrationError(null) }} disabled={calibrationBusy} type="button">取消</Button>
          <Button onClick={() => void runCalibration()} disabled={calibrationBusy} type="button">{calibrationBusy ? '正在校准' : '开始校准'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <ModelCardDialog modelId={cardId} open={Boolean(cardId)} onOpenChange={open => { if (!open) setCardId('') }}/>
  </section>
}
