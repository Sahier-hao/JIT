import { ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'



import { useEffect, useImperativeHandle, useRef, useState, type FormEvent, type Ref } from 'react'
import { updateRepository, type UpdateState } from '@/features/projects/repositoryUpdatesClient'
import { displayTime } from '@/lib/domain'
import { FailureNotice } from '@/components/shared/Feedback'
import { cn } from '@/lib/utils'

// 状态标题文案：把后端 UpdateState.status 翻译成用户能直接理解的一句话。
const LABELS: Record<UpdateState['status'], string> = {
  idle: '尚未开启提醒',
  checking: '正在检查远端提交…',
  analyzing: '正在检查远端提交…',
  updated: '有新提交待分析',
  'up-to-date': '没有新提交',
  error: '检查未完成',
}
// 顶栏按钮上的短状态文案，空间有限时使用。
const SHORT: Record<UpdateState['status'], string> = { idle: '未开启', checking: '检查中', analyzing: '检查中', updated: '有新提交', 'up-to-date': '无新提交', error: '未完成' }
// 常见错误码到可操作提示的映射；未列出的错误码在组件内使用兜底文案。
const ERRORS: Record<string, string> = {
  REPOSITORY_UNAVAILABLE: '无法读取仓库，请检查地址、分支或网络后重试。',
  REPOSITORY_CHECK_TIMEOUT: '检查远端仓库超时，请重试。',
  CONFLICT_ACTIVE_SYNC: '项目已有进行中的分析，结束后可重试检查。',
  SYNC_INTERRUPTED: '服务停止时检查未完成，请重试。',
}
// 状态圆点颜色：active=蓝色（检查中/有新提交），ok=青色（未开启或无新提交），alert=红色（失败）。
const TONE_DOT: Record<string, string> = { active: 'bg-blue', ok: 'bg-teal', alert: 'bg-rose' }

// 可选的命令式句柄：父组件通过 ref 调用 refresh() 时，立即触发一次远端检查。
export type UpdateHandle = { refresh: () => void }

/** 分支提醒：只检查追踪分支的新提交并写站内提醒，绝不自动创建分析。 */
export function RepositoryUpdates({ repositoryId, onUpdated, onAnalyze, ref }: { repositoryId: string; onUpdated: () => void; onAnalyze?: (branch: string) => void; ref?: Ref<UpdateHandle> }) {
  // state 是服务端返回的提醒配置与最近一次检查结果；null 表示尚未读取成功。
  const [state, setState] = useState<UpdateState | null>(null)
  // error 保存读取或提交失败的异常；非空时对话框显示失败提示与“重新读取”入口。
  const [error, setError] = useState<unknown>(null)
  // attempt 是重新读取计数器：初读、轮询刷新、手动重试都通过递增它触发下方的读取 useEffect。
  const [attempt, setAttempt] = useState(0)
  // busy 表示配置/检查请求正在提交，用于禁用按钮并防止重复操作。
  const [busy, setBusy] = useState(false)
  // locked 是同步互斥锁：同一时刻只允许一个 act 请求在途，避免连点重复发送请求。
  const locked = useRef(false)
  // 用 ref 保存最新的 onUpdated 回调，避免父组件每次渲染导致读取副作用重新执行。
  const callback = useRef(onUpdated)
  // open 控制设置/状态对话框开关；branch 与 interval 是表单草稿，
  // 为 null 表示尚未修改、沿用服务端当前配置。
  const [open, setOpen] = useState(false)
  const [branch, setBranch] = useState<string | null>(null)
  const [interval, setIntervalValue] = useState<number | null>(null)
  // lastSignature 记录上一次接受的 `status:remoteHead` 组合，用来判断结果是否真的变化；
  // 只有变化时才通知父页面刷新，避免轮询返回相同数据也反复触发回调。
  const lastSignature = useRef('')
  // 父组件传入的 onUpdated 变化时同步到 ref，不因此重新执行读取请求。
  useEffect(() => { callback.current = onUpdated }, [onUpdated])
  // 接收并落地一次服务端状态：先更新界面状态，再比较签名通知父组件刷新。
  function accept(value: UpdateState) {
    setState(value)
    const signature = `${value.status}:${value.remoteHead ?? ''}`
    if (signature !== lastSignature.current) {
      // 首次读取只记录签名不回调；之后每次状态或远端 HEAD 变化都通知父页面刷新项目数据。
      if (lastSignature.current) callback.current()
      lastSignature.current = signature
    }
  }
  // 读取提醒配置：repositoryId 变化或 attempt 递增时发起；组件卸载时中止在途请求。
  useEffect(() => {
    const controller = new AbortController()
    // GET /api/v1/repositories/{id}/updates 返回当前配置与最近检查结果。
    updateRepository(repositoryId, 'read', undefined, controller.signal).then(value => {
      // 只有请求仍是当前请求时才接受结果并清空旧错误。
      if (!controller.signal.aborted) { accept(value); setError(null) }
    }).catch(failure => { if (!controller.signal.aborted) setError(failure) })
    return () => controller.abort()
  }, [repositoryId, attempt])
  // running 表示服务端正在检查（checking/analyzing），期间禁用“立即检查”和“保存”按钮。
  const running = state?.status === 'checking' || state?.status === 'analyzing'
  const checking = state?.status === 'checking'
  // 轮询：检查中每 2 秒刷新一次结果，已开启订阅且空闲时每 15 秒刷新一次；
  // 页面在后台（hidden）时跳过轮询，减少无效请求。
  useEffect(() => {
    if (!checking && !state?.enabled) return
    const timer = setInterval(() => { if (document.visibilityState !== 'hidden') setAttempt(value => value + 1) }, checking ? 2000 : 15000)
    return () => clearInterval(timer)
  }, [checking, state?.enabled])

  // 统一动作入口：
  // - refresh：POST /refresh 触发一次远端检查；
  // - configure：PATCH /updates 修改订阅开关、分支或检查频率；
  // check=true 表示配置保存后再立刻检查一次（对应“保存并检查”）。
  async function act(action: 'refresh' | 'configure', body?: { enabled?: boolean; branch?: string; intervalSeconds?: number }, check = false) {
    // 已有动作在途时直接忽略，保证同一时间只有一个写操作。
    if (locked.current) return
    // 加锁并进入 busy 状态，同时清掉上一次的错误提示。
    locked.current = true; setBusy(true); setError(null)
    try {
      // 先执行动作本身（refresh 或 configure），并把返回状态显示到界面。
      accept(await updateRepository(repositoryId, action, body))
      // configure 且要求检查时，继续发起一次 refresh，把状态推进到“检查中”。
      if (check) accept(await updateRepository(repositoryId, 'refresh'))
    } catch (failure) { setError(failure) }
    finally { locked.current = false; setBusy(false) }
  }
  // 表单提交“保存并检查”：未修改的分支/频率沿用服务端当前值，默认分支用 HEAD 表示。
  function save(event: FormEvent) {
    event.preventDefault()
    void act('configure', { branch: branch ?? state?.branch ?? 'HEAD', intervalSeconds: interval ?? state?.intervalSeconds ?? 300 }, true)
  }
  // 把 refresh 方法暴露给可选的父级 ref，调用方无需展开对话框也能触发一次检查。
  useImperativeHandle(ref, () => ({ refresh: () => { void act('refresh') } }))
  // 生成展示文案：优先使用远端解析出的真实分支名，否则把 HEAD 解释为“默认分支”。
  const branchLabel = state?.resolvedBranch ?? (state?.branch === 'HEAD' ? '默认分支' : state?.branch) ?? '默认分支'
  // 截取远端 HEAD 的前 7 位用于展示，避免完整 40 位哈希撑破布局。
  const head = state?.remoteHead?.slice(0, 7)
  // 状态色调：失败用 alert；检查中/有新提交/读取中用 active；其余用 ok。
  const tone = state ? (state.status === 'error' ? 'alert' : state.status === 'checking' || state.status === 'analyzing' || state.status === 'updated' ? 'active' : 'ok') : 'active'
  // 根据当前状态生成一句详细描述，展示在对话框状态条中。
  const detail = state ? {
    idle: '开启后定期检查远端分支，只提醒，不自动分析。',
    checking: `正在读取远端 ${branchLabel} 的最新提交。`,
    analyzing: `正在读取远端 ${branchLabel} 的最新提交。`,
    updated: `远端 ${branchLabel}${head ? ` 在 ${head}` : ''} 有新提交。`,
    'up-to-date': `远端 ${branchLabel}${head ? ` 停在 ${head}` : ''}。`,
    error: '这次检查没有完成，可以重试。',
  }[state.status] : ''
  // 渲染顶部“检查分支更新”按钮与对话框：
  // 对话框按 error / state 分支展示读取失败与重试、状态标题和“立即检查”、订阅开关，以及提醒设置表单。
  return <>
    <Button variant="ghost" type="button" className="inline-flex items-center gap-1.5 rounded-sm border border-border-soft bg-card px-2 py-1 text-xs text-foreground-2 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" onClick={() => setOpen(true)} aria-haspopup="dialog">
      <span className={cn('size-1.5 rounded-full', TONE_DOT[tone])} aria-hidden="true"/>
      <b className="font-medium">检查分支更新</b>
      <span className="text-foreground-3">{state ? state.enabled && state.status === 'idle' ? '已开启' : SHORT[state.status] : '读取中'}</span>
      <ChevronRight aria-hidden="true" focusable="false" strokeWidth={1.5} size={13} className="text-foreground-4"/>
    </Button>
    <Dialog open={open} onOpenChange={setOpen}><DialogContent aria-describedby={undefined} className="max-h-[90vh] overflow-auto" style={{width: `min(92vw, ${560}px)`, maxWidth: 'none'}}><DialogHeader><DialogTitle>订阅分支更新</DialogTitle></DialogHeader>{error ? <FailureNotice error={error}/> : null}{!state || error ? <div className="grid justify-items-start gap-2">
        <p className="text-sm text-foreground-3">提醒状态暂时不可用。</p>
        <Button size="sm" disabled={busy} onClick={() => setAttempt(value => value + 1)} variant="outline" type="button">重新读取</Button>
      </div> : <div className="grid gap-3">
        <div className="flex flex-wrap items-center gap-2 rounded-sm border border-border-soft p-2.5">
          <span className={cn('size-2 rounded-full', TONE_DOT[tone])} aria-hidden="true"/>
          <p role="status" data-testid="update-status-title" className="text-sm font-medium text-foreground">{LABELS[state.status]}</p>
          <span className="text-xs text-foreground-3">{state.lastCheckedAt ? displayTime(state.lastCheckedAt) : '尚未检查'}</span>
          <Button className="ml-auto" size="sm" variant={state.status === 'error' ? 'destructive' : 'outline'} disabled={busy || running} onClick={() => void act('refresh')} type="button">{running ? '检查中…' : state.status === 'error' ? '重试检查' : '立即检查'}</Button>
        </div>
        <p className="text-xs leading-body text-foreground-3">{state.status === 'error' ? (ERRORS[state.errorCode ?? ''] ?? `检查未完成（${state.errorCode ?? '未知原因'}），请重试；已有分析记录仍可查看。`) : detail}</p>
        {state.status === 'updated' && onAnalyze ? <div className="flex justify-end"><Button variant='default' size="sm" onClick={() => { setOpen(false); onAnalyze(state.resolvedBranch ?? (state.branch === 'HEAD' ? '' : state.branch)) }} type="button">分析这次更新</Button></div> : null}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-soft pt-2 text-xs text-foreground-3">
          <span className="inline-flex items-center gap-2"><Switch checked={state.enabled} disabled={busy} onCheckedChange={checked => (checked => void act('configure', { enabled: checked }))(checked === true)} aria-label="订阅分支更新"/><span>订阅</span></span>
          <span>{`每 ${state.intervalSeconds / 60} 分钟检查一次`}</span>
        </div>
        <form className="grid gap-2 border-t border-border-soft pt-3" onSubmit={save}>
          <p className="text-sm font-semibold text-foreground">提醒设置</p>
          <div className="grid gap-1.5">
            <span className="text-xs font-medium text-foreground-2">跟踪分支</span>
            <Input aria-label="提醒跟踪分支" value={branch ?? state.branch} onChange={event => setBranch(event.target.value)} disabled={busy || running}/>
          </div>
          <div className="grid gap-1.5">
            <span className="text-xs font-medium text-foreground-2">检查频率</span>
            <Select value={interval ?? state.intervalSeconds == null ? '' : String(interval ?? state.intervalSeconds)} onValueChange={nextValue => (value => setIntervalValue(Number(value)))(nextValue === '__jit_empty__' ? '' : nextValue)} disabled={busy || running}><SelectTrigger aria-label="仓库检查频率"><SelectValue placeholder={"请选择"}/></SelectTrigger><SelectContent>{([...new Set([300, 900, 1800, 3600, state.intervalSeconds])].sort((a, b) => a - b).map(value => ({ value, label: `每 ${value / 60} 分钟` }))).map(option => <SelectItem key={String(option.value)} value={String(option.value) || '__jit_empty__'} disabled={'disabled' in option && option.disabled === true}>{option.label}</SelectItem>)}</SelectContent></Select>
          </div>
          <div className="flex justify-end"><Button type="submit" variant='default' size="sm" disabled={busy || running}>保存并检查</Button></div>
        </form>
      </div>}</DialogContent></Dialog>
  </>
}
