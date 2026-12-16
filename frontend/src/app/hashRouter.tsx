import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

export interface HashLocation {
  pathname: string
  search: string
}

interface HashRouterValue {
  location: HashLocation
  navigate: (to: string, options?: { replace?: boolean }) => void
}

function readLocation(): HashLocation {
  if (typeof window === 'undefined') return { pathname: '/', search: '' }
  const raw = window.location.hash.replace(/^#/, '')
  const queryIndex = raw.indexOf('?')
  const path = (queryIndex === -1 ? raw : raw.slice(0, queryIndex)) || '/'
  const search = queryIndex === -1 ? '' : raw.slice(queryIndex)
  return { pathname: path.startsWith('/') ? path : `/${path}`, search }
}

const HashRouterContext = createContext<HashRouterValue>({
  location: { pathname: '/', search: '' },
  navigate: () => {},
})

/**
 * 轻量哈希路由：应用只使用历史地点读取与 push/replace 导航，
 * 以原生 history + hashchange/popstate 替代完整路由库，减少首屏脚本体积与执行时间。
 */
export function HashRouterProvider({ children }: { children: ReactNode }) {
  const [location, setLocation] = useState<HashLocation>(readLocation)

  useEffect(() => {
    const sync = () => {
      const next = readLocation()
      setLocation(previous => previous.pathname === next.pathname && previous.search === next.search ? previous : next)
    }
    window.addEventListener('hashchange', sync)
    window.addEventListener('popstate', sync)
    return () => {
      window.removeEventListener('hashchange', sync)
      window.removeEventListener('popstate', sync)
    }
  }, [])

  const navigate = useCallback((to: string, options?: { replace?: boolean }) => {
    const target = to.startsWith('/') ? to : `/${to}`
    const hash = `#${target}`
    try {
      if (options?.replace) window.history.replaceState(null, '', hash)
      else window.history.pushState(null, '', hash)
    } catch {
      window.location.hash = target
    }
    const next = readLocation()
    setLocation(previous => previous.pathname === next.pathname && previous.search === next.search ? previous : next)
  }, [])

  return <HashRouterContext.Provider value={{ location, navigate }}>{children}</HashRouterContext.Provider>
}

export function useHashRouter(): HashRouterValue {
  return useContext(HashRouterContext)
}
