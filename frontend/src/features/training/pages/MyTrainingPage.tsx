// “我的训练”页面入口（路由 #/my-training 与 #/my-training/:experimentId）。
// 页面职责：
//   - 列表模式：读取当前账户的训练实验列表，支持按数据版本筛选历史记录、打开“开始训练”对话框；
//   - 详情模式：读取单个实验及其各方法任务状态，展示实验概览与任务监控，并支持取消、重试、登记到模型库、跳转模型评估；
//   - 自动刷新：实验里仍有 running / queued 任务时每 3 秒轮询一次，全部结束后停止；用户操作后 revision + 1 触发重新读取。
// 输入：路由 experimentId（实验 ID）、initialDatasetVersion / initialMethod / initialSchema（新建训练时的预选条件）、
//       historyDatasetVersion（列表按数据版本筛选），以及 navigate、onLoginRequired。
// 输出：列表或实验详情界面；跨页动作包括去“我的数据”、去算法库、去“模型库”、去“模型评估”。
// 状态与指标（初学者关注）：
//   - 任务/实验状态由 trainingStatus / trainingPhase 解释：queued → running → succeeded / partial / failed / cancelled / interrupted；
//   - 详情页概览汇总：方法数、已完成数、已登记到模型库的数量；
//   - “重试”会创建新任务并从头训练，“取消”只是请求停止当前任务；任务登记后才成为模型库里的可用模型；
//   - “评估模型”把 experimentId / taskId / modelId 传给模型评估页，用于在验证集选阈值并复核冻结测试集。
// 失败恢复：读取失败时列表或详情分别给出“重新读取”按钮 / 内联错误；401 交给 onLoginRequired；操作失败保留页面状态并提示。
import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { Button } from '@/components/ui/button'
import { ArrowLeft, Plus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { publishTrainingExperiment } from '@/features/account/activeJobs'
import { queryKeys } from '@/lib/queryKeys'
import { ApiError } from '@/lib/apiContract'
import { formatDate, type TrainingExperiment, type TrainingTask } from '@/features/admin/adminContracts'
import {
  cancelUserTask, registerUserExperimentTask, retryUserTask, userExperiment,
  userExperiments, useUserRevision,
} from '@/features/account/userClient'


import type { Route } from '@/app/navigation'
import { TrainingCreateDialog } from '@/features/training/components/TrainingCreateDialog'
import { TrainingExperimentList } from '@/features/training/components/TrainingExperimentList'
import { TrainingExperimentMonitor } from '@/features/training/components/TrainingExperimentMonitor'
import { CardListSkeleton } from '@/components/shared/Skeletons'
import { EmptyState } from '@/components/shared/Feedback'
import { cn } from '@/lib/utils'
import { datasetVersionLabel, splitPresetLabel } from '@/lib/datasetLabel'
import { isActiveTraining, trainingStatus } from '@/features/training/trainingPresentation'

// 页面入口组件：根据是否传入 experimentId，在“训练列表”和“训练实验详情”两种视图之间切换。
// 详情初始值尝试从 react-query 缓存读取，避免从列表点进详情时闪一下空白。
export function MyTrainingPage({ account = null, experimentId, initialDatasetVersion, initialMethod, initialSchema, historyDatasetVersion, navigate, onLoginRequired }: {
  account?: string | null
  experimentId?: string
  initialDatasetVersion?: string
  initialMethod?: string
  initialSchema?: string
  historyDatasetVersion?: string
  navigate: (route: Route) => void
  onLoginRequired: () => void
}) {
  const client = useQueryClient()
  const [experiment, setExperiment] = useState<TrainingExperiment | null>(() => experimentId
    ? client.getQueryData<TrainingExperiment>(queryKeys.userTrainingExperiment(account, experimentId)) ?? null
    : null)
  const [list, setList] = useState<TrainingExperiment[] | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [revision, setRevision] = useState(0)
  const [createOpen, setCreateOpen] = useState(Boolean(initialDatasetVersion || initialMethod || initialSchema))
  const userRevision = useUserRevision()
  const returnToList = () => navigate({ name: 'my-training', ...(historyDatasetVersion ? { historyDatasetVersion } : {}) })

  // 核心加载逻辑：有 experimentId 时读取单个实验，否则读取实验列表；
  // 若发现还有活动任务（running / queued），设置 3 秒定时器再次执行 load；清理函数负责取消请求与定时器。
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | null = null
    let active = false
    let activeExperimentId: string | undefined
    async function load() {
      try {
        const requestedId = experimentId ?? activeExperimentId
        if (requestedId) {
          const next = await userExperiment(requestedId, controller.signal)
          if (controller.signal.aborted) return
          if (experimentId) {
            setExperiment(next)
            client.setQueryData(queryKeys.userTrainingExperiment(account, experimentId), next)
          } else {
            setList(previous => previous?.map(item => item.experimentId === requestedId ? next : item) ?? null)
          }
          active = next.tasks.some(task => isActiveTraining(task.status))
        } else {
          const value = await userExperiments(controller.signal)
          if (controller.signal.aborted) return
          setList(value)
          activeExperimentId = value.find(item => isActiveTraining(item.status))?.experimentId
          active = activeExperimentId !== undefined
        }
        setError('')
      } catch (failure) {
        if (controller.signal.aborted) return
        if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
        else setError(failure instanceof Error ? failure.message : '训练记录读取失败')
      } finally {
        if (active && !controller.signal.aborted) timer = setTimeout(load, 3000)
      }
    }
    void load()
    return () => { controller.abort(); if (timer) clearTimeout(timer) }
  }, [account, client, experimentId, revision, userRevision, onLoginRequired])

  // 任务级操作：取消或重试。重试返回的是新任务（新 taskId），因此先在本地替换对应任务并更新实验状态，
  // 再通过 revision 触发一次完整重新读取，保证界面与后端一致。
  async function act(task: TrainingTask, action: 'cancel' | 'retry') {
    setBusy(task.taskId); setError('')
    try {
      if (action === 'cancel') {
        await cancelUserTask(task.taskId)
      } else {
        const attempt = await retryUserTask(task.taskId)
        if (experiment && attempt.experimentId === experiment.experimentId) {
          const tasks = experiment.tasks.map(item => item.taskId === task.taskId ? attempt : item)
          const status = tasks.some(item => item.status === 'running') ? 'running'
            : tasks.some(item => item.status === 'queued') ? 'queued' : experiment.status
          const next = { ...experiment, tasks, status }
          setExperiment(next)
          publishTrainingExperiment(client, account, next)
        }
      }
      setRevision(value => value + 1)
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '操作失败')
    } finally { setBusy('') }
  }
  // 登记：把已成功的训练任务登记到模型库；登记成功后该任务才可在预测与模型评估中使用。
  async function register(task: TrainingTask) {
    if (!experiment) return
    setBusy(task.taskId); setError('')
    try {
      await registerUserExperimentTask(experiment.experimentId, task.taskId)
      setRevision(value => value + 1)
    }
    catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '登记失败')
    } finally { setBusy('') }
  }
  if (error && (experimentId ? experiment?.experimentId !== experimentId : !list)) return <EmptyState title="训练记录读取失败" description={error} tone="alert">
    <Button onClick={() => { setError(''); setRevision(value => value + 1) }} variant="outline" type="button">重新读取</Button>
    {experimentId ? <Button onClick={returnToList} variant="ghost" type="button">返回训练列表</Button> : null}
  </EmptyState>
  if (!experimentId) {
    const records = historyDatasetVersion ? list?.filter(item => item.datasetVersion === historyDatasetVersion) : list
    return <section className="mx-auto grid w-full max-w-[68rem] min-w-0 grid-cols-1 gap-4">
      <WorkspacePageHeader title="我的训练"
        meta={historyDatasetVersion ? <span className="font-mono text-xs [overflow-wrap:anywhere]">{historyDatasetVersion}</span> : undefined}
        actions={<>
          {historyDatasetVersion ? <Button variant="ghost" onClick={() => navigate({ name: 'my-training' })} type="button">查看全部训练</Button> : null}
          <Button onClick={() => setCreateOpen(true)} type="button"><Plus aria-hidden="true"/>开始训练</Button>
        </>}/>
      {error ? <p className="text-xs text-rose" role="alert">{error}</p> : null}
      {!records ? <CardListSkeleton label="正在读取训练记录" rows={3}/> : records.length === 0
        ? <EmptyState title={historyDatasetVersion ? '这个数据版本还没有训练记录' : '还没有训练记录'}><Button variant="outline" onClick={() => navigate({ name: 'my-data', ...(historyDatasetVersion ? { datasetVersion: historyDatasetVersion } : {}) })} type="button">{historyDatasetVersion ? '打开数据版本' : '管理我的数据'}</Button></EmptyState>
        : <TrainingExperimentList records={records} navigate={navigate} historyDatasetVersion={historyDatasetVersion}/>}
      <TrainingCreateDialog open={createOpen} onOpenChange={setCreateOpen} initialDatasetVersion={initialDatasetVersion ?? historyDatasetVersion} initialMethod={initialMethod} preferredSchema={initialSchema}
        onOpenData={() => { setCreateOpen(false); navigate({ name: 'my-data' }) }}
        onCreated={created => {
          publishTrainingExperiment(client, account, created)
          navigate({ name: 'my-training', experimentId: created.experimentId, ...(historyDatasetVersion ? { historyDatasetVersion } : {}) })
        }} onLoginRequired={onLoginRequired}/>
    </section>
  }
  if (!experiment || experiment.experimentId !== experimentId) return <section className="grid gap-4"><CardListSkeleton label="正在读取训练实验" rows={2}/></section>

  // 详情页概览统计：已登记模型数、方法种类数、已成功完成的方法数。
  const registeredCount = experiment.tasks.filter(task => task.modelId).length
  const methodCount = new Set(experiment.tasks.map(task => task.method)).size
  const succeededCount = experiment.tasks.filter(task => task.status === 'succeeded').length
  const dataset = datasetVersionLabel(experiment.datasetVersion)
  const status = trainingStatus[experiment.status]
  // 任务监控器的跨页回调：打开训练数据、打开算法说明、取消/重试/登记，以及带着 taskId/modelId 跳转到模型评估。
  const monitor = <TrainingExperimentMonitor key={experimentId} experiment={experiment} busy={busy}
    onOpenDataset={() => navigate({ name: 'my-data', datasetVersion: experiment.datasetVersion })}
    onOpenAlgorithm={method => navigate({ name: 'algorithms', method })}
    onAction={(task, action) => void act(task, action)}
    onRegister={task => void register(task)}
    onEvaluate={task => navigate({
      name: 'model-evaluation',
      source: 'training',
      experimentId: experiment.experimentId,
      taskId: task.taskId,
      modelId: task.modelId ?? undefined,
    })}/>

  const overview = <section aria-label="实验概览" className="min-w-0 overflow-hidden rounded-xl border border-border-soft bg-card">
    <dl className="grid grid-cols-1 gap-px bg-border-soft sm:grid-cols-2 xl:grid-cols-4 [&>div]:min-w-0 [&>div]:bg-card [&>div]:px-4 [&>div]:py-3">
      <div>
        <dt className="text-xs text-foreground-3">数据</dt>
        <dd className="mt-0.5 text-sm font-medium [overflow-wrap:anywhere]" title={experiment.datasetVersion}>{dataset.name}</dd>
        {dataset.range ? <dd className="mt-0.5 text-xs text-foreground-3">{dataset.range}</dd> : null}
      </div>
      <div>
        <dt className="text-xs text-foreground-3">时间切分</dt>
        <dd className="mt-0.5 text-sm tabular-nums">{splitPresetLabel(experiment.splitPreset)}</dd>
      </div>
      <div>
        <dt className="text-xs text-foreground-3">模型</dt>
        <dd className="mt-0.5 text-sm">{methodCount} 个，已完成 {succeededCount} 个</dd>
      </div>
      <div>
        <dt className="text-xs text-foreground-3">模型库</dt>
        <dd className="mt-0.5 text-sm">{registeredCount ? `已登记 ${registeredCount} 个` : '尚未登记'}</dd>
      </div>
    </dl>
  </section>

  // 详情页渲染：标题与实验状态 → 概览统计卡 → 任务监控器（内部展示各方法任务、损失曲线与结果）。
  return <section className="grid min-w-0 grid-cols-1 gap-5">
    <WorkspacePageHeader title="训练实验" meta={<span className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className={cn('inline-flex items-center gap-1.5 font-medium', status.color)}>
        <span className={cn('size-1.5 rounded-full', status.dot)} aria-hidden="true"/>
        {status.label}
      </span>
      <span>创建于 {formatDate(experiment.createdAt)}</span>
    </span>} actions={<>
      <Button variant="ghost" size="sm" onClick={returnToList} type="button"><ArrowLeft aria-hidden="true"/>返回训练列表</Button>
      {registeredCount ? <Button variant="outline" size="sm" onClick={() => navigate({ name: 'my-models' })} type="button">查看模型库</Button> : null}
    </>}/>
    {overview}
    {error ? <p className="text-xs text-rose" role="alert">{error}</p> : null}
    {monitor}
  </section>
}
