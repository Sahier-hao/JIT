// 模型选择与推荐规则（纯函数，不渲染界面）。
// 它回答两个问题：
//   1. 选模型：给定模型目录、任务类型（pr / branch / prediction）和仓库主导语言，recommendModels 把模型分成
//      recommended（推荐）/ others（其他可用）/ incompatible（语言不兼容）/ unavailable（不可用）四组；
//   2. 初始模型：批量 / 自动 PR 分析时，selectInitialPrModel 根据上次使用的 modelId 与仓库语言决定保留还是替换，
//      并返回一句说明 notice；原模型不在目录或不可用时保留原值，绝不静默替换成别的模型。
// 输入：ModelChoice[]（来自 modelClient，含 modelInterface.languages / tasks / explanationKind、isDefault、mine、
//       enabled、state、prPredictionSupported、repositoryPredictionSupported）、任务类型、仓库语言
//       （字符串、字符串数组或带 percent / bytes 的对象）。
// 输出：带能力摘要、语言匹配度、排序结果与原因文案的推荐结构。
// 初学者如何理解排序：
//   - 可用性门槛：模型必须 state === 'ready' 且 enabled；分支分析要求 repositoryPredictionSupported；
//     PR 分析要求 prPredictionSupported 或 repositoryPredictionSupported；预测任务只要求 ready 且 enabled。
//   - 语言匹配：模型未声明语言 = any；仓库语言未知 = unknown（不隐藏模型、不判不兼容）；
//     声明了但不包含主导语言 = mismatch（不兼容，被排除出推荐）。
//   - PR：优先“提交分 + 行级排序”，其次“提交分 + 注意力行排序”，再其次纯行级，最后仅提交分；
//     同档时行级模型先看声明语言更具体者，再看默认模型。
//   - 分支 / 预测：默认模型优先，其次本人模型，其余保持原顺序；预测页的 orderPredictionModels 是同一思路的轻量排序。
import type { ModelChoice } from '@/features/models/modelClient'
import {
  MODEL_EXPLANATION_LABELS,
  MODEL_LANGUAGE_LABELS,
  modelLanguageText,
} from '@/features/models/modelUsage'

export type RecommendationTask = 'pr' | 'branch' | 'prediction'

/** 模型与仓库主导语言的关系：any 表示模型未声明语言（语言无关）。 */
export type LanguageMatch = 'match' | 'mismatch' | 'unknown' | 'any'

export interface RepositoryLanguage {
  code: string
  name: string
  percent: number | null
}

export interface RepositoryLanguageEntry {
  name?: string | null
  code?: string | null
  percent?: number | null
  bytes?: number | null
}

export type RepositoryLanguagesInput =
  | Array<string | RepositoryLanguageEntry>
  | null
  | undefined

export type RecommendationLanguageInput =
  | RepositoryLanguage
  | RepositoryLanguageEntry
  | RepositoryLanguagesInput

const LANGUAGE_ALIASES: Record<string, string> = {
  java: 'java',
  javascript: 'javascript',
  js: 'javascript',
  typescript: 'typescript',
  ts: 'typescript',
  python: 'python',
  py: 'python',
  c: 'c',
  'c++': 'cpp',
  cpp: 'cpp',
  cplusplus: 'cpp',
  go: 'go',
  golang: 'go',
}

const RECOMMENDED_LIMIT = 3

export function normalizeLanguageCode(value: string | null | undefined): string | null {
  if (!value) return null
  return LANGUAGE_ALIASES[value.trim().toLowerCase()] ?? null
}

function languageLabel(code: string): string {
  return MODEL_LANGUAGE_LABELS[code] ?? code
}

function toRepositoryLanguage(code: string, percent: number | null): RepositoryLanguage {
  return { code, name: languageLabel(code), percent }
}

// 从仓库概览的 languages 中挑主导语言：按 percent 从高到低，其次 bytes，再按传入顺序；
// 不认识的名称忽略；纯字符串数组按顺序取第一个已知语言。
/**
 * 从仓库概览的 languages 中取主导语言：只认已知代码映射并按 percent 最高选取，
 * 不认识的名称忽略；纯字符串数组按传入顺序取第一个已知语言。
 */
