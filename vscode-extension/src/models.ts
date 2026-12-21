import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

const run = promisify(execFile)

export interface CommitModel {
  modelId: string
  name: string
  method: string | null
  featureSchema: string
  isDefault: boolean
  runId: string
  capability?: string
  languages?: string[]
}

export interface CommitModelOptions {
  backend: string
  python: string
  pythonArgs?: string[]
  database: string
  artifactRoot: string
}

export interface ModelChoice {
  label: string
  description: string
  detail: string
  model: CommitModel
}

export interface RecommendedModelSelection {
  models: CommitModel[]
  current: CommitModel | null
  currentUnavailable: boolean
  total: number
}

export interface ModelGroup {
  key: string
  label: string
  method: string | null
  featureSchema: string
  models: CommitModel[]
}

function fail(message: string): never {
  throw new Error(message)
}

function record(value: unknown, field: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    fail(`${field} 不是对象`)
  }
  return value as Record<string, unknown>
}

function text(value: unknown, field: string): string {
  if (typeof value !== 'string' || !value.trim()) fail(`${field} 无效`)
  return value.trim()
}

function nullableText(value: unknown, field: string): string | null {
  if (value == null) return null
  return text(value, field)
}

/** 严格解析 CLI 模型列表；空模型、重复 ID 或伪造默认状态都拒绝。 */
export function parseModelList(raw: unknown): CommitModel[] {
  const root = record(raw, '模型列表')
  if (root.format !== 'jit-pr-check-models-v1') fail('不是受支持的 JIT 模型列表')
  if (!Array.isArray(root.models)) fail('模型列表字段无效')
  const seen = new Set<string>()
  return root.models.map((item, index) => {
    const value = record(item, `models[${index}]`)
    const modelId = text(value.modelId, `models[${index}].modelId`)
    if (seen.has(modelId)) fail(`模型 ID 重复：${modelId}`)
    seen.add(modelId)
    if (typeof value.isDefault !== 'boolean') fail(`模型 ${modelId} 的默认状态无效`)
    return {
      modelId,
      name: text(value.name, `models[${index}].name`),
      method: nullableText(value.method, `models[${index}].method`),
      featureSchema: text(value.featureSchema, `models[${index}].featureSchema`),
      isDefault: value.isDefault,
      runId: text(value.runId, `models[${index}].runId`),
      capability: typeof value.capability === 'string' && value.capability.trim() ? value.capability.trim() : undefined,
      languages: Array.isArray(value.languages)
        ? value.languages.filter((language): language is string => typeof language === 'string' && language.trim() !== '')
        : undefined,
    }
  })
}

export function parseModelListOutput(output: string): CommitModel[] {
  let raw: unknown
  try {
    raw = JSON.parse(output)
  } catch {
    fail('模型列表不是有效 JSON')
  }
  return parseModelList(raw)
}

const CAPABILITY_LABELS: Record<string, string> = {
  'commit-score+line-ranking': '提交分 + 行级排序',
  'commit-score+attention': '提交分 + 注意力行排序',
  'commit-score+lime-line-evidence': '提交分 + LIME 行级证据',
  'commit-score': '仅提交分',
}

function capabilityLabel(capability: string | undefined): string {
  if (!capability) return ''
  return CAPABILITY_LABELS[capability] ?? capability
}

function languagesLabel(languages: string[] | undefined): string {
  if (!languages?.length) return ''
  return languages.join('、')
}

export function modelChoices(models: CommitModel[], currentId = ''): ModelChoice[] {
  return models.map(model => ({
    label: `${model.name}${model.isDefault ? ' · 默认' : ''}${model.modelId === currentId ? ' · 当前' : ''}`,
    description: `${model.method ?? '方法未提供'} · ${model.featureSchema}`
      + `${capabilityLabel(model.capability) ? ` · ${capabilityLabel(model.capability)}` : ''}`
      + `${languagesLabel(model.languages) ? ` · ${languagesLabel(model.languages)}` : ''}`,
    detail: `modelId ${model.modelId} · run ${model.runId.slice(0, 12)}`,
    model,
  }))
}

function schemaVersion(schema: string): number {
  const match = /(\d+)\s*$/.exec(schema)
  return match ? Number(match[1]) : 0
}

