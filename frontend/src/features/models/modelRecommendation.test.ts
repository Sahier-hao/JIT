import { describe, expect, it } from 'vitest'
import type { ModelChoice } from '@/features/models/modelClient'
import {
  dominantRepositoryLanguage,
  modelCapability,
  modelLanguageMatch,
  modelSummaryText,
  orderPredictionModels,
  recommendModels,
  selectInitialPrModel,
} from '@/features/models/modelRecommendation'

type InterfaceValue = Partial<NonNullable<ModelChoice['modelInterface']>>

function model(
  modelId: string,
  name: string,
  modelInterface: InterfaceValue | null,
  overrides: Partial<ModelChoice> = {},
): ModelChoice {
  return {
    modelId,
    name,
    method: 'method-v1',
    state: 'ready',
    enabled: true,
    isDefault: false,
    mine: false,
    shared: false,
    research: false,
    repositoryPredictionSupported: true,
    prPredictionSupported: true,
    lifecycleState: 'trial',
    lifecycleLabel: '试用',
    calibration: null,
    usage: { kind: 'admin-preinstalled', label: '管理员预装', trainable: false, reason: null },
    modelInterface: modelInterface ? {
      input: 'pinned-git-commit',
      languages: null,
      tasks: [],
      explanationKind: null,
      ...modelInterface,
    } : null,
    ...overrides,
  }
}

const MULTI_SIX = ['c', 'cpp', 'go', 'javascript', 'python', 'typescript']
const MULTI_SEVEN = [...MULTI_SIX, 'java']

const jitlineJava = model('jitline-java', 'JITLine · Java 试用', {
  languages: ['java'], tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution',
}, { research: true })
const jitlineMulti = model('jitline-multi', 'JITLine · 多语言试用', {
  languages: MULTI_SIX, tasks: ['commit-score', 'line-ranking'], explanationKind: 'lime-token-contribution',
}, { research: true })
const jitSmart = model('jitsmart', 'JIT-Smart · 跨语言试用', {
  languages: MULTI_SEVEN, tasks: ['commit-score', 'line-ranking'], explanationKind: 'line-classifier-score',
}, { research: true })
const jitFine = model('jitfine', 'JIT-Fine · 跨语言试用', {
  languages: MULTI_SEVEN, tasks: ['commit-score', 'line-attention'], explanationKind: 'cls-attention',
}, { research: true })
const deepjit = model('deepjit', 'DeepJIT · 跨语言试用', {
  languages: MULTI_SEVEN, tasks: ['commit-score'], explanationKind: 'commit-message',
}, { research: true })
const tableDefault = model('table-default', '逻辑回归 · 六字段', {
  input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1',
}, {
  isDefault: true, shared: true,
  usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
  lifecycleState: 'released', lifecycleLabel: '已发布',
})
const tableOther = model('table-other', '决策树 · 六字段', {
  input: 'commit-features', languages: null, tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1',
}, {
  shared: true,
  usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
  lifecycleState: 'released', lifecycleLabel: '已发布',
})

const ALL_MODELS = [jitlineJava, jitlineMulti, jitSmart, jitFine, deepjit, tableDefault, tableOther]

describe('dominantRepositoryLanguage', () => {
  it('maps known GitHub language names and picks the highest percent', () => {
    expect(dominantRepositoryLanguage([
      { name: 'Java', bytes: 974, percent: 97.4 },
      { name: 'JavaScript', bytes: 26, percent: 2.6 },
    ])).toEqual({ code: 'java', name: 'Java', percent: 97.4 })
    expect(dominantRepositoryLanguage([{ name: 'C++', percent: 60 }, { name: 'Go', percent: 40 }])).toMatchObject({ code: 'cpp', name: 'C++' })
    for (const [name, code] of [
      ['JavaScript', 'javascript'], ['TypeScript', 'typescript'], ['Python', 'python'],
      ['C', 'c'], ['Go', 'go'],
    ] as const) {
      expect(dominantRepositoryLanguage([{ name, percent: 100 }])?.code).toBe(code)
    }
  })

  it('ignores unknown language names and accepts code arrays', () => {
    expect(dominantRepositoryLanguage([
      { name: 'Jupyter Notebook', percent: 80 },
      { name: 'Python', percent: 20 },
    ])).toMatchObject({ code: 'python', name: 'Python' })
    expect(dominantRepositoryLanguage(['Kotlin', 'TypeScript'])).toMatchObject({ code: 'typescript', name: 'TypeScript' })
    expect(dominantRepositoryLanguage(['Kotlin'])).toBeNull()
    expect(dominantRepositoryLanguage(null)).toBeNull()
    expect(dominantRepositoryLanguage([])).toBeNull()
  })
})

