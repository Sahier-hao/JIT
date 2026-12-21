// 数据清洗页的状态管理与规则编辑逻辑（纯函数 + 自定义 Hook），是清洗页面的“大脑”，不直接渲染界面。
// 在链路里的位置：质量报告给出建议规则 → CurationPage 把 URL 中的 recipe 传进来 →
//   本文件生成可编辑步骤 → 调用预览/派生接口 → 把预览与结果交给 CurationPage 展示。
// 状态流转（初学者按这个顺序读）：
//   1. initialSteps / prefilledSteps 生成草稿步骤：优先使用质量报告配方（只保留当前数据存在的字段和合法参数），
//      否则默认放一条“保留分位区间（5%–95%）”。
//   2. 用户增删改或上下移动步骤 → steps 变化 → recipeOf(steps) 生成服务器可执行的 CurationRecipe（version 2）。
//   3. runPreview() 调用清洗预览接口 → preview 记录结果，同时用 previewRecipe 记下“这次预览对应的配方 JSON”。
//   4. 之后只要规则再变化，recipeText 与 previewRecipe 不再相等，stale 为 true，表示预览已过期，必须重新预览。
//   5. derive() 只在“已有预览且未过期”时调用生成接口，产出新的不可变数据版本 outcome（原版本仍保留），
//      之后由 CurationPage 引导用户去训练、预测或查看新版本。
// 输入：datasets（可清洗的数据版本列表）、initialVersion/initialRecipe（来自 URL，支持从质量报告跨页预填）、onLoginRequired。
// 输出：version/dataset/steps/preview/stale/busy/error/outcome，以及 ready/canPreview/canDerive 与各动作函数。
// 失败恢复：401 交给 onLoginRequired 重新登录；其它错误写入 error 供页面显示；busy 在 finally 中复位，用户可再次点击重试。
import { useEffect, useMemo, useRef, useState } from 'react'
import { ApiError } from '@/lib/apiContract'
import {
  deriveCuration, previewCuration,
  type UserCurationPreview, type UserDataset,
} from '@/features/account/userClient'
import type { CurationRule } from '@/features/datasets/curationContract'
import { decodeCurationRecipe, type CurationRecipe } from '@/features/datasets/qualityContract'

export type CurationOperationId =
  | 'quantile-range' | 'keep-range' | 'keep-date' | 'drop-missing' | 'drop-duplicates'
  | 'min-value' | 'max-value'

export type CurationRuleInput = CurationRule & { id: CurationOperationId }

export interface CurationStepDraft {
  key: string
  rule: CurationRuleInput
}

export interface CurationOutcome {
  version: string
  sourceVersion: string
  preview: UserCurationPreview
}

// 页面“添加规则”可选的清洗操作清单；min-value/max-value 也会从质量报告配方中预填，但不在新增按钮里单列。
export const CURATION_OPERATIONS: { id: CurationOperationId; label: string; summary: string }[] = [
  { id: 'quantile-range', label: '保留分位区间', summary: '按字段分位数裁掉两端极端值' },
  { id: 'keep-range', label: '保留数值区间', summary: '只保留落在上下限之间的行' },
  { id: 'keep-date', label: '保留日期范围', summary: '按作者时间保留一段时间' },
  { id: 'drop-missing', label: '删除缺失字段', summary: '排除所选字段为空的行' },
  { id: 'drop-duplicates', label: '删除重复提交', summary: '按提交 ID 去重' },
]

const OPERATION_LABELS = Object.fromEntries(CURATION_OPERATIONS.map(item => [item.id, item.label]))
const EXTRA_OPERATION_LABELS: Record<string, string> = {
  'min-value': '数值下限',
  'max-value': '数值上限',
}

export function operationLabel(id: CurationOperationId): string {
  return OPERATION_LABELS[id] ?? EXTRA_OPERATION_LABELS[id] ?? id
}

// 默认字段选择：优先用调用方给的合法字段；否则优先行数相关的 la 字段，再退回第一个入模字段。
export function fieldDefault(dataset: UserDataset | null, fallback?: string): string {
  if (fallback && dataset?.featureFields.includes(fallback)) return fallback
  if (!dataset?.featureFields.length) return ''
  return dataset.featureFields.includes('la') ? 'la' : dataset.featureFields[0]
}

