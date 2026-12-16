import { render, screen, waitFor } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { HashRouterProvider, useHashRouter } from '@/app/hashRouter'
import { adoptBootPrefetch, invalidateBootPrefetch, takeBootPrefetch } from '@/lib/bootPrefetch'

afterEach(() => {
  invalidateBootPrefetch()
  window.__jitBootPrefetch = undefined
  vi.restoreAllMocks()
})

function LocationProbe() {
  const { location, navigate } = useHashRouter()
  return <>
    <output data-testid="location">{location.pathname}{location.search}</output>
    <button type="button" onClick={() => navigate('/projects')}>go</button>
  </>
}

function seedPrivatePrefetch() {
  const abort = vi.fn()
  window.__jitBootPrefetch = {
    routeHash: window.location.hash,
    startedAt: Date.now(),
    entries: [{
      scope: 'private',
      path: '/api/v1/user/datasets?scope=usable',
      promise: new Promise<Response>(() => {}),
      abort,
    }],
  }
  adoptBootPrefetch()
  return abort
}

it('preserves a deep link hash including its query in the initial route', () => {
  window.history.replaceState(null, '', '/#/my-data?datasetVersion=demo-v1')
  render(<HashRouterProvider><LocationProbe/></HashRouterProvider>)
  expect(screen.getByTestId('location')).toHaveTextContent('/my-data?datasetVersion=demo-v1')
})

it('invalidates boot prefetch when navigating to a different route', async () => {
  window.history.replaceState(null, '', '/#/my-data')
  const abort = seedPrivatePrefetch()
  render(<HashRouterProvider><LocationProbe/></HashRouterProvider>)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'go' }))
  expect(screen.getByTestId('location')).toHaveTextContent('/projects')
  expect(abort).toHaveBeenCalledOnce()
  expect(takeBootPrefetch('/api/v1/user/datasets?scope=usable')).toBeNull()
})

it('follows forward and back popstate history entries and invalidates stale prefetch', async () => {
  window.history.replaceState(null, '', '/#/my-data')
  const abort = seedPrivatePrefetch()
  render(<HashRouterProvider><LocationProbe/></HashRouterProvider>)
  window.history.pushState(null, '', '/#/projects')
  window.dispatchEvent(new PopStateEvent('popstate'))
  await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects'))
  expect(abort).toHaveBeenCalledOnce()

  const abortAfterForward = seedPrivatePrefetch()
  window.history.replaceState(null, '', '/#/my-data')
  window.dispatchEvent(new PopStateEvent('popstate'))
  await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/my-data'))
  expect(abortAfterForward).toHaveBeenCalledOnce()
})

it('updates the route and invalidates prefetch on external hash changes', async () => {
  window.history.replaceState(null, '', '/#/my-data')
  const abort = seedPrivatePrefetch()
  render(<HashRouterProvider><LocationProbe/></HashRouterProvider>)
  window.location.hash = '#/projects'
  await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects'))
  expect(abort).toHaveBeenCalledOnce()
})
