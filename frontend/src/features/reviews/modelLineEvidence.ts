import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, hexDigest, record, recordList, text } from '@/lib/apiContract'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'

export const EXPLANATION_LABELS = {
  'lime-token-contribution': 'LIME 词元贡献',
  'cls-attention': '最后一层 CLS 注意力',
  'line-classifier-score': 'HAN 行分类分',
  'commit-message': '提交说明',
} as const

export type LineExplanationKind = keyof typeof EXPLANATION_LABELS

export interface ModelLineEvidenceLine {
  side: 'head' | 'base'
  line: number
  mapped: number | null
  path: string
  revision: string
  source: string
  score: number | null
  reason: string | null
  tokens: { token: string; weight: number }[]
}

export interface ModelLineEvidenceCommit {
  sha: string
  coverage: { covered: number | null; candidates: number | null; truncated: number | null } | null
  skipped: { path: string; reason: string }[]
  lines: ModelLineEvidenceLine[]
}

export interface ModelLineEvidenceData {
  kind: LineExplanationKind
  headerHint: string | null
  headerHintState: string | null
  model: { id: string; name: string; sha256: string }
  commits: ModelLineEvidenceCommit[]
}

function lineNumber(value: unknown): number {
  const line = finiteNumber(value)
  if (!Number.isSafeInteger(line) || line < 1) contractFailed('模型证据的 Git 行号无效')
  return line
}

export async function readModelLineEvidence(
  source: PRSnapshot,
  path: string,
  runId: string,
  commitId: string | null,
  signal: AbortSignal,
): Promise<ModelLineEvidenceData> {
  const params = new URLSearchParams({ path, syncId: runId })
  if (commitId) params.set('commitId', commitId)
  const body = record(await apiRequest({
    path: `/api/v1/pr-snapshots/${encodeURIComponent(source.snapshotId)}/line-evidence?${params}`,
    method: 'GET', signal,
  }))
  if (body.schema !== 'pr-model-evidence-v1' || body.snapshotId !== source.snapshotId ||
      body.baseSha !== source.baseSha || body.headSha !== source.headSha || body.path !== path || body.syncId !== runId) {
    contractFailed('模型证据所属运行或固定版本不一致')
  }
  const model = record(body.model)
  const explanation = record(body.explanation)
  const kind = text(explanation.kind)
  if (!Object.hasOwn(EXPLANATION_LABELS, kind)) contractFailed('模型解释类型无法识别')
  const headerHintState = typeof body.headerHintState === 'string' ? body.headerHintState : null
  const headerHint = typeof body.headerHint === 'string' ? body.headerHint : null
  return {
    kind: kind as LineExplanationKind,
    headerHint,
    headerHintState,
    model: { id: text(model.modelId), name: text(model.name), sha256: hexDigest(model.sha256) },
    commits: recordList(body.commits).map(commit => {
      const sha = text(commit.commitId)
      if (!source.commits.some(item => item.sha === sha) || (commitId && commitId !== sha)) contractFailed('模型证据提交不一致')
      const coverage = commit.coverage ? record(commit.coverage) : null
      return {
        sha,
        coverage: coverage ? {
          covered: typeof coverage.covered === 'number' ? coverage.covered : null,
          candidates: typeof coverage.candidates === 'number' ? coverage.candidates : null,
          truncated: typeof coverage.lineTruncations === 'number' ? coverage.lineTruncations : null,
        } : null,
        skipped: recordList(commit.skippedFiles).map(item => ({
          path: text(item.path),
          reason: text(item.reason),
        })),
        lines: recordList(commit.lines).map(row => {
          const side = text(row.side)
          if (side !== 'head' && side !== 'base') contractFailed('模型证据的代码侧无效')
          const line = lineNumber(row.line)
          const mapped = row.headLine == null ? null : lineNumber(row.headLine)
          if (mapped !== null && (side !== 'head' || (row.headPath ?? row.path) !== path)) contractFailed('行映射与当前文件不一致')
          if (typeof row.text !== 'string') contractFailed('模型证据的代码行无效')
          return {
            side, line, mapped, path: text(row.path), revision: text(row.revision), source: row.text,
            score: row.score === null ? null : finiteNumber(row.score),
            reason: typeof row.reason === 'string' ? row.reason : null,
            tokens: recordList(row.tokens).map(item => ({ token: text(item.token), weight: finiteNumber(item.weight) })),
          }
        }),
      }
    }),
  }
}
