import { act, render, screen, waitFor } from '@/lib/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MyDataPage } from '@/features/datasets/pages/MyDataPage'
import { resetCriticalContentReady } from '@/lib/contentPriority'

beforeEach(() => resetCriticalContentReady())

afterEach(() => {
  resetCriticalContentReady()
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
  partitions: {
    train: { records: 12, positives: 3, start: '2026-01-01', end: '2026-06-01' },
    validation: { records: 3, positives: 1, start: '2026-06-02', end: '2026-08-01' },
    test: { records: 3, positives: 1, start: '2026-08-02', end: '2026-10-01' },
  },
}
const IMPORT_TASK = {
  taskId: 'import-completed-1', filename: 'demo.csv', status: 'completed', stage: 'completed',
  processed: 1, total: 1, currentFile: null, rowsTotal: null, rowsWritten: 18,
  versions: [{ version: DATASET.version, project: null, dataset: 'demo', records: 18 }],
  preferredVersion: DATASET.version, createdCount: 1, error: null,
  createdAt: '2026-10-02T00:00:00Z', updatedAt: '2026-10-02T00:00:01Z', legacy: false,
}

it('refreshes once when the first watcher observation reports a completed import missing from the list', async () => {
  let datasetReads = 0
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/api/v1/user/datasets?scope=')) {
      datasetReads += 1
      return Response.json({ datasets: datasetReads === 1 ? [] : [DATASET] })
    }
    if (url.includes('/split-preview')) return Response.json(SPLIT)
    if (url.includes('/api/v1/user/dataset-builds?')) return Response.json({ tasks: [] })
    if (url.includes('/api/v1/user/dataset-imports')) return Response.json({ tasks: [IMPORT_TASK] })
    return Response.json({})
  })
  render(<MyDataPage account="reader" navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByRole('heading', { name: 'demo' })).toBeVisible()
  await waitFor(() => expect(datasetReads).toBe(2))
  expect(await screen.findByText('可用于训练')).toBeVisible()
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 60)) })
  expect(datasetReads).toBe(2)
})

it('refreshes only once even when the completed import version is still missing after the refresh', async () => {
  let datasetReads = 0
  let importReads = 0
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/api/v1/user/datasets?scope=')) {
      datasetReads += 1
      return Response.json({ datasets: [] })
    }
    if (url.includes('/api/v1/user/dataset-builds?')) return Response.json({ tasks: [] })
    if (url.includes('/api/v1/user/dataset-imports')) {
      importReads += 1
      return Response.json({ tasks: [IMPORT_TASK] })
    }
    return Response.json({})
  })
  render(<MyDataPage account="reader" navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('还没有数据')).toBeVisible()
  await waitFor(() => expect(importReads).toBeGreaterThan(0))
  await waitFor(() => expect(datasetReads).toBe(2))
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 60)) })
  expect(datasetReads).toBe(2)
})

it('does not send a duplicate dataset request when the first completed import version is already listed', async () => {
  let datasetReads = 0
  let importReads = 0
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url.includes('/api/v1/user/datasets?scope=')) {
      datasetReads += 1
      return Response.json({ datasets: [DATASET] })
    }
    if (url.includes('/split-preview')) return Response.json(SPLIT)
    if (url.includes('/api/v1/user/dataset-builds?')) return Response.json({ tasks: [] })
    if (url.includes('/api/v1/user/dataset-imports')) {
      importReads += 1
      return Response.json({ tasks: [IMPORT_TASK] })
    }
    return Response.json({})
  })
  render(<MyDataPage account="reader" navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByRole('heading', { name: 'demo' })).toBeVisible()
  await waitFor(() => expect(importReads).toBeGreaterThan(0))
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 60)) })
  expect(datasetReads).toBe(1)
})
