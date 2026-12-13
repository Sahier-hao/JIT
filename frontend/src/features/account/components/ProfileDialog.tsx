import { Button } from '@/components/ui/button'
import { Dialog, DialogClose, DialogContent, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { PasswordField } from '@/components/shared/PasswordField'
import { EmptyState, LoadingNotice } from '@/components/shared/Feedback'
import { ApiError } from '@/lib/apiContract'
import { CalendarDays, ChevronRight, Database, FlaskConical, KeyRound, Layers3, LoaderCircle, UserRound, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  changeUserPassword, linkUserGitHub, updateUserProfile, userExperiments, userModels, userProfile,
  type UserModel, type UserProfile,
} from '@/features/account/userClient'
import {
  deepseekSettings, deleteDeepSeekKey, saveDeepSeekKey, testDeepSeekKey,
  type DeepSeekModel, type DeepSeekSettings, type DeepSeekVerifyStatus,
} from '@/features/account/deepseekClient'
import { NativeSelect } from '@/components/ui/native-select'
import type { TrainingExperiment } from '@/features/admin/adminContracts'
import type { Route } from '@/app/navigation'

const STATUS_LABELS: Record<string, string> = {
  queued: '排队中', running: '训练中', completed: '已完成',
  partial: '部分完成', failed: '失败', cancelled: '已取消', interrupted: '已中断',
}
const VERIFY_LABELS: Record<DeepSeekVerifyStatus, string> = {
  available: '可用', invalid: '密钥无效', 'insufficient-balance': '余额不足',
  'rate-limited': '触发限流', unavailable: '服务不可用', timeout: '连接超时',
}
const DEEPSEEK_MODELS: { value: DeepSeekModel; label: string }[] = [
  { value: 'deepseek-chat', label: 'deepseek-chat' },
  { value: 'deepseek-reasoner', label: 'deepseek-reasoner' },
]

function dateText(epoch: number): string {
  return new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' })
    .format(new Date(epoch * 1000))
}

function timestampText(value: string | null): string {
  if (!value) return '尚未验证'
  const parsed = Date.parse(value)
  if (!Number.isFinite(parsed)) return '尚未验证'
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(new Date(parsed))
}

function modelReady(model: UserModel): boolean {
  return model.enabled && model.state === 'ready'
}

export function ProfileDialog({ open, onOpenChange, onLoginRequired, navigate, account }: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onLoginRequired: () => void
  navigate: (route: Route) => void
  account: string
}) {
  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent aria-describedby={undefined} showCloseButton={false} className="max-h-[90vh] gap-0 overflow-y-auto p-0" style={{ width: 'min(92vw, 620px)', maxWidth: 'none' }}>
      {open ? <ProfileSettings key={account} account={account} onLoginRequired={onLoginRequired} navigate={navigate} onClose={() => onOpenChange(false)}/> : null}
    </DialogContent>
  </Dialog>
}

