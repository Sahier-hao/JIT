// 训练实验“阈值评估 / 对比”的请求与响应契约（纯数据逻辑，不含界面）。
// 链路位置：训练完成后，模型评估页需要看“不同缺陷阈值下 Precision / Recall / F1 怎么变化”。
//   训练阶段会保存验证集上 0.00–1.00（步长 0.01，共 101 个阈值点）的逐阈值计数；
//   本文件解析这些计数，并在用户选择阈值策略时向对比阈值接口请求测试集复核结果。
// 输入：训练实验对比数据（TrainingExperimentComparison）与 ThresholdRequest：
//   - fixed：固定阈值 threshold；
//   - max-f1：以最大 F1 为目标选择阈值；
//   - target-recall：以给定的目标召回率 targetRecall 选择阈值；
//   以及 taskIds（1 个或 2 个训练任务的 ID）。
// 输出：ThresholdEvaluation，包含每个方法在验证集 / 测试集 / 默认阈值下的混淆计数与指标。
// 指标说明：
//   - precision（精确率）= TP / (TP + FP)：所有告警里有多少是真缺陷；
//   - recall（召回率）= TP / (TP + FN)：所有真缺陷里抓到了多少；
//   - f1 = 2 × P × R / (P + R)：精确率与召回率的调和平均；
//   - confusion { tp, fp, tn, fn }：上述指标背后的原始混淆计数；
//   - evaluation：评估模式（formal 正式 / exploratory 探索）、分区、标签策略与样本计数等评估条件。
// 关键校验：逐阈值计数数组必须正好 101 个且为非负整数、不超过正 / 负例总数；
//   接口返回的实验、数据版本、清单哈希、方法任务与当前对比不一致时调用 contractFailed，避免展示错配结果。
import type { TrainingExperimentComparison, TrainingExperimentMethodResult } from '@/features/admin/adminContracts'
import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, record, recordList, riskNumber, text, textOrNull } from '@/lib/apiContract'

// 阈值对比表展示的三项分类指标及其中文标签，训练对比组件与训练评估页共用同一顺序。
export const CLASSIFICATION_METRICS = [['precision', '精确率'], ['recall', '召回率'], ['f1', 'F1']] as const
export type ClassificationMetric = typeof CLASSIFICATION_METRICS[number][0]

export type ThresholdSelection =
  | { strategy: 'fixed'; threshold: number }
  | { strategy: 'max-f1' }
  | { strategy: 'target-recall'; targetRecall: number }
export type ThresholdRequest = ThresholdSelection & { taskIds: [string] | [string, string] }

function counts(value: unknown, max: number): value is number[] {
  return Array.isArray(value) && value.length === 101
    && value.every(count => Number.isInteger(count) && count >= 0 && count <= max)
}

// 解析验证集逐阈值预览：positives / negatives 为非负整数且总数大于 0，
// truePositives / falsePositives 都必须恰好 101 项且不超过各自样本总数；defaultTick 是默认阈值对应的百分比刻度。
export function parseTrainingThresholdPreview(raw: unknown) {
  if (!raw || typeof raw !== 'object') return null
  const { positives, negatives, defaultThreshold, truePositives, falsePositives } = raw as Record<string, unknown>
  if (typeof positives !== 'number' || !Number.isInteger(positives) || positives < 0
    || typeof negatives !== 'number' || !Number.isInteger(negatives) || negatives < 0
    || positives + negatives === 0 || typeof defaultThreshold !== 'number'
    || defaultThreshold < 0 || defaultThreshold > 1 || !Number.isFinite(defaultThreshold)
    || !counts(truePositives, positives) || !counts(falsePositives, negatives)) return null
  return { positives, negatives, defaultTick: Math.round(defaultThreshold * 100), truePositives, falsePositives }
}

export type ThresholdPreview = NonNullable<ReturnType<typeof parseTrainingThresholdPreview>>
export type ThresholdCandidate = { method: TrainingExperimentMethodResult; preview: ThresholdPreview }

// 只有“训练成功”且带合法阈值预览的方法才能做阈值评估；文本语义方法通常缺少这份逐阈值数据，返回 null。
export function thresholdCandidate(method: TrainingExperimentMethodResult): ThresholdCandidate | null {
  const validation = method.metricsByPartition?.validation as { thresholdPreview?: unknown } | undefined
  const preview = parseTrainingThresholdPreview(validation?.thresholdPreview)
  return method.status === 'succeeded' && preview ? { method, preview } : null
}

function count(raw: unknown) {
  const value = finiteNumber(raw)
  if (!Number.isSafeInteger(value) || value < 0) contractFailed()
  return value
}

function classification(raw: unknown) {
  const body = record(raw)
  const counts = record(body.confusion)
  function metric(name: ClassificationMetric) {
    const entry = record(body[name])
    return { value: entry.value === null ? null : riskNumber(entry.value), reason: textOrNull(entry.reason) }
  }
  return {
    precision: metric('precision'), recall: metric('recall'), f1: metric('f1'),
    confusion: { tp: count(counts.tp), fp: count(counts.fp), tn: count(counts.tn), fn: count(counts.fn) },
  }
}

