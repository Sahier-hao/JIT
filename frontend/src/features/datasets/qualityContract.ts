// 数据质量报告与清洗配方（CurationRecipe）的接口契约，以及清洗配方在 URL 中的编解码工具。
// 在链路里的位置：
//   “我的数据”展示质量报告（维度 / 检查项 / 状态）→ 报告里的检查项附带 cleaningRules →
//   MyDataPage 用 encodeCurationRecipe 把规则编码进地址栏 → CurationPage 用 decodeCurationRecipe 还原并预填清洗步骤。
// 输入：后端质量报告 JSON、CurationRecipe 对象；输出：QualityReport、CurationRecipe（解码失败时为 null）。
// 关键指标与状态（初学者如何读）：
//   - QualityStatus：pass（通过）/ attention（注意）/ problem（问题）/ not_recorded（未记录），
//     是质量检查项按 thresholds（passAt / attentionAt）给出的结论，不是模型训练效果。
//   - QualityCheck 的 hits / total / ratio：命中问题的行数、参与检查的总行数、命中比例；
//     examples 最多保留 10 条问题提交示例，cleaningRules 是针对该问题建议的清洗规则。
//   - QualityDimension.summary：该维度下四种状态的检查项个数。
//   - QualitySource：rawRows / includedRows / evaluatedRows / parseErrors 与来源版本，
//     说明报告是在哪份数据、多少行上计算出来的。
//   - QualityComparison：与来源版本对比的 sourceStatus / status 以及 hits / ratio 的差值，
//     用来判断清洗后问题是否改善（available 为 false 时看 reason）。
// 配方编码：version 为 1 或 2 的 JSON 经 Base64URL 编码进入地址栏；解码失败返回 null，由清洗页回退到默认规则。
import { finiteNumber, record, recordList, text, textList } from '@/lib/apiContract'
import type { CurationRule } from '@/features/datasets/curationContract'

// 质量检查项/维度的四种结论；解析时若出现其它字符串会直接抛错，防止界面按错误状态静默渲染。
export type QualityStatus = 'pass' | 'attention' | 'problem' | 'not_recorded'

export interface QualityReference {
  title: string
  url: string | null
}

export interface QualityExample {
  commitId: string
  detail: string
}

export interface QualityCheck {
  id: string
  dimension: string
  title: string
  description: string
  hits: number | null
  total: number | null
  ratio: number | null
  status: QualityStatus
  thresholds: { passAt: number; attentionAt: number } | null
  examples: QualityExample[]
  references: QualityReference[]
  cleaningRules: CurationRule[] | null
  note: string | null
}

export interface QualityDimension {
  id: string
  title: string
  status: QualityStatus
  summary: Record<QualityStatus, number>
  checks: QualityCheck[]
}

export interface QualityComparisonCheck {
  id: string
  dimension: string
  sourceStatus: QualityStatus | null
  status: QualityStatus
  sourceHits: number | null
  hits: number | null
  deltaHits: number | null
  sourceRatio: number | null
  ratio: number | null
  deltaRatio: number | null
}

export interface QualityComparisonDimension {
  id: string
  title: string
  sourceStatus: QualityStatus | null
  status: QualityStatus
  sourceSummary: Record<string, number> | null
  summary: Record<string, number>
}

export interface QualityComparison {
  available: boolean
  sourceVersion: string | null
  sourceManifestSha256: string | null
  reason: string | null
  checks: QualityComparisonCheck[]
  dimensions: QualityComparisonDimension[]
}

export interface QualitySource {
  kind: string
  schemaName: string
  rawRows: number
  includedRows: number
  evaluatedRows: number
  parseErrors: number
  evidenceSource: string | null
  curationSourceVersion: string | null
}

export interface QualityReport {
  reportId: string
  datasetVersion: string
  manifestSha256: string
  generatedAt: string
  schemaName: string
  source: QualitySource
  dimensions: QualityDimension[]
  checks: QualityCheck[]
  limitations: string[]
  comparison: QualityComparison | null
}

export interface CurationRecipe {
  version: number
  rules: CurationRule[]
}

const STATUSES: QualityStatus[] = ['pass', 'attention', 'problem', 'not_recorded']

function status(value: unknown): QualityStatus {
  const raw = text(value)
  if (!STATUSES.includes(raw as QualityStatus)) {
    throw new Error('质量报告状态无效')
  }
  return raw as QualityStatus
}

function optionalNumber(value: unknown): number | null {
  return value == null ? null : finiteNumber(value)
}

function optionalText(value: unknown): string | null {
  return value == null ? null : text(value)
}

function ruleView(raw: unknown): CurationRule {
  const value = record(raw)
  const optional = (key: string) => value[key] == null ? undefined : finiteNumber(value[key])
  const optionalString = (key: string) => value[key] == null ? undefined : text(value[key])
  return {
    id: text(value.id),
    field: optionalString('field'),
    fields: value.fields == null ? undefined : textList(value.fields),
    value: optional('value'),
    min: optional('min'),
    max: optional('max'),
    lower: optional('lower'),
    upper: optional('upper'),
    start: optionalString('start'),
    end: optionalString('end'),
  }
}

function referenceView(raw: unknown): QualityReference {
  const value = record(raw)
  return { title: text(value.title), url: value.url == null ? null : text(value.url) }
}

