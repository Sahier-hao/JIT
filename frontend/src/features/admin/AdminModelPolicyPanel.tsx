import { useEffect, useRef, useState } from 'react'
import { AlertDialog, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/native-select'
import { Switch } from '@/components/ui/switch'
import { fetchModelLifecycle, setModelLifecycle, type AdminModel, type ModelLifecycle } from '@/features/admin/adminContracts'

export function supportsRepositoryScoring(model: AdminModel) {
  return model.repositorySchemaCompatible
    ?? ['openstack-six-v1', 'kamei14-git-v2'].includes(model.featureSchemaVersion)
}

const EVALUATION_LABELS: Record<string, string> = {
  qualified: '发布合格',
  unqualified: '未通过发布门槛',
  'insufficient-evidence': '证据不足',
}

function LifecycleSection({ model, refresh, busy }: { model: AdminModel; refresh: () => void; busy: boolean }) {
  const [lifecycle, setLifecycle] = useState<ModelLifecycle | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [revision, setRevision] = useState(0)
  const [publishOpen, setPublishOpen] = useState(false)
  const [publishError, setPublishError] = useState('')
  const [reportId, setReportId] = useState('')
  const [reportFile, setReportFile] = useState<File | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    fetchModelLifecycle(model.modelId, controller.signal)
      .then(value => {
        if (controller.signal.aborted) return
        setLifecycle(value)
        setReportId(current => current || (typeof value.reports[0]?.reportId === 'string' ? value.reports[0].reportId : ''))
      })
      .catch(failure => {
        if (controller.signal.aborted) return
        setError(failure instanceof Error ? failure.message : '生命周期读取失败')
      })
    return () => controller.abort()
  }, [model.modelId, revision])

  async function change(state: string) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await setModelLifecycle(model.modelId, { state })
      setNotice(`生命周期已更新为${state === 'candidate' ? '候选' : '试用'}。`)
      setRevision(value => value + 1)
      refresh()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '生命周期保存失败')
    } finally { setSaving(false) }
  }

  async function publish() {
    setSaving(true)
    setPublishError('')
    try {
      let body: { state: string; report?: unknown; reportId?: string }
      if (reportFile) {
        let report: unknown
        try {
          report = JSON.parse(await reportFile.text())
        } catch {
          setPublishError('报告文件不是有效的 JSON。')
          return
        }
        body = { state: 'released', report }
      } else {
        body = { state: 'released', reportId }
      }
      await setModelLifecycle(model.modelId, body)
      setPublishOpen(false)
      setNotice('模型已发布；现有 PR 分析结果未改变。')
      setRevision(value => value + 1)
      refresh()
    } catch (failure) {
      setPublishError(failure instanceof Error ? failure.message : '发布失败')
    } finally { setSaving(false) }
  }

  const disabled = busy || saving
  const state = lifecycle?.lifecycleState || model.lifecycleState
  const evaluation = lifecycle?.evaluation
  const evaluationStatus = typeof evaluation?.status === 'string' ? evaluation.status : null
  return <section className="grid min-w-0 gap-2 border-t border-border-soft pt-4" aria-label="生命周期与发布">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-medium text-foreground">生命周期</h3>
      <span className={state === 'released' ? 'rounded-sm bg-teal-soft px-1.5 py-0.5 text-[11px] text-teal-deep'
        : state === 'candidate' ? 'rounded-sm bg-amber-soft px-1.5 py-0.5 text-[11px] text-amber-deep'
          : 'rounded-sm bg-soft px-1.5 py-0.5 text-[11px] text-foreground-3'}>{lifecycle?.lifecycleLabel || model.lifecycleLabel}</span>
    </div>
    {model.prTrial ? <>
      <p className="text-xs text-foreground-3">{evaluation?.available ? `${EVALUATION_LABELS[evaluationStatus ?? ''] ?? '已评价'} · ${evaluation.summary ?? ''}` : '未评估'}</p>
      <div className="flex flex-wrap items-center gap-2">
        {state === 'trial' ? <Button size="sm" type="button" variant="outline" disabled={disabled} onClick={() => void change('candidate')}>标记为候选</Button> : null}
        {state !== 'released' ? <Button size="sm" type="button" disabled={disabled || model.state !== 'ready'} onClick={() => { setPublishError(''); setPublishOpen(true) }}>发布</Button> : null}
        {state !== 'trial' ? <Button size="sm" type="button" variant="outline" disabled={disabled} onClick={() => void change('trial')}>回退试用</Button> : null}
        {saving ? <span className="text-xs text-foreground-3" role="status">正在保存…</span> : null}
      </div>
      {error ? <p className="text-xs text-rose" role="alert">{error}</p> : null}
      {notice ? <p className="text-xs text-foreground-2" role="status">{notice}</p> : null}
    </> : <p className="text-xs text-foreground-3">仓库分析模型固定为已发布，不提供生命周期操作。</p>}
    <AlertDialog open={publishOpen} onOpenChange={open => { setPublishOpen(open); if (!open) { setPublishError(''); setReportFile(null) } }}>
      <AlertDialogContent className="max-h-[90dvh] overflow-y-auto">
        <AlertDialogHeader>
          <AlertDialogTitle className="break-words [overflow-wrap:anywhere]">发布「{model.name}」</AlertDialogTitle>
          <AlertDialogDescription>发布必须引用匹配当前模型身份、结论为合格且样本门槛满足的评价报告。</AlertDialogDescription>
        </AlertDialogHeader>
        <div className="grid gap-2">
          {lifecycle?.reports.length ? <label className="grid gap-1 text-xs text-foreground-3">
            选择已有报告
            <NativeSelect aria-label="评价报告" size="sm" value={reportId} onChange={event => { setReportId(event.target.value); setReportFile(null) }}>
              <option value="">不使用已有报告</option>
              {lifecycle.reports.map(report => {
                const id = typeof report.reportId === 'string' ? report.reportId : ''
                const status = typeof report.status === 'string' ? EVALUATION_LABELS[report.status] ?? report.status : '状态未知'
                const generated = typeof report.generatedAt === 'string' ? report.generatedAt : ''
                return <option key={id} value={id}>{`${status} · ${generated} · ${id.slice(0, 12)}`}</option>
              })}
            </NativeSelect>
          </label> : null}
          <label className="grid gap-1 text-xs text-foreground-3">
            或上传 JSON 报告
            <input className="text-xs" type="file" accept=".json,application/json"
              onChange={event => { setReportFile(event.target.files?.[0] ?? null); if (event.target.files?.[0]) setReportId('') }}/>
          </label>
          {reportFile ? <p className="text-xs text-foreground-2">已选择 {reportFile.name}</p>
            : reportId ? <p className="text-xs text-foreground-2">已选择报告 {reportId.slice(0, 12)}</p>
            : <p className="text-xs text-foreground-3">请选择或上传评价报告。</p>}
          {publishError ? <p className="text-xs text-rose" role="alert">{publishError}</p> : null}
        </div>
        <AlertDialogFooter>
          <Button size="sm" type="button" variant="outline" onClick={() => setPublishOpen(false)}>取消</Button>
          <Button size="sm" type="button" disabled={disabled || (!reportId && !reportFile)} onClick={() => void publish()}>确认发布</Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </section>
}

