// 本文件负责“模型”这一环节：列出本地真实可用的提交模型、严格校验后端输出、
// 生成推荐列表与分组，并把 modelId 交回给 extension.ts 保存或传给分析命令。
// 调用链：extension.ts 的 chooseModel()/selectModel() -> listCommitModels()
//   -> 子进程 `python -m jit_baseline.cli pr-check-models --database ... --artifact-root ... --json`
//   -> parseModelListOutput() 严格解析 -> recommendedModels()/groupModels() -> QuickPick 选项。
// 设计要点：
//   - 模型来自目录库和产物目录，扩展只展示真实 modelId/runId，绝不编造或静默替换模型；
//   - 解析时格式、重复 ID、默认标记、字段类型不合法都会抛中文错误；
//   - 每个模型附带 capability（是否行级排序/注意力/LIME）和 languages，供界面标注能力边界。
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

// 把 execFile 回调式 API 转成 Promise，方便 async/await 处理异步子进程。
const run = promisify(execFile)

// CommitModel 是 CLI 返回的单个模型条目（已通过校验）。
// modelId 是目录库中的唯一主键；name 是展示名；method 是训练方法标识（如 logistic-regression-l2-v1）；
// featureSchema 是特征版本（如 kamei14-git-v2）；isDefault 表示目录库默认模型；
// runId 标识某一次训练运行；capability/languages 描述行级能力与支持语言（可选）。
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

// CommitModelOptions 调用模型列表 CLI 所需的参数：后端 cwd、解释器及其参数、目录库与产物目录。
export interface CommitModelOptions {
  backend: string
  python: string
  pythonArgs?: string[]
  database: string
  artifactRoot: string
}

// ModelChoice 是 QuickPick 中一个可选模型的展示数据（label/description/detail）及对应模型对象。
export interface ModelChoice {
  label: string
  description: string
  detail: string
  model: CommitModel
}

// RecommendedModelSelection 是“推荐模型”视图的数据：
// models 为去重后的推荐项；current 为当前已保存的模型（若在列表内）；currentUnavailable 表示
// 当前保存的模型 ID 不在本地兼容列表中（界面只提示，不会自动替换）；total 是完整模型总数。
export interface RecommendedModelSelection {
  models: CommitModel[]
  current: CommitModel | null
  currentUnavailable: boolean
  total: number
}

// ModelGroup 是“全部模型”视图中的一个分组：同名、同方法、同 schema、同语言列表的训练运行归为一组。
export interface ModelGroup {
  key: string
  label: string
  method: string | null
  featureSchema: string
  models: CommitModel[]
}

// fail 统一抛出带中文说明的 Error；返回类型 never 表示调用后不会继续执行。
function fail(message: string): never {
  throw new Error(message)
}

// record 校验值是非空且非数组的普通对象，否则抛出“<字段> 不是对象”。
function record(value: unknown, field: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    fail(`${field} 不是对象`)
  }
  return value as Record<string, unknown>
}

// text 校验字段是非空字符串并去除首尾空白；不合法时抛“<字段> 无效”。
function text(value: unknown, field: string): string {
  if (typeof value !== 'string' || !value.trim()) fail(`${field} 无效`)
  return value.trim()
}

// nullableText 允许字段缺失或为 null，否则按 text() 校验并返回字符串或 null。
function nullableText(value: unknown, field: string): string | null {
  if (value == null) return null
  return text(value, field)
}

// parseModelList 严格解析 CLI 输出的模型列表 JSON 对象：
// - 根对象 format 必须是 'jit-pr-check-models-v1'，防止把别的 JSON 当成模型列表；
// - models 必须是数组；每个元素必须是对象，modelId/name/featureSchema/runId 非空；
// - modelId 不允许重复；isDefault 必须是布尔值（不信任伪造的默认状态）。
// 解析失败直接 throw，由 chooseModel() 捕获并回退到手动输入或给出提示。
/** 严格解析 CLI 模型列表；空模型、重复 ID 或伪造默认状态都拒绝。 */
export function parseModelList(raw: unknown): CommitModel[] {
  const root = record(raw, '模型列表')
  if (root.format !== 'jit-pr-check-models-v1') fail('不是受支持的 JIT 模型列表')
  if (!Array.isArray(root.models)) fail('模型列表字段无效')
  // seen 用来检测重复 modelId，保证每个条目身份唯一。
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
      // capability 可选：字符串且非空时保留，否则为 undefined。
      capability: typeof value.capability === 'string' && value.capability.trim() ? value.capability.trim() : undefined,
      // languages 可选：只保留非空字符串项；不是数组时为 undefined。
      languages: Array.isArray(value.languages)
        ? value.languages.filter((language): language is string => typeof language === 'string' && language.trim() !== '')
        : undefined,
    }
  })
}

// parseModelListOutput 解析 CLI 的 stdout 文本：先 JSON.parse（失败说明输出不是 JSON），
// 再交给 parseModelList 做结构校验。解析失败统一抛错误。
export function parseModelListOutput(output: string): CommitModel[] {
  let raw: unknown
  try {
    raw = JSON.parse(output)
  } catch {
    fail('模型列表不是有效 JSON')
  }
  return parseModelList(raw)
}

// 把后端返回的 capability 英文标识翻译成中文展示；未知能力原样显示。
const CAPABILITY_LABELS: Record<string, string> = {
  'commit-score+line-ranking': '提交分 + 行级排序',
  'commit-score+attention': '提交分 + 注意力行排序',
  'commit-score+lime-line-evidence': '提交分 + LIME 行级证据',
  'commit-score': '仅提交分',
}

