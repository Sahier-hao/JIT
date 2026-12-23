import { useCallback, useEffect, useState } from 'react'
import { apiRequest } from '@/lib/apiClient'
import { record, textOrNull } from '@/lib/apiContract'
import { confirmBootIdentity, invalidateBootPrefetch } from '@/lib/bootPrefetch'

// 会话状态只有三种：authenticated（已登录）、anonymous（确认未登录）与 failed（会话接口请求失败）。
// 界面依据 status 决定展示工作区还是登录页；failed 不能当作已登录，也不能当成“确认匿名”。
export interface UserSession {
  authenticated: boolean
  username: string | null
  status: 'authenticated' | 'anonymous' | 'failed'
}
// 写入 localStorage 的时间戳键：其它标签页监听 storage 事件后重新向服务端确认会话，
// 这样同一个浏览器里一个标签页退出登录，另一个标签页不会继续停留在旧身份。
export const SESSION_EPOCH_KEY = 'jit:user-session-epoch'
function markSessionChanged() {
  // 身份变化前先作废首屏按旧身份预取的数据，避免把上一账号的内容展示给新账号。
  invalidateBootPrefetch()
  // 再写入时间戳通知同一浏览器的其它标签页复核会话。
  // 隐私模式等原因写入失败时忽略异常，最终身份仍以服务端会话接口为准。
  try { localStorage.setItem(SESSION_EPOCH_KEY, String(Date.now())) } catch { /* 存储不可用时仍由服务端会话决定 */ }
}
function activeSession(username: string | null, authenticated: boolean): UserSession {
  // 只有“接口返回已认证”且“用户名非空”才算已登录，避免空用户名产生假登录状态。
  return { authenticated: authenticated && Boolean(username), username,
           status: authenticated && username ? 'authenticated' : 'anonymous' }
}
export async function userSession(signal?: AbortSignal): Promise<UserSession> {
  // 读取当前浏览器会话（应用启动、窗口重新聚焦、会话事件都会走到这里）。
  // 每次校验后通知首屏预取缓存当前身份，保证缓存数据与登录身份一致。
  const body = record(await apiRequest({ path: '/api/user/session', method: 'GET', signal }))
  const session = activeSession(textOrNull(body.username), body.authenticated === true)
  confirmBootIdentity(session.authenticated, session.username)
  return session
}

export async function userRegister(username: string, password: string): Promise<UserSession> {
  // 注册并自动登录：先作废旧身份的首屏预取，再提交到注册接口；
  // 成功后广播会话变化，并把接口结果转换为前端会话对象交给登录页跳转。
  invalidateBootPrefetch()
  const body = record(await apiRequest({ path: '/api/user/register', method: 'POST', body: { username, password } }))
  markSessionChanged()
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userLogin(username: string, password: string): Promise<UserSession> {
  // 用户登录：与注册流程相同，成功后清除旧身份预取并广播会话变化。
  invalidateBootPrefetch()
  const body = record(await apiRequest({ path: '/api/user/login', method: 'POST', body: { username, password } }))
  markSessionChanged()
  return activeSession(textOrNull(body.username), body.authenticated === true)
}

export async function userLogout(): Promise<void> {
  // 退出登录：先作废首屏预取，再请求服务端清除会话，最后广播会话变化。
  // 请求失败会抛出异常，由调用方（UserAccount）决定如何提示或兜底。
  invalidateBootPrefetch()
  await apiRequest({ path: '/api/user/logout', method: 'POST' })
  markSessionChanged()
}

export function useUserSession() {
  // 整个应用共用的会话 Hook，返回：
  // - session：最近一次校验得到的会话，null 表示尚未确认；
  // - verifying：是否正在向服务端确认，用来避免登录页闪现；
  // - generation：每次重新校验都会自增，依赖它的数据查询会按新身份重新取数。
  const [session, setSession] = useState<UserSession | null>(null)
  const [generation, setGeneration] = useState(0)
  const [verifying, setVerifying] = useState(true)
  const verify = useCallback(() => {
    // 发起校验前先进入“确认中”，防止旧会话在请求返回前继续被当作当前身份。
    setVerifying(true)
    userSession()
      .then(value => setSession(value))
      // 网络或服务端异常时显式标记 failed，而不是乐观地保持/假设已登录。
      .catch(() => setSession({ authenticated: false, username: null, status: 'failed' }))
      // 无论成功失败都结束确认并递增 generation，触发依赖身份的界面与查询刷新。
      .finally(() => { setVerifying(false); setGeneration(value => value + 1) })
  }, [])
  const refresh = useCallback(() => {
    // 会话复核可能跨账号或跨登录态，先作废尚未消费的首屏私有预取再重新校验。
    invalidateBootPrefetch()
    verify()
  }, [verify])
  useEffect(() => {
    // 首次挂载时先确认一次当前会话。
    verify()
    const storage = (event: StorageEvent) => {
      // 其它标签页登录/退出，或写入审查缓存时，本页跟随复核会话。
      if (event.key === SESSION_EPOCH_KEY || event.key === null || (event.key ?? '').startsWith('jit:pr-review:')) refresh()
    }
    const focus = () => { if (document.visibilityState !== 'hidden') refresh() }
    // 三类“可能换了身份”的时机都触发复核：页内会话事件、跨标签页 storage、页面重新获得焦点/可见。
    window.addEventListener(USER_CHANGED, refresh)
    window.addEventListener('storage', storage)
    window.addEventListener('focus', focus)
    document.addEventListener('visibilitychange', focus)
    return () => {
      // 卸载时移除全部监听，避免重复注册导致一次操作发出多次会话请求。
      window.removeEventListener(USER_CHANGED, refresh)
      window.removeEventListener('storage', storage)
      window.removeEventListener('focus', focus)
      document.removeEventListener('visibilitychange', focus)
    }
  }, [verify, refresh])
  return { session, setSession, reload: refresh, generation, verifying }
}


// 同一标签页内的“用户已变化”自定义事件名：登录成功后通知工作区和查询缓存刷新。
export const USER_CHANGED = 'jit:user-changed'
// 派发会话变化事件，所有监听者收到后会重新校验身份或刷新用户相关数据。
export function notifyUserChanged() { window.dispatchEvent(new Event(USER_CHANGED)) }
// 轻量的用户数据版本号：只在会话变化时自增，供个人数据页面把版本放进请求依赖中重新加载。
export function useUserRevision() {
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const bump = () => setRevision(value => value + 1)
    window.addEventListener(USER_CHANGED, bump)
    return () => window.removeEventListener(USER_CHANGED, bump)
  }, [])
  return revision
}
