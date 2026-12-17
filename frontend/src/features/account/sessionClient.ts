import { useCallback, useEffect, useState } from 'react'
import { apiRequest } from '@/lib/apiClient'
import { record, textOrNull } from '@/lib/apiContract'
import { confirmBootIdentity, invalidateBootPrefetch } from '@/lib/bootPrefetch'

export interface UserSession {
  authenticated: boolean
  username: string | null
  status: 'authenticated' | 'anonymous' | 'failed'
}
export const SESSION_EPOCH_KEY = 'jit:user-session-epoch'
function markSessionChanged() {
  invalidateBootPrefetch()
  try { localStorage.setItem(SESSION_EPOCH_KEY, String(Date.now())) } catch { /* 存储不可用时仍由服务端会话决定 */ }
}
function activeSession(username: string | null, authenticated: boolean): UserSession {
  return { authenticated: authenticated && Boolean(username), username,
           status: authenticated && username ? 'authenticated' : 'anonymous' }
}
export async function userSession(signal?: AbortSignal): Promise<UserSession> {
  const body = record(await apiRequest({ path: '/api/user/session', method: 'GET', signal }))
  const session = activeSession(textOrNull(body.username), body.authenticated === true)
  confirmBootIdentity(session.authenticated, session.username)
  return session
}

export async function userRegister(username: string, password: string): Promise<UserSession> {
  invalidateBootPrefetch()
  const body = record(await apiRequest({ path: '/api/user/register', method: 'POST', body: { username, password } }))
  markSessionChanged()
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userLogin(username: string, password: string): Promise<UserSession> {
  invalidateBootPrefetch()
  const body = record(await apiRequest({ path: '/api/user/login', method: 'POST', body: { username, password } }))
  markSessionChanged()
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userLogout(): Promise<void> {
  invalidateBootPrefetch()
  await apiRequest({ path: '/api/user/logout', method: 'POST' })
  markSessionChanged()
}

export function useUserSession() {
  const [session, setSession] = useState<UserSession | null>(null)
  const [generation, setGeneration] = useState(0)
  const [verifying, setVerifying] = useState(true)
  const verify = useCallback(() => {
    setVerifying(true)
    userSession()
      .then(value => setSession(value))
      .catch(() => setSession({ authenticated: false, username: null, status: 'failed' }))
      .finally(() => { setVerifying(false); setGeneration(value => value + 1) })
  }, [])
  const refresh = useCallback(() => {
    // 会话复核可能跨账号或跨登录态，先作废尚未消费的首屏私有预取再重新校验。
    invalidateBootPrefetch()
    verify()
  }, [verify])
  useEffect(() => {
    verify()
    const storage = (event: StorageEvent) => {
      if (event.key === SESSION_EPOCH_KEY || event.key === null || (event.key ?? '').startsWith('jit:pr-review:')) refresh()
    }
    const focus = () => { if (document.visibilityState !== 'hidden') refresh() }
    window.addEventListener(USER_CHANGED, refresh)
    window.addEventListener('storage', storage)
    window.addEventListener('focus', focus)
    document.addEventListener('visibilitychange', focus)
    return () => {
      window.removeEventListener(USER_CHANGED, refresh)
      window.removeEventListener('storage', storage)
      window.removeEventListener('focus', focus)
      document.removeEventListener('visibilitychange', focus)
    }
  }, [verify, refresh])
  return { session, setSession, reload: refresh, generation, verifying }
}


export const USER_CHANGED = 'jit:user-changed'
export function notifyUserChanged() { window.dispatchEvent(new Event(USER_CHANGED)) }
export function useUserRevision() {
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const bump = () => setRevision(value => value + 1)
    window.addEventListener(USER_CHANGED, bump)
    return () => window.removeEventListener(USER_CHANGED, bump)
  }, [])
  return revision
}
