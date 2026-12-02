import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/native-select'
import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, hexDigest, record, recordList, text } from '@/lib/apiContract'
import type { SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import type { PRCandidate, PRSnapshot } from '@/features/reviews/prReviewClient'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

const explanationLabels = {
  'lime-token-contribution': 'LIME 词元贡献',
  'cls-attention': '最后一层 CLS 注意力',
  'line-classifier-score': 'HAN 行分类分',
  'commit-message': '提交说明',
} as const

const gapLabels: Record<string, string> = {
  truncated: '输入截断',
  'ambiguous-token-boundary': '词元边界无法映射',
  'no-token-contribution': '无词元贡献',
}

function lineNumber(value: unknown): number {
  const line = finiteNumber(value)
  if (!Number.isSafeInteger(line) || line < 1) contractFailed('模型证据的 Git 行号无效')
  return line
}

async function readEvidence(source: PRSnapshot, path: string, runId: string, commitId: string | null, signal: AbortSignal) {
  const params = new URLSearchParams({ path, syncId: runId })
  if (commitId) params.set('commitId', commitId)
  const body = record(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(source.snapshotId)}/line-evidence?${params}`, method: 'GET', signal }))
  if (body.schema !== 'pr-model-evidence-v1' || body.snapshotId !== source.snapshotId ||
      body.baseSha !== source.baseSha || body.headSha !== source.headSha || body.path !== path || body.syncId !== runId) {
    contractFailed('模型证据所属运行或固定版本不一致')
  }
  const model = record(body.model)
  const explanation = record(body.explanation)
  const kind = text(explanation.kind)
  if (!Object.hasOwn(explanationLabels, kind)) contractFailed('模型解释类型无法识别')
  return {
    kind: kind as keyof typeof explanationLabels,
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

export function PRModelLineEvidence({ source, path, runs, selectedCommit, onLocate, onAdd }: {
  source: PRSnapshot
  path: string
  runs: SnapshotAnalysis[]
  selectedCommit: string | null
  onLocate: (line: number) => void
  onAdd: (candidate: PRCandidate) => void
}) {
  const [selectedRun, setSelectedRun] = useState<string>()
  const run = runs.find(item => item.sync.syncId === selectedRun) ?? runs[0]
  const runId = run.sync.syncId
  const account = useReviewAccount()
  const evidence = useQuery({
    queryKey: ['pr-model-line-evidence', account.account, account.generation, source.snapshotId, source.headSha, runId, path, selectedCommit],
    queryFn: ({ signal }) => readEvidence(source, path, runId, selectedCommit, signal),
    retry: false,
  })
  const value = evidence.data
  return <div className="space-y-3 p-4" aria-label="已保存的模型行级排序">
    {runs.length > 1 ? <NativeSelect value={runId} onChange={event => setSelectedRun(event.target.value)} aria-label="行级分析记录">
      {runs.map(item => <option key={item.sync.syncId} value={item.sync.syncId}>{item.sync.createdAt} · {item.sync.syncId.slice(0, 8)}</option>)}
    </NativeSelect> : null}
    {evidence.isPending ? <p className="text-xs text-foreground-3" role="status">正在读取已保存的行级排序</p> : null}
    {evidence.error ? <div role="alert" className="space-y-2 text-xs"><p>{evidence.error.message}</p><Button size="sm" variant="outline" onClick={() => void evidence.refetch()}>重试</Button></div> : null}
    {value ? <>
      <div className="text-xs text-foreground-3"><b className="text-foreground">{value.model.name}</b> · {explanationLabels[value.kind]}<br/>
        <code title={value.model.sha256}>{value.model.sha256.slice(0, 12)}</code> · 运行 <code title={runId}>{runId.slice(0, 8)}</code>
      </div>
      {value.kind === 'commit-message' ? <p className="text-xs text-foreground-3">该版本读取提交说明，提供提交分。</p> : null}
      {value.kind !== 'commit-message' && !value.commits.length ? <p className="text-xs text-foreground-3">这次运行未覆盖当前文件或提交。</p> : null}
      {value.kind !== 'commit-message' && value.commits.map(commit => <section key={commit.sha}>
        <h3 className="mb-1 text-xs font-medium"><code>{commit.sha.slice(0, 12)}</code> · {commit.lines.filter(line => line.mapped !== null).length}/{commit.lines.length} 行可定位</h3>
        {commit.coverage?.covered != null && commit.coverage.candidates != null ? <p className="text-xs text-foreground-3">提交覆盖 {commit.coverage.covered}/{commit.coverage.candidates} 行</p> : null}
        {commit.coverage?.truncated ? <p className="text-xs text-foreground-3">提交中 {commit.coverage.truncated} 行超出模型输入上限</p> : null}
        <ol className="max-h-96 divide-y divide-border-soft overflow-auto">
          {commit.lines.map((line, index) => <li key={`${line.side}:${line.path}:${line.line}`} className="py-2 text-xs">
            <details>
              <summary className="cursor-pointer text-foreground-2">{line.score === null ? (gapLabels[line.reason ?? ''] ?? '无行分') : `第 ${index + 1} 位`} · {line.mapped !== null ? `目标侧 ${line.mapped} 行` : `原${line.side === 'head' ? '提交' : '父提交'} ${line.line} 行`}{line.score === null ? null : ` · ${line.score.toFixed(5)}`}</summary>
              <code className="my-1 block break-all whitespace-pre-wrap text-foreground-2">{line.source}</code>
              {line.mapped === null ? <p className="text-foreground-3">原始位置 <code>{line.revision.slice(0, 12)}:{line.path}:{line.line}</code></p> : null}
              {line.tokens.length ? <p className="break-all text-foreground-3">{line.tokens.map(token => `${token.token} ${token.weight.toFixed(5)}`).join(' · ')}</p> : null}
            </details>
            {line.mapped !== null ? <div className="mt-1.5 flex gap-2">
              <Button size="xs" variant="outline" onClick={() => onLocate(line.mapped!)}>定位第 {line.mapped} 行</Button>
              {line.score !== null ? <Button size="xs" variant="ghost" onClick={() => onAdd({ side: 'head', path, line: line.mapped!,
                ruleId: value.model.id, ruleVersion: runId, evidenceKind: 'model-line', message: `${value.model.name} 排序第 ${index + 1} 位`,
                evidence: `${commit.sha} · ${path}:${line.mapped} · ${explanationLabels[value.kind]} ${line.score} · 权重 ${value.model.sha256}\n${line.source}` })}>加入审查记录</Button> : null}
            </div> : null}
          </li>)}
        </ol>
      </section>)}
    </> : null}
  </div>
}
