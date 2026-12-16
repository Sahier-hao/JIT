import { render, screen, waitFor } from '@/lib/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import App from '@/app/App'
import { adoptBootPrefetch, invalidateBootPrefetch } from '@/lib/bootPrefetch'
import { resetCriticalContentReady } from '@/lib/contentPriority'

afterEach(() => {
  invalidateBootPrefetch()
  resetCriticalContentReady()
  window.__jitBootPrefetch = undefined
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
const BATCH_ID = '33333333-3333-4333-8333-333333333333'
const BATCH = {
  batchId: BATCH_ID, mode: 'batch',
  sourceKind: 'dataset', source: { kind: 'dataset', label: '数据版本', reference: {} },
  datasetVersion: 'demo-v1', dataset: 'deep-link-batch', model: MODEL, threshold: 0.5,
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
const RECORD = {
  predictionId: 'deep-prediction', recordId: 'deep-record-0',
  authorTime: '2026-10-01T00:00:00Z', label: 1, labelStatus: 'positive',
  labelAvailability: 'available', sourceKind: 'dataset', sourceRef: 'ref',
  risk: 0.82, features: { ns: 1, nd: 2, nf: 3, ent: 0.8, la: 10, ld: 2 },
  explanation: {
    status: 'supported', method: 'occlusion-mean-v1', summary: '本次预测风险为 0.820。',
    items: [{ feature: 'la', value: 10, baseline: 3, delta: 0.12, direction: 'increases' }],
  },
}
const DETAIL = { ...BATCH, records: [RECORD], limit: 50, offset: 0, sort: 'risk', search: null }

it('opens a prediction deep link on the real boot path and consumes its prefetched full result once', async () => {
  vi.stubGlobal('PerformanceObserver', undefined)
  const routeHash = `#/my-predictions/${BATCH_ID}`
  window.history.replaceState(null, '', `/${routeHash}`)
  const detailPath = `/api/v1/user/prediction-batches/${BATCH_ID}?limit=50&offset=0&sort=risk`
  const sessionAbort = vi.fn()
  const detailAbort = vi.fn()
  window.__jitBootPrefetch = {
    routeHash,
    startedAt: Date.now(),
    entries: [
      { scope: 'session', path: '/api/user/session', promise: Promise.resolve(Response.json({ authenticated: true, username: 'reader' })), abort: sessionAbort },
      { scope: 'private', path: detailPath, promise: Promise.resolve(Response.json(DETAIL)), abort: detailAbort },
    ],
  }
  adoptBootPrefetch()
  expect(window.__jitBootPrefetch).toBeUndefined()

  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    const url = String(input)
    if (url === '/api/v1/user/prediction-batches?limit=30') return Response.json({ batches: [BATCH] })
    if (url.startsWith('/api/v1/repositories?')) return Response.json({ repositories: [], total: 0, offset: 0, limit: 100 })
    if (url.startsWith('/api/v1/project-events')) return Response.json({ events: [], total: 0 })
    return Response.json({})
  })

  render(<App />)

  expect(await screen.findByRole('heading', { name: 'deep-link-batch' })).toBeVisible()
  expect(await screen.findByRole('table')).toBeVisible()
  expect(screen.getByText('deep-record-0')).toBeVisible()
  expect(screen.getByText('结果边界')).toBeVisible()
  expect(await screen.findByRole('heading', { name: '预测记录' })).toBeVisible()

  await waitFor(() => expect(
    fetch.mock.calls.some(([url]) => String(url) === '/api/user/session' || String(url) === detailPath),
  ).toBe(false))
  expect(sessionAbort).not.toHaveBeenCalled()
  expect(detailAbort).not.toHaveBeenCalled()
})
