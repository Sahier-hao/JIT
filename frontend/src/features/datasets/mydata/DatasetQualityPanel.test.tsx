import { render, screen } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { DatasetQualityPanel } from '@/features/datasets/mydata/DatasetQualityPanel'

const MANIFEST = 'a'.repeat(64)

function report(comparison: Record<string, unknown> | null = null) {
  return {
    reportId: 'dataset-quality-v1',
    datasetVersion: 'demo-2026-01-01_2026-10-01',
    manifestSha256: MANIFEST,
    generatedAt: '2026-12-11T00:00:00Z',
    schemaName: 'kamei14-git-v2',
    source: {
      kind: 'repository', schemaName: 'kamei14-git-v2', rawRows: 20,
      includedRows: 18, evaluatedRows: 20, parseErrors: 0,
      evidenceSource: 'manifest', curationSourceVersion: 'source-version',
    },
    dimensions: [
      {
        id: 'completeness', title: '完整性', status: 'problem',
        summary: { pass: 1, attention: 0, problem: 1, not_recorded: 1 },
        checks: [
          {
            id: 'completeness.field_missing.la', dimension: 'completeness',
            title: '字段 la 缺失', description: '入模字段在原始 CSV 中为空或不可解析的行。',
            hits: 2, total: 20, ratio: 0.1, status: 'problem',
            thresholds: { passAt: 0, attentionAt: 0.05 },
            examples: [{ commitId: 'b'.repeat(40), detail: '字段 la 为空或不可解析' }],
            references: [{ title: 'Shepperd et al. 2013', url: 'https://doi.org/10.1109/TSE.2013.11' }],
            cleaningRules: [{ id: 'drop-missing', fields: ['la'] }], note: null,
          },
          {
            id: 'completeness.timestamp_missing', dimension: 'completeness',
            title: '时间戳缺失', description: '作者时间缺失或无法解析的原始行。',
            hits: 0, total: 20, ratio: 0, status: 'pass',
            thresholds: { passAt: 0, attentionAt: 0.01 },
            examples: [], references: [], cleaningRules: null, note: null,
          },
          {
            id: 'completeness.label_immature', dimension: 'completeness',
            title: '未成熟标签', description: '逐提交状态中未成熟的标签比例。',
            hits: null, total: null, ratio: null, status: 'not_recorded',
            thresholds: { passAt: 0.1, attentionAt: 0.3 },
            examples: [], references: [], cleaningRules: null, note: '该版本未记录逐提交标签状态',
          },
        ],
      },
      {
        id: 'consistency', title: '一致性', status: 'attention',
        summary: { pass: 1, attention: 1, problem: 0, not_recorded: 0 },
        checks: [{
          id: 'consistency.fix_field_mismatch', dimension: 'consistency',
          title: 'fix 与 SZZ 修复集合', description: 'fix 字段与 SZZ 修复集合不一致的纳入行。',
          hits: 3, total: 18, ratio: 0.1667, status: 'attention',
          thresholds: { passAt: 0.15, attentionAt: 0.35 },
          examples: [], references: [], cleaningRules: null, note: 'fix=1 但 SZZ 未识别 3 行；fix=0 但 SZZ 识别 0 行',
        }],
      },
      {
        id: 'accuracy', title: '准确性', status: 'pass',
        summary: { pass: 1, attention: 0, problem: 0, not_recorded: 0 },
        checks: [{
          id: 'accuracy.fix_source_keyword', dimension: 'accuracy',
          title: '修复识别来源', description: '仅关键词识别的修复信号占全部修复信号的比例。',
          hits: 1, total: 10, ratio: 0.1, status: 'pass',
          thresholds: { passAt: 0.3, attentionAt: 0.6 },
          examples: [], references: [], cleaningRules: null, note: null,
        }],
      },
    ],
    checks: [],
    limitations: ['未成熟标签：该版本未记录逐提交标签状态'],
    comparison,
  }
}

afterEach(() => vi.restoreAllMocks())

it('renders three dimension cards and expands examples with a cleaning action', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(report()))
  const onClean = vi.fn()
  render(<DatasetQualityPanel version="demo" onClean={onClean}/>)

  expect(await screen.findByRole('heading', { name: '完整性' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '一致性' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '准确性' })).toBeVisible()
  expect(screen.getByText('dataset-quality-v1')).toBeVisible()

  const user = userEvent.setup()
  await user.click(screen.getByText('字段 la 缺失'))
  expect(screen.getByText('字段 la 为空或不可解析')).toBeVisible()
  expect(screen.getByRole('link', { name: /Shepperd et al. 2013/ })).toHaveAttribute(
    'href', 'https://doi.org/10.1109/TSE.2013.11')
  await user.click(screen.getByRole('button', { name: '用此规则预览清洗' }))
  expect(onClean).toHaveBeenCalledWith([{ id: 'drop-missing', fields: ['la'] }])
})

it('shows missing facts and does not offer a cleaning rule for them', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(report()))
  render(<DatasetQualityPanel version="demo"/>)
  expect(await screen.findByText('未记录：未成熟标签')).toBeVisible()
  expect(screen.queryByRole('button', { name: '用此规则预览清洗' })).not.toBeInTheDocument()
})

it('loads the source report and shows per-check deltas', async () => {
  const source = report({
    available: true,
    sourceVersion: 'source-version',
    sourceManifestSha256: 'c'.repeat(64),
    reason: null,
    checks: [{
      id: 'completeness.field_missing.la', dimension: 'completeness',
      sourceStatus: 'attention', status: 'problem',
      sourceHits: 1, hits: 2, deltaHits: 1,
      sourceRatio: 0.05, ratio: 0.1, deltaRatio: 0.05,
    }],
    dimensions: [],
  })
  const fetch = vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(Response.json(report()))
    .mockResolvedValueOnce(Response.json(source))
  render(<DatasetQualityPanel version="demo" sourceVersion="source-version"/>)

  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: '对比来源版本' }))
  expect(await screen.findByText('较来源 +1')).toBeVisible()
  expect(screen.getByRole('button', { name: '隐藏来源对比' })).toBeVisible()
  expect(String(fetch.mock.calls[1][0])).toContain('compareTo=source-version')
})

it('reports a contract failure and retries', async () => {
  vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(Response.json({ unexpected: true }))
    .mockResolvedValueOnce(Response.json(report()))
  render(<DatasetQualityPanel version="demo"/>)
  expect(await screen.findByRole('alert')).toHaveTextContent('服务返回的数据与约定不一致')
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '重新读取' }))
  expect(await screen.findByRole('heading', { name: '完整性' })).toBeVisible()
})