// capabilityLabel 返回能力中文标签；未提供能力时返回空字符串（界面不显示该段）。
function capabilityLabel(capability: string | undefined): string {
  if (!capability) return ''
  return CAPABILITY_LABELS[capability] ?? capability
}

// languagesLabel 把支持语言数组拼成“JavaScript、TypeScript”形式；为空返回空字符串。
function languagesLabel(languages: string[] | undefined): string {
  if (!languages?.length) return ''
  return languages.join('、')
}

// modelChoices 把 CommitModel 转成 QuickPick 选项文本：
// label 标出“默认”“当前”，description 显示方法/schema/能力/语言，detail 显示完整 modelId 与短 runId。
// 这里只构造展示数据，不改变模型身份。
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

// schemaVersion 从 featureSchema 末尾提取版本号（例如 kamei14-git-v2 -> 2）；没有数字时返回 0。
function schemaVersion(schema: string): number {
  const match = /(\d+)\s*$/.exec(schema)
  return match ? Number(match[1]) : 0
}

// isCalibrated 根据模型名判断是否为“校准”版本（名字含“校准”或 calibrated）。
function isCalibrated(model: CommitModel): boolean {
  return /校准|calibrat/i.test(model.name)
}

// familyKey 生成“方法族”键：优先用 method；method 缺失时退化为按模型名分组。
// 推荐列表每个方法族只保留一个代表，避免同名多训练运行铺满一屏。
function familyKey(model: CommitModel): string {
  return model.method ?? `name:${model.name}`
}

// compareRepresentatives 决定同一方法族里哪个模型作为代表：
// 依次比较：是否默认（默认优先）-> featureSchema 版本新（数字大优先）-> 非校准优先（校准靠后）
// -> 名字更短优先 -> 列表中原始顺序靠前优先。返回负数表示 left 排在前面。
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

// recommendedModels 构造“推荐模型”列表（仅展示层收口，不修改配置）：
// 先加入当前已保存的模型（若存在），再加入所有 isDefault 模型，
// 最后对尚未覆盖的方法族各选一个代表（compareRepresentatives）。
// currentUnavailable 为 true 表示配置里的 modelId 已不在本地兼容列表中，界面会提示但不会自动替换。
/**
 * 推荐模型只收口展示层：默认模型、当前模型优先，其余按方法族各取一个代表。
 * 返回的每一项都保留真实 modelId/runId；不会替换已保存配置。
 */
export function recommendedModels(models: CommitModel[], currentId = ''): RecommendedModelSelection {
  // 找到当前配置的模型对象；列表里没有时为 null。
  const current = models.find(model => model.modelId === currentId) ?? null
  const selected: CommitModel[] = []
  // seen 按 modelId 去重；covered 按方法族去重，记录已放进推荐列表的方法族。
  const seen = new Set<string>()
  const covered = new Set<string>()
  // add 把模型加入推荐列表，并标记其所属方法族已被覆盖。
  const add = (model: CommitModel): void => {
    if (seen.has(model.modelId)) return
    seen.add(model.modelId)
    selected.push(model)
    covered.add(familyKey(model))
  }
  // 优先放入当前模型，保证用户当前选择始终可见。
  if (current) add(current)
  // 其次放入所有默认模型。
  for (const model of models) {
    if (model.isDefault) add(model)
  }
  // 按方法族分组，保存每个模型的原始索引作为最终排序兜底。
  const families = new Map<string, { model: CommitModel; index: number }[]>()
  models.forEach((model, index) => {
    const key = familyKey(model)
    const entries = families.get(key) ?? []
    entries.push({ model, index })
    families.set(key, entries)
  })
  // 对尚未覆盖的方法族，选出最优代表加入推荐列表。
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

// groupModels 把完整模型列表按“名称 + 方法 + schema + 支持语言”分组，
// 避免同名不同训练运行铺满一屏；每组内部按 默认 -> 当前 -> 原始顺序 排序。
/** 完整列表按 名称+方法+schema 分组，避免同名不同 run 铺满一屏。 */
export function groupModels(models: CommitModel[], currentId = ''): ModelGroup[] {
  const groups = new Map<string, ModelGroup>()
  const order = new Map<string, number>()
  models.forEach((model, index) => {
    // 记录每个 modelId 在原始列表中的顺序，用于组内稳定排序。
    order.set(model.modelId, index)
    // key 用 \u0000 拼接各字段，避免字段内容含分隔符时误合并不同组。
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

// listCommitModels 异步运行后端模型列表命令并解析结果：
// 参数通过 execFile 数组传入，不经过 shell；cwd 设为 backend；
// timeout 30 秒、maxBuffer 4 MiB、强制 UTF-8 环境变量；失败时 reject，由调用方处理。
export async function listCommitModels(options: CommitModelOptions): Promise<CommitModel[]> {
  const args = [
    ...(options.pythonArgs ?? []),
    '-m', 'jit_baseline.cli', 'pr-check-models',
    '--database', options.database,
    '--artifact-root', options.artifactRoot,
    '--json',
  ]
  // 等待子进程结束并读取 stdout（JSON 文本），随后做严格解析。
  const { stdout } = await run(options.python, args, {
    cwd: options.backend,
    windowsHide: true,
    timeout: 30_000,
    maxBuffer: 4 * 1024 * 1024,
    env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
  })
  return parseModelListOutput(stdout)
}
