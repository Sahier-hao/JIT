import { useCallback, useState } from 'react'

/**
 * 入口页语言选择：落地页与登录页共用，默认中文，切换后写入 localStorage，
 * 跨页面导航保持同一选择。仅覆盖公开入口页；工作区页面仍为中文，
 * 既有测试与界面文案不受影响。
 */
export type EntryLanguage = 'zh' | 'en'

const STORAGE_KEY = 'jit-entry-language'

export function readEntryLanguage(): EntryLanguage {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === 'en' ? 'en' : 'zh'
  } catch {
    // 隐私模式等存储不可用场景按默认中文处理。
    return 'zh'
  }
}

export function useEntryLanguage(): [EntryLanguage, () => void] {
  const [language, setLanguage] = useState<EntryLanguage>(readEntryLanguage)
  const toggle = useCallback(() => {
    setLanguage(previous => {
      const next: EntryLanguage = previous === 'zh' ? 'en' : 'zh'
      try {
        window.localStorage.setItem(STORAGE_KEY, next)
      } catch {
        // 存储失败时本次会话内仍然生效。
      }
      return next
    })
  }, [])
  return [language, toggle]
}