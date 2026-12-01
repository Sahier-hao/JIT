import { expect, it } from 'vitest'
import { parseLineReviewEvidence, type LineEvidenceContext } from '@/features/research/lineEvidence'

const CONTEXT: LineEvidenceContext = {
  sourceKind: 'pr-snapshot',
  resourceId: 'snapshot-1',
  repositoryId: 'repository-1',
  commitId: 'a'.repeat(40),
  path: 'src/value.ts',
  side: 'head',
}

function evidence() {
  return {
    schema: 'line-review-evidence-v1',
    status: 'supported',
    reason: null,
    sourceKind: 'pr-snapshot',
    resourceId: 'snapshot-1',
    repositoryId: 'repository-1',
    commitId: 'a'.repeat(40),
    ref: 'a'.repeat(40),
    path: 'src/value.ts',
    side: 'head',
    language: 'typescript',
    coverage: { patchComplete: true, status: 'supported', addedLines: 2, eligibleLines: 2, skippedBlank: 0,
      textSource: 'patch', usesFullFile: false },
    explanationMethod: 'linear-logodds-line-v1',
    explanationUnit: 'logit',
    contributionCaveat: '行级特征贡献，不是缺陷原因。',
    artifactSha256: 'b'.repeat(64),
    intercept: -1,
    lines: [
      {
        rank: 1, path: 'src/value.ts', side: 'head', line: 12, text: 'return value',
        score: .8, logit: 1.386, languageContribution: .2,
        contributions: [
          { feature: 'lineLength', label: '行长', value: 12, weight: 2, contribution: 24, direction: 'increases' },
          { feature: 'return', label: 'return 语句', value: 1, weight: -1.4, contribution: -1.4, direction: 'decreases' },
        ],
        contributionTotal: 22.6, otherContribution: 22.6,
      },
      {
        rank: 2, path: 'src/value.ts', side: 'head', line: 3, text: 'const value = 1',
        score: .4, logit: -.405, languageContribution: .2,
        contributions: [],
        contributionTotal: 0, otherContribution: 0,
      },
    ],
    caveats: ['研究预览，不是缺陷概率。'],
  }
}

it('accepts logit contributions outside [-1,1] and binds immutable identity', () => {
  const parsed = parseLineReviewEvidence(evidence(), CONTEXT)
  expect(parsed.lines[0].contributions[0].contribution).toBe(24)
  expect(parsed.explanationUnit).toBe('logit')
  expect(parsed.lines.map(row => row.line)).toEqual([12, 3])
})

it('rejects mismatched identity, ordering and malformed contributions', () => {
  expect(() => parseLineReviewEvidence({ ...evidence(), commitId: 'c'.repeat(40) }, CONTEXT)).toThrow()
  const descending = evidence()
  descending.lines[0].score = .2
  expect(() => parseLineReviewEvidence(descending, CONTEXT)).toThrow()
  const direction = evidence()
  direction.lines[0].contributions[0].direction = 'decreases'
  expect(() => parseLineReviewEvidence(direction, CONTEXT)).toThrow()
})

it('requires unsupported evidence to have no rows', () => {
  const unsupported = {
    ...evidence(),
    status: 'unsupported-language',
    reason: 'unsupported-language',
    language: null,
    artifactSha256: null,
    intercept: null,
    lines: [],
  }
  expect(parseLineReviewEvidence(unsupported, CONTEXT).status).toBe('unsupported-language')
  expect(() => parseLineReviewEvidence({ ...unsupported, lines: evidence().lines }, CONTEXT)).toThrow()
})

it('accepts Java evidence with frozen model identity and real Git lines', () => {
  const context: LineEvidenceContext = { ...CONTEXT, path: 'src/main/java/org/apache/Token.java' }
  const payload = {
    ...evidence(),
    path: context.path,
    language: 'java',
    coverage: {
      ...evidence().coverage,
      supportedLanguages: ['java', 'javascript', 'typescript'],
      gitLines: true,
    },
    model: {
      id: 'line-model-java-v1',
      name: 'Java 行级研究模型',
      shortName: 'Java 行级模型',
      method: 'linear-logodds-line-v1',
      version: 'line-preview-model-v1',
      languages: ['java'],
      status: 'research-preview',
      evidence: 'docs/evidence/add-java-line-review-model/README.md',
      artifactSha256: 'b'.repeat(64),
      generatedAt: '2026-12-01T00:00:00Z',
      training: { repos: ['kamei14-git-v2-commons-lang'], commits: 105, samples: 1093, positives: 639 },
      holdout: { repo: null, repos: ['kamei14-git-v2-commons-lang'], commits: 27, samples: 203, positives: 92, kind: 'commit' },
      metrics: { rocAuc: 0.76, prAuc: 0.74, brier: 0.2, randomPrAuc: 0.45 },
      localization: { proxy: true, top5: 1, recallAt20PercentLines: 0.4 },
      limitations: ['同仓库留出，不是未见仓库。'],
    },
    attribution: { kind: 'log-odds', label: '行内特征 log-odds 贡献', unit: 'logit', available: true },
    lines: evidence().lines.map(row => ({ ...row, path: context.path })),
  }
  const parsed = parseLineReviewEvidence(payload, context)
  expect(parsed.language).toBe('java')
  expect(parsed.model?.id).toBe('line-model-java-v1')
  expect(parsed.model?.artifactSha256).toBe(payload.artifactSha256)
  expect(parsed.lines.map(row => row.line)).toEqual([12, 3])
  expect(parsed.attribution.kind).toBe('log-odds')
})

it('rejects a model identity whose artifact or method differs from the evidence', () => {
  const payload = {
    ...evidence(),
    model: {
      id: 'line-model-v1', name: 'JS/TS', shortName: 'JS/TS', method: 'linear-logodds-line-v1',
      version: 'line-preview-model-v1', languages: ['javascript', 'typescript'], status: 'research-preview',
      evidence: null, artifactSha256: 'c'.repeat(64), generatedAt: null,
      training: { repos: [], commits: 1, samples: 1, positives: 1 },
      holdout: { repo: null, repos: [], commits: 1, samples: 1, positives: 1, kind: null },
      metrics: { rocAuc: null, prAuc: null, brier: null, randomPrAuc: null },
      localization: { proxy: false, top5: null, recallAt20PercentLines: null },
      limitations: [],
    },
  }
  expect(() => parseLineReviewEvidence(payload, CONTEXT)).toThrow()
})

it('accepts a sorting-only attribution without fabricating contributions', () => {
  const payload = {
    ...evidence(),
    attribution: { kind: 'line-score', label: '逐行排序分', unit: 'score', available: false },
    lines: evidence().lines.map(row => ({ ...row, contributions: [], contributionTotal: 0, otherContribution: 0 })),
  }
  const parsed = parseLineReviewEvidence(payload, CONTEXT)
  expect(parsed.attribution).toEqual({ kind: 'line-score', label: '逐行排序分', unit: 'score', available: false })
  expect(parsed.lines.every(row => row.contributions.length === 0)).toBe(true)
})
