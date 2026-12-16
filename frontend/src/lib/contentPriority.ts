import { useEffect, useReducer, useState } from 'react'
import { useLcpSettled } from '@/lib/lcp'

/**
 * 首屏关键内容就绪信号：页面在核心数据渲染完成后标记，页面外设（全局导航、
 * 项目列表、后台任务、通知等）再开始发起非关键请求，避免与 LCP 内容争抢带宽与主线程。
 *
 * 只保存已完成的作用域名称；同一路由后续再次进入时直接视为就绪。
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
 * 等首屏内容真正绘制一帧后再挂载下方重型区域：第一次提交只渲染首屏关键内容，
 * 通过两帧 rAF 确保浏览器完成一次绘制，再把列表/详情/表格加入主线程。
 */
export function useDeferredMount(enabled = true): boolean {
  const [mounted, setMounted] = useState(false)
  useEffect(() => {
    if (!enabled) {
      setMounted(false)
      return
    }
    let first = 0
    let second = 0
    let timer = 0
    if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
      first = window.requestAnimationFrame(() => {
        second = window.requestAnimationFrame(() => setMounted(true))
      })
    } else {
      timer = window.setTimeout(() => setMounted(true), 0)
    }
    return () => {
      if (first) window.cancelAnimationFrame(first)
      if (second) window.cancelAnimationFrame(second)
      if (timer) window.clearTimeout(timer)
    }
  }, [enabled])
  return enabled && mounted
}

/**
 * 在一帧实际绘制之后再返回 true：首屏只提交关键内容，重型列表与下方详情
 * 在浏览器完成第一次绘制后挂载，不阻塞 LCP 的渲染与布局。
 */
export function useAfterFirstPaint(): boolean {
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let frame = 0
    let timer = 0
    const finish = () => setReady(true)
    if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
      frame = window.requestAnimationFrame(() => { timer = window.setTimeout(finish, 0) })
    } else {
      timer = window.setTimeout(finish, 0)
    }
    return () => {
      if (frame) window.cancelAnimationFrame(frame)
      if (timer) window.clearTimeout(timer)
    }
  }, [])
  return ready
}

/**
 * 当 deferred 为 false 时立即返回 true；为 true 时等待对应作用域标记就绪。
 * 使用外部 store + 订阅，避免在等待期间依赖定时器。
 */
export function useCriticalContentReady(scope: string, deferred: boolean): boolean {
  const [, forceRender] = useReducer((value: number) => value + 1, 0)
  const lcpSettled = useLcpSettled()
  useEffect(() => {
    if (!deferred || readyScopes.has(scope)) return
    const listener = () => forceRender()
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  }, [scope, deferred])
  return !deferred || (readyScopes.has(scope) && lcpSettled)
}