export function dominantRepositoryLanguage(input: RepositoryLanguagesInput): RepositoryLanguage | null {
  if (!Array.isArray(input)) return null
  const candidates: Array<{ code: string; percent: number | null; bytes: number | null; index: number }> = []
  input.forEach((entry, index) => {
    if (typeof entry === 'string') {
      const code = normalizeLanguageCode(entry)
      if (code) candidates.push({ code, percent: null, bytes: null, index })
      return
    }
    if (!entry) return
    const code = normalizeLanguageCode(entry.code ?? entry.name)
    if (!code) return
    const percent = typeof entry.percent === 'number' && Number.isFinite(entry.percent) ? entry.percent : null
    const bytes = typeof entry.bytes === 'number' && Number.isFinite(entry.bytes) ? entry.bytes : null
    candidates.push({ code, percent, bytes, index })
  })
  if (!candidates.length) return null
  const best = [...candidates].sort((a, b) => {
    if (a.percent != null || b.percent != null) {
      const difference = (b.percent ?? -1) - (a.percent ?? -1)
      if (difference) return difference
    }
    if (a.bytes != null || b.bytes != null) {
      const difference = (b.bytes ?? -1) - (a.bytes ?? -1)
      if (difference) return difference
    }
    return a.index - b.index
  })[0]
  return toRepositoryLanguage(best.code, best.percent)
}

function resolveLanguage(input: RecommendationLanguageInput | null | undefined): RepositoryLanguage | null {
  if (!input) return null
  if (Array.isArray(input)) return dominantRepositoryLanguage(input)
  if (typeof input === 'string') return dominantRepositoryLanguage([input])
  const raw = input as RepositoryLanguageEntry
  const code = normalizeLanguageCode(raw.code ?? raw.name)
  if (!code) return null
  const percent = typeof raw.percent === 'number' && Number.isFinite(raw.percent) ? raw.percent : null
  return toRepositoryLanguage(code, percent)
}

export interface ModelCapability {
  tasks: string[]
  hasCommitScore: boolean
  hasLineRanking: boolean
  lineKind: 'line-ranking' | 'line-attention' | null
  /** 例如：提交分 + 行级排序、提交分 + 注意力行排序、仅提交分 */
  summary: string
  explanationKind: string | null
  /** 解释口径中文标签，例如：LIME 词元贡献、CLS 注意力、HAN 行分类分 */
  explanation: string | null
  /** 一行能力文案：`提交分 + 行级排序 · LIME 词元贡献` */
  text: string
}

// 能力摘要只依据模型真实声明的 tasks / explanationKind 生成，不猜测；
// tasks 为空时按旧约定视为“仅提交分”（hasCommitScore 为 true）。
/** 只按真实声明的 tasks / explanationKind 生成能力说明；空 tasks 视为仅提交分。 */
export function modelCapability(model: Pick<ModelChoice, 'modelInterface'>): ModelCapability {
  const tasks = model.modelInterface?.tasks ?? []
  const hasCommitScore = tasks.length === 0 ? true : tasks.includes('commit-score')
  const lineKind = tasks.includes('line-ranking')
    ? 'line-ranking'
    : tasks.includes('line-attention')
      ? 'line-attention'
      : null
  const hasLineRanking = lineKind !== null
  const summary = lineKind === 'line-ranking'
    ? (hasCommitScore ? '提交分 + 行级排序' : '行级排序')
    : lineKind === 'line-attention'
      ? (hasCommitScore ? '提交分 + 注意力行排序' : '注意力行排序')
      : hasCommitScore ? '仅提交分' : '未声明任务'
  const explanationKind = model.modelInterface?.explanationKind ?? null
  const explanation = explanationKind ? (MODEL_EXPLANATION_LABELS[explanationKind] ?? explanationKind) : null
  return {
    tasks,
    hasCommitScore,
    hasLineRanking,
    lineKind,
    summary,
    explanationKind,
    explanation,
    text: [summary, explanation].filter(Boolean).join(' · '),
  }
}

// 判断模型是否支持仓库主导语言：模型未声明语言返回 any；仓库语言未知返回 unknown；否则按是否包含比较。
export function modelLanguageMatch(
  model: Pick<ModelChoice, 'modelInterface'>,
  language: RepositoryLanguage | null,
): LanguageMatch {
  const languages = model.modelInterface?.languages
  if (!languages || languages.length === 0) return 'any'
  if (!language) return 'unknown'
  return languages.includes(language.code) ? 'match' : 'mismatch'
}

export function modelLanguageSummary(model: Pick<ModelChoice, 'modelInterface'>): string {
  const languages = model.modelInterface?.languages
  return languages?.length ? `支持语言：${modelLanguageText(languages)}` : '语言无关'
}

