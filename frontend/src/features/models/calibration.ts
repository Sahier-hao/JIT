// 概率校准（Calibration）结果的解析与展示辅助，不负责发起校准请求。
// 背景：分类模型原始打分不一定等于“真缺陷概率”；校准会在验证集上拟合 Platt（sigmoid）或 isotonic（保序回归），
// 按固定规则选择其中一个，再在测试集上报告校准前后的指标。校准后的模型是父模型的派生模型。
// 输入：后端返回的校准身份、校准报告、候选方法与证据 JSON（字段可能缺失或为 null）。
// 输出：CalibrationIdentity / CalibrationReport / CalibrationEvidence 等强类型结构，以及方法中文名与指标文本。
// 关键指标（校准报告中的字段，越小通常越好）：
//   - brier：预测概率与真实 0/1 标签的均方误差；
//   - logLoss：对数损失，对高置信度错误惩罚更重；
//   - ece：期望校准误差，按概率分桶后“平均预测概率与实际正例率之差”的加权平均，越小说明概率越可信；
//   - buckets：每个概率区间的 records / share / meanPredicted / observedRate / difference，
//     用于画可靠性曲线：difference 接近 0 说明该区间的预测概率与实际发生频率一致；
//   - ranking.before / after 与 ties：校准前后模型排序指标的变化及并列分数情况，提示校准对排序/阈值的影响。
// 容错：不合法或旧格式响应返回 null 或 status='unavailable'，不伪造指标；无值指标在页面上显示 “—”。
import { record, textOrNull } from '@/lib/apiContract'

// 校准派生模型的身份标识：指向父模型（parentModelId / parentName / parentRunId）与校准器哈希。
export interface CalibrationIdentity {
  calibrated: boolean
  method: string | null
  methodLabel: string | null
  calibratorSha256: string | null
  parentModelId: string | null
  parentName: string | null
  parentRunId: string | null
}

export interface CalibrationBucket {
  index: number
  range: [number, number]
  records: number
  share: number | null
  meanPredicted: number | null
  observedRate: number | null
  difference: number | null
}

export interface CalibrationReport {
  status: string
  label: string | null
  reason: string | null
  records: number | null
  positives: number | null
  negatives: number | null
  brier: number | null
  logLoss: number | null
  ece: number | null
  buckets: CalibrationBucket[]
}

export interface CalibrationCandidate {
  method: string
  label: string
  valid: boolean
  reason: string | null
  strictlyMonotonic: boolean | null
  validation: CalibrationReport | null
}

export interface CalibrationMetric {
  value: number | null
  reason: string | null
}

export interface CalibrationEvidence {
  parentModelId: string | null
  parentName: string | null
  parentRunId: string | null
  parentModelSha256: string | null
  method: string | null
  methodLabel: string | null
  calibratorSha256: string | null
  selectionRule: string | null
  selectionCompared: string | null
  validation: CalibrationReport | null
  before: CalibrationReport | null
  after: CalibrationReport | null
  candidates: CalibrationCandidate[]
  ranking: {
    members: number | null
    tieRule: string | null
    before: Record<string, CalibrationMetric>
    after: Record<string, CalibrationMetric>
    ties: { createdRecords: number | null; groups: number | null; maxGroup: number | null }
  } | null
  thresholds: { high: number | null; medium: number | null; meaning: string | null }
  createdAt: string | null
}

function number(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function integer(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) ? value : null
}

function object(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : {}
}

// 方法名中文化：platt / isotonic 是后端识别的两种校准方法；未知方法原样显示，未记录显示“未记录”。
export function calibrationMethodLabel(method: string | null): string {
  if (method === 'platt') return 'Platt / sigmoid'
  if (method === 'isotonic') return 'isotonic 保序回归'
  return method ?? '未记录'
}

// 模型目录里的 calibration 字段：只有 calibrated === true 才认作校准派生模型，
// 避免把普通模型误标为“校准后概率”。
export function parseCalibrationIdentity(raw: unknown): CalibrationIdentity | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  if (value.calibrated !== true) return null
  return {
    calibrated: true,
    method: textOrNull(value.method),
    methodLabel: textOrNull(value.methodLabel),
    calibratorSha256: textOrNull(value.calibratorSha256),
    parentModelId: textOrNull(value.parentModelId),
    parentName: textOrNull(value.parentName),
    parentRunId: textOrNull(value.parentRunId),
  }
}