// 解析单个方法结果：阈值、验证集 / 测试集 / 默认阈值的分类指标与混淆计数，
// 以及 evaluation 中的正式性判断（formalAvailable / mode）、数据分区、标签纳入 / 排除口径和样本数。
function evaluatedMethod(raw: unknown) {
    const method = record(raw)
    const evaluationRaw = method.evaluation == null ? null : record(method.evaluation)
    const partition = evaluationRaw?.partition == null ? null : record(evaluationRaw.partition)
    const labelPolicy = evaluationRaw?.labelPolicy == null ? null : record(evaluationRaw.labelPolicy)
    const excluded = labelPolicy?.excludedCounts == null ? null : record(labelPolicy.excludedCounts)
    const samples = evaluationRaw?.sampleCounts == null ? null : record(evaluationRaw.sampleCounts)
  return {
    taskId: text(method.taskId), artifactRunId: text(method.artifactRunId),
    runId: textOrNull(method.runId), modelId: textOrNull(method.modelId), method: text(method.method),
    threshold: riskNumber(method.threshold), defaultThreshold: riskNumber(method.defaultThreshold),
    validation: classification(method.validation), test: classification(method.test),
    defaultTest: classification(method.defaultTest),
    evaluation: evaluationRaw && partition && labelPolicy && excluded && samples ? {
      format: text(evaluationRaw.format),
      source: text(evaluationRaw.source),
      mode: evaluationRaw.mode === 'formal' ? 'formal' as const : 'exploratory' as const,
      formalAvailable: evaluationRaw.formalAvailable === true,
      formalUnavailableReason: textOrNull(evaluationRaw.formalUnavailableReason),
      partition: {
        kind: text(partition.kind),
        memberSha256: textOrNull(partition.memberSha256),
        labelSnapshot: partition.labelSnapshot === true,
      },
      labelPolicy: {
        version: text(labelPolicy.version),
        included: Array.isArray(labelPolicy.included) ? labelPolicy.included.map(value => text(value)) : [],
        excludedCounts: Object.fromEntries(
          Object.entries(excluded).map(([key, value]) => [key, finiteNumber(value)]),
        ),
      },
      sampleCounts: {
        included: finiteNumber(samples.included),
        positives: finiteNumber(samples.positives),
        negatives: finiteNumber(samples.negatives),
        excluded: finiteNumber(samples.excluded),
      },
    } : null,
  }
}

export interface ThresholdEvaluation {
  format: 'training-threshold-evaluation-v1'
  experimentId: string
  datasetVersion: string
  manifestSha256: string
  splitMemberSha256: string
  selection: ThresholdSelection
  methods: ReturnType<typeof evaluatedMethod>[]
}

// 请求测试集阈值评估：scope 为 user 走用户接口、为 admin 走管理接口；
// 返回结果必须与当前对比和请求（任务、运行、分割成员哈希、阈值策略）完全一致，否则视为契约失败。
export async function fetchThresholdEvaluation(
  comparison: TrainingExperimentComparison, scope: 'admin' | 'user', request: ThresholdRequest, signal: AbortSignal,
): Promise<ThresholdEvaluation> {
  const path = scope === 'user' ? '/api/v1/user/training-experiments' : '/api/v1/training-experiments'
  const body = record(await apiRequest({
    path: `${path}/${encodeURIComponent(comparison.experimentId)}/comparison/thresholds`,
    method: 'POST', body: request, signal,
  }))
  const methods = recordList(body.methods).map(evaluatedMethod)
  const selection = record(body.selection)
  const splitMemberSha256 = text(body.splitMemberSha256)
  const sameSelection = selection.strategy === request.strategy
    && (request.strategy !== 'fixed' || selection.threshold === request.threshold)
    && (request.strategy !== 'target-recall' || selection.targetRecall === request.targetRecall)
  if (body.format !== 'training-threshold-evaluation-v1' || body.experimentId !== comparison.experimentId
    || body.datasetVersion !== comparison.datasetVersion || body.manifestSha256 !== comparison.manifestSha256
    || !sameSelection || methods.length !== request.taskIds.length
    || methods.some((method, index) => {
      const original = comparison.methods.find(row => row.taskId === request.taskIds[index])
      return original?.taskId !== method.taskId || original.artifactRunId !== method.artifactRunId
        || original.splitMemberSha256 !== splitMemberSha256
    })) contractFailed('测试结果的训练运行或评估条件与当前选择不一致')
  return {
    format: body.format, experimentId: comparison.experimentId, datasetVersion: comparison.datasetVersion,
    manifestSha256: comparison.manifestSha256, splitMemberSha256, selection: selection as ThresholdSelection, methods,
  }
}

// 导出工具：把训练对比与可选的阈值评估打包成格式化 JSON 文本，便于复制或留档。
export function comparisonExportText(comparison: TrainingExperimentComparison, thresholdEvaluation?: ThresholdEvaluation): string {
  return JSON.stringify(thresholdEvaluation ? { ...comparison, thresholdEvaluation } : comparison, null, 2)
}