/** 当前所选模型的一行摘要：支持语言 + 能力 + 解释口径。 */
export function modelSummaryText(model: Pick<ModelChoice, 'modelInterface'>): string {
  return `${modelLanguageSummary(model)} · ${modelCapability(model).text}`
}

/** 选项里的能力补充；旧响应没有 interface 时不追加，避免猜测。 */
export function modelOptionNote(model: Pick<ModelChoice, 'modelInterface'>): string | null {
  return model.modelInterface ? modelCapability(model).text : null
}

// 任务可用性：先要求模型已就绪且启用，再按任务类型检查能力开关。
export function modelAvailableForTask(model: ModelChoice, task: RecommendationTask): boolean {
  if (model.state !== 'ready' || !model.enabled) return false
  if (task === 'pr') return model.prPredictionSupported || model.repositoryPredictionSupported
  if (task === 'branch') return model.repositoryPredictionSupported
  return true
}

export interface ModelRecommendationEntry {
  model: ModelChoice
  capability: ModelCapability
  languageMatch: LanguageMatch
  reason: string | null
}

export interface ModelRecommendation {
  task: RecommendationTask
  language: RepositoryLanguage | null
  recommended: ModelRecommendationEntry[]
  others: ModelRecommendationEntry[]
  incompatible: ModelRecommendationEntry[]
  unavailable: ModelRecommendationEntry[]
}

function declaredLanguageCount(model: ModelChoice): number {
  const languages = model.modelInterface?.languages
  return languages?.length ? languages.length : Number.MAX_SAFE_INTEGER
}

/** PR 任务优先级：提交分+行级排序 > 提交分+注意力行排序 > 仅行级 > 仅提交分。 */
function prTier(capability: ModelCapability): number {
  if (capability.hasLineRanking && capability.hasCommitScore && capability.lineKind === 'line-ranking') return 0
  if (capability.hasLineRanking && capability.hasCommitScore && capability.lineKind === 'line-attention') return 1
  if (capability.hasLineRanking) return 2
  return 3
}

function sortPrEligible(entries: ModelRecommendationEntry[]): ModelRecommendationEntry[] {
  return entries
    .map((entry, index) => ({ entry, index }))
    .sort((a, b) => {
      const tier = prTier(a.entry.capability) - prTier(b.entry.capability)
      if (tier) return tier
      const bothLine = a.entry.capability.hasLineRanking && b.entry.capability.hasLineRanking
      if (bothLine) {
        const specificity = declaredLanguageCount(a.entry.model) - declaredLanguageCount(b.entry.model)
        if (specificity) return specificity
      }
      const preferred = Number(b.entry.model.isDefault) - Number(a.entry.model.isDefault)
      if (preferred) return preferred
      if (!bothLine) {
        const specificity = declaredLanguageCount(a.entry.model) - declaredLanguageCount(b.entry.model)
        if (specificity) return specificity
      }
      return a.index - b.index
    })
    .map(item => item.entry)
}

function sortBranchEligible(entries: ModelRecommendationEntry[]): ModelRecommendationEntry[] {
  return entries
    .map((entry, index) => ({ entry, index }))
    .sort((a, b) => Number(b.entry.model.isDefault) - Number(a.entry.model.isDefault)
      || Number(b.entry.model.mine) - Number(a.entry.model.mine)
      || a.index - b.index)
    .map(item => item.entry)
}

// 主入口：先按任务可用性与语言兼容性分组，再按任务规则排序；
// PR 最多推荐 3 个行级模型（没有行级模型时回退为仅提交分模型），分支/预测优先默认与本人模型，否则最多推荐 2 个。
/**
 * 按任务与仓库主导语言给出推荐模型、其他模型与不兼容/不可用模型。
 * - PR：优先兼容的行级模型（提交分+行级排序 > 注意力行排序），没有行级模型时回退兼容的仅提交分模型。
 * - 分支/预测：默认模型优先，其次是本人模型；没有默认和本人模型时推荐前几个兼容模型。
 * - 仓库语言未知时不隐藏模型，不判定不兼容，只把行级模型排前并按声明展示支持语言。
 */
