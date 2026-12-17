import type { PredictionPartition } from '@/features/predictions/predictionClient'

export const PAGE_SIZE = 50
export const SAMPLE_PAGE_SIZE = 10
export const LABEL_STATUS: Record<string, string> = {
  positive: '已确认正例',
  immature: '观察未满',
  unobserved: '观察期内未见修复',
  unknown: '标签状态未知',
  unavailable: '无标签',
}
export const PARTITION_LABEL: Record<PredictionPartition, string> = {
  train: '训练集', validation: '验证集', test: '测试集',
}

export function countText(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('zh-CN') : '—'
}

export function scoreText(value: number | null): string {
  return value == null ? '未评分' : value.toFixed(4)
}

export function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

