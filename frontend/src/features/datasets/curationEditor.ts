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

export function fieldDefault(dataset: UserDataset | null, fallback?: string): string {
  if (fallback && dataset?.featureFields.includes(fallback)) return fallback
  if (!dataset?.featureFields.length) return ''
  return dataset.featureFields.includes('la') ? 'la' : dataset.featureFields[0]
}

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

export function recipeOf(steps: CurationStepDraft[]): { version: number; rules: CurationRule[] } {
  return { version: 2, rules: steps.map(step => recipeRule(step.rule)) }
}

function dateText(value: unknown): string | undefined {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/u.test(value) ? value : undefined
}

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
