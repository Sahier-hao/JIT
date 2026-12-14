import { render, screen, waitFor } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { response } from '@/features/projects/projectActivity.fixture'
import { SzzFlowPanel } from '@/features/datasets/mydata/SzzFlowPanel'

afterEach(() => vi.restoreAllMocks())

function flow(overrides: Record<string, unknown> = {}) {
  return {
    schema: 'dataset-szz-flow-v1', version: 'demo-v1', dataset: 'demo', available: true, reason: null,
    rule: 'szz-full-v1', mode: 'full',
    source: { publisher: 'collected', url: 'https://github.com/example/repo', revision: 'a'.repeat(40), branch: 'main' },
    windows: {
      sampleWindow: { since: '2024-01-01', until: '2024-01-31', startEpoch: 1704067200, endEpoch: 1706659200 },
      observationWindow: { fromEpoch: 1704067200, throughEpoch: 1706659200, through: '2024-01-31' },
      observedThrough: 1706659200, observedThroughIso: '2024-01-31T00:00:00Z', maturityDays: 90,
      revision: 'a'.repeat(40), historyStatus: 'complete',
      coverage: { complete: true, truncated: false, historyBounded: false },
    },
    labelCounts: { positive: 2, unobserved: 3, immature: 1 },
    stats: { fixCommits: 3, evidencePairs: 2, unresolvedRanges: 1, outsideWindow: 4, truncated: false },
    defectTypes: {
      rule: 'defect-type-rules-v1', available: true, reason: null, source: 'szz',
      taxonomy: [
        { key: 'security', label: '安全', english: 'Security' },
        { key: 'performance', label: '性能', english: 'Performance' },
        { key: 'unclassified', label: '未分类', english: 'Unclassified' },
      ],
      counts: { security: 0, performance: 2, unclassified: 1 }, classified: 2, unclassified: 1, total: 3,
      confidence: { high: 1, medium: 1, low: 1, none: 0 }, sources: {}, issueMetadata: {},
      items: {
        total: 2, offset: 0, limit: 20, type: null,
        items: [{
          fixCommit: 'b'.repeat(40), subject: 'fix: slow query', primary: 'performance',
          types: ['performance', 'database'], confidence: 'high', issueMetadata: 'snapshot',
          fixTime: '2024-01-03T00:00:00Z', rule: 'defect-type-rules-v1', issueRefs: [12],
          signals: [{ type: 'performance', source: 'issue-label', word: 'performance', match: 'performance', issue: 12, issueKind: 'issue' }],
        }],
      },
    },
    flow: {
      current: {
        mode: 'full', rule: 'szz-full-v1', title: '完整 SZZ', summary: '完整流程说明。',
        steps: ['固定 revision', '识别修复'], differences: ['使用 issue 元数据'],
      },
      methods: ['full', 'line', 'simple'].map(mode => ({
        mode, rule: `szz-${mode}-v1`, title: `${mode} 方法`, summary: `${mode} 摘要`,
        steps: ['步骤一', '步骤二'], differences: [`${mode} 差异`],
      })),
      steps: [
        { id: 'revision', title: '固定 revision 与观察窗', detail: '记录固定 SHA。', value: 'a'.repeat(40), unit: null, state: 'observed' },
        { id: 'blame', title: '变更行回溯', detail: '按删除/修改行回溯。', value: 2, unit: '条证据', state: 'observed' },
        { id: 'filter', title: '噪声与预算过滤', detail: '记录截断。', value: 0, unit: '个跳过', state: 'truncated' },
      ],
    },
    evidence: {
      total: 12, offset: 0, limit: 10, source: 'file',
      items: [{
        introducedCommit: 'a'.repeat(40), fixCommit: 'b'.repeat(40), path: 'pkg/a.py', oldPath: null,
        lineRanges: [[3, 4]], parentRanges: [[8, 9]], fixTime: '2024-01-03T00:00:00Z',
        fixSource: 'issue', issueRefs: [12],
      }],
    },
    signals: {
      total: 1,
      items: [{
        fixCommit: 'b'.repeat(40), source: 'issue', issueRefs: [12],
        issues: [{ number: 12, title: 'repair parser', state: 'closed', labels: ['bug'], kind: 'issue', url: null }],
        fixTime: '2024-01-03T00:00:00Z', metadataStatus: 'snapshot',
      }],
    },
    gaps: [{
      code: 'unresolved-ranges', label: '未解析行区间', count: 1,
      message: '部分行未能回溯。',
    }],
    comparisons: [{
      version: 'line-v1', rule: 'szz-line-v1', mode: 'line', revision: 'a'.repeat(40),
      stats: { fixCommits: 2, labeledCommits: 1, evidencePairs: 1, unresolvedRanges: 0, truncated: false },
      labelCounts: { positive: 1 },
    }],
    ...overrides,
  }
}

