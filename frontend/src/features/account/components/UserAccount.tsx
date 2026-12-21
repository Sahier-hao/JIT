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
  // 记录当前页面的 hash（没有则回项目列表），登录成功后 LoginPage 会优先跳回这里。
  const next = window.location.hash || '#/projects'
  // 通过 hash 路由进入登录页，role=user 固定为普通用户入口；next 需要编码避免查询参数被截断。
  window.location.hash = `#/login?role=user&next=${encodeURIComponent(next)}`
}

// 个人中心由全局自定义事件打开：页面任意位置调用 requestProfile()，顶栏 UserAccount 收到后展示 ProfileDialog。
export const OPEN_PROFILE_EVENT = 'jit:open-profile'
export function requestProfile() {
  // 广播“打开个人中心”事件，由下方 UserAccount 的 useEffect 监听并打开弹窗。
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
  // profileOpen 控制个人中心弹窗；直接访问 #/profile 时即使没点按钮也视为打开。
  const [profileOpen, setProfileOpen] = useState(false)
  const showProfile = profileOpen || route.name === 'profile'
  // 监听其它页面发出的“打开个人中心”事件；组件卸载时移除监听避免泄漏。
  useEffect(() => {
    const open = () => setProfileOpen(true)
    window.addEventListener(OPEN_PROFILE_EVENT, open)
    return () => window.removeEventListener(OPEN_PROFILE_EVENT, open)
  }, [])

  // 关闭弹窗时，如果当前地址是 #/profile，则退回项目列表，避免地址与界面内容不一致。
  function changeProfileOpen(open: boolean) {
    setProfileOpen(open)
    if (!open && route.name === 'profile') navigate({ name: 'repositories' })
  }

  // 退出登录：请求服务端注销，并在 finally 中清空本地会话状态、广播用户变化、回到首页。
  // 注意：即使注销请求失败，本地也会被标记为未登录并离开工作区。
  async function logout() {
    try { await userLogout() } finally {
      onChange({ authenticated: false, username: null, status: 'anonymous' })
      notifyUserChanged()
      navigate({ name: 'landing' })
    }
  }
  // 已登录：渲染懒加载的账户菜单触发器与个人中心弹窗；未登录：仅提供登录/注册按钮。
  if (session?.authenticated) {
    // 用户名缺失时用兜底文案，但仍以已登录身份渲染账户菜单。
    const username = session.username ?? '我的账户'
    // 下方 JSX 根据 ready 决定显示占位触发器还是真实菜单，弹窗按需懒加载。
    return <>
      {ready ? <Suspense fallback={<AccountTriggerPlaceholder username={username}/>}>
        <AccountMenu username={username} role="user"
          onProfile={() => setProfileOpen(true)} onLogout={() => void logout()}/>
      </Suspense> : <AccountTriggerPlaceholder username={username}/>}
      {showProfile ? <Suspense fallback={null}><ProfileDialog key={session.username ?? ''} open onOpenChange={changeProfileOpen}
        onLoginRequired={requestLogin} navigate={navigate} account={session.username ?? ''}/></Suspense> : null}
    </>
  }
  // 未登录时只显示入口按钮；点击后带上 role=user 进入登录页。
  // 注意：这里没有像 requestLogin 那样携带 next 回跳地址，登录成功后会回项目列表而不是当前页。
  return <Button className="max-w-[min(40vw,180px)] truncate" variant="ghost" size="sm" onClick={() => navigate({ name: 'login', role: 'user' })} type="button">登录 / 注册</Button>
}

// 懒加载账户菜单期间的占位触发器：保持与正式菜单相同的尺寸与外观，减少布局抖动。
function AccountTriggerPlaceholder({ username }: { username: string }) {
  // 纯装饰性占位，不接收点击事件，并让辅助技术忽略它（aria-hidden）。
  return <span aria-hidden="true" title={username}
    className="inline-flex h-9 min-w-0 max-w-[min(38vw,11rem)] shrink items-center justify-center gap-1.5 whitespace-nowrap rounded-full border border-border-soft bg-card py-0 pl-1 pr-2 text-sm font-medium">
    <span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-accent">
      <UserRound className="size-3.5" aria-hidden="true"/>
    </span>
    <span className="min-w-0 truncate">{username}</span>
    <ChevronDown className="size-3.5 text-foreground-3" aria-hidden="true"/>
  </span>
}
