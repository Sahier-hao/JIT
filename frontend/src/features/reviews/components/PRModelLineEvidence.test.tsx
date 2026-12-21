import { render, screen } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { PRModelLineEvidence } from '@/features/reviews/components/PRModelLineEvidence'
import type { SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'
import type { PRLineRanking } from '@/features/reviews/lineRanking'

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
    headerHint: 'c', headerHintState: 'source-extension',
    commits: [{
      commitId: SOURCE.headSha,
      skippedFiles: [
        { path: 'src/two.h', reason: 'header-language-ambiguous' },
        { path: 'src/three.ts', reason: 'unsupported-language' },
      ],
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
  expect(screen.getByText(/未纳入文件 2/)).toBeInTheDocument()
  expect(screen.getByText(/C\/C\+\+ 头文件无法判定/)).toBeInTheDocument()
  expect(screen.getByText(/模型未声明此语言/)).toBeInTheDocument()
  expect(screen.getByText(/C\/C\+\+ 头文件：C · 按本次改动的源文件后缀判定/)).toBeVisible()
})

function scoreEvidence() {
  return {
    ...evidence(),
    commits: [{
      commitId: SOURCE.headSha,
      coverage: { covered: 3, candidates: 4, lineTruncations: 0 },
      skippedFiles: [],
      lines: [
        { path: 'src/one.ts', side: 'head', line: 1, text: 'value', revision: SOURCE.headSha, headLine: 1, score: 0, reason: null, tokens: [{ token: 'value', weight: -.1 }] },
        { path: 'src/one.ts', side: 'head', line: 2, text: 'value2', revision: SOURCE.headSha, headLine: 2, score: 2.9e-5, reason: null, tokens: [{ token: 'value2', weight: 2.9e-5 }] },
        { path: 'src/one.ts', side: 'head', line: 3, text: 'value3', revision: SOURCE.headSha, headLine: 3, score: .123456, reason: null, tokens: [{ token: 'value3', weight: .123456 }] },
        { path: 'src/one.ts', side: 'head', line: 4, text: 'value4', revision: SOURCE.headSha, headLine: 4, score: null, reason: 'no-token-contribution', tokens: [] },
      ],
    }],
  }
}

function rankingData(): PRLineRanking {
  return {
    snapshotId: 'v1', baseSha: SOURCE.baseSha, headSha: SOURCE.headSha, syncId: 'run-1',
    model: { modelId: 'model-1', name: 'JITLine · 我的训练', method: 'jitline-git-multilanguage-v1', sha256: 'c'.repeat(64) },
    explanationKind: 'lime-token-contribution',
    rule: { topPercent: 10, elevatedPercent: 30 },
    population: { scoredLines: 1, top: 1, elevated: 0, baseline: 0, allTied: false },
    lines: [{ path: 'src/two.ts', line: 7, score: .9, rank: 1, tier: 'top', tieGroupSize: 1, commitId: SOURCE.headSha, text: 'fixed' }],
    files: [{ path: 'src/two.ts', status: 'scored', reasonCodes: [], scoredLines: 1, unscoredLines: 0, unmappedLines: 0, patchComplete: true }],
  }
}

it('explains zero scores, preserves small values, collapses no-token lines and keeps focus support', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(scoreEvidence()))
  render(<PRModelLineEvidence source={SOURCE} path="src/one.ts" runs={[RUN]} selectedCommit={null}
                              focusLine={4} onLocate={vi.fn()} onAdd={vi.fn()}/>)
  expect(await screen.findByText(/本提交排序第 1 位 · 目标侧 1 行 · 0（无正向贡献）/)).toBeVisible()
  expect(screen.getByText(/本提交排序第 2 位 · 目标侧 2 行 · 0\.000029/)).toBeVisible()
  expect(screen.getByText(/本提交排序第 3 位 · 目标侧 3 行 · 0\.123/)).toBeVisible()
  expect(screen.queryByText(/0\.00000/)).not.toBeInTheDocument()
  expect(screen.getByText(/3\/4 行有词元贡献并参与排序/)).toBeVisible()
  expect(screen.getByText(/其余 1 行不计入排序/)).toBeVisible()
  expect(screen.getByText(/无词元贡献 1 行（该行没有出现在 LIME 解释中的词元，不计入排序）/)).toBeVisible()
  expect(screen.getByTestId('line-score-legend')).toHaveTextContent(/不是缺陷概率/)
  expect(screen.getByTestId('line-score-legend')).toHaveTextContent(/0 表示没有正向贡献词元/)
  const focused = document.querySelector('[data-ranking-line="head:4"]')
  expect(focused).toHaveAttribute('data-focused', 'true')
  expect(focused?.closest('details')).toHaveAttribute('open')
})

it('points to the highest positive line in another file when the current file has none', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(evidence()))
  const onOpenLocation = vi.fn()
  render(<PRModelLineEvidence source={SOURCE} path="src/one.ts" runs={[RUN]} selectedCommit={null}
                              ranking={rankingData()} onOpenLocation={onOpenLocation}
                              onLocate={vi.fn()} onAdd={vi.fn()}/>)
  expect(await screen.findByText(/当前文件没有正向贡献行/)).toBeVisible()
  expect(screen.getByText(/src\/two\.ts:7 最高（0\.9）/)).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: '打开 src/two.ts:7' }))
  expect(onOpenLocation).toHaveBeenCalledWith('src/two.ts', 7)
})
