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
  'code-text-and-commit-features': '代码文本 + 提交特征',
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
  'expert-occlusion-semantic-block': '专家遮挡 + 语义块聚合',
}
export const MODEL_LANGUAGE_LABELS: Record<string, string> = {
  c: 'C', cpp: 'C++', go: 'Go', java: 'Java', javascript: 'JavaScript', python: 'Python', typescript: 'TypeScript',
}
export const MODEL_LIFECYCLE_LABELS: Record<string, string> = {
  trial: '试用', candidate: '候选', released: '已发布',
}
const MULTILANGUAGE_SET = ['c', 'cpp', 'go', 'javascript', 'python', 'typescript']

export function modelLanguageText(languages: string[] | null | undefined): string {
  return (languages ?? []).map(language => MODEL_LANGUAGE_LABELS[language] ?? language).join('、')
}

function coverageShape(languages: string[] | null | undefined): 'seven' | 'six' | 'java' | null {
  const values = new Set(languages ?? [])
  if (!values.size) return null
  if (values.size === 7 && values.has('java') && MULTILANGUAGE_SET.every(language => values.has(language))) return 'seven'
  if (values.size === 6 && MULTILANGUAGE_SET.every(language => values.has(language))) return 'six'
  if (values.size === 1 && values.has('java')) return 'java'
  return null
}

/** 明确是否含 Java 的覆盖范围标签，用于模型选择器与能力摘要；未声明时返回空字符串，不推断。 */
export function modelLanguageCoverageDetail(languages: string[] | null | undefined): string {
  const values = new Set(languages ?? [])
  if (!values.size) return ''
  const shape = coverageShape(languages)
  if (shape === 'seven') return '七语言（含 Java）'
  if (shape === 'six') return '六语言（不含 Java）'
  if (shape === 'java') return 'Java'
  return modelLanguageText([...values])
}

/** 多语言覆盖范围补充标签；单语言或已写成完整语言列表时返回 null。 */
export function modelLanguageCoverageNote(languages: string[] | null | undefined): string | null {
  if (!languages || languages.length < 2) return null
  const detail = modelLanguageCoverageDetail(languages)
  return detail && detail !== modelLanguageText(languages) ? detail : null
}

export function modelLifecycleLabel(state: string | null | undefined): string {
  return (state && MODEL_LIFECYCLE_LABELS[state]) || '已发布'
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
