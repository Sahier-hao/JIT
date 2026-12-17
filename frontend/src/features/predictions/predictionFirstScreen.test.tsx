import { act, render, screen, waitFor } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { MyPredictionsPage } from '@/features/predictions/pages/MyPredictionsPage'
import { resetCriticalContentReady } from '@/lib/contentPriority'

afterEach(() => {
  resetCriticalContentReady()
  vi.unstubAllGlobals()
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
const detailOf = (batch: typeof BATCH, records = [recordAt(0)]) => ({
  ...batch, records, limit: 50, offset: 0, sort: 'risk', search: null,
})

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

it('renders the full first page of 50 result rows and details without any performance observer', async () => {
  vi.stubGlobal('PerformanceObserver', undefined)
  const records = Array.from({ length: 50 }, (_, index) => recordAt(index))
  const detailUrls: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url === '/api/v1/user/prediction-batches?limit=30') {
      return Response.json({ batches: [BATCH] })
    }
    if (url.includes(`/api/v1/user/prediction-batches/${BATCH.batchId}?`)) {
      detailUrls.push(url)
      return Response.json(detailOf(BATCH, records))
    }
    throw new Error(`未处理的请求：${url}`)
  })
  render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)

  expect(await screen.findByRole('heading', { name: 'demo' })).toBeVisible()
  expect(await screen.findByRole('table')).toBeVisible()
  expect(screen.getAllByRole('row')).toHaveLength(51)
  expect(screen.getByText('record-049')).toBeVisible()
  expect(screen.getByText('1–50 / 120')).toBeVisible()
  expect(screen.getByText('结果边界')).toBeVisible()
  expect(screen.getByRole('heading', { name: '预测记录' })).toBeVisible()
  expect(detailUrls).toHaveLength(1)
  expect(detailUrls[0]).toContain('limit=50&offset=0&sort=risk')
  expect(detailUrls.some(url => url.includes('limit=1&'))).toBe(false)
})

it('discards a stale batch response after switching batches quickly and aborts the old request', async () => {
  const batchA = { ...BATCH, batchId: 'batch-a', dataset: 'dataset-a' }
  const batchB = { ...BATCH, batchId: 'batch-b', dataset: 'dataset-b' }
  const pending = new Map<string, ReturnType<typeof deferred<Response>>>()
  const signals = new Map<string, AbortSignal | undefined>()
  vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = String(input)
    if (url === '/api/v1/user/prediction-batches?limit=30') {
      return Promise.resolve(Response.json({ batches: [batchA, batchB] }))
    }
    const match = /prediction-batches\/(batch-[ab])\?/.exec(url)
    if (match) {
      signals.set(match[1], init?.signal ?? undefined)
      const pendingResponse = deferred<Response>()
      pending.set(match[1], pendingResponse)
      return pendingResponse.promise
    }
    return Promise.resolve(Response.json({}))
  })
  const { rerender } = render(<MyPredictionsPage batchId="batch-a" navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  await waitFor(() => expect(pending.has('batch-a')).toBe(true))
  rerender(<MyPredictionsPage batchId="batch-b" navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  await waitFor(() => expect(pending.has('batch-b')).toBe(true))
  expect(signals.get('batch-a')?.aborted).toBe(true)

  await act(async () => {
    pending.get('batch-b')!.resolve(Response.json(detailOf(batchB, [recordAt(2)])))
  })
  expect(await screen.findByRole('heading', { name: 'dataset-b' })).toBeVisible()
  await act(async () => {
    pending.get('batch-a')!.resolve(Response.json(detailOf(batchA, [recordAt(1)])))
    await Promise.resolve()
  })
  expect(screen.getByRole('heading', { name: 'dataset-b' })).toBeVisible()
  expect(screen.queryByRole('heading', { name: 'dataset-a' })).not.toBeInTheDocument()
  expect(screen.queryByText('record-001')).not.toBeInTheDocument()
  expect(await screen.findByText('record-002')).toBeVisible()
})

it('shows a failure notice and recovers when the result request is retried', async () => {
  let attempts = 0
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url === '/api/v1/user/prediction-batches?limit=30') return Response.json({ batches: [BATCH] })
    if (url.includes(`/api/v1/user/prediction-batches/${BATCH.batchId}?`)) {
      attempts += 1
      if (attempts === 1) throw new TypeError('offline')
      return Response.json(detailOf(BATCH))
    }
    throw new Error(`未处理的请求：${url}`)
  })
  render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  const user = userEvent.setup()
  expect(await screen.findByRole('button', { name: '重试读取' })).toBeVisible()
  expect(screen.getByRole('alert')).toHaveTextContent('无法连接后端服务')
  await user.click(screen.getByRole('button', { name: '重试读取' }))
  expect(await screen.findByRole('heading', { name: 'demo' })).toBeVisible()
  expect(await screen.findByRole('table')).toBeVisible()
  expect(attempts).toBe(2)
})

it('aborts the in-flight result request when leaving the page', async () => {
  let detailSignal: AbortSignal | undefined
  const pending = deferred<Response>()
  vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = String(input)
    if (url === '/api/v1/user/prediction-batches?limit=30') return Promise.resolve(Response.json({ batches: [BATCH] }))
    if (url.includes(`/api/v1/user/prediction-batches/${BATCH.batchId}?`)) {
      detailSignal = init?.signal ?? undefined
      return pending.promise
    }
    return Promise.resolve(Response.json({}))
  })
  const { unmount } = render(<MyPredictionsPage batchId={BATCH.batchId} navigate={vi.fn()} onLoginRequired={vi.fn()}/>)
  await waitFor(() => expect(detailSignal).toBeDefined())
  unmount()
  expect(detailSignal?.aborted).toBe(true)
})