function parseBucket(raw: unknown): CalibrationBucket {
  const value = object(raw)
  const range = Array.isArray(value.range) ? value.range : []
  return {
    index: integer(value.index) ?? 0,
    range: [number(range[0]) ?? 0, number(range[1]) ?? 0],
    records: integer(value.records) ?? 0,
    share: number(value.share),
    meanPredicted: number(value.meanPredicted),
    observedRate: number(value.observedRate),
    difference: number(value.difference),
  }
}

// 校准报告解析：记录数/正负例为整数，brier / logLoss / ece 非有限数时为 null，
// 状态缺失记为 'unavailable'；buckets 缺失时为空数组。
export function parseCalibrationReport(raw: unknown): CalibrationReport {
  const value = object(raw)
  return {
    status: textOrNull(value.status) ?? 'unavailable',
    label: textOrNull(value.label),
    reason: textOrNull(value.reason),
    records: integer(value.records),
    positives: integer(value.positives),
    negatives: integer(value.negatives),
    brier: number(value.brier),
    logLoss: number(value.logLoss),
    ece: number(value.ece),
    buckets: Array.isArray(value.buckets) ? value.buckets.map(parseBucket) : [],
  }
}

function parseMetricMap(raw: unknown): Record<string, CalibrationMetric> {
  const result: Record<string, CalibrationMetric> = {}
  for (const [key, value] of Object.entries(object(raw))) {
    const entry = object(value)
    result[key] = { value: number(entry.value), reason: textOrNull(entry.reason) }
  }
  return result
}

function parseCandidate(raw: unknown): CalibrationCandidate {
  const value = object(raw)
  return {
    method: textOrNull(value.method) ?? '',
    label: textOrNull(value.label) ?? calibrationMethodLabel(textOrNull(value.method)),
    valid: value.valid === true,
    reason: textOrNull(value.reason),
    strictlyMonotonic: typeof value.strictlyMonotonic === 'boolean' ? value.strictlyMonotonic : null,
    validation: value.validation == null ? null : parseCalibrationReport(value.validation),
  }
}

// 校准证据解析：既没有 parentModelId 又没有 method 时视为无效证据（返回 null）；
// 测试集校准前后的报告分别放在 before / after，候选方法列表与排序指标在 candidates / ranking。
export function parseCalibrationEvidence(raw: unknown): CalibrationEvidence | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  if (!textOrNull(value.parentModelId) && !textOrNull(value.method)) return null
  const test = object(value.test)
  const ranking = object(value.ranking)
  const ties = object(ranking.ties)
  const thresholds = object(value.thresholds)
  return {
    parentModelId: textOrNull(value.parentModelId),
    parentName: textOrNull(value.parentName),
    parentRunId: textOrNull(value.parentRunId),
    parentModelSha256: textOrNull(value.parentModelSha256),
    method: textOrNull(value.method),
    methodLabel: textOrNull(value.methodLabel) ?? calibrationMethodLabel(textOrNull(value.method)),
    calibratorSha256: textOrNull(value.calibratorSha256),
    selectionRule: textOrNull(value.selectionRule),
    selectionCompared: textOrNull(value.selectionCompared),
    validation: value.validation == null ? null : parseCalibrationReport(value.validation),
    before: test.before == null ? null : parseCalibrationReport(test.before),
    after: test.after == null ? null : parseCalibrationReport(test.after),
    candidates: Array.isArray(value.candidates) ? value.candidates.map(parseCandidate) : [],
    ranking: Object.keys(ranking).length ? {
      members: integer(ranking.members),
      tieRule: textOrNull(ranking.tieRule),
      before: parseMetricMap(ranking.before),
      after: parseMetricMap(ranking.after),
      ties: {
        createdRecords: integer(ties.createdRecords),
        groups: integer(ties.groups),
        maxGroup: integer(ties.maxGroup),
      },
    } : null,
    thresholds: {
      high: number(thresholds.high),
      medium: number(thresholds.medium),
      meaning: textOrNull(thresholds.meaning),
    },
    createdAt: textOrNull(value.createdAt),
  }
}

// 指标文本格式化：有值保留指定小数位（默认 4 位）；无值时显示 “—”，带原因时显示“—（原因）”。
export function metricText(metric: CalibrationMetric | undefined, digits = 4): string {
  if (!metric || metric.value === null) return metric?.reason ? `—（${metric.reason}）` : '—'
  return metric.value.toFixed(digits)
}

export function calibrationMethodName(method: string | null): string {
  return calibrationMethodLabel(method)
}
