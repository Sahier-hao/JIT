import { useEffect, useReducer, useState } from 'react'

/**
 * 首屏内容就绪信号：页面在核心数据完成渲染并绘制后标记，页面外设（全局导航、
 * 项目列表、后台任务、通知等）再开始挂载并发起非关键请求，避免与首屏内容争抢带宽与主线程。
 *
 * 该信号只依据实际内容是否就绪与是否完成绘制，不依赖任何性能观察指标；
 * 同一作用域完成后再次进入直接视为就绪。
 */
const readyScopes = new Set<string>()
const listeners = new Set<() => void>()

export function markCriticalContentReady(scope: string): void {
  if (readyScopes.has(scope)) return
  readyScopes.add(scope)
  for (const listener of listeners) listener()
}

export function isCriticalContentReady(scope: string): boolean {
  return readyScopes.has(scope)
}

/** 仅用于测试或路由重置：清空已标记作用域。 */
export function resetCriticalContentReady(scope?: string): void {
  if (scope === undefined) readyScopes.clear()
  else readyScopes.delete(scope)
  for (const listener of listeners) listener()
}

/**
 * 当 deferred 为 false 时立即返回 true；为 true 时等待对应作用域标记就绪。
 * 使用外部 store + 订阅，避免在等待期间依赖定时器。
 */
export function useCriticalContentReady(scope: string, deferred: boolean): boolean {
  const [, forceRender] = useReducer((value: number) => value + 1, 0)
  useEffect(() => {
    if (!deferred || readyScopes.has(scope)) return
    const listener = () => forceRender()
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  }, [scope, deferred])
  return !deferred || readyScopes.has(scope)
}

/**
 * 在 `ready` 变为 true 并完成实际绘制后，等浏览器进入空闲阶段再返回 true。
 * 用于把首屏之外的外设、下方详情与按需分块排在内容绘制之后；不依赖任何性能观察指标，
 * 也不延迟首屏主要内容的提交与绘制。
 */
export function usePaintedAfter(ready: boolean): boolean {
  const [painted, setPainted] = useState(false)
  useEffect(() => {
    if (!ready || painted) return
    let cancelled = false
    let frame = 0
    let idleId: number | null = null
    let timer = 0
    const finish = () => { if (!cancelled) setPainted(true) }
    const scheduleIdle = () => {
      if (cancelled) return
      if (typeof window !== 'undefined' && typeof window.requestIdleCallback === 'function') {
        idleId = window.requestIdleCallback(finish, { timeout: 200 })
      } else {
        timer = window.setTimeout(finish, 0)
      }
    }
    if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
      // 连续三帧 rAF 确保包含当前内容的那一帧已经完成绘制并呈现，再在空闲阶段调用次级工作。
      frame = window.requestAnimationFrame(() => {
        if (cancelled) return
        frame = window.requestAnimationFrame(() => {
          if (cancelled) return
          frame = window.requestAnimationFrame(() => {
            if (cancelled) return
            timer = window.setTimeout(scheduleIdle, 0)
          })
        })
      })
    } else {
      timer = window.setTimeout(scheduleIdle, 0)
    }
    return () => {
      cancelled = true
      if (frame) window.cancelAnimationFrame(frame)
      if (idleId !== null && typeof window !== 'undefined' && typeof window.cancelIdleCallback === 'function') {
        window.cancelIdleCallback(idleId)
      }
      if (timer) window.clearTimeout(timer)
    }
  }, [ready, painted])
  return painted
}
