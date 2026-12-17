import { act, render, screen, waitFor, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { MyPredictionsPage } from '@/features/predictions/pages/MyPredictionsPage'
import { resetCriticalContentReady } from '@/lib/contentPriority'

afterEach(() => {
  resetCriticalContentReady()
  vi.restoreAllMocks()
})

const MODEL = {
  modelId: '11111111-1111-4111-8111-111111111111', name: '逻辑回归 · 六字段',
  method: 'logistic-regression-l2-v1', runId: 'run-demo', featureSchemaVersion: 'openstack-six-v1',
  artifactDatasetVersion: 'demo-v1',
  featureNames: ['ns', 'nd', 'nf', 'ent', 'la', 'ld'],
  isDefault: true, mine: true, shared: false,
}
const thresholds = () => Array.from({ length: 101 }, (_, index) => index / 100)
const BATCH = {
  batchId: '22222222-2222-4222-8222-222222222222', mode: 'batch',
  sourceKind: 'dataset', source: { kind: 'dataset', label: '数据版本', reference: {} },
  datasetVersion: 'demo-v1', dataset: 'demo', model: MODEL, threshold: 0.5,
  splitPreset: null, partition: null, memberSha256: 'f'.repeat(64),
  counts: { records: 120, labeledAvailable: 120, unavailable: 0, positives: 5, negatives: 115, flagged: 6 },
  labelStatusCounts: { positive: 5, unobserved: 115 },
  labelAvailabilityCounts: { available: 120, unavailable: 0 },
  thresholdPreview: {
    thresholds: thresholds(), positives: 5, negatives: 115,
    truePositives: Array.from({ length: 101 }, (_, index) => Math.max(0, 5 - Math.floor(index / 21))),
    falsePositives: Array.from({ length: 101 }, (_, index) => Math.max(0, 115 - Math.floor(index / 2))),
  },
  evaluationEligible: true, evaluationReason: '包含可用真实标签，可进入评估',
  explanationCoverage: { method: 'occlusion-mean-v1', limit: 10, recorded: 1, failed: 0 },
  featureNames: ['ns', 'nd', 'nf', 'ent', 'la', 'ld'], createdAt: '2026-11-21T00:00:00Z',
  limitations: ['预测分数是提交级模型估计，不是缺陷概率。'],
}
const recordAt = (index: number) => ({
  predictionId: `prediction-${index}`, recordId: `record-${String(index).padStart(3, '0')}`,
  authorTime: '2026-10-01T00:00:00Z', label: 1, labelStatus: 'positive',
  labelAvailability: 'available', sourceKind: 'dataset', sourceRef: 'ref',
  risk: 0.82, features: { ns: 1, nd: 2, nf: 3, ent: 0.8, la: 10, ld: 2 },
  explanation: {
    status: 'supported', method: 'occlusion-mean-v1',
    summary: '本次预测风险为 0.820。',
    items: [{ feature: 'la', value: 10, baseline: 3, delta: 0.12, direction: 'increases' }],
  },
})
const detailOf = (records: ReturnType<typeof recordAt>[], overrides: {
  offset?: number; sort?: 'risk' | 'time'; search?: string | null
} = {}) => ({
  ...BATCH, records, limit: 50,
  offset: overrides.offset ?? 0,
  sort: overrides.sort ?? 'risk',
  search: overrides.search ?? null,
})

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

interface PendingRequest {
  url: URL
  signal?: AbortSignal
  resolve: (value: Response) => void
  reject: (reason?: unknown) => void
}
type QueryKey = string
const queryKeyOf = (url: URL) => [
  url.searchParams.get('offset') ?? '0',
  url.searchParams.get('sort') ?? 'risk',
  url.searchParams.get('search') ?? '',
].join('|')

function installFetch(initial: Response, pending: Map<QueryKey, PendingRequest>, requested: URL[] = []) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = new URL(String(input), 'http://localhost')
    if (url.pathname === '/api/v1/user/prediction-batches') {
      return Promise.resolve(Response.json({ batches: [BATCH] }))
    }
    if (url.pathname === `/api/v1/user/prediction-batches/${BATCH.batchId}`) {
      requested.push(url)
      const key = queryKeyOf(url)
      if (key === '0|risk|' && requested.length === 1) return Promise.resolve(initial)
      const request = deferred<Response>()
      pending.set(key, { url, signal: init?.signal ?? undefined, ...request })
      return request.promise
    }
    return Promise.resolve(Response.json({}))
  })
}

function explainButtons() {
  return screen.queryAllByRole('button', { name: /查看解释|生成解释/ })
}

