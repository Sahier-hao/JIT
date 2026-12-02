import { render, screen } from '@/lib/test-utils'
import { expect, it, vi } from 'vitest'
import { PRModelLineEvidence } from '@/features/reviews/components/PRModelLineEvidence'
import type { SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'

const SOURCE: PRSnapshot = {
  number: 1, title: 'PR', author: 'author', url: 'https://github.com/example/project/pull/1',
  updatedAt: '2026-12-02T00:00:00Z', remoteState: 'open', snapshotId: 'v1', repositoryId: '11111111-1111-4111-8111-111111111111',
  owner: 'example', name: 'project', body: '', baseSha: 'b'.repeat(40), headSha: 'a'.repeat(40),
  baseBranch: 'main', headBranch: 'feature', baseRepository: 'example/project', headRepository: 'example/project',
  capturedAt: '2026-12-02T00:00:00Z', files: [], totalFiles: 1, filesComplete: true,
  commits: [{ sha: 'a'.repeat(40), message: 'change' }], totalCommits: 1, commitsComplete: true,
}

const RUN = {
  sync: { syncId: 'run-1', createdAt: '2026-12-02T00:00:00Z' },
  contextValid: true, scores: [], fileRisks: [], bindingLimitations: [],
} as unknown as SnapshotAnalysis

function evidence() {
  return {
    schema: 'pr-model-evidence-v1', snapshotId: 'v1', baseSha: SOURCE.baseSha, headSha: SOURCE.headSha,
    path: 'src/one.ts', syncId: 'run-1',
    model: { modelId: 'model-1', name: 'JITLine · 多语言试用', sha256: 'c'.repeat(64) },
    explanation: { kind: 'lime-token-contribution' },
    commits: [{
      commitId: SOURCE.headSha,
      lines: [
        { path: 'src/one.ts', side: 'head', line: 1, text: 'value', revision: SOURCE.headSha, headLine: 1, score: null, reason: 'no-token-contribution', tokens: [] },
        { path: 'src/one.ts', side: 'head', line: 2, text: 'value2', revision: SOURCE.headSha, headLine: 2, score: null, reason: 'truncated', tokens: [] },
        { path: 'src/one.ts', side: 'head', line: 3, text: 'value3', revision: SOURCE.headSha, headLine: 3, score: null, reason: 'ambiguous-token-boundary', tokens: [] },
      ],
    }],
  }
}

it('labels each gap reason instead of treating every missing score as an unmappable token', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(evidence()))
  render(<PRModelLineEvidence source={SOURCE} path="src/one.ts" runs={[RUN]} selectedCommit={null}
                              onLocate={vi.fn()} onAdd={vi.fn()}/>)
  expect(await screen.findByText(/无词元贡献/)).toBeVisible()
  expect(screen.getByText(/输入截断/)).toBeVisible()
  expect(screen.getByText(/词元边界无法映射/)).toBeVisible()
})