function checkView(raw: unknown): QualityCheck {
  const value = record(raw)
  const thresholds = value.thresholds == null ? null : record(value.thresholds)
  return {
    id: text(value.id),
    dimension: text(value.dimension),
    title: text(value.title),
    description: text(value.description),
    hits: optionalNumber(value.hits),
    total: optionalNumber(value.total),
    ratio: optionalNumber(value.ratio),
    status: status(value.status),
    thresholds: thresholds == null ? null : {
      passAt: finiteNumber(thresholds.passAt),
      attentionAt: finiteNumber(thresholds.attentionAt),
    },
    examples: recordList(value.examples ?? []).slice(0, 10).map(item => ({
      commitId: text(item.commitId), detail: text(item.detail),
    })),
    references: recordList(value.references ?? []).map(referenceView),
    cleaningRules: value.cleaningRules == null ? null : recordList(value.cleaningRules).map(ruleView),
    note: optionalText(value.note),
  }
}

function summaryView(raw: unknown): Record<QualityStatus, number> {
  const value = record(raw)
  return {
    pass: finiteNumber(value.pass ?? 0),
    attention: finiteNumber(value.attention ?? 0),
    problem: finiteNumber(value.problem ?? 0),
    not_recorded: finiteNumber(value.not_recorded ?? 0),
  }
}

function dimensionView(raw: unknown): QualityDimension {
  const value = record(raw)
  return {
    id: text(value.id),
    title: text(value.title),
    status: status(value.status),
    summary: summaryView(value.summary),
    checks: recordList(value.checks ?? []).map(checkView),
  }
}

function comparisonView(raw: unknown): QualityComparison {
  const value = record(raw)
  return {
    available: value.available === true,
    sourceVersion: optionalText(value.sourceVersion),
    sourceManifestSha256: optionalText(value.sourceManifestSha256),
    reason: optionalText(value.reason),
    checks: recordList(value.checks ?? []).map(item => ({
      id: text(item.id),
      dimension: text(item.dimension),
      sourceStatus: item.sourceStatus == null ? null : status(item.sourceStatus),
      status: status(item.status),
      sourceHits: optionalNumber(item.sourceHits),
      hits: optionalNumber(item.hits),
      deltaHits: optionalNumber(item.deltaHits),
      sourceRatio: optionalNumber(item.sourceRatio),
      ratio: optionalNumber(item.ratio),
      deltaRatio: optionalNumber(item.deltaRatio),
    })),
    dimensions: recordList(value.dimensions ?? []).map(item => ({
      id: text(item.id),
      title: text(item.title),
      sourceStatus: item.sourceStatus == null ? null : status(item.sourceStatus),
      status: status(item.status),
      sourceSummary: item.sourceSummary == null ? null : record(item.sourceSummary) as Record<string, number>,
      summary: item.summary == null ? {} : record(item.summary) as Record<string, number>,
    })),
  }
}

// 入口一：解析质量报告响应；status 字段严格校验，可选字段缺失时用 null / 空数组表示“未记录”。
export function parseQualityReport(raw: unknown): QualityReport {
  const value = record(raw)
  const source = record(value.source)
  return {
    reportId: text(value.reportId),
    datasetVersion: text(value.datasetVersion),
    manifestSha256: text(value.manifestSha256),
    generatedAt: text(value.generatedAt),
    schemaName: text(value.schemaName),
    source: {
      kind: text(source.kind),
      schemaName: text(source.schemaName),
      rawRows: finiteNumber(source.rawRows),
      includedRows: finiteNumber(source.includedRows),
      evaluatedRows: finiteNumber(source.evaluatedRows),
      parseErrors: finiteNumber(source.parseErrors ?? 0),
      evidenceSource: optionalText(source.evidenceSource),
      curationSourceVersion: optionalText(source.curationSourceVersion),
    },
    dimensions: recordList(value.dimensions ?? []).map(dimensionView),
    checks: recordList(value.checks ?? []).map(checkView),
    limitations: textList(value.limitations ?? []),
    comparison: value.comparison == null ? null : comparisonView(value.comparison),
  }
}

// 入口二：清洗配方与 URL 参数的互转。URL 中只使用 URL 安全的 Base64URL 字符，
// 避免版本号、中文或规则里的特殊字符破坏路由；调用方传入 version 2 的配方，解码同时接受历史 version 1 与 2。
function toBase64Url(value: string): string {
  const bytes = new TextEncoder().encode(value)
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/u, '')
}

function fromBase64Url(value: string): string {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/')
    + '==='.slice((value.length + 3) % 4)
  const binary = atob(padded)
  return new TextDecoder().decode(Uint8Array.from(binary, char => char.charCodeAt(0)))
}

// 把清洗配方序列化为可放入地址栏的字符串；规则越多，编码后的地址就越长。
export function encodeCurationRecipe(recipe: CurationRecipe): string {
  return toBase64Url(JSON.stringify(recipe))
}

// 从地址栏还原清洗配方：参数为空、Base64/JSON 损坏、版本号不受支持时一律返回 null（不抛出）。
export function decodeCurationRecipe(value: string | undefined): CurationRecipe | null {
  if (!value) return null
  try {
    const parsed: unknown = JSON.parse(fromBase64Url(value))
    const recipe = record(parsed)
    const version = finiteNumber(recipe.version)
    if (version !== 1 && version !== 2) return null
    return { version, rules: recordList(recipe.rules).map(ruleView) }
  } catch {
    return null
  }
}