// 新增操作时的初始规则参数：例如时间范围默认取数据版本起止日期的前 10 位（YYYY-MM-DD）。
export function defaultRule(operation: CurationOperationId, dataset: UserDataset | null): CurationRuleInput {
  const field = fieldDefault(dataset)
  if (operation === 'drop-duplicates') return { id: operation }
  if (operation === 'drop-missing') return { id: operation, fields: field ? [field] : [] }
  if (operation === 'keep-date') {
    const start = typeof dataset?.timeRange.start === 'string' ? dataset.timeRange.start.slice(0, 10) : undefined
    const end = typeof dataset?.timeRange.end === 'string' ? dataset.timeRange.end.slice(0, 10) : undefined
    return { id: operation, start, end }
  }
  if (operation === 'quantile-range') return { id: operation, field, lower: 0.05, upper: 0.95 }
  return { id: operation, field, min: 0, max: 1000 }
}

export function initialSteps(dataset: UserDataset | null): CurationStepDraft[] {
  const field = fieldDefault(dataset)
  return field ? [{ key: `initial-${field}`, rule: { id: 'quantile-range', field, lower: 0.05, upper: 0.95 } }] : []
}

// 前端规则校验：决定“预览结果 / 生成新版本”按钮是否可用；参数不合法时不能发送到后端。
export function isRuleValid(rule: CurationRuleInput): boolean {
  if (rule.id === 'drop-duplicates') return true
  if (rule.id === 'drop-missing') return Boolean(rule.fields?.length)
  if (rule.id === 'keep-date') return Boolean(rule.start || rule.end)
  if (!rule.field) return false
  if (rule.id === 'quantile-range') {
    return rule.lower != null && rule.upper != null
      && Number.isFinite(rule.lower) && Number.isFinite(rule.upper)
      && rule.lower >= 0 && rule.lower < rule.upper && rule.upper <= 1
  }
  if (rule.id === 'min-value' || rule.id === 'max-value') {
    return Boolean(rule.field) && rule.value != null && Number.isFinite(rule.value)
  }
  return Boolean(rule.field) && (rule.min != null || rule.max != null)
}

// 把界面草稿规则规范化成后端协议里的精简形状：去掉当前规则类型用不到的字段。
export function recipeRule(rule: CurationRuleInput): CurationRule {
  if (rule.id === 'drop-duplicates') return { id: rule.id }
  if (rule.id === 'drop-missing') return { id: rule.id, fields: rule.fields ?? [] }
  if (rule.id === 'keep-date') return {
    id: rule.id,
    ...(rule.start ? { start: rule.start } : {}),
    ...(rule.end ? { end: rule.end } : {}),
  }
  if (rule.id === 'quantile-range') return {
    id: rule.id, field: rule.field ?? '', lower: rule.lower ?? 0.05, upper: rule.upper ?? 0.95,
  }
  if (rule.id === 'min-value' || rule.id === 'max-value') return {
    id: rule.id, field: rule.field ?? '', value: rule.value ?? 0,
  }
  return {
    id: rule.id,
    field: rule.field ?? '',
    ...(rule.min == null ? {} : { min: rule.min }),
    ...(rule.max == null ? {} : { max: rule.max }),
  }
}

// 由当前步骤数组生成不可变的清洗配方；页面每次渲染都用它和预览时的快照比较来判断 stale。
export function recipeOf(steps: CurationStepDraft[]): { version: number; rules: CurationRule[] } {
  return { version: 2, rules: steps.map(step => recipeRule(step.rule)) }
}

function dateText(value: unknown): string | undefined {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/u.test(value) ? value : undefined
}