export function AdminModelPolicyPanel({ model, busy, saving, update, updateSharing, open, refresh }: {
  model: AdminModel
  busy: boolean
  saving: boolean
  update: (id: string, changes: { enabled?: boolean; isDefault?: boolean }) => Promise<void>
  updateSharing: (id: string, shared: boolean) => Promise<void>
  open: () => void
  refresh: () => void
}) {
  const [confirm, setConfirm] = useState(false)
  const [shareConfirm, setShareConfirm] = useState(false)
  const policyButtonRef = useRef<HTMLButtonElement>(null)
  const compatible = supportsRepositoryScoring(model)
  const ready = model.state === 'ready'

  return <article className="grid min-w-0 grid-cols-1 gap-4 rounded-xl border border-border-soft bg-card p-5 shadow-2" aria-label="模型设置">
    <div className="flex min-w-0 flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h2 className="break-words text-xl font-semibold tracking-tight text-foreground [overflow-wrap:anywhere]">{model.name}</h2>
        <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
          {model.isDefault ? <span className="rounded-md bg-accent-soft px-2 py-1 text-accent">默认模型</span> : null}
          <span className="rounded-md bg-soft px-2 py-1 text-foreground-2">{model.enabled ? '已启用' : '已停用'}</span>
          <span className="rounded-md bg-soft px-2 py-1 text-foreground-3">{ready ? '上次校验通过' : '不可用'}</span>
          {model.shared ? <span className="rounded-md bg-teal-soft px-2 py-1 text-teal-deep">已开放</span> : null}
        </div>
      </div>
      <Button size="sm" type="button" variant="outline" onClick={open}>查看详情</Button>
    </div>
    {model.validationMessage ? <p className="text-sm text-foreground-3">{model.validationMessage}</p> : null}
    <dl className="grid min-w-0 grid-cols-1 gap-x-5 gap-y-3 border-t border-border-soft pt-4 text-sm sm:grid-cols-2 [&_dd]:mt-1 [&_dd]:min-w-0 [&_dd]:[overflow-wrap:anywhere] [&_dt]:text-xs [&_dt]:text-foreground-3">
      <div className="min-w-0"><dt>训练方法</dt><dd>{model.method}</dd></div>
      <div className="min-w-0"><dt>字段规范</dt><dd>{model.featureSchemaVersion}</dd></div>
      <div className="min-w-0"><dt>来源</dt><dd>{model.ownerUserId ? `用户 ${model.ownerUserId}` : '系统内置'}</dd></div>
      {model.artifactDatasetVersion ? <div className="min-w-0"><dt>训练数据版本</dt><dd>{model.artifactDatasetVersion}</dd></div> : null}
    </dl>
    <section className="grid min-w-0 gap-2 border-t border-border-soft pt-4" aria-label="使用设置">
      <div className="flex flex-wrap items-center gap-2">
        {!model.isDefault ? <Button size="sm" type="button" variant="outline" disabled={busy || !ready || !compatible || !model.enabled}
          onClick={() => void update(model.modelId, { isDefault: true })}>设为默认</Button> : null}
        <Button ref={policyButtonRef} size="sm" type="button" variant="outline" disabled={busy || model.isDefault || (!model.enabled && (!ready || !(compatible || model.prTrial)))}
          onClick={() => model.enabled ? setConfirm(true) : void update(model.modelId, { enabled: true })}>
          {model.enabled ? '停用模型' : '启用模型'}
        </Button>
        {saving ? <span className="text-xs text-foreground-3" role="status">正在保存…</span> : null}
      </div>
      {model.isDefault ? <p className="text-xs text-foreground-3">设立新的默认模型后可停用此模型。</p>
        : ready && model.prTrial ? <p className="text-xs text-foreground-3">适用于 Java PR 试用。</p>
          : ready && !compatible ? <p className="text-xs text-foreground-3">此字段规范不适用于仓库打分。</p> : null}
    </section>
    <LifecycleSection model={model} refresh={refresh} busy={busy || saving}/>
    <section className="grid min-w-0 gap-2 border-t border-border-soft pt-4" aria-label="共享设置">
      <div className="flex items-start justify-between gap-3">
        <div className="grid gap-0.5">
          <span className="text-sm font-medium text-foreground">开放给所有用户</span>
          <span className="text-xs text-foreground-3">{model.prTrial ? '用户可在兼容的 Java PR 中选用。' : '用户可在分析与缺陷预测中选用；撤销后保留已有结果。'}</span>
        </div>
        <Switch checked={model.shared} disabled={busy || (!model.shared && !ready)} aria-label="开放给所有用户"
          onCheckedChange={next => next ? void updateSharing(model.modelId, true) : setShareConfirm(true)}/>
      </div>
      {!ready && !model.shared ? <p className="text-xs text-foreground-3">模型不可用，暂不能开放。</p> : null}
    </section>
    <AlertDialog open={confirm} onOpenChange={setConfirm}>
      <AlertDialogContent className="max-h-[90dvh] overflow-y-auto"
        onCloseAutoFocus={event => { event.preventDefault(); policyButtonRef.current?.focus() }}>
        <AlertDialogHeader>
          <AlertDialogTitle className="break-words [overflow-wrap:anywhere]">停用「{model.name}」？</AlertDialogTitle>
          <AlertDialogDescription>已完成结果保留。新分析无法选择此模型，尚未开始使用此模型的任务会报告停用原因。</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <Button size="sm" type="button" variant="outline" onClick={() => setConfirm(false)}>取消</Button>
          <Button size="sm" type="button" variant="destructive" disabled={busy} onClick={() => {
            setConfirm(false)
            void update(model.modelId, { enabled: false })
          }}>确认停用</Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    <AlertDialog open={shareConfirm} onOpenChange={setShareConfirm}>
      <AlertDialogContent className="max-h-[90dvh] overflow-y-auto">
        <AlertDialogHeader>
          <AlertDialogTitle className="break-words [overflow-wrap:anywhere]">停止开放「{model.name}」？</AlertDialogTitle>
          <AlertDialogDescription>用户将无法再选择此模型；已有分析与评分保留。</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <Button size="sm" type="button" variant="outline" onClick={() => setShareConfirm(false)}>取消</Button>
          <Button size="sm" type="button" variant="destructive" disabled={busy} onClick={() => {
            setShareConfirm(false)
            void updateSharing(model.modelId, false)
          }}>停止开放</Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </article>
}



