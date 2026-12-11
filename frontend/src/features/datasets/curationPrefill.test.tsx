import { render, screen, waitFor, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { CurationPage } from '@/features/datasets/pages/CurationPage'
import { prefilledSteps } from '@/features/datasets/curationEditor'
import { decodeCurationRecipe, encodeCurationRecipe } from '@/features/datasets/qualityContract'
import type { UserDataset } from '@/features/account/userClient'

const DATASET = {
  version: 'demo-2026-01-01_2026-10-01', dataset: 'demo', schema: 'kamei14-git-v2',
  timeRange: { start: '2026-01-01T00:00:00Z', end: '2026-10-01T00:00:00Z' },
  quality: { rawRows: 20, includedRows: 18, positiveLabels: 5, excluded: {} },
  file: { name: 'demo.csv', sha256: 'a'.repeat(64), bytes: 100 },
  source: { url: 'https://github.com/example/demo' }, labelRule: 'szz-full-v1', limitations: [],
  mine: true, shared: false, usage: 'branch', fieldCount: 2, featureFields: ['la', 'nf'],
  timestamps: { registeredAt: null, builtAt: null, importedAt: null, ownedAt: null },
} as unknown as UserDataset

const SPLIT = {
  datasetVersion: DATASET.version, schemaName: 'kamei14-git-v2', timezone: 'UTC', datasetRecords: 18,
  preset: { id: 'temporal-70-15-15', ratios: { train: 70, validation: 15, test: 15 }, timezone: 'UTC' },
  available: true, reason: null,
  partitions: { train: { records: 12, positives: 3, start: '2026-01-01', end: '2026-06-01' },
    validation: { records: 3, positives: 1, start: '2026-06-02', end: '2026-08-01' },
    test: { records: 3, positives: 1, start: '2026-08-02', end: '2026-10-01' } },
}

afterEach(() => vi.restoreAllMocks())

it('keeps rules that match the current schema and drops unknown fields', () => {
  const steps = prefilledSteps(DATASET, {
    version: 2,
    rules: [
      { id: 'drop-missing', fields: ['la', 'unknown'] },
      { id: 'keep-date', start: '2024-01-01' },
      { id: 'min-value', field: 'la', value: 0 },
      { id: 'keep-range', field: 'nf', min: 1 },
      { id: 'quantile-range', field: 'missing', lower: 0.1, upper: 0.9 },
    ],
  })
  expect(steps.map(step => step.rule)).toEqual([
    { id: 'drop-missing', fields: ['la'] },
    { id: 'keep-date', start: '2024-01-01' },
    { id: 'min-value', field: 'la', value: 0 },
    { id: 'keep-range', field: 'nf', min: 1 },
  ])
})

it('round-trips a recipe through the URL-safe encoding', () => {
  const recipe = { version: 2 as const, rules: [{ id: 'drop-duplicates' }] }
  expect(decodeCurationRecipe(encodeCurationRecipe(recipe))).toEqual(recipe)
  expect(decodeCurationRecipe('not-base64')).toBeNull()
})

it('prefills the cleaning page from the quality report and still requires a preview', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, options) => {
    const value = String(input)
    if (value.includes('/api/v1/user/datasets?scope=')) return Response.json({ datasets: [DATASET] })
    if (value.includes('/curation/preview') && options?.method === 'POST') return Response.json({
      sourceVersion: DATASET.version, recipeSha256: 'c'.repeat(64),
      stats: { rawRows: 20, includedRows: 18, excludedRows: 2, positiveLabels: 5, timeRange: null, excluded: { missing: 2 }, sampleExcluded: [] },
      beforeStats: { rawRows: 20, includedRows: 20, excludedRows: 0, positiveLabels: 6, timeRange: null, excluded: {}, sampleExcluded: [] },
      featureComparison: [], steps: [],
    })
    if (value.includes('/split-preview')) return Response.json(SPLIT)
    return Response.json({})
  })
  const recipe = encodeCurationRecipe({
    version: 2,
    rules: [{ id: 'drop-missing', fields: ['la'] }],
  })
  render(<CurationPage version={DATASET.version} recipe={recipe} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)

  expect(await screen.findByText('已从质量评价预填 1 条清洗规则，先预览再生成。')).toBeVisible()
  const panel = screen.getByRole('region', { name: '清洗与预处理' })
  expect(within(panel).getByText('删除缺失字段')).toBeVisible()
  expect(within(panel).getByRole('button', { name: '生成新版本' })).toBeDisabled()
  const user = userEvent.setup()
  await user.click(within(panel).getByRole('button', { name: '预览结果' }))
  await waitFor(() => expect(within(panel).getByRole('button', { name: '生成新版本' })).toBeEnabled())
})