function isCalibrated(model: CommitModel): boolean {
  return /校准|calibrat/i.test(model.name)
}

function familyKey(model: CommitModel): string {
  return model.method ?? `name:${model.name}`
}

function compareRepresentatives(left: { model: CommitModel; index: number },
                                 right: { model: CommitModel; index: number }): number {
  if (left.model.isDefault !== right.model.isDefault) return left.model.isDefault ? -1 : 1
  const schemaDiff = schemaVersion(right.model.featureSchema) - schemaVersion(left.model.featureSchema)
  if (schemaDiff !== 0) return schemaDiff
  const calibrationDiff = Number(isCalibrated(left.model)) - Number(isCalibrated(right.model))
  if (calibrationDiff !== 0) return calibrationDiff
  const lengthDiff = left.model.name.length - right.model.name.length
  if (lengthDiff !== 0) return lengthDiff
  return left.index - right.index
}

/**
 * 推荐模型只收口展示层：默认模型、当前模型优先，其余按方法族各取一个代表。
 * 返回的每一项都保留真实 modelId/runId；不会替换已保存配置。
 */
export function recommendedModels(models: CommitModel[], currentId = ''): RecommendedModelSelection {
  const current = models.find(model => model.modelId === currentId) ?? null
  const selected: CommitModel[] = []
  const seen = new Set<string>()
  const covered = new Set<string>()
  const add = (model: CommitModel): void => {
    if (seen.has(model.modelId)) return
    seen.add(model.modelId)
    selected.push(model)
    covered.add(familyKey(model))
  }
  if (current) add(current)
  for (const model of models) {
    if (model.isDefault) add(model)
  }
  const families = new Map<string, { model: CommitModel; index: number }[]>()
  models.forEach((model, index) => {
    const key = familyKey(model)
    const entries = families.get(key) ?? []
    entries.push({ model, index })
    families.set(key, entries)
  })
  for (const [key, entries] of families) {
    if (covered.has(key)) continue
    const best = [...entries].sort(compareRepresentatives)[0]
    add(best.model)
  }
  return {
    models: selected,
    current,
    currentUnavailable: Boolean(currentId) && current === null,
    total: models.length,
  }
}

/** 完整列表按 名称+方法+schema 分组，避免同名不同 run 铺满一屏。 */
export function groupModels(models: CommitModel[], currentId = ''): ModelGroup[] {
  const groups = new Map<string, ModelGroup>()
  const order = new Map<string, number>()
  models.forEach((model, index) => {
    order.set(model.modelId, index)
    const key = `${model.name}\u0000${model.method ?? ''}\u0000${model.featureSchema}\u0000${languagesLabel(model.languages)}`
    let group = groups.get(key)
    if (!group) {
      group = {
        key,
        label: `${model.name} · ${model.method ?? '方法未提供'} · ${model.featureSchema}${capabilityLabel(model.capability) ? ` · ${capabilityLabel(model.capability)}` : ''}${languagesLabel(model.languages) ? ` · ${languagesLabel(model.languages)}` : ''}`,
        method: model.method,
        featureSchema: model.featureSchema,
        models: [],
      }
      groups.set(key, group)
    }
    group.models.push(model)
  })
  return [...groups.values()].map(group => ({
    ...group,
    models: [...group.models].sort((left, right) => {
      if (left.isDefault !== right.isDefault) return left.isDefault ? -1 : 1
      const leftCurrent = left.modelId === currentId
      const rightCurrent = right.modelId === currentId
      if (leftCurrent !== rightCurrent) return leftCurrent ? -1 : 1
      return (order.get(left.modelId) ?? 0) - (order.get(right.modelId) ?? 0)
    }),
  }))
}

export async function listCommitModels(options: CommitModelOptions): Promise<CommitModel[]> {
  const args = [
    ...(options.pythonArgs ?? []),
    '-m', 'jit_baseline.cli', 'pr-check-models',
    '--database', options.database,
    '--artifact-root', options.artifactRoot,
    '--json',
  ]
  const { stdout } = await run(options.python, args, {
    cwd: options.backend,
    windowsHide: true,
    timeout: 30_000,
    maxBuffer: 4 * 1024 * 1024,
    env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
  })
  return parseModelListOutput(stdout)
}
