import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from '@/components/ui/select'
import type { ModelChoice } from '@/features/models/modelClient'
import { repositorySchemaReason } from '@/features/models/modelCompatibility'
import { modelLanguageCoverageDetail } from '@/features/models/modelUsage'

/** 可参与仓库分析/试算的模型：已校验、启用且字段规范兼容。 */
export function usableModel(model?: ModelChoice | null): boolean {
  return Boolean(model && model.state === 'ready' && model.enabled && model.repositoryPredictionSupported)
}

export function modelUnavailableReason(model: ModelChoice): string {
  if (model.state !== 'ready') return '模型未就绪'
  if (!model.enabled) return '已停用'
  if (!model.repositoryPredictionSupported) {
    return repositorySchemaReason(model.featureSchemaVersion) ?? '不可用于仓库分析'
  }
  return '不可用'
}

function optionLabel(model: ModelChoice, duplicate: boolean): string {
  const name = duplicate ? `${model.name} · ${model.modelId.slice(0, 8)}` : model.name
  const coverage = modelLanguageCoverageDetail(model.modelInterface?.languages)
  const calibration = model.calibration ? ' · 校准后概率' : ''
  return `${name}${calibration}${coverage ? ` · ${coverage}` : ''}${model.isDefault ? ' · 默认' : ''}`
}

/** 管理员预装的试用包与用户自训的语义模型；与普通共享模型分开。 */
function researchModel(model: ModelChoice): boolean {
  return model.research || model.usage?.kind === 'admin-preinstalled'
}

function trialModel(model: ModelChoice): boolean {
  return researchModel(model) && model.lifecycleState !== 'released'
}

export interface ModelSelectGroup {
  key: string
  label: string
  models: ModelChoice[]
}

export interface ModelSelectOptionMeta {
  /** 追加在选项名后的补充说明（如能力与解释口径）。 */
  note?: string | null
  /** 额外禁用该选项（如不支持当前仓库主导语言）。 */
  disabled?: boolean
  /** 额外禁用原因。 */
  reason?: string | null
}

export interface ModelSelectProps {
  models: ModelChoice[]
  value: string
  onValueChange: (value: string) => void
  label: string
  placeholder?: string
  disabled?: boolean
  /** 保留不可用模型并标出原因；默认只列可选模型。 */
  allowUnavailable?: boolean
  excludeIds?: string[]
  /** 原选模型不在当前可选范围时的说明。 */
  missingLabel?: string
  /** 不可用模型的明确原因；缺省时使用通用原因。 */
  unavailableReason?: (model: ModelChoice) => string
  /** 自定义分组；缺省按“我的模型 / 语义模型 / 共享模型”分组。 */
  groups?: ModelSelectGroup[]
  /** 逐项补充说明或禁用原因。 */
  optionMeta?: (model: ModelChoice) => ModelSelectOptionMeta | undefined
}

/**
 * 统一的模型选择器：按“我的模型 / 共享模型”分组，只列可选模型。
 * 原选模型不可见时保留为禁用项，避免静默替换。
 */
export function ModelSelect({ models, value, onValueChange, label, placeholder = '选择模型', disabled, allowUnavailable = false, excludeIds = [], missingLabel, unavailableReason, groups: customGroups, optionMeta }: ModelSelectProps) {
  const excluded = new Set(excludeIds)
  const pool = models.filter(model => !excluded.has(model.modelId))
  const shown = allowUnavailable ? pool : pool.filter(usableModel)
  const shownIds = new Set(shown.map(model => model.modelId))
  const groups = (customGroups
    ? customGroups.map(group => ({
        key: group.key,
        label: group.label,
        items: group.models.filter(model => shownIds.has(model.modelId)),
      }))
    : [
        { key: 'mine', label: '我的模型', items: shown.filter(model => model.mine) },
        { key: 'trial', label: '语义模型（试用）', items: shown.filter(model => !model.mine && trialModel(model)) },
        { key: 'research', label: '语义模型（已发布）', items: shown.filter(model => !model.mine && researchModel(model) && !trialModel(model)) },
        { key: 'shared', label: '共享模型', items: shown.filter(model => !model.mine && !researchModel(model) && model.shared) },
        { key: 'other', label: '其他模型', items: shown.filter(model => !model.mine && !researchModel(model) && !model.shared) },
      ]).filter(group => group.items.length)
  const listed = groups.flatMap(group => group.items)
  const names = new Map<string, number>()
  for (const model of listed) names.set(model.name, (names.get(model.name) ?? 0) + 1)
  const missing = Boolean(value) && !listed.some(model => model.modelId === value)
  const triggerPlaceholder = missing ? (missingLabel ?? '原选模型（不可用）') : placeholder
  return <Select value={value} onValueChange={onValueChange} disabled={disabled}>
    <SelectTrigger aria-label={label}><SelectValue placeholder={triggerPlaceholder}/></SelectTrigger>
    <SelectContent>
      {missing ? <SelectGroup>
        <SelectLabel>原选模型</SelectLabel>
        <SelectItem value={value} disabled>{missingLabel ?? '原选模型（不可用）'}</SelectItem>
      </SelectGroup> : null}
      {groups.map(group => <SelectGroup key={group.key}>
        <SelectLabel>{group.label}</SelectLabel>
        {group.items.map(model => {
          const meta = optionMeta?.(model)
          const unavailable = allowUnavailable && !usableModel(model)
          const optionDisabled = unavailable || meta?.disabled === true
          const reason = unavailable ? (unavailableReason?.(model) ?? modelUnavailableReason(model)) : meta?.reason ?? null
          return <SelectItem key={model.modelId} value={model.modelId} disabled={optionDisabled}>
            {optionLabel(model, (names.get(model.name) ?? 0) > 1)}
            {meta?.note ? ` · ${meta.note}` : ''}
            {optionDisabled && reason ? `（${reason}）` : ''}
          </SelectItem>
        })}
      </SelectGroup>)}
    </SelectContent>
  </Select>
}
