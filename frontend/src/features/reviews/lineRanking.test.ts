import { describe, expect, it } from 'vitest'
import { ContractError } from '@/lib/apiContract'
import { fileStatusText, formatLineScore, formatScoreNumber, formatSignedScore, highestPositiveLine, lineScoreLegend, parseLineRanking, positiveLinesByFile, rankingLinesByFile } from '@/features/reviews/lineRanking'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'

const SOURCE: PRSnapshot = {
  number: 7, title: 'Ranking', author: 'author', url: 'https://github.com/example/project/pull/7',
  updatedAt: '2026-12-12T00:00:00Z', remoteState: 'open', snapshotId: 'snap-1',
  repositoryId: 'repo-1', owner: 'example', name: 'project', body: '',
  baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40), baseBranch: 'main', headBranch: 'feature',
  baseRepository: 'example/project', headRepository: 'example/project',
  capturedAt: '2026-12-12T00:00:00Z', filesComplete: true, totalFiles: 2,
  commitsComplete: true, totalCommits: 1, commits: [{ sha: 'b'.repeat(40), message: 'change' }],
  files: [
    { path: 'src/a.ts', previousPath: null, blobSha: 'c'.repeat(40), status: 'modified', additions: 2, deletions: 0, patch: '', patchComplete: true },
    { path: 'src/b.ts', previousPath: null, blobSha: 'd'.repeat(40), status: 'modified', additions: 1, deletions: 0, patch: '', patchComplete: true },
  ],
}

function payload() {
  return {
    schema: 'pr-line-ranking-v1', snapshotId: SOURCE.snapshotId,
    baseSha: SOURCE.baseSha, headSha: SOURCE.headSha, syncId: 'run-1',
    model: { modelId: 'model-1', method: 'm', name: 'JIT-Fine · 跨语言试用', sha256: 'e'.repeat(64), releaseState: 'trial' },
    explanation: { kind: 'cls-attention' },
    rule: { id: 'pr-line-tier-v1', topPercent: 10, elevatedPercent: 30 },
    population: { scoredLines: 3, top: 1, elevated: 1, baseline: 1, allTied: false },
    lines: [
      { path: 'src/a.ts', line: 10, score: 0.9, rank: 1, tier: 'top', tieGroupSize: 1, commitId: SOURCE.headSha, text: 'a10' },
      { path: 'src/b.ts', line: 2, score: 0.5, rank: 2, tier: 'elevated', tieGroupSize: 1, commitId: SOURCE.headSha, text: 'b2' },
      { path: 'src/a.ts', line: 11, score: 0.1, rank: 3, tier: 'baseline', tieGroupSize: 1, commitId: SOURCE.headSha, text: 'a11' },
    ],
    files: [
      { path: 'src/a.ts', status: 'scored', reasonCodes: [], scoredLines: 2, unscoredLines: 0, unmappedLines: 0, patchComplete: true },
      { path: 'src/b.ts', status: 'scored', reasonCodes: ['truncated'], scoredLines: 1, unscoredLines: 1, unmappedLines: 0, patchComplete: true },
    ],
  }
}

describe('parseLineRanking', () => {
  it('keeps PR-wide tiers and per-file status reasons', () => {
    const ranking = parseLineRanking(payload(), SOURCE, 'run-1')
    expect(ranking.population).toEqual({ scoredLines: 3, top: 1, elevated: 1, baseline: 1, allTied: false })
    expect(ranking.model.name).toContain('JIT-Fine')
    expect([...rankingLinesByFile(ranking, 'src/a.ts').keys()]).toEqual([10, 11])
    expect(fileStatusText(ranking.files[1])).toBe('已纳入 PR 行级排序 · 输入截断')
  })

  it('rejects a ranking from another snapshot or run', () => {
    expect(() => parseLineRanking(payload(), SOURCE, 'run-2')).toThrow(ContractError)
    expect(() => parseLineRanking({ ...payload(), headSha: 'f'.repeat(40) }, SOURCE, 'run-1')).toThrow(ContractError)
  })

  it('rejects count, duplicate or out-of-snapshot rows', () => {
    const wrongCount = payload()
    wrongCount.population.top = 2
    expect(() => parseLineRanking(wrongCount, SOURCE, 'run-1')).toThrow(ContractError)
    const duplicate = payload()
    duplicate.lines[1] = { ...duplicate.lines[1], path: 'src/a.ts', line: 10 }
    expect(() => parseLineRanking(duplicate, SOURCE, 'run-1')).toThrow(ContractError)
    const outside = payload()
    outside.lines[0].path = 'src/other.ts'
    expect(() => parseLineRanking(outside, SOURCE, 'run-1')).toThrow(ContractError)
  })

  it('formats line scores without truncating tiny values and explains zero for LIME', () => {
    expect(formatScoreNumber(0)).toBe('0')
    expect(formatScoreNumber(.123456)).toBe('0.123')
    expect(formatScoreNumber(2.9e-5)).toBe('0.000029')
    expect(formatScoreNumber(1)).toBe('1')
    expect(formatSignedScore(-.012345)).toBe('-0.0123')
    expect(formatLineScore(0, 'lime-token-contribution')).toBe('0（无正向贡献）')
    expect(formatLineScore(0, 'line-classifier-score')).toBe('0')
    expect(formatLineScore(null, 'lime-token-contribution')).toBe('无行分')
    expect(lineScoreLegend('lime-token-contribution')).toContain('不是缺陷概率')
    expect(lineScoreLegend('lime-token-contribution')).toContain('不参与排序')
    expect(lineScoreLegend('commit-message')).toBeNull()
  })

  it('finds the highest positive line and per-file positive lines from PR-wide ranking', () => {
    const ranking = parseLineRanking(payload(), SOURCE, 'run-1')
    expect(highestPositiveLine(ranking)).toMatchObject({ path: 'src/a.ts', line: 10, score: .9 })
    expect(positiveLinesByFile(ranking, 'src/a.ts').map(line => line.line)).toEqual([10, 11])
    expect(positiveLinesByFile(ranking, 'src/b.ts').map(line => line.line)).toEqual([2])
    expect(highestPositiveLine(undefined)).toBeUndefined()
  })
})