function ProfileSettings({ account, onLoginRequired, navigate, onClose }: {
  account: string
  onLoginRequired: () => void
  navigate: (route: Route) => void
  onClose: () => void
}) {
  const [profile, setProfile] = useState<UserProfile | null>(null)
  const [recent, setRecent] = useState<TrainingExperiment[]>([])
  const [models, setModels] = useState<UserModel[]>([])
  const [displayName, setDisplayName] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState('')
  const [githubBusy, setGithubBusy] = useState(false)
  const [tab, setTab] = useState('overview')
  const [deepseek, setDeepseek] = useState<DeepSeekSettings | null>(null)
  const [deepseekLoading, setDeepseekLoading] = useState(true)
  const [deepseekLoadError, setDeepseekLoadError] = useState('')
  const [deepseekKey, setDeepseekKey] = useState('')
  const [deepseekModel, setDeepseekModel] = useState<DeepSeekModel>('deepseek-chat')
  const [deepseekBusy, setDeepseekBusy] = useState('')
  const [deepseekNotice, setDeepseekNotice] = useState('')
  const [deepseekError, setDeepseekError] = useState('')
  const [deepseekEditing, setDeepseekEditing] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const deepseekTicket = useRef(0)

  const loadDeepseek = useCallback(async (signal?: AbortSignal) => {
    const ticket = ++deepseekTicket.current
    setDeepseekLoading(true)
    setDeepseekLoadError('')
    try {
      const value = await deepseekSettings(undefined, signal)
      if (signal?.aborted || ticket !== deepseekTicket.current) return
      setDeepseek(value)
      if (value.model) setDeepseekModel(value.model)
    } catch (failure) {
      if (signal?.aborted || ticket !== deepseekTicket.current) return
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setDeepseekLoadError(failure instanceof Error ? failure.message : 'DeepSeek 接入状态读取失败')
    } finally {
      if (!signal?.aborted && ticket === deepseekTicket.current) setDeepseekLoading(false)
    }
  }, [onLoginRequired])

  useEffect(() => {
    const controller = new AbortController()
    deepseekTicket.current += 1
    Promise.all([
      userProfile(controller.signal).then(value => {
        if (controller.signal.aborted) return null
        setProfile(value)
        setDisplayName(value.displayName ?? '')
        return value
      }),
      userExperiments(controller.signal).catch(() => []),
      userModels(controller.signal).catch(() => []),
    ]).then(([, experiments, ownedModels]) => {
      if (controller.signal.aborted) return
      setRecent(experiments.slice(0, 3))
      setModels(ownedModels)
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '个人资料读取失败')
    })
    void loadDeepseek(controller.signal)
    return () => controller.abort()
  }, [account, loadDeepseek, onLoginRequired])

  async function saveName(event: FormEvent) {
    event.preventDefault()
    setBusy('name')
    setError('')
    setNotice('')
    try {
      const result = await updateUserProfile(displayName)
      setProfile(value => value ? { ...value, displayName: result.displayName } : value)
      setNotice('显示名称已保存')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '保存失败')
    } finally {
      setBusy('')
    }
  }

  async function savePassword(event: FormEvent) {
    event.preventDefault()
    setBusy('password')
    setError('')
    setNotice('')
    try {
      await changeUserPassword(currentPassword, newPassword)
      setCurrentPassword('')
      setNewPassword('')
      setNotice('密码已更新；其他浏览器的登录已失效')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : '密码修改失败')
    } finally {
      setBusy('')
    }
  }

  async function connectGitHub() {
    setGithubBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await linkUserGitHub()
      setProfile(value => value ? { ...value, github: result } : value)
      setNotice(result.login ? `GitHub 已关联：@${result.login}` : 'GitHub 关联已检测')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setError(failure instanceof Error ? failure.message : 'GitHub 关联失败')
    } finally {
      setGithubBusy(false)
    }
  }

  async function saveDeepseekKey(event: FormEvent) {
    event.preventDefault()
    setDeepseekBusy('save')
    setDeepseekError('')
    setDeepseekNotice('')
    try {
      const value = await saveDeepSeekKey(deepseekKey.trim(), deepseekModel)
      setDeepseek(value)
      setDeepseekKey('')
      setDeepseekEditing(false)
      setConfirmDelete(false)
      setDeepseekNotice('密钥已保存')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setDeepseekError(failure instanceof Error ? failure.message : '保存密钥失败')
    } finally {
      setDeepseekBusy('')
    }
  }

  async function testDeepseekConnection() {
    setDeepseekBusy('test')
    setDeepseekError('')
    setDeepseekNotice('')
    try {
      const entered = deepseekKey.trim()
      const result = await testDeepSeekKey({
        model: deepseekModel,
        ...(entered ? { apiKey: entered } : {}),
      })
      setDeepseekNotice(`测试结果：${VERIFY_LABELS[result.status]}`)
      if (!entered) setDeepseek(await deepseekSettings())
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setDeepseekError(failure instanceof Error ? failure.message : '测试连接失败')
    } finally {
      setDeepseekBusy('')
    }
  }

  async function removeDeepseekKey() {
    setDeepseekBusy('delete')
    setDeepseekError('')
    setDeepseekNotice('')
    try {
      const value = await deleteDeepSeekKey()
      setDeepseek(value)
      setDeepseekKey('')
      setDeepseekEditing(false)
      setConfirmDelete(false)
      setDeepseekNotice('密钥已删除；已保存的 AI 建议仍保留')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onLoginRequired()
      else setDeepseekError(failure instanceof Error ? failure.message : '删除密钥失败')
    } finally {
      setDeepseekBusy('')
    }
  }

  const name = profile?.displayName || profile?.username || ''
  const readyModels = models.filter(modelReady).length
  return <>
    <header className="relative bg-dark px-5 py-4 text-on-dark">
      <div className="flex items-center gap-3 pr-10">
        <span className="grid size-11 shrink-0 place-items-center rounded-md border border-on-dark/15 bg-on-dark/10 font-display text-lg font-semibold text-on-dark" aria-hidden="true">{name ? name.slice(0, 1).toUpperCase() : '·'}</span>
        <div className="grid min-w-0 content-center gap-0.5">
          <DialogTitle className="truncate text-base font-semibold text-on-dark">个人中心</DialogTitle>
          <p className="truncate text-xs text-on-dark-soft">{profile ? `${profile.displayName || profile.username} · @${profile.username}` : ''}</p>
        </div>
      </div>
      <DialogClose asChild><Button type="button" variant="ghost" size="icon-sm" aria-label="关闭" className="absolute right-3 top-3 text-on-dark-soft hover:bg-on-dark/10 hover:text-on-dark"><X aria-hidden="true"/></Button></DialogClose>
    </header>
    {!profile ? <div className="p-6">{error
      ? <EmptyState title="个人资料不可用" description={error}/>
      : <LoadingNotice label="正在读取个人资料"/>}</div> : <div className="px-6 pb-6 pt-4">
      <Tabs value={tab} onValueChange={value => { setTab(value); setError(''); setNotice('') }} className="gap-0">
        <TabsList className="grid h-10 w-full grid-cols-3 rounded-md bg-sunken p-1">
          <TabsTrigger value="overview"><UserRound aria-hidden="true"/>概览</TabsTrigger>
          <TabsTrigger value="settings"><KeyRound aria-hidden="true"/>账户设置</TabsTrigger>
          <TabsTrigger value="deepseek"><KeyRound aria-hidden="true"/>DeepSeek</TabsTrigger>
        </TabsList>
        {error ? <p className="mt-4 text-xs text-rose" role="alert">{error}</p> : null}
        {notice ? <p className="mt-4 text-xs text-teal-deep" role="status">{notice}</p> : null}
        <TabsContent value="overview" className="grid gap-5 pt-5">
          <div className="flex items-center gap-2 text-xs text-foreground-3"><CalendarDays aria-hidden="true" size={14}/><span>加入于 {dateText(profile.createdAt)}</span></div>
          <div className="grid gap-2 sm:grid-cols-3">
            {([
              { icon: Database, label: '数据版本', value: profile.datasetCount, route: { name: 'my-data' } as Route },
              { icon: FlaskConical, label: '训练实验', value: profile.experimentCount, route: { name: 'my-training' } as Route },
              { icon: Layers3, label: '模型', value: profile.modelCount, route: { name: 'my-models' } as Route },
            ]).map(item => <Button key={item.label} variant="ghost" type="button" className="grid h-auto min-w-0 gap-2 rounded-md border border-border-soft bg-card p-3 text-left hover:bg-hover" onClick={() => { onClose(); navigate(item.route) }}>
              <span className="flex items-center gap-2 text-xs text-foreground-3"><item.icon aria-hidden="true" size={15}/>{item.label}</span>
              <strong className="text-2xl font-semibold tabular-nums text-foreground">{item.value}</strong>
              <span className="flex items-center justify-between text-xs text-foreground-3">查看记录<ChevronRight aria-hidden="true" size={14}/></span>
            </Button>)}
          </div>
          <section className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border-soft bg-card px-3 py-3">
            <div className="grid min-w-0 gap-0.5">
              <span className="text-sm font-medium text-foreground">GitHub 关联</span>
              <span className="text-xs text-foreground-3">
                {profile.github.connected
                  ? (profile.github.login ? `已关联 @${profile.github.login}，可读取有权限的私有仓库。` : '已检测到 GitHub 授权，可读取有权限的私有仓库。')
                  : '私有仓库的 PR 同步前需要先关联 GitHub。'}
              </span>
            </div>
            <Button type="button" variant="outline" size="sm" disabled={githubBusy} onClick={() => void connectGitHub()}>
              {githubBusy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}
              {profile.github.connected ? '检测账号' : '关联 GitHub'}
            </Button>
          </section>
          <section className="grid gap-2">
            <div className="flex items-baseline justify-between gap-2"><h2 className="text-sm font-semibold text-foreground">最近训练</h2><Button type="button" variant="ghost" size="sm" onClick={() => { onClose(); navigate({ name: 'my-training' }) }}>全部训练<ChevronRight aria-hidden="true"/></Button></div>
            {recent.length ? recent.map(item => <Button key={item.experimentId} variant="ghost" type="button" className="flex h-auto min-w-0 items-center justify-between gap-3 rounded-sm border border-border-soft bg-card px-3 py-2.5 text-left hover:bg-hover" onClick={() => { onClose(); navigate({ name: 'my-training', experimentId: item.experimentId }) }}>
              <span className="grid min-w-0 gap-0.5"><strong className="truncate text-sm font-medium text-foreground">{item.datasetVersion}</strong><span className="text-xs text-foreground-3">{item.tasks.length} 个方法 · {item.splitPreset}</span></span>
              <span className="shrink-0 text-xs text-foreground-3">{STATUS_LABELS[item.status] ?? item.status}</span>
            </Button>) : <div className="rounded-sm border border-dashed border-border-soft px-3 py-4 text-sm text-foreground-3">还没有训练记录</div>}
          </section>
          <section className="flex items-center justify-between gap-3 rounded-md border border-border-soft bg-card px-3 py-3">
            <div className="grid gap-0.5"><span className="text-sm font-medium text-foreground">模型可用状态</span><span className="text-xs text-foreground-3">{readyModels} 个可用 · {profile.modelCount} 个模型</span></div>
            <Button type="button" variant="ghost" size="sm" onClick={() => { onClose(); navigate({ name: 'my-models' }) }}>查看模型<ChevronRight aria-hidden="true"/></Button>
          </section>
        </TabsContent>
        <TabsContent value="settings" className="grid gap-5 pt-5">
          <form className="grid gap-5" onSubmit={saveName}>
            <label className="grid gap-2">
              <span className="text-xs font-medium text-foreground-2">显示名称</span>
              <Input className="h-10 bg-sunken/60" aria-label="显示名称" maxLength={40} value={displayName} onChange={event => setDisplayName(event.target.value)} placeholder="留空则显示账户名"/>
            </label>
            <div className="flex justify-end"><Button size="sm" className="min-w-24" type="submit" disabled={Boolean(busy === 'name')}>{busy === 'name' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}保存名称</Button></div>
          </form>
          <div className="border-t border-border-soft pt-5">
          <form className="grid gap-4" onSubmit={savePassword}>
            <label className="grid gap-2"><span className="text-xs font-medium text-foreground-2">当前密码</span>
              <PasswordField className="h-10 bg-sunken/60" aria-label="当前密码" autoComplete="current-password" value={currentPassword} onChange={event => setCurrentPassword(event.target.value)}/>
            </label>
            <label className="grid gap-2"><span className="text-xs font-medium text-foreground-2">新密码</span>
              <PasswordField className="h-10 bg-sunken/60" aria-label="新密码" autoComplete="new-password" value={newPassword} onChange={event => setNewPassword(event.target.value)}/>
            </label>
            <div className="flex justify-end"><Button size="sm" className="min-w-24" type="submit" disabled={Boolean(!currentPassword || newPassword.length < 8) || Boolean(busy === 'password')}>{busy === 'password' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}更新密码</Button></div>
          </form>
          </div>
        </TabsContent>
        <TabsContent value="deepseek" className="grid gap-5 pt-5">
          {deepseekLoadError ? <div className="grid gap-2 text-xs" role="alert">
            <p className="text-rose">{deepseekLoadError}</p>
            <Button type="button" size="sm" variant="outline" className="justify-self-start"
              disabled={deepseekLoading} onClick={() => void loadDeepseek()}>
              {deepseekLoading ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}重试读取接入状态
            </Button>
          </div> : null}
          {!deepseek ? (deepseekLoading ? <LoadingNotice label="正在读取 DeepSeek 接入状态"/> : null) : <>
            <section className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border-soft bg-card px-3 py-3">
              <div className="grid min-w-0 gap-0.5">
                <span className="text-sm font-medium text-foreground">DeepSeek 接入</span>
                <span className="text-xs text-foreground-3">
                  {deepseek.configured && !deepseek.needsReentry
                    ? `已接入 · ${deepseek.maskedKey ?? 'sk-…'} · ${deepseek.model ?? '未选模型'}`
                    : deepseek.needsReentry ? '需要重新填写密钥' : '未接入'}
                </span>
                {deepseek.configured && !deepseek.needsReentry
                  ? <span className="text-xs text-foreground-3">最近验证 {timestampText(deepseek.lastVerifiedAt)}</span>
                  : null}
              </div>
              {deepseek.configured && !deepseek.needsReentry && !deepseekEditing ? <div className="flex flex-wrap gap-2">
                <Button type="button" size="sm" variant="outline" disabled={Boolean(deepseekBusy)} onClick={() => void testDeepseekConnection()}>
                  {deepseekBusy === 'test' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}测试连接
                </Button>
                <Button type="button" size="sm" variant="outline" onClick={() => { setDeepseekEditing(true); setDeepseekError(''); setDeepseekNotice('') }}>替换密钥</Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setConfirmDelete(true)}>删除</Button>
              </div> : null}
            </section>
            {confirmDelete ? <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-rose/30 bg-rose-soft px-3 py-2 text-xs text-rose-deep">
              <span>确认删除密钥？已保存的 AI 建议仍保留。</span>
              <div className="flex gap-2">
                <Button type="button" size="sm" variant="destructive" disabled={Boolean(deepseekBusy)} onClick={() => void removeDeepseekKey()}>确认删除</Button>
                <Button type="button" size="sm" variant="outline" onClick={() => setConfirmDelete(false)}>取消</Button>
              </div>
            </div> : null}
            {(!deepseek.configured || deepseek.needsReentry || deepseekEditing) ? <form className="grid gap-4" onSubmit={saveDeepseekKey}>
              <label className="grid gap-2">
                <span className="text-xs font-medium text-foreground-2">API Key</span>
                <PasswordField className="h-10 bg-sunken/60" aria-label="DeepSeek API Key" autoComplete="off" value={deepseekKey} onChange={event => setDeepseekKey(event.target.value)} placeholder="sk-…"/>
              </label>
              <label className="grid gap-2">
                <span className="text-xs font-medium text-foreground-2">模型</span>
                <NativeSelect aria-label="DeepSeek 模型" value={deepseekModel} onChange={event => setDeepseekModel(event.target.value as DeepSeekModel)}>
                  {DEEPSEEK_MODELS.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
                </NativeSelect>
              </label>
              <p className="text-xs text-foreground-3">地址 {deepseek.baseUrl}</p>
              <div className="flex flex-wrap justify-end gap-2">
                {deepseekEditing ? <Button type="button" size="sm" variant="outline" onClick={() => { setDeepseekEditing(false); setDeepseekKey(''); setDeepseekError(''); setDeepseekNotice('') }}>取消</Button> : null}
                <Button type="button" size="sm" variant="outline" disabled={Boolean(deepseekBusy)} onClick={() => void testDeepseekConnection()}>
                  {deepseekBusy === 'test' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}测试连接
                </Button>
                <Button type="submit" size="sm" disabled={!deepseekKey.trim() || Boolean(deepseekBusy)}>
                  {deepseekBusy === 'save' ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}保存密钥
                </Button>
              </div>
            </form> : null}
            {deepseekNotice ? <p className="text-xs text-teal-deep" role="status">{deepseekNotice}</p> : null}
            {deepseekError ? <p className="text-xs text-rose" role="alert">{deepseekError}</p> : null}
          </>}
        </TabsContent>
      </Tabs>
    </div>}
  </>
}