describe('PR recommendation', () => {
  it('recommends Java JITLine first for a Java-dominant repository and excludes multi-language JITLine', () => {
    const result = recommendModels(ALL_MODELS, 'pr', [
      { name: 'Java', percent: 97.4 }, { name: 'JavaScript', percent: 2.4 },
    ])
    expect(result.language).toMatchObject({ code: 'java', name: 'Java' })
    expect(result.recommended.map(entry => entry.model.modelId)).toEqual(['jitline-java', 'jitsmart', 'jitfine'])
    expect(result.recommended.map(entry => entry.model.name)).toEqual(['JITLine · Java 试用', 'JIT-Smart · 跨语言试用', 'JIT-Fine · 跨语言试用'])
    expect(result.incompatible.map(entry => entry.model.modelId)).toEqual(['jitline-multi'])
    expect(result.incompatible[0].reason).toBe('不支持当前仓库语言 Java')
    expect(result.others.map(entry => entry.model.modelId)).toEqual(['table-default', 'deepjit', 'table-other'])
    expect(result.recommended.some(entry => entry.model.modelId === 'jitline-multi')).toBe(false)
  })

  it('recommends multi-language JITLine first for JavaScript and Python repositories', () => {
    for (const language of [
      [{ name: 'JavaScript', percent: 88 }, { name: 'Java', percent: 12 }],
      [{ name: 'Python', percent: 91 }],
    ]) {
      const result = recommendModels(ALL_MODELS, 'pr', language)
      expect(result.recommended.map(entry => entry.model.modelId)).toEqual(['jitline-multi', 'jitsmart', 'jitfine'])
      expect(result.incompatible.map(entry => entry.model.modelId)).toEqual(['jitline-java'])
      expect(result.incompatible[0].reason).toMatch(/^不支持当前仓库语言 (JavaScript|Python)$/)
    }
  })

  it('falls back to compatible commit-only models when no line-level model is compatible', () => {
    const models = [tableDefault, tableOther, jitlineMulti]
    const result = recommendModels(models, 'pr', [{ name: 'Java', percent: 100 }])
    expect(result.recommended.map(entry => entry.model.modelId)).toEqual(['table-default', 'table-other'])
    expect(result.incompatible.map(entry => entry.model.modelId)).toEqual(['jitline-multi'])
    expect(result.recommended[0].capability.text).toBe('仅提交分 · 遮挡式特征归因')
  })

  it('keeps line-level models first and language labels explicit when the repository language is unknown', () => {
    const result = recommendModels(ALL_MODELS, 'pr', null)
    expect(result.language).toBeNull()
    expect(result.incompatible).toEqual([])
    expect(result.recommended.every(entry => entry.capability.hasLineRanking)).toBe(true)
    expect(result.recommended[0].model.modelId).toBe('jitline-java')
    expect(result.others.map(entry => entry.model.modelId)).toEqual(expect.arrayContaining(['deepjit', 'table-default', 'table-other']))
    expect(modelSummaryText(jitlineJava)).toBe('支持语言：Java · 提交分 + 行级排序 · LIME 词元贡献')
    expect(modelSummaryText(tableDefault)).toBe('语言无关 · 仅提交分 · 遮挡式特征归因')
  })

  it('treats models without declared languages as language-independent commit-only models', () => {
    const result = recommendModels([tableDefault, tableOther], 'pr', [{ name: 'Java', percent: 100 }])
    expect(result.incompatible).toEqual([])
    expect(result.recommended.map(entry => entry.model.modelId)).toEqual(['table-default', 'table-other'])
    expect(result.recommended.every(entry => entry.languageMatch === 'any')).toBe(true)
    expect(result.recommended.every(entry => !entry.capability.hasLineRanking)).toBe(true)
  })
})

