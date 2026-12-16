import { useEffect, useState } from 'react'

/**
 * 首屏 LCP 稳定信号：在最后一个有意义的 LCP 候选绘制后稍等再进入后台阶段，
 * 让非首屏资源与请求排在关键绘制之后，避免进入首屏关键依赖图。
 * 测试环境不经过 main.tsx，不会启动观察器，使用方会立即就绪。
 */
let started = false
let settled = false
let timer = 0
let fallbackTimer = 0
const listeners = new Set<() => void>()

function settle(): void {
  if (settled) return
  settled = true
  if (timer) window.clearTimeout(timer)
  if (fallbackTimer) window.clearTimeout(fallbackTimer)
  for (const listener of [...listeners]) {
    listeners.delete(listener)
    listener()
  }
}

function schedule(delay = 180): void {
  if (!started || settled || typeof window === 'undefined') return
  if (timer) window.clearTimeout(timer)
  timer = window.setTimeout(settle, delay)
}

export function startLcpSettlement(): void {
  if (started || typeof window === 'undefined') return
  started = true
  if (typeof PerformanceObserver === 'function') {
    try {
      const observer = new PerformanceObserver(list => {
        const meaningful = list.getEntries().some(entry => {
          const element = (entry as PerformanceEntry & { element?: Element | null }).element
          if (!element) return false
          return !element.closest('[role="status"]') && !element.closest('.workspace-boot')
        })
        if (meaningful) schedule(180)
      })
      observer.observe({ type: 'largest-contentful-paint', buffered: true })
      fallbackTimer = window.setTimeout(settle, 2500)
      return
    } catch {
      // 观察器不可用时走 load 回退。
    }
  }
  if (document.readyState === 'complete') schedule(200)
  else window.addEventListener('load', () => schedule(200), { once: true })
}

export function onLcpSettled(listener: () => void): () => void {
  if (settled || !started) {
    listener()
    return () => {}
  }
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useLcpSettled(): boolean {
  const [value, setValue] = useState(() => !started || settled)
  useEffect(() => {
    if (value) return
    if (!started) {
      setValue(true)
      return
    }
    return onLcpSettled(() => setValue(true))
  }, [value])
  return value
}