export function recommendModels(
  models: ModelChoice[],
  task: RecommendationTask,
  languageInput?: RecommendationLanguageInput | null,
): ModelRecommendation {
  const language = resolveLanguage(languageInput)
  const entries: ModelRecommendationEntry[] = models.map(model => {
    const capability = modelCapability(model)
    const languageMatch = modelLanguageMatch(model, language)
    return {
      model,
      capability,
      languageMatch,
      reason: languageMatch === 'mismatch' && language ? `不支持当前仓库语言 ${language.name}` : null,
    }
  })
  const available = entries.filter(entry => modelAvailableForTask(entry.model, task))
  const unavailable = entries.filter(entry => !modelAvailableForTask(entry.model, task))
  const compatible = available.filter(entry => entry.languageMatch !== 'mismatch')
  const incompatible = available.filter(entry => entry.languageMatch === 'mismatch')

  let recommended: ModelRecommendationEntry[]
  let sorted: ModelRecommendationEntry[]
  if (task === 'pr') {
    sorted = sortPrEligible(compatible)
    const lineEntries = sorted.filter(entry => entry.capability.hasLineRanking)
    const priority = lineEntries.length ? lineEntries : sorted
    recommended = priority.slice(0, RECOMMENDED_LIMIT)
  } else {
    sorted = sortBranchEligible(compatible)
    const preferred = sorted.filter(entry => entry.model.isDefault || entry.model.mine)
    recommended = preferred.length ? preferred.slice(0, RECOMMENDED_LIMIT) : sorted.slice(0, Math.min(2, sorted.length))
  }
  const recommendedIds = new Set(recommended.map(entry => entry.model.modelId))
  return {
    task,
    language,
    recommended,
    others: sorted.filter(entry => !recommendedIds.has(entry.model.modelId)),
    incompatible,
    unavailable,
  }
}

export interface PrInitialModelSelection {
  modelId: string
  notice: string | null
  replaced: boolean
}

// 初始选择策略（见上方文件头）：无原模型时选最优推荐；原模型不在目录 / 不可用时原样保留交给页面提示；
// 原模型语言不兼容，或仅支持提交分而推荐里有行级模型时，才改用推荐模型并返回一行替换说明。
/**
 * 批量/自动 PR 分析的初始模型选择：
 * - 原模型不可用或不在目录时保留并交给原不可用提示，不静默替换；
 * - 原模型与仓库主导语言不兼容，或仅支持提交分而仓库存在行级推荐时，改用最优推荐并给出一行说明；
 * - 其余情况保留用户上次的模型，无原模型时选最优推荐。
 */
export function selectInitialPrModel(input: {
  models: ModelChoice[]
  language?: RecommendationLanguageInput | null
  requestedModelId?: string | null
}): PrInitialModelSelection {
  const { models, requestedModelId } = input
  const recommendation = recommendModels(models, 'pr', input.language)
  const language = recommendation.language
  const top = recommendation.recommended[0]?.model ?? null
  if (!requestedModelId) return { modelId: top?.modelId ?? '', notice: null, replaced: false }
  const requested = models.find(model => model.modelId === requestedModelId)
  if (!requested) return { modelId: requestedModelId, notice: null, replaced: false }
  if (!modelAvailableForTask(requested, 'pr')) return { modelId: requested.modelId, notice: null, replaced: false }
  const fit = modelLanguageMatch(requested, language)
  if (fit === 'mismatch') {
    if (top && top.modelId !== requested.modelId && language) {
      return {
        modelId: top.modelId,
        notice: `原批次模型「${requested.name}」不支持当前仓库语言 ${language.name}，已推荐「${top.name}」`,
        replaced: true,
      }
    }
    return { modelId: requested.modelId, notice: null, replaced: false }
  }
  if (top && top.modelId !== requested.modelId
    && !modelCapability(requested).hasLineRanking && modelCapability(top).hasLineRanking) {
    return {
      modelId: top.modelId,
      notice: `原批次模型「${requested.name}」仅提供提交分，已推荐「${top.name}」`,
      replaced: true,
    }
  }
  return { modelId: requested.modelId, notice: null, replaced: false }
}

/** 缺陷预测页轻量排序：默认模型优先，其次本人模型，其余保持原顺序。 */
export function orderPredictionModels<T extends { isDefault: boolean; mine?: boolean }>(models: T[]): T[] {
  return models
    .map((model, index) => ({ model, index }))
    .sort((a, b) => Number(b.model.isDefault) - Number(a.model.isDefault)
      || Number(Boolean(b.model.mine)) - Number(Boolean(a.model.mine))
      || a.index - b.index)
    .map(item => item.model)
}
