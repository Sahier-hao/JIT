import { render, screen, waitFor } from '@/lib/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { MyDataPage } from '@/features/datasets/pages/MyDataPage'
import { resetCriticalContentReady } from '@/lib/contentPriority'

afterEach(() => {
  resetCriticalContentReady()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const DATASET = {
  version: 'kamei14-git-v2-demo-2026-01-01_2026-10-01', dataset: 'demo', schema: 'kamei14-git-v2',
  timeRange: { start: '2026-01-01T00:00:00Z', end: '2026-10-01T00:00:00Z' },
  quality: { rawRows: 20, includedRows: 18, positiveLabels: 5, excluded: { merges: 2 } },
  file: { name: 'demo.csv', sha256: 'a'.repeat(64), bytes: 100 },
  source: { url: 'https://github.com/example/demo' }, labelRule: 'szz-full-v1', limitations: [],
  mine: true, shared: false, usage: 'branch', fieldCount: 14, featureFields: ['ns', 'la', 'nf'],
  timestamps: { registeredAt: '2026-10-01T00:00:00Z', builtAt: '2026-10-01T00:00:00Z', importedAt: null, ownedAt: '2026-10-01T00:00:00Z' },
}
const SPLIT = {
  datasetVersion: DATASET.version, schemaName: 'kamei14-git-v2', timezone: 'UTC', datasetRecords: 18,
  preset: { id: 'temporal-70-15-15', ratios: { train: 70, validation: 15, test: 15 }, timezone: 'UTC' },
  available: true, reason: null,
  partitions: { train: { records: 12, positives: 3, start: '2026-01-01', end: '2026-06-01' },
    validation: { records: 3, positives: 1, start: '2026-06-02', end: '2026-08-01' },
    test: { records: 3, positives: 1, start: '2026-08-02', end: '2026-10-01' } },
}

it('renders the full dataset detail and training eligibility without any performance observer', async () => {
  vi.stubGlobal('PerformanceObserver', undefined)
  const requested: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    requested.push(url)
    if (url.includes('/api/v1/user/datasets?scope=')) return Response.json({ datasets: [DATASET] })
    if (url.includes('/split-preview')) return Response.json(SPLIT)
    if (url.includes('/api/v1/user/dataset-builds?')) return Response.json({ tasks: [] })
    return Response.json({})
  })
  render(<MyDataPage navigate={vi.fn()} onLoginRequired={vi.fn()}/>)

  expect(await screen.findByRole('heading', { name: 'demo' })).toBeVisible()
  expect(await screen.findByText('可用于训练')).toBeVisible()
  expect(await screen.findByRole('region', { name: '来源与元数据' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '数据质量' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '标签与限制' })).toBeVisible()
  expect(screen.getByRole('heading', { name: '文件与谱系' })).toBeVisible()
  expect(screen.getByText('合并提交')).toBeVisible()
  expect(requested.some(url => url.includes('/split-preview'))).toBe(true)
})

it('aborts the stale training-eligibility request when the selected dataset changes quickly', async () => {
  const second = { ...DATASET, version: 'kamei14-git-v2-demo-2026-02-01_2026-11-01', dataset: 'second' }
  const pending = new Map<string, { resolve: (response: Response) => void; signal?: AbortSignal }>()
  vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = String(input)
    if (url.includes('/api/v1/user/datasets?scope=')) return Promise.resolve(Response.json({ datasets: [DATASET, second] }))
    if (url.includes('/api/v1/user/dataset-builds?')) return Promise.resolve(Response.json({ tasks: [] }))
    if (url.includes('/split-preview')) {
      const version = decodeURIComponent(url.split('/datasets/')[1].split('/split-preview')[0])
      return new Promise<Response>(resolve => {
        pending.set(version, { resolve, signal: init?.signal ?? undefined })
      })
    }
    return Promise.resolve(Response.json({}))
  })
  render(<MyDataPage navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  await waitFor(() => expect(pending.has(DATASET.version)).toBe(true))
  const user = (await import('@testing-library/user-event')).default.setup()
  await user.click(await screen.findByRole('option', { name: /second/ }))
  await waitFor(() => expect(pending.has(second.version)).toBe(true))
  expect(pending.get(DATASET.version)?.signal?.aborted).toBe(true)
  pending.get(second.version)?.resolve(Response.json({ ...SPLIT, datasetVersion: second.version }))
  expect(await screen.findByRole('heading', { name: 'second' })).toBeVisible()
  expect(await screen.findByText('可用于训练')).toBeVisible()
})
