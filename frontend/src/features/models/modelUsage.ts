import { record, textList, textOrNull } from '@/lib/apiContract'

export type ModelUsageKind = 'trainable' | 'import-only' | 'admin-preinstalled'

export interface ModelUsage {
  kind: ModelUsageKind
  label: string
  trainable: boolean
  reason: string | null
}

export interface ModelInterface {
  input: string | null
  languages: string[] | null
  tasks: string[]
  explanationKind: string | null
}

const KINDS: ModelUsageKind[] = ['trainable', 'import-only', 'admin-preinstalled']
const LABELS: Record<ModelUsageKind, string> = {
  trainable: '可训练',
  'import-only': '只能导入',
  'admin-preinstalled': '管理员预装',
}

export const MODEL_INPUT_LABELS: Record<string, string> = {
  'commit-features': '提交度量',
  'commit-message': '提交说明',
  'pinned-git-commit': '固定 Git 提交及代码改动',
}
export const MODEL_TASK_LABELS: Record<string, string> = {
  'commit-score': '提交分',
  'line-ranking': '行排序',
  'line-attention': '注意力行排序',
}
export const MODEL_EXPLANATION_LABELS: Record<string, string> = {
  'occlusion-mean-v1': '遮挡式特征归因',
  'lime-token-contribution': 'LIME 词元贡献',
  'cls-attention': 'CLS 注意力',
  'line-classifier-score': 'HAN 行分类分',
  'commit-message': '无行级解释',
}

/** 旧响应或测试夹具没有用途字段时返回 null，不猜测类别。 */
export function parseModelUsage(raw: unknown): ModelUsage | null {
  if (raw == null || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  const kind = value.kind
  if (!KINDS.includes(kind as ModelUsageKind)) return null
  return {
    kind: kind as ModelUsageKind,
    label: typeof value.label === 'string' && value.label ? value.label : LABELS[kind as ModelUsageKind],
    trainable: value.trainable === true,
    reason: textOrNull(value.reason),
  }
}

export function parseModelInterface(raw: unknown): ModelInterface | null {
  if (raw == null || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = record(raw)
  return {
    input: textOrNull(value.input),
    languages: Array.isArray(value.languages) ? textList(value.languages) : null,
    tasks: Array.isArray(value.tasks) ? textList(value.tasks) : [],
    explanationKind: textOrNull(value.explanationKind),
  }
}
