// 缺陷阈值评估的纯计算模块：把“每个阈值下的命中/误报计数”换算成表格与图表要展示的指标。
// 链路位置：训练时保存验证集 0.00–1.00（共 101 个阈值点，步长 0.01）的 truePositives / falsePositives；
// 已保存的预测批次也保存同样的逐阈值计数；模型评估页滑动阈值时调用 evaluationPoint 实时重算，
// 不重新训练，也不重新推理。
// 输入：ThresholdCounts { positives, negatives, truePositives[101], falsePositives[101] } 与刻度 tick（0–100）。
// 输出：EvaluationPoint { threshold, alerts, hits, falseAlarms, missed, precision, recall, f1 }。
// 指标公式与边界（初学者重点）：
//   - threshold = tick / 100；
//   - alerts（告警数）= 命中 + 误报 = TP + FP；
//   - hits（命中）= truePositives[tick]；falseAlarms（误报）= falsePositives[tick]；
//   - missed（漏报）= positives − hits：真实正例中没有被预警的数量；
//   - precision（精确率）= hits / alerts：告警里有多少是真缺陷；alerts 为 0 时无定义，返回 null；
//   - recall（召回率）= hits / positives：真缺陷里抓到了多少；positives 为 0 时返回 null；
//   - f1 = 2 × P × R / (P + R)：精确率与召回率的调和平均；P/R 缺失或两者之和为 0 时返回 null。
// 阈值越低通常 recall 越高、precision 越低；评估页让用户据此选择合适的工作点。
export interface ThresholdCounts {
  positives: number
  negatives: number
  truePositives: number[]
  falsePositives: number[]
}

export interface EvaluationPoint {
  threshold: number
  alerts: number
  hits: number
  falseAlarms: number
  missed: number
  precision: number | null
  recall: number | null
  f1: number | null
}

// 单个阈值点的计算：索引 tick 对应阈值 tick / 100；数组越界按 0 处理；分母为 0 时对应指标为 null，不产生 NaN。
export function evaluationPoint(preview: ThresholdCounts, tick: number): EvaluationPoint {
  const hit = preview.truePositives[tick] ?? 0
  const falseAlarm = preview.falsePositives[tick] ?? 0
  const missed = preview.positives - hit
  const alerts = hit + falseAlarm
  const precision = alerts ? hit / alerts : null
  const recall = preview.positives ? hit / preview.positives : null
  const f1 = precision != null && recall != null && precision + recall
    ? 2 * precision * recall / (precision + recall) : null
  return {
    threshold: tick / 100,
    alerts,
    hits: hit,
    falseAlarms: falseAlarm,
    missed,
    precision,
    recall,
    f1,
  }
}

// 批量计算全部阈值点（按 truePositives 的长度映射），供对比图表/表格使用。
export function evaluationRows(preview: ThresholdCounts): EvaluationPoint[] {
  return preview.truePositives.map((_, tick) => evaluationPoint(preview, tick))
}

