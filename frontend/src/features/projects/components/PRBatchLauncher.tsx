import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { modelUnavailableReason, usableModel } from '@/features/models/components/ModelSelect'
import { RecommendedModelSelect } from '@/features/models/components/RecommendedModelSelect'
import { repositoryModels, type ModelChoice } from '@/features/models/modelClient'
import { modelCapability, modelLanguageMatch, selectInitialPrModel } from '@/features/models/modelRecommendation'
import { analyzeAllProjectPRs, projectPROpenCount, type PRBatch, type PRBatchScope } from '@/features/projects/projectActivityClient'
import { useRepositoryLanguages } from '@/features/projects/repositoryLanguages'

// 批量范围有三种选择：全部开放 PR、前 N 个（limit），以及“当前开放列表第 N 页整页”。
type ScopeKind = 'all' | 'limit' | 'page'

// 批量分析 PR 的入口按钮与配置对话框。
// 打开时读取可用 PR 模型和开放 PR 数量，结合仓库主导语言推荐初始模型；
// 提交成功后把新建的批次信息交给父组件（ProjectPullRequests），由父组件展示进度、取消与重试。
export function PRBatchLauncher({ repositoryId, modelId, openPage, onStarted, variant = 'outline' }: {
  repositoryId: string
  modelId?: string
  openPage?: number
  onStarted: (batch: PRBatch) => void
  variant?: 'default' | 'outline'
}) {
  // 对话框开关；loading=true 表示正在读取模型目录与开放 PR 数量；
  // attempt 是读取重试计数，点击“重试读取模型”时递增以重新执行加载副作用。
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)
  // submitting=true 时禁用所有控件并阻止关闭对话框，防止同一批次被重复提交。
  const [submitting, setSubmitting] = useState(false)
  // 两类错误分开保存：readError 是打开时读取目录/数量失败；submitError 是提交批次失败。
  const [readError, setReadError] = useState('')
  const [submitError, setSubmitError] = useState('')
  // 模型目录、当前选中的模型 id，以及自动推荐模型时附带的提示文案。
  const [models, setModels] = useState<ModelChoice[]>([])
  const [selectedModel, setSelectedModel] = useState('')
  const [selectionNotice, setSelectionNotice] = useState('')
  // 开放 PR 数量（读取失败时为 null）、范围选择类型，以及“前 N 个”的数量输入草稿（默认 50）。
  const [openCount, setOpenCount] = useState<number | null>(null)
  const [scopeKind, setScopeKind] = useState<ScopeKind>('all')
  const [limitText, setLimitText] = useState('50')
  // 用户手动选过模型后置为 true，之后的异步推荐更新不再覆盖用户选择。
  const manualSelection = useRef(false)
  // 只在对话框打开时读取仓库主导语言，用于初始模型推荐与语言兼容性判断。
  const { dominant: dominantLanguage } = useRepositoryLanguages(repositoryId, open)

  // 打开对话框时并行读取可用 PR 模型和开放 PR 数量；
  // 关闭对话框或切换仓库时中止在途请求，避免旧结果覆盖新打开的状态。
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    // 每次重新加载先置为加载中并清除上一次读取错误。
    setLoading(true)
    setReadError('')
    const load = async () => {
      // 两个请求相互独立：模型目录失败会显示 readError；数量失败只把 openCount 置空，不阻塞提交。
      const [catalog, count] = await Promise.allSettled([
        repositoryModels(controller.signal, 'pr'),
        projectPROpenCount(repositoryId, controller.signal),
      ])
      if (controller.signal.aborted) return
      setOpenCount(count.status === 'fulfilled' ? count.value : null)
      if (catalog.status === 'fulfilled') {
        setModels(catalog.value)
      } else {
        // 模型目录是提交所必需的：失败时清空模型列表并显示错误，等待用户点“重试读取模型”。
        setModels([])
        setReadError(catalog.reason instanceof Error ? catalog.reason.message : '读取模型失败')
      }
      setLoading(false)
    }
    void load()
    return () => controller.abort()
  }, [open, repositoryId, attempt])

  // 模型目录与仓库主导语言都就绪后，按任务（pr）、语言和原批次模型选出初始模型；
  // 若用户已手动改过模型则跳过，避免异步加载完成把用户选择改回去。
  useEffect(() => {
    if (!open || loading || !models.length || manualSelection.current) return
    const selection = selectInitialPrModel({ models, language: dominantLanguage, requestedModelId: modelId })
    setSelectedModel(selection.modelId)
    setSelectionNotice(selection.notice ?? '')
  }, [open, loading, models, dominantLanguage, modelId])

  // 把数量输入转成数字；只有 1–500 的整数才合法，空值/非数字/越界都会得到 false。
  const limit = Number(limitText)
  const limitValid = Number.isInteger(limit) && limit >= 1 && limit <= 500
  // 只有从“开放”页签进入时才知道当前页码；“第 N 页”选项在其它页签下退化为全部。
  const effectiveKind = scopeKind === 'page' && openPage == null ? 'all' : scopeKind
  // 把界面选择转换成提交接口需要的 scope 结构。
  const scope: PRBatchScope = effectiveKind === 'limit' ? { kind: 'limit', limit }
    : effectiveKind === 'page' && openPage != null ? { kind: 'page', page: openPage }
    : { kind: 'all' }
  // limit 范围下必须通过数量校验，其它范围始终有效。
  const valid = scope.kind !== 'limit' || limitValid
  // 找到当前选中的模型及其可用性、能力、语言兼容情况，用于禁用提交与生成提示。
  const selected = models.find(model => model.modelId === selectedModel)
  const modelAvailable = Boolean(selected && usableModel(selected))
  // 原模型被停用或不可用时保留该选择并显示原因，不静默替换成其它模型。
  const selectedReason = selected && !modelAvailable ? modelUnavailableReason(selected) : null
  // 行级排序能力决定下方提示文案是否提到“可在 PR 中查看行级排序”。
  const selectedCapability = selected ? modelCapability(selected) : null
  // 非空表示当前模型与仓库主导语言不匹配，界面会提示用户换模型。
  const selectedLanguageMismatch = Boolean(selected && modelAvailable && dominantLanguage
    && modelLanguageMatch(selected, dominantLanguage) === 'mismatch')
  // 目录里是否存在任何不可用模型，用于补充解释灰色模型选项的含义。
  const hasUnavailable = models.some(model => !usableModel(model))
  // 根据模型能力生成 AI 修复建议提示；有行级排序时补充说明可在 PR 中查看行级排序。
  const repairHint = selectedCapability?.hasLineRanking
    ? '分析后可在 PR 中查看行级排序；AI 修复建议需在个人中心接入 DeepSeek 并在文件 Diff 中生成。'
    : 'AI 修复建议需在个人中心接入 DeepSeek 并在文件 Diff 中生成。'

  // 提交批量分析：复用同一个模型为选定范围内的开放 PR 逐个评分；
  // 成功后关闭对话框并回调 onStarted，让父组件展示新批次进度；失败保留对话框显示错误。
  async function submit() {
    // 防御性检查：加载中、提交中、没有可用模型或范围不合法时都不发送请求。
    if (loading || submitting || !modelAvailable || !valid) return
    // 提交期间清空上次错误并锁定按钮。
    setSubmitting(true)
    setSubmitError('')
    try {
      // POST /pull-requests/analyze 创建或复用批次；返回的 batch 包含状态、计数与条目快照。
      const batch = await analyzeAllProjectPRs(repositoryId, selectedModel, scope)
      setOpen(false)
      onStarted(batch)
    } catch (failure) {
      // 保留对话框与用户的模型/范围选择，只展示失败原因，方便直接重试提交。
      setSubmitError(failure instanceof Error ? failure.message : '提交批量分析失败')
    } finally {
      setSubmitting(false)
    }
  }

  // 对话框打开/关闭逻辑：提交进行中禁止关闭；每次重新打开都重置模型选择、范围与错误，
  // 保证看到的是一份干净的新表单，而不是上一次失败或提交留下的状态。
  // 渲染入口按钮“批量分析 PR”和配置对话框（加载 / 读取失败 / 表单三种内容分支）。
  return <Dialog open={open} onOpenChange={next => {
    if (submitting) return
    if (next) {
      setLoading(true)
      setSubmitError('')
      setSelectedModel('')
      setSelectionNotice('')
      manualSelection.current = false
      setScopeKind('all')
    }
    setOpen(next)
  }}>
    <DialogTrigger asChild><Button variant={variant} type="button">批量分析 PR</Button></DialogTrigger>
    <DialogContent className="max-h-[90vh] overflow-auto sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>批量分析 PR</DialogTitle>
        <DialogDescription>用同一个模型给选中的开放 PR 逐个评分，方便安排审查顺序。</DialogDescription>
      </DialogHeader>
      {loading ? <p role="status" className="text-sm text-foreground-3">正在读取模型和开放 PR 数量…</p>
        : readError ? <div className="flex flex-wrap items-center gap-2">
          <p role="alert" className="text-sm text-rose">{readError}</p>
          <Button variant="outline" size="sm" type="button" onClick={() => setAttempt(value => value + 1)}>重试读取模型</Button>
        </div>
        : <div className="grid gap-3">
          <div className="grid gap-1.5 text-sm">
            <span>模型</span>
            <RecommendedModelSelect models={models} value={selectedModel}
              onValueChange={value => {
                manualSelection.current = true
                setSelectionNotice('')
                setSelectedModel(value)
              }}
              label="批量分析模型" task="pr" language={dominantLanguage}
              disabled={submitting || models.length === 0}
              allowUnavailable unavailableReason={modelUnavailableReason}
              placeholder={models.length ? '选择模型' : '没有可用模型'}/>
          </div>
          {selectionNotice ? <p className="text-xs text-amber-deep" role="status">{selectionNotice}</p> : null}
          {selectedLanguageMismatch && !selectionNotice && dominantLanguage ? <p className="text-xs text-amber-deep" role="status">
            当前模型不支持当前仓库语言 {dominantLanguage.name}。
          </p> : null}
          {selectedReason ? <p className="text-xs text-amber-deep" role="status">
            原分析模型不可用（{selectedReason}），未自动替换；请明确选择可用模型。
          </p> : hasUnavailable ? <p className="text-xs text-foreground-3">
            灰色模型不可用于仓库分析；标签中已标明原因。
          </p> : null}
          {modelAvailable ? <p className="text-xs text-foreground-3">{repairHint}</p> : null}
          <label className="grid gap-1.5 text-sm">
            范围
            <Select value={effectiveKind} onValueChange={value => setScopeKind(value as ScopeKind)} disabled={submitting}>
              <SelectTrigger aria-label="批量分析范围"><SelectValue/></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部开放 PR</SelectItem>
                <SelectItem value="limit">前 N 个开放 PR</SelectItem>
                {openPage != null ? <SelectItem value="page">开放列表第 {openPage} 页（整页）</SelectItem> : null}
              </SelectContent>
            </Select>
          </label>
          {scope.kind === 'limit' ? <label className="grid gap-1.5 text-sm">
            数量（1–500）
            <Input aria-label="批量分析数量" aria-invalid={!limitValid} min={1} max={500} value={limitText}
              onChange={event => setLimitText(event.target.value)} disabled={submitting} type="number"/>
          </label> : null}
          <p className="text-xs text-foreground-3">{openCount == null ? '开放 PR 数量暂不可用' : `开放 PR 共 ${openCount} 个`}
            {openCount != null && scope.kind === 'limit' && limitValid ? ` · 预计处理 ${Math.min(openCount, limit)} 个` : ''}
          </p>
        </div>}
      {submitError ? <p role="alert" className="text-sm text-rose">{submitError}</p> : null}
      <DialogFooter>
        <Button variant="outline" type="button" disabled={submitting} onClick={() => setOpen(false)}>取消</Button>
        <Button type="button" disabled={loading || submitting || !modelAvailable || !valid} onClick={() => void submit()}>
          {submitting ? '正在提交…' : '提交批量分析'}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
}