it('hides previous rows and row actions while paging, searching and sorting until the matching query resolves', async () => {
  const pending = new Map<QueryKey, PendingRequest>()
  const requested: URL[] = []
  installFetch(Response.json(detailOf([recordAt(0)])), pending, requested)
  const user = userEvent.setup()
  render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('record-000')).toBeVisible()
  expect(explainButtons()).toHaveLength(1)
  expect(screen.getByText('1–1 / 120')).toBeVisible()

  const range = screen.getByText('1–1 / 120')
  const [, next] = within(range.parentElement!).getAllByRole('button')
  await user.click(next)
  await waitFor(() => expect(pending.has('50|risk|')).toBe(true))
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(0)
  expect(screen.queryByText('1–1 / 120')).not.toBeInTheDocument()
  expect(screen.getByText('正在读取预测结果')).toBeVisible()
  await act(async () => {
    pending.get('50|risk|')!.resolve(Response.json(detailOf([recordAt(50)], { offset: 50 })))
  })
  expect(await screen.findByText('record-050')).toBeVisible()
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(1)

  await user.type(screen.getByLabelText('搜索预测记录'), 'record-060')
  await user.click(screen.getByRole('button', { name: '搜索' }))
  await waitFor(() => expect(pending.has('0|risk|record-060')).toBe(true))
  expect(screen.queryByText('record-050')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(0)
  await act(async () => {
    pending.get('0|risk|record-060')!.resolve(Response.json(detailOf([recordAt(60)], { search: 'record-060' })))
  })
  expect(await screen.findByText('record-060')).toBeVisible()
  expect(explainButtons()).toHaveLength(1)

  await user.selectOptions(screen.getByLabelText('预测结果排序'), 'time')
  await waitFor(() => expect(pending.has('0|time|record-060')).toBe(true))
  expect(screen.queryByText('record-060')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(0)
  await act(async () => {
    pending.get('0|time|record-060')!.resolve(Response.json(detailOf([recordAt(61)], { sort: 'time', search: 'record-060' })))
  })
  expect(await screen.findByText('record-061')).toBeVisible()
  expect(screen.queryByText('record-060')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(1)
})

it('keeps old rows hidden while retrying a failed query and shows only the retried result', async () => {
  const pending = new Map<QueryKey, PendingRequest>()
  const requested: URL[] = []
  installFetch(Response.json(detailOf([recordAt(0)])), pending, requested)
  const user = userEvent.setup()
  render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('record-000')).toBeVisible()

  const range = screen.getByText('1–1 / 120')
  const [, next] = within(range.parentElement!).getAllByRole('button')
  await user.click(next)
  await waitFor(() => expect(pending.has('50|risk|')).toBe(true))
  await act(async () => { pending.get('50|risk|')!.reject(new TypeError('offline')) })
  expect(await screen.findByRole('button', { name: '重试读取' })).toBeVisible()
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(0)

  await user.click(screen.getByRole('button', { name: '重试读取' }))
  await waitFor(() => expect(requested.filter(url => queryKeyOf(url) === '50|risk|')).toHaveLength(2))
  const retried = pending.get('50|risk|')!
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(0)
  expect(screen.getByText('正在读取预测结果')).toBeVisible()
  await act(async () => {
    retried.resolve(Response.json(detailOf([recordAt(55)], { offset: 50 })))
  })
  expect(await screen.findByText('record-055')).toBeVisible()
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(1)
})

it('rejects a response whose echoed query differs from the requested query', async () => {
  const pending = new Map<QueryKey, PendingRequest>()
  const requested: URL[] = []
  installFetch(Response.json(detailOf([recordAt(0)])), pending, requested)
  const user = userEvent.setup()
  render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('record-000')).toBeVisible()

  const range = screen.getByText('1–1 / 120')
  const [, next] = within(range.parentElement!).getAllByRole('button')
  await user.click(next)
  await waitFor(() => expect(pending.has('50|risk|')).toBe(true))
  await act(async () => {
    pending.get('50|risk|')!.resolve(Response.json(detailOf([recordAt(1)], { offset: 0 })))
  })
  expect(await screen.findByRole('alert')).toHaveTextContent('预测结果与当前查询不一致')
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(screen.queryByText('record-001')).not.toBeInTheDocument()
  expect(explainButtons()).toHaveLength(0)
})

it('discards a late response from the previous query after parameters change', async () => {
  const pending = new Map<QueryKey, PendingRequest>()
  const requested: URL[] = []
  const fetch = installFetch(Response.json(detailOf([recordAt(0)])), pending, requested)
  const user = userEvent.setup()
  render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  expect(await screen.findByText('record-000')).toBeVisible()

  const range = screen.getByText('1–1 / 120')
  const [, next] = within(range.parentElement!).getAllByRole('button')
  await user.click(next)
  await waitFor(() => expect(pending.has('50|risk|')).toBe(true))
  const stale = pending.get('50|risk|')!
  await user.selectOptions(screen.getByLabelText('预测结果排序'), 'time')
  await waitFor(() => expect(pending.has('0|time|')).toBe(true))
  expect(stale.signal?.aborted).toBe(true)

  await act(async () => {
    pending.get('0|time|')!.resolve(Response.json(detailOf([recordAt(70)], { sort: 'time' })))
  })
  expect(await screen.findByText('record-070')).toBeVisible()
  await act(async () => {
    stale.resolve(Response.json(detailOf([recordAt(50)], { offset: 50 })))
    await Promise.resolve()
  })
  expect(screen.getByText('record-070')).toBeVisible()
  expect(screen.queryByText('record-050')).not.toBeInTheDocument()
  expect(screen.queryByText('record-000')).not.toBeInTheDocument()
  expect(fetch.mock.calls.some(([input]) => String(input).includes(`/prediction-batches/${BATCH.batchId}?`))).toBe(true)
})
