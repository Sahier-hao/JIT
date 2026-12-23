// 数据清洗预览的接口契约：把后端返回的清洗结果解析成前端可用的强类型结构，不包含界面或业务计算。
// 在“数据清洗”链路里的位置：
//   用户在清洗页选择数据版本并配置 CurationRule（如保留分位区间、删除缺失字段）→ 调用清洗预览接口 →
//   本文件把响应整理成 CurationPreview，随后由 curationEditor 管理状态、由 CurationPage 展示逐步效果。
// 输入：后端 JSON（未知形态）；输出：CurationPreview。
// 关键指标与字段（初学者按这个顺序读）：
//   - CurationStats.rawRows / includedRows / excludedRows / positiveLabels：
//     清洗前后的总行数、保留行数、排除行数与正例数，用来回答“这条规则删掉了什么、正例是否被误删”。
//   - CurationFeatureStats：单个特征参与统计的记录数、缺失数、均值、中位数、最小/最大值和分箱计数。
//   - CurationStep.beforeStats / afterStats 与 featureComparison：
//     每一步规则执行前后的统计对比，以及每个特征在分箱（bins）里的分布变化，
//     帮助初学者按步骤核对“规则 → 行数/正例变化 → 特征分布变化”。
//   - CurationRule 的字段随规则类型变化：drop-duplicates 无字段；quantile-range 用 field/lower/upper；
//     keep-date 用 start/end；keep-range 用 min/max；min-value/max-value 用 value。
// 阅读建议：先看 CurationRule 与 CurationPreview.steps，再对照 qualityContract 的质量报告与配方，
// 理解“质量检查发现问题 → 生成清洗配方 → 预览逐步效果 → 派生新版本”的完整流程。
import { finiteNumber, record, recordList, text, textList } from '@/lib/apiContract'

// 单次清洗前后的汇总统计：正例数与排除原因都直接展示在清洗结果栏。
export interface CurationStats {
  rawRows: number
  includedRows: number
  excludedRows: number
  positiveLabels: number
  timeRange: Record<string, unknown> | null
  excluded: Record<string, unknown>
  sampleExcluded: Record<string, unknown>[]
}

export interface CurationFeatureStats {
  records: number
  present: number
  missing: number
  mean: number | null
  median: number | null
  min: number | null
  max: number | null
  bucketCounts: number[]
}

export interface CurationFeatureComparison {
  field: string
  bins: { start: number; end: number }[]
  before: CurationFeatureStats
  after: CurationFeatureStats
}

export interface CurationRule {
  id: string
  field?: string
  fields?: string[]
  value?: number
  min?: number
  max?: number
  lower?: number
  upper?: number
  start?: string
  end?: string
}

export interface CurationStep {
  index: number
  rule: CurationRule
  details: Record<string, unknown>
  beforeStats: CurationStats
  afterStats: CurationStats
  featureComparison: CurationFeatureComparison[]
}

export interface CurationPreview {
  sourceVersion: string
  recipeSha256: string
  stats: CurationStats
  beforeStats: CurationStats | null
  featureComparison: CurationFeatureComparison[]
  steps: CurationStep[]
}

// 规则类型到中文标签的映射，供预览面板和步骤列表显示规则名称。
export const CURATION_RULE_LABELS: Record<string, string> = {
  'drop-duplicates': '删除重复提交',
  'drop-missing': '删除缺失字段',
  'max-value': '数值上限',
  'min-value': '数值下限',
  'keep-range': '保留数值区间',
  'quantile-range': '保留分位区间',
  'keep-date': '保留日期范围',
}

function statsView(raw: unknown): CurationStats {
  const value = record(raw)
  return {
    rawRows: finiteNumber(value.rawRows),
    includedRows: finiteNumber(value.includedRows),
    excludedRows: finiteNumber(value.excludedRows),
    positiveLabels: finiteNumber(value.positiveLabels),
    timeRange: value.timeRange == null ? null : record(value.timeRange),
    excluded: value.excluded == null ? {} : record(value.excluded),
    sampleExcluded: value.sampleExcluded == null ? [] : recordList(value.sampleExcluded),
  }
}

function featureStatsView(value: Record<string, unknown>): CurationFeatureStats {
  return {
    records: finiteNumber(value.records),
    present: finiteNumber(value.present),
    missing: finiteNumber(value.missing),
    mean: value.mean == null ? null : finiteNumber(value.mean),
    median: value.median == null ? null : finiteNumber(value.median),
    min: value.min == null ? null : finiteNumber(value.min),
    max: value.max == null ? null : finiteNumber(value.max),
    bucketCounts: Array.isArray(value.bucketCounts)
      ? value.bucketCounts.map(item => finiteNumber(item))
      : [],
  }
}

function featureComparisonView(raw: unknown): CurationFeatureComparison {
  const value = record(raw)
  return {
    field: text(value.field),
    bins: recordList(value.bins).map(bin => ({
      start: finiteNumber(bin.start),
      end: finiteNumber(bin.end),
    })),
    before: featureStatsView(record(value.before)),
    after: featureStatsView(record(value.after)),
  }
}

function featureComparisonList(raw: unknown): CurationFeatureComparison[] {
  return raw == null ? [] : recordList(raw).map(featureComparisonView)
}

function ruleView(raw: unknown): CurationRule {
  const value = record(raw)
  const optionalText = (key: string) => value[key] == null ? undefined : text(value[key])
  const optionalNumber = (key: string) => value[key] == null ? undefined : finiteNumber(value[key])
  return {
    id: text(value.id),
    field: optionalText('field'),
    fields: value.fields == null ? undefined : textList(value.fields),
    value: optionalNumber('value'),
    min: optionalNumber('min'),
    max: optionalNumber('max'),
    lower: optionalNumber('lower'),
    upper: optionalNumber('upper'),
    start: optionalText('start'),
    end: optionalText('end'),
  }
}

function stepView(raw: unknown): CurationStep {
  const value = record(raw)
  return {
    index: finiteNumber(value.index),
    rule: ruleView(value.rule),
    details: value.details == null ? {} : record(value.details),
    beforeStats: statsView(value.beforeStats),
    afterStats: statsView(value.afterStats),
    featureComparison: featureComparisonList(value.featureComparison),
  }
}

// 唯一对外入口：把清洗预览接口的未知 JSON 转为已整理结构的 CurationPreview；
// 缺失的可选字段用空对象/空数组/null 兜底，不在这里做过早的业务判断。
export function parseCurationPreview(raw: unknown): CurationPreview {
  const value = record(raw)
  return {
    sourceVersion: text(value.sourceVersion),
    recipeSha256: text(value.recipeSha256),
    stats: statsView(value.stats),
    beforeStats: value.beforeStats == null ? null : statsView(value.beforeStats),
    featureComparison: featureComparisonList(value.featureComparison),
    steps: value.steps == null ? [] : recordList(value.steps).map(stepView),
  }
}
