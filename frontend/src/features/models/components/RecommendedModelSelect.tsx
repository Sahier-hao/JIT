import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { ModelSelect, usableModel, type ModelSelectGroup, type ModelSelectOptionMeta } from '@/features/models/components/ModelSelect'
import type { ModelChoice } from '@/features/models/modelClient'
import {
  modelCapability, modelLanguageSummary, modelOptionNote, recommendModels,
  type ModelRecommendationEntry, type RecommendationTask, type RepositoryLanguage,
} from '@/features/models/modelRecommendation'
import { modelLanguageCoverageNote } from '@/features/models/modelUsage'

export interface RecommendedModelSelectProps {
  models: ModelChoice[]
  value: string
  onValueChange: (value: string) => void
  label: string
  task: RecommendationTask
  language?: RepositoryLanguage | null
  placeholder?: string
  disabled?: boolean
  missingLabel?: string
  excludeIds?: string[]
  allowUnavailable?: boolean
  unavailableReason?: (model: ModelChoice) => string
  /** 在下方显示当前所选模型的一行摘要（支持语言 + 能力 + 解释口径）。 */
  showSummary?: boolean
}

function entryModels(entries: ModelRecommendationEntry[]): ModelChoice[] {
  return entries.map(entry => entry.model)
}

/**
 * 收口后的模型选择器：默认只列推荐模型（及当前已选模型），
 * 通过「显示全部模型」展开其余可用模型、语言不兼容项与不可用项。
 */
export function RecommendedModelSelect({
  models, value, onValueChange, label, task, language = null, placeholder, disabled,
  missingLabel, excludeIds = [], allowUnavailable = false, unavailableReason, showSummary = true,
}: RecommendedModelSelectProps) {
  const [expanded, setExpanded] = useState(false)
  const excluded = new Set(excludeIds)
  const pool = models.filter(model => !excluded.has(model.modelId))
  const recommendation = recommendModels(pool, task, language)
  const selected = pool.find(model => model.modelId === value) ?? null
  const entryById = new Map<string, ModelRecommendationEntry>()
  for (const entry of [...recommendation.recommended, ...recommendation.others, ...recommendation.incompatible, ...recommendation.unavailable]) {
    entryById.set(entry.model.modelId, entry)
  }
  const recommendedIds = new Set(recommendation.recommended.map(entry => entry.model.modelId))
  const selectedEntry = selected ? entryById.get(selected.modelId) ?? null : null
  const showCurrent = Boolean(selectedEntry && !recommendedIds.has(selectedEntry.model.modelId)
    && (allowUnavailable || usableModel(selectedEntry.model)))
  const optionMeta = (model: ModelChoice): ModelSelectOptionMeta => {
    const entry = entryById.get(model.modelId)
    const mismatch = entry?.languageMatch === 'mismatch'
    return {
      note: modelOptionNote(model),
      disabled: mismatch || undefined,
      reason: mismatch && language ? `不支持当前仓库语言 ${language.name}` : undefined,
    }
  }
  const expandedGroups: ModelSelectGroup[] = [
    { key: 'recommended', label: '推荐模型', models: entryModels(recommendation.recommended) },
    { key: 'others', label: '其他可用模型', models: entryModels(recommendation.others) },
    { key: 'incompatible', label: language ? `不兼容当前仓库语言（${language.name}）` : '不兼容模型', models: entryModels(recommendation.incompatible) },
    ...(allowUnavailable ? [{ key: 'unavailable', label: '不可用模型', models: entryModels(recommendation.unavailable) }] : []),
  ].filter(group => group.models.length)
  const collapsedGroups: ModelSelectGroup[] = [
    { key: 'recommended', label: '推荐模型', models: entryModels(recommendation.recommended) },
    ...(showCurrent && selectedEntry ? [{ key: 'current', label: '当前选择', models: [selectedEntry.model] }] : []),
  ].filter(group => group.models.length)
  const visibleEntries = [
    ...recommendation.recommended, ...recommendation.others, ...recommendation.incompatible,
    ...(allowUnavailable ? recommendation.unavailable : []),
  ]
  const collapsedIds = new Set<string>()
  for (const entry of recommendation.recommended) collapsedIds.add(entry.model.modelId)
  if (showCurrent && selectedEntry) collapsedIds.add(selectedEntry.model.modelId)
  const hasHidden = visibleEntries.some(entry => !collapsedIds.has(entry.model.modelId))
  return <div className="grid gap-1">
    <ModelSelect
      models={models} value={value} onValueChange={onValueChange} label={label}
      placeholder={placeholder} disabled={disabled} missingLabel={missingLabel}
      excludeIds={excludeIds} allowUnavailable={allowUnavailable} unavailableReason={unavailableReason}
      groups={expanded ? expandedGroups : collapsedGroups} optionMeta={optionMeta}
    />
    {hasHidden ? <Button
      type="button" variant="link" size="sm"
      className="h-auto justify-self-start px-0 text-xs"
      onClick={() => setExpanded(current => !current)}
    >
      {expanded ? '收起模型列表' : `显示全部模型（${visibleEntries.length}）`}
    </Button> : null}
    {showSummary && selected ? <p className="text-xs text-foreground-3">
      <span>{modelLanguageSummary(selected)}</span>
      {modelLanguageCoverageNote(selected.modelInterface?.languages) ? <span> · {modelLanguageCoverageNote(selected.modelInterface?.languages)}</span> : null}
      <span> · {modelCapability(selected).text}</span>
    </p> : null}
  </div>
}