describe('model capability copy', () => {
  it('builds task and explanation copy from declared fields', () => {
    expect(modelCapability(jitlineJava)).toMatchObject({
      summary: '提交分 + 行级排序', explanation: 'LIME 词元贡献', text: '提交分 + 行级排序 · LIME 词元贡献',
    })
    expect(modelCapability(jitSmart).text).toBe('提交分 + 行级排序 · HAN 行分类分')
    expect(modelCapability(jitFine)).toMatchObject({
      summary: '提交分 + 注意力行排序', explanation: 'CLS 注意力', text: '提交分 + 注意力行排序 · CLS 注意力',
    })
    expect(modelCapability(deepjit).text).toBe('仅提交分 · 无行级解释')
    expect(modelCapability(tableDefault).text).toBe('仅提交分 · 遮挡式特征归因')
    expect(modelCapability(model('legacy', '旧模型', null))).toMatchObject({
      summary: '仅提交分', explanation: null, text: '仅提交分', hasLineRanking: false,
    })
  })
})

describe('model language matching', () => {
  it('distinguishes match, mismatch, unknown and language-independent models', () => {
    const java = { code: 'java', name: 'Java', percent: 100 }
    expect(modelLanguageMatch(jitlineJava, java)).toBe('match')
    expect(modelLanguageMatch(jitlineMulti, java)).toBe('mismatch')
    expect(modelLanguageMatch(jitlineMulti, null)).toBe('unknown')
    expect(modelLanguageMatch(tableDefault, java)).toBe('any')
  })
})

describe('selectInitialPrModel', () => {
  const java = [{ name: 'Java', percent: 100 }]

  it('replaces an incompatible previous batch model with the Java recommendation and explains why', () => {
    expect(selectInitialPrModel({ models: ALL_MODELS, language: java, requestedModelId: 'jitline-multi' })).toEqual({
      modelId: 'jitline-java',
      notice: '原批次模型「JITLine · 多语言试用」不支持当前仓库语言 Java，已推荐「JITLine · Java 试用」',
      replaced: true,
    })
  })

  it('replaces a commit-only previous model when a line-level recommendation exists', () => {
    const selection = selectInitialPrModel({ models: ALL_MODELS, language: java, requestedModelId: 'table-default' })
    expect(selection.modelId).toBe('jitline-java')
    expect(selection.notice).toContain('仅提供提交分')
    expect(selection.notice).toContain('已推荐「JITLine · Java 试用」')
  })

  it('keeps a compatible line-level previous model, disabled models and unknown-language choices', () => {
    expect(selectInitialPrModel({ models: ALL_MODELS, language: java, requestedModelId: 'jitline-java' }))
      .toEqual({ modelId: 'jitline-java', notice: null, replaced: false })
    const disabled = model('disabled', '停用模型', null, { enabled: false })
    expect(selectInitialPrModel({ models: [...ALL_MODELS, disabled], language: java, requestedModelId: 'disabled' }))
      .toEqual({ modelId: 'disabled', notice: null, replaced: false })
    expect(selectInitialPrModel({ models: ALL_MODELS, language: null, requestedModelId: 'jitline-multi' }))
      .toEqual({ modelId: 'jitline-multi', notice: null, replaced: false })
  })

  it('defaults to the top recommendation when there is no previous model', () => {
    expect(selectInitialPrModel({ models: ALL_MODELS, language: java }))
      .toEqual({ modelId: 'jitline-java', notice: null, replaced: false })
    expect(selectInitialPrModel({ models: ALL_MODELS, language: [{ name: 'Python', percent: 100 }] }))
      .toEqual({ modelId: 'jitline-multi', notice: null, replaced: false })
  })
})

describe('branch and prediction ordering', () => {
  it('prefers the default model then the user own models for branch analysis', () => {
    const mine = model('mine', '我的模型', {
      input: 'commit-features', tasks: ['commit-score'], explanationKind: 'occlusion-mean-v1',
    }, {
      mine: true, lifecycleState: 'released', lifecycleLabel: '已发布',
      usage: { kind: 'trainable', label: '可训练', trainable: true, reason: null },
    })
    const result = recommendModels([tableOther, mine, tableDefault], 'branch', null)
    expect(result.recommended.map(entry => entry.model.modelId)).toEqual(['table-default', 'mine'])
    expect(result.others.map(entry => entry.model.modelId)).toEqual(['table-other'])
  })

  it('orders default prediction models first without dropping others', () => {
    const models = [
      { modelId: 'a', name: 'A', isDefault: false, mine: true, shared: false },
      { modelId: 'b', name: 'B', isDefault: false, mine: false, shared: true },
      { modelId: 'c', name: 'C', isDefault: true, mine: false, shared: true },
    ]
    expect(orderPredictionModels(models).map(item => item.modelId)).toEqual(['c', 'a', 'b'])
  })
})