// 预填单条规则：把质量报告里的规则映射成当前数据版本可编辑的草稿；
// 字段不在当前数据入模字段中、日期区间倒置、分位区间越界等情况返回 null（丢弃该规则），不猜测修正。
function prefilledRule(dataset: UserDataset, rule: CurationRule): CurationRuleInput | null {
  const fields = new Set(dataset.featureFields)
  const field = typeof rule.field === 'string' && fields.has(rule.field) ? rule.field : ''
  const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
  if (rule.id === 'drop-duplicates') return { id: 'drop-duplicates' }
  if (rule.id === 'drop-missing') {
    const selected = (rule.fields ?? []).filter(name => fields.has(name))
    return selected.length ? { id: 'drop-missing', fields: selected } : null
  }
  if (rule.id === 'keep-date') {
    const start = dateText(rule.start)
    const end = dateText(rule.end)
    if (!start && !end) return null
    if (start && end && start > end) return null
    return { id: 'keep-date', ...(start ? { start } : {}), ...(end ? { end } : {}) }
  }
  if (!field) return null
  if (rule.id === 'quantile-range') {
    if (!finite(rule.lower) || !finite(rule.upper)) return null
    if (!(rule.lower >= 0 && rule.lower < rule.upper && rule.upper <= 1)) return null
    return { id: 'quantile-range', field, lower: rule.lower, upper: rule.upper }
  }
  if (rule.id === 'min-value' || rule.id === 'max-value') {
    if (!finite(rule.value)) return null
    return { id: rule.id, field, value: rule.value }
  }
  if (rule.id === 'keep-range') {
    const min = finite(rule.min) ? rule.min : undefined
    const max = finite(rule.max) ? rule.max : undefined
    if (min == null && max == null) return null
    if (min != null && max != null && min > max) return null
    return { id: 'keep-range', field, ...(min != null ? { min } : {}), ...(max != null ? { max } : {}) }
  }
  return null
}

/** 把质量报告配方转换为当前数据版本可执行的步骤；非法或越界规则被丢弃。 */
export function prefilledSteps(dataset: UserDataset | null, recipe: CurationRecipe | null): CurationStepDraft[] {
  if (!dataset || !recipe) return []
  const steps: CurationStepDraft[] = []
  for (const rule of recipe.rules) {
    const normalized = prefilledRule(dataset, rule)
    if (normalized && isRuleValid(normalized)) {
      steps.push({ key: `prefill-${steps.length}-${normalized.id}`, rule: normalized })
    }
  }
  return steps
}

/** 一句话说明这条规则在看什么，用于步骤标题与结果回读。 */
export function ruleSummary(rule: CurationRuleInput): string {
  if (rule.id === 'drop-duplicates') return '按提交 ID 去重'
  if (rule.id === 'drop-missing') return rule.fields?.length ? rule.fields.join('、') : '未选择字段'
  if (rule.id === 'keep-date') {
    const range = [rule.start, rule.end].filter(Boolean).join(' 至 ')
    return range || '未设置日期'
  }
  if (rule.id === 'quantile-range') {
    if (rule.lower == null || rule.upper == null) return rule.field ?? ''
    return `${rule.field ?? ''} ${Math.round(rule.lower * 100)}%–${Math.round(rule.upper * 100)}%`
  }
  if (rule.id === 'min-value') return `${rule.field ?? ''} ≥ ${rule.value ?? ''}`
  if (rule.id === 'max-value') return `${rule.field ?? ''} ≤ ${rule.value ?? ''}`
  const parts = [
    rule.min == null ? null : `≥ ${rule.min}`,
    rule.max == null ? null : `≤ ${rule.max}`,
  ].filter(Boolean)
  return `${rule.field ?? ''} ${parts.join(' ')}`.trim()
}

