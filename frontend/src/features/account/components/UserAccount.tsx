import { Button } from '@/components/ui/button'
import type { Route } from '@/app/navigation'
import { type UserSession, notifyUserChanged, userLogout } from '@/features/account/sessionClient'
import { ChevronDown, UserRound } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'

const AccountMenu = lazy(() => import('@/components/layout/AccountMenu').then(module => ({ default: module.AccountMenu })))
const ProfileDialog = lazy(() => import('@/features/account/components/ProfileDialog').then(module => ({ default: module.ProfileDialog })))




/** 打开登录页并记住当前地址；页面遇到 401 时调用。 */
export const LOGIN_EVENT = 'jit:show-login'
export function requestLogin() {
  const next = window.location.hash || '#/projects'
  window.location.hash = `#/login?role=user&next=${encodeURIComponent(next)}`
}

export const OPEN_PROFILE_EVENT = 'jit:open-profile'
export function requestProfile() {
  window.dispatchEvent(new Event(OPEN_PROFILE_EVENT))
}

/** 顶栏账户入口：未登录跳登录页，登录后提供个人中心窗口和退出。 */
export function UserAccount({ session, onChange, navigate, route, ready = true }: {
  session: UserSession | null
  onChange: (session: UserSession) => void
  navigate: (route: Route) => void
  route: Route
  ready?: boolean
}) {
  const [profileOpen, setProfileOpen] = useState(false)
  const showProfile = profileOpen || route.name === 'profile'
  useEffect(() => {
    const open = () => setProfileOpen(true)
    window.addEventListener(OPEN_PROFILE_EVENT, open)
    return () => window.removeEventListener(OPEN_PROFILE_EVENT, open)
  }, [])

  function changeProfileOpen(open: boolean) {
    setProfileOpen(open)
    if (!open && route.name === 'profile') navigate({ name: 'repositories' })
  }

  async function logout() {
    try { await userLogout() } finally {
      onChange({ authenticated: false, username: null, status: 'anonymous' })
      notifyUserChanged()
      navigate({ name: 'landing' })
    }
  }
  if (session?.authenticated) {
    const username = session.username ?? '我的账户'
    return <>
      {ready ? <Suspense fallback={<AccountTriggerPlaceholder username={username}/>}>
        <AccountMenu username={username} role="user"
          onProfile={() => setProfileOpen(true)} onLogout={() => void logout()}/>
      </Suspense> : <AccountTriggerPlaceholder username={username}/>}
      {showProfile ? <Suspense fallback={null}><ProfileDialog key={session.username ?? ''} open onOpenChange={changeProfileOpen}
        onLoginRequired={requestLogin} navigate={navigate} account={session.username ?? ''}/></Suspense> : null}
    </>
  }
  return <Button className="max-w-[min(40vw,180px)] truncate" variant="ghost" size="sm" onClick={() => navigate({ name: 'login', role: 'user' })} type="button">登录 / 注册</Button>
}

function AccountTriggerPlaceholder({ username }: { username: string }) {
  return <span aria-hidden="true" title={username}
    className="inline-flex h-9 min-w-0 max-w-[min(38vw,11rem)] shrink items-center justify-center gap-1.5 whitespace-nowrap rounded-full border border-border-soft bg-card py-0 pl-1 pr-2 text-sm font-medium">
    <span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-accent">
      <UserRound className="size-3.5" aria-hidden="true"/>
    </span>
    <span className="min-w-0 truncate">{username}</span>
    <ChevronDown className="size-3.5 text-foreground-3" aria-hidden="true"/>
  </span>
}
