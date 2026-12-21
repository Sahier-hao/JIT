import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { invalidateBootPrefetch } from '@/lib/bootPrefetch'

export interface HashLocation {
  pathname: string
  search: string
}

interface HashRouterValue {
  location: HashLocation
  navigate: (to: string, options?: { replace?: boolean }) => void
}

// 把 # 后的地址读成数据，具体显示哪个页面由上层决定。
function readLocation(): HashLocation {
  if (typeof window === 'undefined') return { pathname: '/', search: '' }
  const raw = window.location.hash.replace(/^#/, '')
  const queryIndex = raw.indexOf('?')
  const path = (queryIndex === -1 ? raw : raw.slice(0, queryIndex)) || '/'
  const search = queryIndex === -1 ? '' : raw.slice(queryIndex)
  return { pathname: path.startsWith('/') ? path : `/${path}`, search }
}

function sameLocation(left: HashLocation, right: HashLocation): boolean {
  return left.pathname === right.pathname && left.search === right.search
}

const HashRouterContext = createContext<HashRouterValue>({
  location: { pathname: '/', search: '' },
  navigate: () => {},
})

/**
 * 轻量哈希路由：应用只使用历史地点读取与 push/replace 导航，
 * 以原生 history + hashchange/popstate 替代完整路由库，减少首屏脚本体积与执行时间。
 * 任何实际的路由地点变化（导航、前进后退、外部 hash 变更）都会结束首屏预取生命周期。
 */
export function HashRouterProvider({ children }: { children: ReactNode }) {
  const [location, setLocation] = useState<HashLocation>(readLocation)
  // 后退操作可能连续触发多个事件。ref 立即保存刚处理的地址，避免等 React 重绘后才能去重。
  const locationRef = useRef(location)

  const apply = useCallback((next: HashLocation) => {
    if (sameLocation(locationRef.current, next)) return
    locationRef.current = next
    // 首屏预取结果属于旧地址，换页时清掉它。
    invalidateBootPrefetch()
    setLocation(next)
  }, [])

  useEffect(() => {
    const sync = () => apply(readLocation())
    // 同时监听手动改地址和历史记录前进、后退。卸载时使用同一个 sync 引用解除监听。
    window.addEventListener('hashchange', sync)
    window.addEventListener('popstate', sync)
    return () => {
      window.removeEventListener('hashchange', sync)
      window.removeEventListener('popstate', sync)
    }
  }, [apply])

  const navigate = useCallback((to: string, options?: { replace?: boolean }) => {
    const target = to.startsWith('/') ? to : `/${to}`
    const hash = `#${target}`
    try {
      if (options?.replace) window.history.replaceState(null, '', hash)
      else window.history.pushState(null, '', hash)
    } catch {
      window.location.hash = target
    }
    apply(readLocation())
  }, [apply])

  return <HashRouterContext.Provider value={{ location, navigate }}>{children}</HashRouterContext.Provider>
}

export function useHashRouter(): HashRouterValue {
  return useContext(HashRouterContext)
}
