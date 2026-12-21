import type { ModelCard as GeneratedModelCard } from '@/lib/api-generated/types.gen'
import type { ModelCard } from '@/features/models/modelCardClient'

/**
 * 编译期对齐检查：手写模型卡公开的每个字段，
 * 都必须仍可由生成的公共契约赋值。若字段改名或类型改变，
 * `npm run typecheck` 会首先在这里失败。
 */
type ScalarKeys =
  | 'available' | 'reason' | 'modelId' | 'name' | 'method' | 'featureSchemaVersion'
  | 'runId' | 'artifactRunId' | 'modelSha256' | 'datasetVersion' | 'datasetSha256'
  | 'metricSet' | 'threshold' | 'splitRule' | 'limitations'
  | 'lifecycleState' | 'lifecycleLabel'
type CardFromContract = Pick<GeneratedModelCard, ScalarKeys>
type _Aligned = ModelCard extends CardFromContract ? true : never
const _aligned: _Aligned = true

export { _aligned }