// Hook 本体：集中维护“当前版本 + 步骤草稿 + 最近一次预览 + 派生结果 + 加载/错误状态”。
// 组件只通过返回值读写状态，避免把请求逻辑散落在 JSX 中。
export function useCurationEditor({ datasets, initialVersion, initialRecipe, onLoginRequired }: {
  datasets: UserDataset[]
  initialVersion?: string
  initialRecipe?: string
  onLoginRequired: () => void
}) {
  const [version, setVersion] = useState(initialVersion ?? datasets[0]?.version ?? '')
  const dataset = datasets.find(item => item.version === version) ?? datasets[0] ?? null
  const [steps, setSteps] = useState<CurationStepDraft[]>(() => initialSteps(dataset))
  const [preview, setPreview] = useState<UserCurationPreview | null>(null)
  const [previewRecipe, setPreviewRecipe] = useState('')
  const [outcome, setOutcome] = useState<CurationOutcome | null>(null)
  const [busy, setBusy] = useState<'preview' | 'derive' | ''>('')
  const [error, setError] = useState('')
  const [prefilledCount, setPrefilledCount] = useState(0)
  const sequence = useRef(0)
  const initialRecipeValue = useRef<CurationRecipe | null>(decodeCurationRecipe(initialRecipe))
  const recipeApplied = useRef(false)

  // 切换数据版本（或首次拿到数据列表）时重置步骤与预览：
  // 只有首次且版本匹配（或未指定初始版本）时才尝试应用 URL 中的预填配方，避免把旧版本的结果带到新版本上。
  useEffect(() => {
    if (!dataset) return
    const applyRecipe = !recipeApplied.current
      && (!initialVersion || dataset.version === initialVersion)
    const seeded = applyRecipe ? prefilledSteps(dataset, initialRecipeValue.current) : []
    setSteps(seeded.length ? seeded : initialSteps(dataset))
    if (applyRecipe) {
      recipeApplied.current = true
      setPrefilledCount(seeded.length)
    } else {
      setPrefilledCount(0)
    }
    setPreview(null)
    setPreviewRecipe('')
    setError('')
  }, [dataset?.version])

  const recipe = useMemo(() => recipeOf(steps), [steps])
  const recipeText = JSON.stringify(recipe)
  const ready = steps.length > 0 && steps.every(step => isRuleValid(step.rule))
  const stale = preview !== null && previewRecipe !== recipeText

  function addStep(operation: CurationOperationId) {
    sequence.current += 1
    const key = `${operation}-${sequence.current}`
    setSteps(items => [...items, { key, rule: defaultRule(operation, dataset) }])
    setError('')
  }

  function updateStep(key: string, rule: CurationRuleInput) {
    setSteps(items => items.map(step => step.key === key ? { ...step, rule } : step))
    setError('')
  }

  function moveStep(index: number, direction: -1 | 1) {
    setSteps(items => {
      const target = index + direction
      if (target < 0 || target >= items.length) return items
      const next = [...items]
      ;[next[index], next[target]] = [next[target], next[index]]
      return next
    })
  }

  function removeStep(key: string) {
    setSteps(items => items.filter(step => step.key !== key))
    setError('')
  }

  function reset() {
    setSteps(initialSteps(dataset))
    setPreview(null)
    setPreviewRecipe('')
    setError('')
    setPrefilledCount(0)
  }

  function openVersion(next: string) {
    setVersion(next)
    setOutcome(null)
  }

  // 预览只计算“如果执行这些规则会保留哪些行”，不会创建新数据版本；
  // 成功后同时记录配方快照，供 stale 判断使用。
  async function runPreview() {
    if (!dataset || !ready || busy) return
    setBusy('preview')
    setError('')
    try {
      const result = await previewCuration(dataset.version, recipe)
      setPreview(result)
      setPreviewRecipe(recipeText)
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '清洗预览失败')
    } finally {
      setBusy('')
    }
  }

  // 生成新版本：前提是存在未过期的预览；成功后把“新版本号 + 来源版本 + 预览统计”写入 outcome，
  // 老的来源版本保持不变（清洗结果是追加的不可变版本，而不是原地覆盖）。
  async function derive() {
    if (!dataset || !preview || stale || busy) return
    setBusy('derive')
    setError('')
    try {
      const result = await deriveCuration(dataset.version, recipe)
      setOutcome({ version: result.version, sourceVersion: dataset.version, preview: result.preview })
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '生成清洗版本失败')
    } finally {
      setBusy('')
    }
  }

  return {
    version: dataset?.version ?? version, dataset, steps, preview, stale, busy, error, outcome, recipe,
    prefilledCount,
    ready, canPreview: Boolean(dataset) && ready && !busy,
    canDerive: Boolean(dataset) && preview !== null && !stale && !busy,
    setVersion: openVersion,
    addStep, updateStep, moveStep, removeStep, reset,
    runPreview, derive,
    clearOutcome: () => setOutcome(null),
    clearError: () => setError(''),
  }
}
