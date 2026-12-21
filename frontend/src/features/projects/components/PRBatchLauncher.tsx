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

type ScopeKind = 'all' | 'limit' | 'page'

export function PRBatchLauncher({ repositoryId, modelId, openPage, onStarted, variant = 'outline' }: {
  repositoryId: string
  modelId?: string
  openPage?: number
  onStarted: (batch: PRBatch) => void
  variant?: 'default' | 'outline'
}) {
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [readError, setReadError] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [models, setModels] = useState<ModelChoice[]>([])
  const [selectedModel, setSelectedModel] = useState('')
  const [selectionNotice, setSelectionNotice] = useState('')
  const [openCount, setOpenCount] = useState<number | null>(null)
  const [scopeKind, setScopeKind] = useState<ScopeKind>('all')
  const [limitText, setLimitText] = useState('50')
  const manualSelection = useRef(false)
  const { dominant: dominantLanguage } = useRepositoryLanguages(repositoryId, open)

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setLoading(true)
    setReadError('')
    const load = async () => {
      const [catalog, count] = await Promise.allSettled([
        repositoryModels(controller.signal, 'pr'),
        projectPROpenCount(repositoryId, controller.signal),
      ])
      if (controller.signal.aborted) return
      setOpenCount(count.status === 'fulfilled' ? count.value : null)
      if (catalog.status === 'fulfilled') {
        setModels(catalog.value)
      } else {
        setModels([])
        setReadError(catalog.reason instanceof Error ? catalog.reason.message : '读取模型失败')
      }
      setLoading(false)
    }
    void load()
    return () => controller.abort()
  }, [open, repositoryId, attempt])

  // 模型目录与仓库主导语言都就绪后选出初始模型；用户手动选择后不再覆盖。
  useEffect(() => {
    if (!open || loading || !models.length || manualSelection.current) return
    const selection = selectInitialPrModel({ models, language: dominantLanguage, requestedModelId: modelId })
    setSelectedModel(selection.modelId)
    setSelectionNotice(selection.notice ?? '')
  }, [open, loading, models, dominantLanguage, modelId])

  const limit = Number(limitText)
  const limitValid = Number.isInteger(limit) && limit >= 1 && limit <= 500
  const effectiveKind = scopeKind === 'page' && openPage == null ? 'all' : scopeKind
  const scope: PRBatchScope = effectiveKind === 'limit' ? { kind: 'limit', limit }
    : effectiveKind === 'page' && openPage != null ? { kind: 'page', page: openPage }
    : { kind: 'all' }
  const valid = scope.kind !== 'limit' || limitValid
  const selected = models.find(model => model.modelId === selectedModel)
  const modelAvailable = Boolean(selected && usableModel(selected))
  const selectedReason = selected && !modelAvailable ? modelUnavailableReason(selected) : null
  const selectedCapability = selected ? modelCapability(selected) : null
  const selectedLanguageMismatch = Boolean(selected && modelAvailable && dominantLanguage
    && modelLanguageMatch(selected, dominantLanguage) === 'mismatch')
  const hasUnavailable = models.some(model => !usableModel(model))
  const repairHint = selectedCapability?.hasLineRanking
    ? '分析后可在 PR 中查看行级排序；AI 修复建议需在个人中心接入 DeepSeek 并在文件 Diff 中生成。'
    : 'AI 修复建议需在个人中心接入 DeepSeek 并在文件 Diff 中生成。'

  async function submit() {
    if (loading || submitting || !modelAvailable || !valid) return
    setSubmitting(true)
    setSubmitError('')
    try {
      const batch = await analyzeAllProjectPRs(repositoryId, selectedModel, scope)
      setOpen(false)
      onStarted(batch)
    } catch (failure) {
      setSubmitError(failure instanceof Error ? failure.message : '提交批量分析失败')
    } finally {
      setSubmitting(false)
    }
  }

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