it('renders the SZZ steps, gaps, evidence, metadata and real run comparisons', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(flow()))
  render(<SzzFlowPanel version="demo-v1"/>)
  expect(await screen.findByText('固定 revision 与观察窗')).toBeVisible()
  expect(screen.getAllByText('SZZ 标签流程').length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText(/未解析行区间/)).toBeVisible()
  expect(screen.getByText('pkg/a.py')).toBeVisible()
  expect(screen.getByText('3–4')).toBeVisible()
  expect(screen.getAllByText('issue 类型确认').length).toBeGreaterThanOrEqual(1)
  await userEvent.click(screen.getByText('修复信号与 issue 元数据（1）'))
  expect(screen.getByText(/repair parser/)).toBeVisible()
  expect(screen.getByText('line 方法')).toBeVisible()
  expect(screen.getByText('同来源、同 revision、同样本窗的运行')).toBeVisible()
  expect(screen.getByText('line-v1')).toBeVisible()
  expect(fetch.mock.calls[0][0]).toContain('/api/v1/user/datasets/demo-v1/szz?offset=0&limit=10')
  expect(screen.getAllByText('缺陷类型').length).toBeGreaterThanOrEqual(1)
  expect(screen.getAllByText('性能').length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText('issue 标签 · performance · #12')).toBeVisible()
})

it('filters fix commits by defect type', async () => {
  const calls: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    calls.push(String(input))
    return response(flow())
  })
  render(<SzzFlowPanel version="demo-v1"/>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: /性能/ }))
  await waitFor(() => expect(calls.some(url => url.includes('type=performance'))).toBe(true))
})

it('shows no type information for a legacy flow payload', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(flow({ defectTypes: undefined })))
  render(<SzzFlowPanel version="legacy-v1"/>)
  expect(await screen.findByText('这个版本没有缺陷类型记录。')).toBeVisible()
})

it('shows CSV-provided type counts even when the SZZ flow is unavailable', async () => {
  const base = flow()
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(flow({
    available: false, rule: null, mode: null,
    reason: { code: 'no-collection', message: '这个版本来自 CSV 导入或旧数据，没有 Git 采集与 SZZ 流程记录。' },
    flow: { current: null, methods: base.flow.methods, steps: [] },
    evidence: { total: 0, offset: 0, limit: 10, source: null, items: [] },
    gaps: [], comparisons: [],
    defectTypes: {
      ...base.defectTypes, rule: 'defect-type-rules-v2', source: 'csv',
      total: 1, classified: 1, unclassified: 0,
      counts: { ...base.defectTypes.counts, performance: 1 },
      reason: { code: 'csv-defect-types', message: '类型来自导入 CSV 的 defect_type 列，没有修复提交下钻。' },
      items: { total: 0, offset: 0, limit: 20, type: null, items: [] },
    },
  })))
  render(<SzzFlowPanel version="imported-v1"/>)
  expect(await screen.findByText(/CSV 列记录 1/)).toBeVisible()
  expect(screen.queryByText(/defect-type-rules-v2/)).not.toBeInTheDocument()
  expect(screen.queryByText('修复提交 1')).not.toBeInTheDocument()
})

it('pages evidence without changing the selected version', async () => {
  const calls: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    calls.push(String(input))
    return response(flow())
  })
  render(<SzzFlowPanel version="demo-v1"/>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: /下一页/ }))
  await waitFor(() => expect(calls.some(url => url.includes('offset=10'))).toBe(true))
})

it('shows an explicit missing state for imported CSV and still compares method definitions', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(flow({
    available: false, rule: null, mode: null,
    reason: { code: 'no-collection', message: '这个版本来自 CSV 导入或旧数据，没有 Git 采集与 SZZ 流程记录。' },
    flow: { current: null, methods: flow().flow.methods, steps: [] },
    evidence: { total: 0, offset: 0, limit: 10, source: null, items: [] },
    gaps: [], comparisons: [],
  })))
  render(<SzzFlowPanel version="imported-v1"/>)
  expect((await screen.findAllByText(/没有 Git 采集与 SZZ 流程记录/)).length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText('full 方法')).toBeVisible()
  expect(screen.getByText('只有一种运行记录；以下只比较流程差异')).toBeVisible()
  expect(screen.queryByText('引入与修复证据')).not.toBeInTheDocument()
})
