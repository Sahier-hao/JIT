import { Button } from '@/components/ui/button'
import { LoaderCircle } from 'lucide-react'
import { PasswordField } from '@/components/shared/PasswordField'
import { Input } from '@/components/ui/input'
import { useEffect, useState, type FormEvent } from 'react'
import { apiRequest } from '@/lib/apiClient'
import { record } from '@/lib/apiContract'
import type { Route } from '@/app/navigation'
import { userLogin, userRegister, type UserSession } from '@/features/account/sessionClient'
import { useEntryLanguage } from '@/features/account/entryLanguage'
import { loginCopy } from '@/features/account/entryCopy'

import { EntryPage, EntryHeader } from '@/components/layout/EntryChrome'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/light-tabs'

type Role = 'user' | 'admin'

// 登录/注册统一入口：普通用户和管理员通过页签切换身份，
// 两种身份调用各自的后端接口，登录成功后的去向也不同（项目工作区 vs 管理工作区）。
/** 登录页：用户与管理员共用入口，按角色调用各自的会话接口；支持中/英切换（默认中文）。 */
export function LoginPage({ route, session, navigate, onUser }: {
  route: Extract<Route, { name: 'login' }>
  session: UserSession | null
  navigate: (route: Route) => void
  onUser: (session: UserSession) => void
}) {
  // 入口页语言：默认中文，切换写入 localStorage，与落地页共享同一选择。
  const [language, toggleLanguage] = useEntryLanguage()
  const t = loginCopy[language]
  // role 决定当前页签和提交到哪个接口；初始值来自地址栏 ?role=admin|user。
  const [role, setRole] = useState<Role>(route.role ?? 'user')
  // 普通用户可以在“登录”和“注册”两种表单模式间切换；管理员不使用该状态。
  const [mode, setMode] = useState<'login' | 'register'>('login')
  // 用户名与密码等输入全部受控，便于提交失败后清空密码。
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  // 管理员首次初始化时需要二次输入密码确认。
  const [confirmation, setConfirmation] = useState('')
  // 当前表单的错误提示（接口失败信息或两次密码不一致）。
  const [error, setError] = useState('')
  // 提交进行中标记：为 true 时禁用提交按钮并显示加载图标，避免重复提交。
  const [busy, setBusy] = useState(false)
  // 管理员会话探测结果：
  // loading=是否仍在检查；authenticated=管理员是否已登录；
  // setupRequired=系统还没有管理员账户（需要先执行初始化）。
  const [admin, setAdmin] = useState<{ loading: boolean; authenticated: boolean; setupRequired: boolean; username: string | null }>({
    loading: true, authenticated: false, setupRequired: false, username: null,
  })

  // 地址栏里的角色变化时同步页签选择，并清除上一个角色留下的错误信息。
  useEffect(() => { setRole(route.role ?? 'user'); setError('') }, [route.role])
  // 只有切到管理员页签时才去探测管理员会话；角色切回用户或组件卸载时中止请求。
  useEffect(() => {
    if (role !== 'admin') return
    const controller = new AbortController()
    // 先标记“检查中”，避免在结果返回前把旧状态当成已确认。
    setAdmin(value => ({ ...value, loading: true }))
    // GET /api/admin/session 返回 authenticated、setupRequired、username。
    apiRequest({ path: '/api/admin/session', method: 'GET', signal: controller.signal }).then(body => {
      const value = record(body)
      // 请求在途中角色已切走时丢弃结果，防止覆盖新页签的状态。
      if (controller.signal.aborted) return
      setAdmin({
        loading: false,
        authenticated: value.authenticated === true,
        setupRequired: value.setupRequired === true,
        username: typeof value.username === 'string' ? value.username : null,
      })
    // 探测失败按“未登录且无需初始化”兜底，让页面仍能展示管理员登录表单。
    }).catch(() => { if (!controller.signal.aborted) setAdmin({ loading: false, authenticated: false, setupRequired: false, username: null }) })
    return () => controller.abort()
  }, [role])

  // 用户登录/注册成功后的衔接：先更新父组件的会话状态，
  // 若登录前带了合法的 #/... 回跳地址则回到原页面，否则进入项目列表。
  function afterUser(result: UserSession) {
    onUser(result)
    if (route.next && route.next.startsWith('#/')) window.location.hash = route.next.slice(1)
    else navigate({ name: 'repositories' })
  }
  // 管理员登录/初始化成功后统一进入管理工作区的模型视图。
  function afterAdmin() { navigate({ name: 'admin', view: 'models' }) }
  // 表单提交处理：按角色和模式分发到不同接口，并统一处理错误与按钮锁定。
  async function submit(event: FormEvent) {
    event.preventDefault()
    // 每次提交先复位错误并锁定按钮，防止用户连点造成重复请求。
    setBusy(true); setError('')
    try {
      if (role === 'admin') {
        if (admin.setupRequired) {
          // 首次初始化管理员：两次密码必须一致，否则不发送请求。
          if (password !== confirmation) throw new Error(t.mismatchError)
          await apiRequest({ path: '/api/admin/setup', method: 'POST', body: { username, password } })
        } else {
          // 已存在管理员账户：走普通管理员登录。
          await apiRequest({ path: '/api/admin/login', method: 'POST', body: { username, password } })
        }
        afterAdmin()
      } else {
        // 普通用户：根据当前模式调用注册或登录接口，返回值即最新会话。
        const result = mode === 'register' ? await userRegister(username, password) : await userLogin(username, password)
        afterUser(result)
      }
    } catch (failure) {
      // 优先展示接口返回的具体错误；非 Error 对象时按角色给一句兜底提示。
      setError(failure instanceof Error ? failure.message : (role === 'admin' ? t.adminFallbackError : t.userFallbackError))
    } finally { setBusy(false); setPassword(''); setConfirmation('') }
  }

  // 管理员状态检查完成后才算“管理员区域就绪”；
  // 未就绪时页面会提示“正在检查管理员状态…”，同时表单仍会渲染（见下方条件）。
  const adminReady = role === 'admin' && !admin.loading
  // 渲染登录页外壳、角色页签与表单；具体状态均由上面的 role/mode/admin/error/busy 驱动。
  return <EntryPage>
    <EntryHeader onHome={() => navigate({ name: 'landing' })} right={<>
      <Button variant="ghost" size="sm" type="button" aria-label={t.toggleAria} onClick={toggleLanguage}>{t.toggleLabel}</Button>
      <Button variant="ghost" size="sm" onClick={() => navigate({ name: 'landing' })} type="button">{t.backHome}</Button>
    </>}/>
    <main className="mx-auto grid w-full max-w-[1040px] flex-1 items-center gap-8 px-5 py-8 md:grid-cols-[minmax(0,1fr)_400px] md:gap-16 md:px-8 md:py-14">
      <section className="grid max-w-[480px] gap-4">
        <h1 className="font-display text-2xl leading-[1.18] tracking-tight text-foreground sm:text-3xl">{role === 'admin' ? t.titleAdmin : t.titleUser}</h1>
        <p className="text-sm leading-[1.85] text-foreground-2">{role === 'admin' ? t.descAdmin : t.descUser}</p>
      </section>

      <Tabs value={role} onValueChange={value => { setRole(value === 'admin' ? 'admin' : 'user'); setError('') }}
        className="grid gap-4 rounded-xl border border-border-soft bg-card p-4 shadow-sm sm:p-6" aria-label={t.formLabel}>
        <TabsList className="grid h-10 w-full grid-cols-2" aria-label={t.roleLabel}>
          <TabsTrigger value="user">{t.tabUser}</TabsTrigger>
          <TabsTrigger value="admin">{t.tabAdmin}</TabsTrigger>
        </TabsList>

        <TabsContent value={role} className="grid gap-3">
          {role === 'admin' && admin.loading ? <p className="text-xs text-foreground-3">{t.adminChecking}</p> : null}
          {role === 'admin' && adminReady && admin.authenticated ? <div className="grid justify-items-start gap-3">
            <p className="text-sm text-foreground-2">{t.adminLoggedInPrefix}{admin.username ?? ''}{t.adminLoggedInSuffix}</p>
            <Button variant='default' onClick={afterAdmin} className="w-full" type="button">{t.enterAdmin}</Button>
          </div> : null}
          {role === 'user' && session?.authenticated ? <div className="grid justify-items-start gap-3">
            <p className="text-sm text-foreground-2">{t.userLoggedInPrefix}{session.username}{t.userLoggedInSuffix}</p>
            <Button variant='default' onClick={() => navigate({ name: 'repositories' })} className="w-full" type="button">{t.continueProjects}</Button>
          </div> : null}

          {(!adminReady || !admin.authenticated) && !(role === 'user' && session?.authenticated) ? <form className="grid gap-3" onSubmit={submit}>
            {role === 'admin' && admin.setupRequired ? <p className="text-xs text-foreground-3">{t.setupHint}</p> : null}
            <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">{t.usernameLabel}</span>
              <Input aria-label={role === 'admin' ? t.usernameAriaAdmin : t.usernameAriaUser} autoComplete="username" maxLength={80} value={username} onChange={event => setUsername(event.target.value)}/>
            </label>
            <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">{t.passwordLabel}</span>
              <PasswordField aria-label={role === 'admin' ? t.passwordAriaAdmin : t.passwordAriaUser} autoComplete={mode === 'register' || admin.setupRequired ? 'new-password' : 'current-password'} maxLength={256} value={password} onChange={event => setPassword(event.target.value)}/>
            </label>
            {role === 'admin' && admin.setupRequired ? <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">{t.confirmLabel}</span>
              <PasswordField aria-label={t.confirmAria} autoComplete="new-password" maxLength={256} value={confirmation} onChange={event => setConfirmation(event.target.value)}/>
            </label> : null}
            {role === 'user' && mode === 'register' ? <p className="text-xs text-foreground-3">{t.registerHint}</p> : null}
            {error ? <p className="text-xs text-rose" role="alert">{error}</p> : null}
            <Button variant='default' type="submit" className="w-full" disabled={Boolean(busy)}>{busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}{role === 'admin' ? (admin.setupRequired ? t.submitSetup : t.submitAdmin) : (mode === 'register' ? t.submitRegister : t.submitLogin)}</Button>
            {role === 'user' ? <Button variant="ghost" type="button" className="justify-self-start border-0 bg-transparent text-xs text-accent underline underline-offset-2 hover:text-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError('') }}>
              {mode === 'login' ? t.toRegister : t.toLogin}
            </Button> : null}
          </form> : null}
        </TabsContent>
      </Tabs>
    </main>
  </EntryPage>
}