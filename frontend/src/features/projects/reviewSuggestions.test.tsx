import { render, screen, waitFor } from '@/lib/test-utils'
import { afterEach, expect, it, vi } from 'vitest'

import { CommitReviewSuggestions } from '@/features/projects/components/CommitReviewSuggestions'
import { parseSuggestions, type SuggestionContext } from '@/features/projects/reviewSuggestions'

const context: SuggestionContext = {
  repositoryId: '11111111-1111-4111-8111-111111111111',
  viewSyncId: '22222222-2222-4222-8222-222222222222',
  commitId: 'a'.repeat(40),
  path: 'src/main/java/demo/ReviewHandler.java',
  method: 'occlusion-mean-v1',
}

function body(overrides: Record<string, unknown> = {}) {
  return {
    ...context,
    path: 'src/main/java/demo/ReviewHandler.java',
    explanation: {
      status: 'supported', method: 'occlusion-mean-v1', unit: 'probability',
      generatedAt: '2026-12-13T00:00:00Z', reasonCode: null, reason: null,
    },
    templateVersion: 'commit-template-v1',
    suggestionSources: {
      rule: { implemented: true, version: 'rule-suggestions-v1' },
      template: { implemented: true, version: 'commit-template-v1' },
      llm: { implemented: false, version: null },
    },
    suggestions: [{
      source: 'template', templateVersion: 'commit-template-v1',
      suggestionId: 'commit-template-la-v1', title: '核对新增代码',
      rationale: '新增行数（la）本次值 120，基线 20，对分数贡献 +0.310（推高分数）。检查新增代码是否涉及多个独立改动，再决定是否拆分提交或分文件审查。',
      feature: 'la', featureLabel: '新增行数', value: 120, baseline: 20,
      delta: 0.31, direction: 'increases', explanationMethod: 'occlusion-mean-v1',
    }],
    defectTypes: {
      status: 'available', scope: 'file', path: 'src/main/java/demo/ReviewHandler.java',
      evidenceCount: 2,
      types: [{ type: 'performance', label: '性能', count: 2, confidence: 'high',
        confidenceLabel: '高', fixCommits: ['f'.repeat(40)] }],
    },
    limitations: ['模板建议来自已保存模型解释。'],
    ...overrides,
  }
}

afterEach(() => vi.restoreAllMocks())

it('parses template suggestions with source and defect evidence', () => {
  const parsed = parseSuggestions(body(), { ...context, method: 'occlusion-mean-v1', path: 'src/main/java/demo/ReviewHandler.java' })
  expect(parsed.suggestions[0].source).toBe('template')
  expect(parsed.suggestions[0].delta).toBeCloseTo(0.31)
  expect(parsed.defectTypes.types[0].label).toBe('性能')
  expect(parsed.suggestionSources.llm.implemented).toBe(false)
})

it('rejects suggestions from another commit or version', () => {
  expect(() => parseSuggestions(body({ commitId: 'b'.repeat(40) }), context)).toThrow()
  expect(() => parseSuggestions(body({ viewSyncId: 'other' }), context)).toThrow()
  expect(() => parseSuggestions(body({ repositoryId: 'other' }), context)).toThrow()
})

it('rejects a mismatched file, explanation method, source, version or contribution', () => {
  const original = body()
  for (const unit of [null, 'unknown']) {
    expect(() => parseSuggestions(body({ explanation: { ...original.explanation, unit } }), context)).toThrow()
  }
  expect(() => parseSuggestions(original, { ...context, path: 'another.java' })).toThrow()
  expect(() => parseSuggestions(original, { ...context, method: 'linear-logodds-v1' })).toThrow()
  expect(() => parseSuggestions(body({ defectTypes: { ...original.defectTypes, path: 'other.java' } }), context)).toThrow()
  for (const change of [{ source: 'llm' }, { templateVersion: 'other' }, { direction: 'decreases' },
    { baseline: null }, { explanationMethod: 'tree-shap-v1' }]) {
    const result = body({ suggestions: [{ ...original.suggestions[0], ...change }] })
    expect(() => parseSuggestions(result, context)).toThrow()
  }
})

it('renders the fixed template suggestion, values and defect types', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(body()), { status: 200 }))
  render(<CommitReviewSuggestions context={context} method="occlusion-mean-v1"
    path="src/main/java/demo/ReviewHandler.java" status="supported"/>)
  await waitFor(() => expect(screen.getByText('基于模型解释的模板建议')).toBeInTheDocument())
  expect(screen.getByText('核对新增代码')).toBeInTheDocument()
  expect(screen.getByText(/新增行数（la）本次值 120，基线 20，对分数贡献 \+0\.310（推高分数）/)).toBeInTheDocument()
  expect(screen.getByText('occlusion-mean-v1 · 分数变化')).toBeVisible()
  expect(screen.getByText('commit-template-v1')).toBeInTheDocument()
  expect(screen.getByText(/性能 × 2 · 高/)).toBeInTheDocument()
  expect(screen.getByText('类型由 SZZ 修复证据推断，未经人工确认。')).toBeInTheDocument()
})

it('shows the real missing-evidence state instead of inventing types', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(body({
    defectTypes: { status: 'no-evidence', scope: 'file', path: 'src/main/java/demo/ReviewHandler.java', types: [], evidenceCount: 0 },
    suggestions: [],
    explanation: { status: 'supported', method: 'occlusion-mean-v1', unit: 'probability',
      generatedAt: '2026-12-13T00:00:00Z', reasonCode: 'NO_KAMEI_CONTRIBUTION',
      reason: '本次解释没有可用的 Kamei 字段贡献，未生成模板建议。' },
  })), { status: 200 }))
  render(<CommitReviewSuggestions context={context} method="occlusion-mean-v1"
    path="src/main/java/demo/ReviewHandler.java" status="supported"/>)
  await waitFor(() => expect(screen.getByText('无历史修复证据')).toBeInTheDocument())
  expect(screen.getByText('本次解释没有可用的 Kamei 字段贡献，未生成模板建议。')).toBeInTheDocument()
})

it('does not request suggestions when the explanation is not supported', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch')
  render(<CommitReviewSuggestions context={context} method="occlusion-mean-v1"
    path="src/main/java/demo/ReviewHandler.java" status="not-generated"/>)
  await Promise.resolve()
  expect(fetch).not.toHaveBeenCalled()
  expect(screen.queryByText('基于模型解释的模板建议')).not.toBeInTheDocument()
})
