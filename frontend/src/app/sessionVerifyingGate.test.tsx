import { act, render, screen, waitFor } from '@/lib/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '@/app/App'
import { SESSION_EPOCH_KEY } from '@/features/account/sessionClient'
import { resetCriticalContentReady } from '@/lib/contentPriority'

vi.mock('@/app/routePages', async () => {
  const React = await import('react')
  const { canWriteReview, requireAccount, useReviewAccount } = await import('@/features/reviews/reviewAccount')
  function Probe({ page }: { page: string }) {
    const value = useReviewAccount()
    let required = ''
    try {
      required = requireAccount(value)
    } catch (failure) {
      required = failure instanceof Error ? failure.message : '身份不可用'
    }
    return React.createElement('div', {
      'data-testid': 'account-probe',
      'data-page': page,
      'data-status': value.status,
      'data-account': value.account ?? '',
      'data-required': required,
      'data-writable': String(canWriteReview(value)),
    })
  }
  const page = (name: string) => function RouteProbe() { return React.createElement(Probe, { page: name }) }
  return {
    AlgorithmLibraryPage: page('AlgorithmLibraryPage'),
    AnalysisComparison: page('AnalysisComparison'),
    CurationPage: page('CurationPage'),
    FixedPRSnapshot: page('FixedPRSnapshot'),
    ModelEvaluationPage: page('ModelEvaluationPage'),
    MyDataPage: page('MyDataPage'),
    MyEvaluationPage: page('MyEvaluationPage'),
    MyModelsPage: page('MyModelsPage'),
    MyPredictionsPage: page('MyPredictionsPage'),
    MyTrainingPage: page('MyTrainingPage'),
    PersonalWorks: page('PersonalWorks'),
    ProjectEvents: page('ProjectEvents'),
    ProjectPage: page('ProjectPage'),
    ProjectsPage: page('ProjectsPage'),
    PullRequestWork: page('PullRequestWork'),
    ReviewWorkbench: page('ReviewWorkbench'),
    VSCodePluginPage: page('VSCodePluginPage'),
    AdminWorkspace: page('AdminWorkspace'),
    DocsPage: page('DocsPage'),
    LandingPage: page('LandingPage'),
    LineResearchPage: page('LineResearchPage'),
    preloadRoutePage: () => undefined,
  }
})

vi.mock('@/components/layout/AppShell', async () => {
  const React = await import('react')
  return {
    AppShell: ({ children }: { children: React.ReactNode }) => React.createElement('div', null, children),
  }
})

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  resetCriticalContentReady()
})

afterEach(() => {
  resetCriticalContentReady()
  vi.restoreAllMocks()
})

it.each(['#/projects', '#/my-data', '#/my-predictions'])(
  'keeps the review account verifying while a cross-tab session recheck runs on %s',
  async (hash) => {
    window.history.replaceState({}, '', '/' + hash)
    const recheck = deferred<Response>()
    let sessionRequests = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const url = String(input)
      if (url.includes('/api/user/session')) {
        sessionRequests += 1
        if (sessionRequests === 1) return Response.json({ authenticated: true, username: 'reader' })
        return recheck.promise
      }
      return Response.json({ repositories: [], total: 0, offset: 0, limit: 100 })
    })
    render(<App/>)
    const initial = await screen.findByTestId('account-probe')
    expect(initial).toHaveAttribute('data-status', 'authenticated')
    expect(initial).toHaveAttribute('data-account', 'reader')
    expect(initial).toHaveAttribute('data-required', 'reader')
    expect(initial).toHaveAttribute('data-writable', 'true')

    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SESSION_EPOCH_KEY, newValue: String(Date.now()) }))
    })
    const during = await waitFor(() => {
      const probe = screen.getByTestId('account-probe')
      expect(probe).toHaveAttribute('data-status', 'verifying')
      return probe
    })
    expect(during).toHaveAttribute('data-account', 'reader')
    expect(during.getAttribute('data-required')).toContain('登录身份尚未确认')
    expect(during.getAttribute('data-required')).not.toBe('reader')
    expect(during).toHaveAttribute('data-writable', 'true')

    await act(async () => {
      recheck.resolve(Response.json({ authenticated: true, username: 'other' }))
      await Promise.resolve()
    })
    const after = await waitFor(() => {
      const probe = screen.getByTestId('account-probe')
      expect(probe).toHaveAttribute('data-status', 'authenticated')
      return probe
    })
    expect(after).toHaveAttribute('data-account', 'other')
    expect(after).toHaveAttribute('data-required', 'other')
    expect(after).toHaveAttribute('data-writable', 'true')
  },
)
