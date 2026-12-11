/** 与服务端 `defect-type-rules-v1` 固定的 9 类 + 未分类保持一致。 */
export const DEFECT_TYPE_LABELS: Record<string, string> = {
  security: '安全',
  performance: '性能',
  network: '网络',
  database: '数据库',
  configuration: '配置',
  gui: 'GUI',
  'permission-deprecation': '权限/弃用',
  'test-code': '测试代码',
  'program-anomaly': '程序异常',
  unclassified: '未分类',
}

export const DEFECT_TYPE_CONFIDENCE_LABELS: Record<string, string> = {
  high: '高',
  medium: '中',
  low: '低',
  none: '无',
}

export function defectTypeLabel(key: string | null | undefined): string {
  return key ? DEFECT_TYPE_LABELS[key] ?? key : '未分类'
}

export function defectTypeConfidenceLabel(key: string | null | undefined): string {
  return key ? DEFECT_TYPE_CONFIDENCE_LABELS[key] ?? key : '无'
}
