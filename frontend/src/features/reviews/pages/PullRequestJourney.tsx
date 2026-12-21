// ───────────────────────────────────────────────────────────────────────────
// 文件职责：PR 审查工作台的主入口（PullRequestWork）。
// 路由 pr-work 进入后由 WorkspaceRoutes 渲染本组件；它把“读取固定 PR 快照 →
// 创建/恢复个人工作单 → 阅读代码与提交 → 记录问题与结论 → 备份/导出”串成一条流程。
// 同时重新导出 FixedPRSnapshot，供站内提醒/固定来源链接的只读预览路由复用同一个懒加载分包。
//
// 调用链概览：
//   路由（#/reviews/... 或 #/projects/:id/prs/...）
//     → PullRequestWork（本文件）
//       → refreshPR / getPRSnapshot（prReviewClient.ts：拉取或读取固定版本快照）
//       → 无工作单：PullRequestPreview 只读预览；点击开始后调用 begin() → createWork() → commit()
//       → 有工作单：PRModelClues（提交级线索）、CommitPrediction（提交解释）、
//         ReviewCommitTable（提交排序）、ReviewCode（代码/行级结果）、WorkPanels（问题编辑、结论、备份）
//       → commit()（本文件）→ saveWork()（prReview.ts：按账户命名空间写入 localStorage）
//       → check() → refreshPR() + adoptVersion()（发现新版本时生成新一轮，旧版本与旧问题保留）
//
// 固定快照：
//   一个 PR 的每次检查结果都有一个不可变的 snapshotId；PRWork.rounds 以 snapshotId 为键保存每一轮草稿，
//   latestSnapshotId 是最近一次知道的远端版本，viewedSnapshotId 是当前正在阅读的固定版本。
//   切换到旧版本只改 viewedSnapshotId，不会回退 latestSnapshotId；每条 Evidence 都带 snapshotId/path/side/line/blobSha，
//   因此旧版本上的证据始终指向当时的代码版本，不会随着新版本漂移。
//
// 草稿与恢复：
//   所有编辑（阅读进度、问题、笔记、结论、交付草稿、候选判断等）都经过 commit(next) 这一条写路径；
//   commit 调用 saveWork 做带 revision 乐观锁的 localStorage 写入。写入失败（配额、跨页修订冲突等）时，
//   本组件保留内存中的 next 并写入 recovery 副本，界面展示保存错误、导出草稿和重试入口。
//
// 账户切换：
//   账户由 reviewAccount context 提供；WorkspaceRoutes 以 account 为 key 重挂载整个工作区，
//   所以切换账户后本组件会得到全新的状态。会话重新核验期间 account 仍保留上一次确认的身份，
//   canWriteReview 允许继续写入旧账户命名空间；核验若发现身份变化，重新挂载后不会把旧写入带到新账户。
//
// 异步状态：
//   - 读取快照：useEffect 中用 AbortController 取消旧请求，readError 展示失败并支持“重试读取”；
//   - 检查更新：check() 用 lock/busy 防止重复进入，失败把错误写入 work.checkError 并保留此前版本；
//   - 规则检查与行级结果：usePRCandidateChecks / useSnapshotAnalyses / ReviewCode 内部的 React Query
//     分别管理加载、错误、重试和按版本/账户隔离的缓存。
// ───────────────────────────────────────────────────────────────────────────
import { NativeSelect } from '@/components/ui/native-select'
import { Checkbox } from '@/components/ui/checkbox'
import { Textarea } from '@/components/ui/textarea'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { LoaderCircle, X, ArrowLeft, Eye, RefreshCw, FileText, ExternalLink, Search, Plus, Save } from 'lucide-react'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'

import { useEffect, useId, useRef, useState } from 'react'






import { repositoryRoute } from '@/app/navigation'
import { ReviewCode } from '@/features/reviews/components/ReviewCode'
import { PRModelClues } from '@/features/reviews/components/PRModelClues'
import { CommitPrediction } from '@/features/reviews/components/CommitPrediction'
import { Markdown } from '@/components/shared/Markdown'
import { useSnapshotAnalyses } from '@/features/projects/useSnapshotAnalyses'
import { ProgressBar } from '@/features/projects/components/JobProgress'
import { PullRequestPreview } from '@/features/reviews/components/PullRequestPreview'
import { ReviewSyncNotice } from '@/features/reviews/components/ReviewSyncNotice'
import { ReviewCommitTable } from '@/features/reviews/components/ReviewCommitTable'
import { DeliveryForm, FeedbackCases, QuestionEditor, WorkBackup } from '@/features/reviews/components/WorkPanels'
import { displayTime } from '@/lib/domain'
import { getPRSnapshot, refreshPR, type PRCandidate, samePRSource, type PRSnapshot } from '@/features/reviews/prReviewClient'
import { reviewStatusLabels, adoptVersion, addAiToRound, addCandidateToRound, clearRecovery, conclusionLabels, createWork, downloadText, exportReview, question, readRecovery, readStatusLabels as fileLabel, readWorks, remoteStateLabels as remoteLabel, saveRecovery, saveWork, setFileState, workKey, type Conclusion, type Evidence, type FileState, type PRWork, type ReviewQuestion } from '@/features/reviews/prReview'
import { requestProfile } from '@/features/account/components/UserAccount'
import { canWriteReview, useReviewAccount } from '@/features/reviews/reviewAccount'
import { usePRCandidateChecks } from '@/features/reviews/usePRCandidateChecks'
import { cn } from '@/lib/utils'
import { backup, FILE_FLAG, message, splitPath, validateProjectSource, type Navigate } from '@/features/reviews/pages/reviewShared'

// 只读固定快照页从本文件重新导出：routePages.ts 懒加载 PullRequestJourney 分包时，
// 同时取出 PullRequestWork 与 FixedPRSnapshot 两个页面组件，共享同一份分包代码。
export { FixedPRSnapshot } from '@/features/reviews/pages/FixedPRSnapshot'

// PullRequestWork 属性：
//   owner / repositoryName / number：GitHub PR 的三个定位字段（case-insensitive 校验来源）；
//   repositoryId：从项目 PR 列表进入时携带的项目 ID，用于校验工作单/快照属于当前项目；
//   preview：只读预览模式（从工作台点击“查看只读版本”进入），不显示工作单编辑区；
//   navigate：路由跳转函数。
// 组件状态既包含服务端固定快照（source），也包含本地个人草稿（work），
// 所有写操作都先更新内存并同步保存到当前登录账户的 localStorage。
export function PullRequestWork({ owner, repositoryName, number, repositoryId, preview = false, navigate }: { owner: string; repositoryName: string; number: number; repositoryId?: string; preview?: boolean; navigate: Navigate }) {
  // 账户上下文：account 是当前（或核验中保留的上一次）已确认用户名；null 表示身份尚未确认/未登录。
  // 个人工作单按 account 隔离存储，账户切换时路由层会用新的 key 重新挂载本组件。
  const reviewAccount = useReviewAccount()
  const account = reviewAccount.account
  // 首次挂载时从本地读取该账户下这个 PR 的工作单和未保存恢复副本。
  // workKey(owner, name, number) 忽略 owner/name 大小写，与 prReview.ts 保持一致。
  // - 找到 work 后先做 validateProjectSource：若当前路由带 repositoryId（从项目进入），
  //   草稿记录的固定来源必须属于这个项目，否则拒绝展示，避免张冠李戴；
  // - 任何异常（存储损坏、来源不一致等）只在初始化时记录为 initial.error，
  //   不修改本地草稿；后续渲染只读这些初始快照，不会自动清空本地存储。
  const [initial] = useState(() => {
    const key = workKey(owner, repositoryName, number)
    try {
      const work = account ? readWorks(account).find(w => w.key === key) ?? null : null
      if (work) validateProjectSource(work.rounds[work.viewedSnapshotId].source, owner, repositoryName, number, repositoryId)
      return { work, error: '', recovery: account ? readRecovery(account, key) : null }
    } catch (error) { return { work: null, error: message(error), recovery: null } }
  })
  // work：当前工作单（null 表示尚未创建，先展示只读预览/加载/错误页）；
  // recovery：上次保存失败留下的恢复副本（挂载时读取，供工作台顶部提醒恢复）。
  const [work, setWork] = useState<PRWork | null>(initial.work)
  const [recovery, setRecovery] = useState<PRWork | null>(initial.recovery)
  // 下面几个 ref 是异步回调与卸载清理读取最新值的通道：
  // accountRef / reviewAccountRef 保存最近一次渲染时的账户上下文（防止异步回调拿到 stale closure）；
  // saveErrorRef 标记当前内存草稿是否存在未保存错误，事件监听与卸载清理据此决定是否覆盖/补存恢复副本；
  // current 保存最新的 work 对象：所有 changeRound/commit 都先同步更新 current.current，
  // 这样同一帧内连续发生多次修改也不会基于旧 React state 互相覆盖。
  const accountRef = useRef(account)
  const reviewAccountRef = useRef(reviewAccount)
  const saveErrorRef = useRef(Boolean(initial.error))
  accountRef.current = account
  reviewAccountRef.current = reviewAccount
  saveErrorRef.current = Boolean(initial.error)
  const current = useRef(work)
  const [saveError, setSaveError] = useState(initial.error)
  // 跨页面/跨标签页的本地同步事件：reviewSync.ts 在 replaceLocalWork（把服务端工作单写回本机）时
  // 派发 jit:pr-work-changed，且 detail.source === 'server'；本组件只接受“同一账户、同一 PR、
  // 服务端来源”的事件，用本地存储里的最新快照替换内存 work。
  // 如果当前正处在保存失败状态（saveErrorRef 为 true），不覆盖内存里尚未保存的编辑。
  useEffect(() => {
    const changed = (event: Event) => {
      const detail = (event as CustomEvent<{ account?: string; workKey?: string; source?: string }>).detail
      if (!detail || detail.source !== 'server' || detail.account !== accountRef.current
          || detail.workKey !== workKey(owner, repositoryName, number) || saveErrorRef.current) return
      const next = readWorks(accountRef.current).find(item => item.key === detail.workKey)
      if (next) { current.current = next; setWork(next) }
    }
    window.addEventListener('jit:pr-work-changed', changed)
    return () => window.removeEventListener('jit:pr-work-changed', changed)
  }, [owner, repositoryName, number])
  // 服务端读取状态：
  // source 是当前正在阅读版本（version）的完整固定快照，包含 files[].patch 与 commits；
  // 本地工作单为减小体积只在 round.source 保存去掉 patch 的固定来源（localSource），
  // 所以真正展示代码前还需用 getPRSnapshot(version) 重新读取完整快照，并由 samePRSource 校验未被篡改。
  const [source, setSource] = useState<PRSnapshot | null>(null)
  // remoteState / remoteCheckedAt：最近一次 refreshPR 得到的远端 PR 状态与检查时间；
  // 创建新工作单时写入 work，让工作台先显示最新远端状态（open/closed/merged）。
  const [remoteState, setRemoteState] = useState<PRSnapshot['remoteState'] | null>(null)
  const [remoteCheckedAt, setRemoteCheckedAt] = useState<string | null>(null)
  // readError：读取快照失败（网络/契约校验）；attempt 是“重试读取”的计数器，触发重新拉取。
  const [readError, setReadError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  // lock 与 busy 配对：lock 同步防重入（同一事件循环内连续点击也只发起一次 refresh），
  // busy 用于禁用按钮和显示加载图标。
  const lock = useRef(false)
  const [attempt, setAttempt] = useState(0)
  // 侧栏问题列表与编辑器的选中状态；用作受控值时只影响 UI 选中项，
  // 真正持久化的选中项是 round.selectedQuestionId（经 changeRound 写入工作单）。
  const [selectedId, setSelectedId] = useState('')
  // locationRequest 是“请求把代码区滚动/聚焦到某行”的递增令牌：
  // 父组件切换版本、查找文件名、点证据定位时递增它，ReviewCode 内据此重新定位；
  // evidenceJump 标记本次版本切换是否由证据跳转触发，用于决定切过去后是否强制进入文件视图。
  const [locationRequest, setLocationRequest] = useState(0)
  const [evidenceError, setEvidenceError] = useState('')
  const evidenceJump = useRef(false)
  // 输出意见弹层：delivery 保存一次“检查版本并预览意见”的结果；
  // checked 表示预览前 check() 是否成功；oldConfirmed 是用户在旧版本上确认交付的勾选值。
  const [delivery, setDelivery] = useState<{ kind: Conclusion; note: string; preview: string; checked: boolean; oldConfirmed: boolean } | null>(null)
  // 右侧抽屉互斥：source=版本与说明、delivery=输出意见、backup=草稿备份与反馈。
  const [drawer, setDrawer] = useState<'source' | 'delivery' | 'backup' | null>(null)
  // 文件列表筛选：路径关键字、阅读状态过滤（all/unread/read/recheck/draft）、
  // 排序（risk=按文件涉及提交的最高风险分，path=按路径），以及移动端文件抽屉开关。
  // filesPanelId 给 aria-controls 提供稳定 id。
  const [filter, setFilter] = useState('')
  const [fileStateFilter, setFileStateFilter] = useState('all')
  const [filesOpen, setFilesOpen] = useState(false)
  const filesPanelId = useId()
  const [fileOrder, setFileOrder] = useState<'risk' | 'path'>('risk')
  // 提交视角：selectedCommit 为 null 时文件栏显示整个 PR；
  // reviewView 在“提交列表(commits)”与“文件阅读区(files)”之间切换；
  // commitOrder 控制提交表的排序；diffView 控制统一/并排 Diff 布局。
  const [selectedCommit, setSelectedCommit] = useState<string | null>(null)
  const [reviewView, setReviewView] = useState<'commits' | 'files'>('commits')
  const [commitOrder, setCommitOrder] = useState<'risk' | 'order'>('risk')
  const [diffView, setDiffView] = useState<'unified' | 'split'>('unified')
  // version 永远指向当前 work 的固定阅读版本；round 的草稿、进度、问题都按这个版本隔离。
  // 没有 work 时 version=''，此时各查询 hook 也会被禁用（空 snapshotId）。
  const version = work?.viewedSnapshotId ?? ''
  // usePRCandidateChecks：仅在文件视图（且非只读预览）时启用规则候选查询，
  // 避免提交列表/加载阶段的无谓请求；预览模式不拉候选，文件列表只显示简单状态。
  const checks = usePRCandidateChecks(reviewView === 'files' && !preview ? version : '')
  // useSnapshotAnalyses(version)：读取该固定快照已有的模型分析结果，
  // 派生 fileRisks（文件涉及提交最高分，用于排序）、commitRisks（提交分/文件映射/未评分原因）、
  // primary（主分析）、running/loading/error 等；只读，不改草稿。
  const analysis = useSnapshotAnalyses(version)
  const { fileRisks, commitRisks } = analysis
  // 版本切换后的本地视角恢复：清空提交筛选，并根据新版本 round 里持久化的
  // reviewView / location 决定进入提交列表还是文件视图；若本次是证据跳转
  // （evidenceJump=true），强制进入文件视图直达目标行，然后复位该标记。
  useEffect(() => {
    setSelectedCommit(null)
    const round = current.current?.rounds[version]
    setReviewView(evidenceJump.current ? 'files' : round?.reviewView ?? (round?.location ? 'files' : 'commits'))
    evidenceJump.current = false
  }, [version])
  // commit 是整份工作单唯一的同步写入通道：
  // 1. 捕获当前已确认账户（ownerAccount）与账户权限状态；每次编辑可能发生在等待核验期间，
  //    因此必须写入“发起编辑时”的账户命名空间，而不是未来可能变化的新账户。
  // 2. 可写时调用 saveWork（带 revision 冲突检测）；成功后清空 saveError/recovery。
  // 3. 不可写或写入抛错时保存 recovery 副本，并保留 next 在内存（current.current/setWork），
  //    使输入内容仍显示在页面上；返回的 saved 仍为 next（revision 未推进）。
  function commit(next: PRWork) {
    const ownerAccount = accountRef.current
    let saved = next, failed = false
    try {
      if (!ownerAccount) throw new Error('登录身份尚未确认，个人工作单不写入')
      if (!canWriteReview(reviewAccountRef.current)) {
        saveRecovery(ownerAccount, next)
        failed = true
        setSaveError(`登录身份正在核验，草稿保留在账户 ${ownerAccount} 的恢复副本中；核验完成后请重试保存。`)
      } else {
        saved = saveWork(ownerAccount, next)
        setSaveError('')
        setRecovery(null)
      }
    } catch (error) {
      if (ownerAccount) saveRecovery(ownerAccount, next)
      failed = true
      setSaveError(`尚未保存：${message(error)}。正在编辑的文本仍在本页，可重试或导出完整草稿。`)
    }
    saveErrorRef.current = failed
    current.current = saved; setWork(saved)
    return saved
  }
  // 卸载兜底：如果离开页面时仍有未成功保存的编辑，再写一次 recovery 副本，
  // 防止 component state 被销毁后丢失最后一次内存内容（依赖空数组，所以全部通过 ref 读取最新值）。
  useEffect(() => () => {
    if (accountRef.current && saveErrorRef.current && current.current) {
      saveRecovery(accountRef.current, current.current)
    }
  }, [])
  // 恢复未保存副本：用当前已保存 work 的 revision 作为基线写回 saveWork（乐观锁），
  // 成功后清空恢复副本状态与 saveError；失败则保留副本并提示，不覆盖当前已保存工作单。
  function restoreRecovery() {
    if (!recovery || !account) return
    try {
      const saved = saveWork(account, { ...recovery, revision: work?.revision ?? 0 })
      saveErrorRef.current = false
      current.current = saved; setWork(saved); setRecovery(null); setSaveError('')
    } catch (error) {
      setSaveError(`恢复未保存内容失败：${message(error)}。恢复副本仍保留在账户 ${account}。`)
    }
  }
  // 忽略恢复副本：从 localStorage 中清除该账户此 PR 的 recovery 记录，并关闭提醒。
  function dismissRecovery() {
    if (account) clearRecovery(account, work?.key ?? workKey(owner, repositoryName, number))
    setRecovery(null)
  }
  // 读取当前版本快照的 effect（依赖 owner/name/number/repositoryId/version/attempt）：
  // - 没有任何本地工作单时（第一次进 PR），调用 refreshPR 向服务端确认远端最新状态并拿回完整快照；
  // - 已有本地工作单时，按 viewedSnapshotId 调用 getPRSnapshot 读取“固定版本”快照，
  //   并校验 samePRSource(本地草稿保存的来源, 服务端返回的固定快照)，避免服务端版本与本地草稿错配；
  // - 每次依赖变化或组件卸载都会 abort 上一个请求，回调只在 signal 未取消时 setState，
  //   防止旧版本请求覆盖新版本页面；切换版本时 switchVersion 会先把 source 清空，
  //   重新读取期间界面退回显示 round.source 的本地来源（无 patch）。
  useEffect(() => {
    const controller = new AbortController()
    const cached = current.current
    if (!cached) {
      refreshPR(owner, repositoryName, number, repositoryId).then(result => { if (!controller.signal.aborted) { setSource(result.snapshot); setRemoteState(result.remoteState); setRemoteCheckedAt(result.checkedAt); setReadError(null) } }).catch(error => { if (!controller.signal.aborted) setReadError(error) })
    } else {
      getPRSnapshot(cached.viewedSnapshotId, controller.signal).then(result => { if (!controller.signal.aborted) { if (!samePRSource(cached.rounds[cached.viewedSnapshotId].source, result)) throw new Error('返回代码与草稿固定版本不一致'); setSource(result); setReadError(null) } }).catch(error => { if (!controller.signal.aborted) { setReadError(error); setSource(null) } })
    }
    return () => controller.abort()
  }, [owner, repositoryName, number, repositoryId, version, attempt])
  // 创建审查工作单：仅在只读预览加载出 source 后调用。
  // createWork 生成初始轮次（默认问题和每文件 unread 进度），并带上刚才 refreshPR 的远端状态与检查时间，
  // commit 写入当前账户 localStorage；随后 version 变为该 snapshotId，进入正式工作台。
  function begin() {
    if (!source) return
    commit({ ...createWork(source), remoteState: remoteState ?? source.remoteState, checkedAt: remoteCheckedAt ?? source.capturedAt })
    setReadError(null)
  }
  // 特殊分支一：本地没有 work（首次进入/已被清空），但有上次保存失败留下的 recovery 副本。
  // 这里只提示恢复/忽略，不自动覆盖，符合“个人草稿必须由用户明确决定”的原则；
  // 忽略后页面继续落到下面的预览/加载分支（source 可能已由 effect 读取）。
  if (!work && recovery) {
    return <section className="grid gap-3" aria-label="恢复未保存内容">
      <Alert variant="default"><AlertTitle>{`账户 ${account} 有本 PR 的未保存恢复副本`}</AlertTitle><div className="col-start-2 flex flex-wrap gap-2">{<div className="flex items-center flex-nowrap gap-2" style={{gap: 4}}><Button size="sm" variant='default' onClick={restoreRecovery} type="button">恢复未保存内容</Button><Button size="sm" onClick={dismissRecovery} variant="outline" type="button">忽略</Button></div>}</div></Alert>
    </section>
  }
  // 特殊分支二：只读预览模式（preview=true）或尚无工作单（!work）。
  // - 若 source 已加载且没有读取错误/初始化错误，渲染 PullRequestPreview 只读详情：
  //   预览内可以看提交/文件/代码，也可以在候选或 AI 建议上点“加入问题草稿”；
  //   没有工作单时 onStart=begin 创建初始工作单；已有工作单时 onStart=toWork 直接回工作台。
  //   onDraft 会把新增草稿 commit 后跳到文件视图/工作单。
  // - 否则显示读取中/失败的 Dialog：读取失败提供“重试读取”（attempt+1 重跑 effect）与返回按钮。
  if (preview || !work) {
    const failed = Boolean(readError || initial.error)
    if (!failed && source) {
      const toWork = () => navigate({ name: 'pr-work', repositoryId, owner, repositoryName, number })
      return <PullRequestPreview source={source} remoteState={remoteState} repositoryId={repositoryId} navigate={navigate} onStart={work ? toWork : begin}
        onDraft={next => { commit(next); setReviewView('files'); if (preview) toWork() }}
        startLabel={work ? '进入工作单' : undefined} back={work ? { label: '返回工作单', onClick: toWork } : undefined}/>
    }
    const detail = failed ? message(readError ?? new Error(initial.error)) : '正在拉取 PR 文件与固定代码版本。'
    const back = () => navigate(repositoryId ? repositoryRoute(repositoryId, 'prs') : { name: 'my-reviews' })
    return <Dialog open onOpenChange={next => { if (!next) back() }}><DialogContent className="max-h-[90vh] overflow-auto" style={{width: `min(92vw, ${480}px)`, maxWidth: 'none'}}><DialogHeader><DialogTitle>{<span className="inline-flex items-center gap-2"><span className={cn('size-2 rounded-full', failed ? 'bg-rose' : 'bg-blue')} aria-hidden="true"/>{failed ? '这个 PR 暂时读不出来' : '正在读取 PR'}</span>}</DialogTitle><DialogDescription>{<span role={failed ? 'alert' : 'status'}>{detail}</span>}</DialogDescription></DialogHeader>{failed ? null : <ProgressBar value={null} state="queued" label="正在读取 PR"/>}<DialogFooter>{<>
        {failed ? <Button variant='default' onClick={() => { setReadError(null); setAttempt(v => v + 1) }} type="button">重试读取</Button> : null}
        <Button variant={failed ? undefined : 'default'} onClick={back} type="button">返回{repositoryId ? '项目 PR 审查' : '我的审查'}</Button>
      </>}</DialogFooter></DialogContent></Dialog>
  }
  // 以下进入正式工作台（work 一定存在）。
  // round：当前固定版本（version）的草稿轮次；live：用于展示的代码快照。
  // 优先使用刚从服务端读到的完整 source（同一版本），否则使用本地 round.source（无 patch 的兜底副本）。
  const round = work.rounds[version], live = source?.snapshotId === version ? source : round.source
  // 当前文件、当前选中的问题、阅读统计与待处理统计。
  // path/file 决定右侧 ReviewCode 展示哪个文件；selected 的兜底顺序为：
  // 本地选中 selectedId → 工作单持久化的 round.selectedQuestionId → 第一条问题。
  // readCount/recheckCount/pendingCount 分别统计“已阅读文件 / 待复核文件 / 未关闭或需复核问题”，供标题进度与意见导出提示。
  const path = round.currentFile, file = live.files.find(f => f.path === path)
  const selected = round.questions.find(q => q.id === selectedId) ?? round.questions.find(q => q.id === round.selectedQuestionId) ?? round.questions[0]
  const readCount = Object.values(round.progress).filter(p => p.state === 'read').length
  const recheckCount = Object.values(round.progress).filter(p => p.state === 'recheck').length
  const pendingCount = round.questions.filter(q => q.status === 'open' || q.requiresRecheck).length
  // changeRound：对当前固定版本 round 做不可变更新并立即 commit 保存。
  // 注意必须从 current.current 读取最新 work（而不是闭包里的 work），
  // 这样连续调用 changeRound 时后一次不会覆盖前一次的结果。
  function changeRound(update: (value: typeof round) => typeof round) {
    const active = current.current!
    commit({ ...active, rounds: { ...active.rounds, [version]: update(active.rounds[version]) } })
  }
  // 更新某条问题记录（问题正文、类型、判断、理由、状态、反馈或证据列表等）。
  function updateQuestion(value: ReviewQuestion) { changeRound(r => ({ ...r, questions: r.questions.map(q => q.id === value.id ? value : q) })) }
  // 在文件列表中切换当前文件：把 reviewView 持久化为 files，并更新 currentFile；
  // 仅当文件真正改变时清除原行的 location（同文件重复点击保留定位）；关闭移动端文件抽屉与证据错误。
  function chooseFile(value: string) {
    changeRound(r => ({ ...r, reviewView: 'files', currentFile: value, location: r.currentFile === value ? r.location : undefined }))
    setFilesOpen(false)
    setEvidenceError('')
  }
  // openLocation：从行级排序面板的“打开最高正分行”等入口跳到指定文件的目标侧行。
  // 先确认该文件属于当前版本，再更新 currentFile/location 并递增 locationRequest 触发 ReviewCode 滚动定位。
  function openLocation(nextPath: string, line: number) {
    if (!live.files.some(item => item.path === nextPath)) return
    changeRound(r => ({ ...r, reviewView: 'files', currentFile: nextPath, location: { side: 'head', line } }))
    setFilesOpen(false)
    setEvidenceError('')
    setLocationRequest(request => request + 1)
  }
  // 把规则/AI 候选加入问题草稿：调用 prReview.ts 的 addCandidateToRound 去重并绑定原版本证据，
  // 然后同步选中新加入的问题（selectedId 与 round.selectedQuestionId 都更新）。
  function addCandidate(item: PRCandidate) {
    const next = addCandidateToRound(current.current!.rounds[version], item)
    changeRound(() => next)
    setSelectedId(next.selectedQuestionId ?? '')
  }
  // 把 AI 生成的修复建议转成问题草稿：addAiToRound 会按 requestId+suggestionIndex 去重，
  // 若同一建议重复添加则只选中已有问题，不复制新记录。
  function addAiQuestion(question: ReviewQuestion) {
    const next = addAiToRound(current.current!.rounds[version], question)
    changeRound(() => next)
    setSelectedId(next.selectedQuestionId ?? '')
  }
  // 从提交列表/提交表选择某条提交：选中后切到文件视图（ReviewCode 用 selectedCommit 显示该提交的解释与文件范围）。
  // commitRisks[sha].files 是分析记录中该提交触及的文件；若当前文件不在其中，自动切到第一个触及文件，
  // 避免右侧仍停留在与所选提交无关的代码上；若尚未分析或旧分析无映射，下方文件列表保持全部文件。
  function selectCommit(sha: string | null) {
    setSelectedCommit(sha)
    setReviewView('files')
    const files = sha ? commitRisks[sha]?.files ?? [] : []
    if (sha && files.length && !files.includes(path)) chooseFile(files[0])
    else if (round.reviewView !== 'files') changeRound(r => ({ ...r, reviewView: 'files' }))
  }
  // 返回提交列表：清空提交选择并把 reviewView 持久化回 commits。
  function showCommitList() {
    setReviewView('commits')
    setSelectedCommit(null)
    if (round.reviewView !== 'commits') changeRound(r => ({ ...r, reviewView: 'commits' }))
  }
  // switchVersion：在固定版本之间切换（版本与说明抽屉的版本选择、证据跳转、stale 提示“开始复核新版本”）。
  // 关键点：
  // - 只改 viewedSnapshotId，不删除任何旧 round，也不自动关闭旧问题；
  // - options.evidence 表示从某条问题的证据跳到其原版本：先检查目标文件是否存在于该版本；
  //   不在文件列表时设置 evidenceError 提示“原版本与位置已保留”，同时仍记录待定位参数并递增 locationRequest；
  // - 切换版本时把 source 清空，让读取 effect 按新 version 重新拉完整快照；若版本没变则不需要重拉；
  // - 关闭当前意见预览（delivery），清空读取错误，并设置 evidenceJump 供版本 effect 决定切到文件视图。
  function switchVersion(value: string, targetPath?: string, location?: { side: 'base' | 'head'; line: number }, options?: { evidence?: boolean }) {
    const active = current.current!
    const evidence = Boolean(options?.evidence && targetPath)
    if (evidence) {
      const readable = active.rounds[value]?.source.files.some(item => item.path === targetPath)
      setEvidenceError(readable ? '' : '证据文件不在该版本的文件列表中；原版本与位置已保留。')
      setLocationRequest(request => request + 1)
      setSelectedCommit(null)
      setFilter('')
      setFileStateFilter('all')
    } else {
      setEvidenceError('')
    }
    if (evidence && value === version) setReviewView('files')
    evidenceJump.current = evidence && value !== version
    commit({ ...active, viewedSnapshotId: value, rounds: targetPath ? { ...active.rounds, [value]: { ...active.rounds[value], currentFile: targetPath, location, reviewView: 'files' } } : active.rounds })
    if (value !== version) setSource(null)
    setReadError(null); setDelivery(null)
    if (!evidence) evidenceJump.current = false
  }
  // check：手动“检查 PR 更新”/预览交付意见前的远端检查。
  // 通过 lock 防止并发重复请求；refreshPR 成功后调用 adoptVersion 把新快照并入工作单：
  // - 若远端返回的是同一 snapshotId，adoptVersion 原样返回 work；
  // - 若是新 snapshotId，生成新 round，旧 round 与旧问题保持不动，只把受影响项标记 requiresRecheck；
  // commit 会持久化 remoteState/checkedAt/checkError 等元数据。
  // 若检查期间 viewedSnapshotId 就是这次读到的最新版本，则顺便把 source 替换成刚读取的快照；
  // 失败时把错误写入 work.checkError（保留原版本与旧结果），同时 setReadError 让页面显示可重试错误。
  // 返回值为保存后的 work（失败返回 null），供交付流程判断是否已完成检查。
  async function check(): Promise<PRWork | null> {
    if (lock.current) return null
    lock.current = true; setBusy(true); setReadError(null)
    try {
      const result = await refreshPR(owner, repositoryName, number, repositoryId)
      const updated = commit({ ...adoptVersion(current.current!, result.snapshot), remoteState: result.remoteState, checkedAt: result.checkedAt, checkError: '' })
      if (updated.viewedSnapshotId === result.snapshot.snapshotId) setSource(result.snapshot)
      return updated
    } catch (error) { commit({ ...current.current!, checkError: message(error) }); setReadError(error); return null }
    finally { lock.current = false; setBusy(false) }
  }
  // anchor：在代码行上点击行号时，把该行作为证据绑定到当前选中的问题（没有则新建一个问题）。
  // Evidence 记录当前固定版本 version、文件路径、base/head 侧、行号及文件 blobSha，
  // 同一个版本+文件+侧+行只保留一条证据；相关文件加入问题的 relatedFiles，
  // round.location 记录最后定位位置，问题选中状态同步到 selectedId 与 round.selectedQuestionId。
  function anchor(side: 'base' | 'head', line: number) {
    if (!file) return
    const q = selected ?? question(live)
    const value: Evidence = { snapshotId: version, path, side, line, blobSha: file.blobSha, note: '' }
    const exists = q.evidence.some(e => e.snapshotId === version && e.path === path && e.side === side && e.line === line)
    const next = exists ? q : { ...q, relatedFiles: [...new Set([...q.relatedFiles, path])], evidence: [...q.evidence, value] }
    changeRound(r => ({ ...r, location: { side, line }, selectedQuestionId: q.id,
      questions: selected ? r.questions.map(entry => entry.id === q.id ? next : entry) : [...r.questions, next] }))
    setSelectedId(q.id)
  }
  // 交付意见第 1 步：先 check() 确认远端版本，再用 exportReview 为“当前正在阅读的版本 version”
  // 生成 Markdown 预览（包含已读/未覆盖文件、人工记录与待核对问题）。
  // checked 记录这次检查是否成功；preview 只是本地预览，不会发送到 GitHub。
  async function prepareDelivery(kind: Conclusion, note: string) {
    const checked = await check()
    const active = checked ?? current.current!
    setDelivery({ kind, note, preview: exportReview(active, version, kind, note), checked: Boolean(checked), oldConfirmed: false })
  }
  // 交付意见第 2 步：确认保存本轮结论。
  // 再次 check() 以防预览后远端又有更新；如果：
  // - 本次检查失败/被并发锁拦截（checked 为 null），或
  // - 检查发现远端最新版本 active.latestSnapshotId 已不是当前阅读的旧版本 version，
  // 则不能直接保存，必须让用户勾选 oldConfirmed（确认按当前旧版本交付并保留未覆盖说明）；
  // 在这种情况下只更新 delivery 预览与 checked/oldConfirmed 状态，不写 conclusion。
  // 否则把结论（kind/note/导出 markdown/createdAt）写入当前固定版本的 round 并关闭弹层；
  // 结论只属于该固定版本，不会自动解决旧问题，也不代表已发送/批准。
  async function confirmDelivery() {
    if (!delivery) return
    const checked = await check()
    const active = checked ?? current.current!
    if ((!checked || active.latestSnapshotId !== version) && !delivery.oldConfirmed) { setDelivery({ ...delivery, checked: Boolean(checked), preview: exportReview(active, version, delivery.kind, delivery.note) }); return }
    changeRound(r => ({ ...r, conclusion: { kind: delivery.kind, note: delivery.note, markdown: exportReview(active, version, delivery.kind, delivery.note), createdAt: new Date().toISOString() } }))
    setDelivery(null)
  }
  // 以下为渲染前的派生视图数据：
  // readPercent：当前版本已阅读文件占快照总文件数的百分比（进度条）；
  // needle：路径筛选关键字的小写形式；scoredCommits：有模型分数的提交数；
  // selectedFiles/scopedFiles：若选中某条提交，则限缩到该提交触及的文件（旧分析无映射时退回全部）；
  // filesWithDrafts：存在未关闭/待复核问题，或其 relatedFiles/当前版本 evidence 指向的文件集合（用于“有草稿”标记与草稿筛选）；
  // filteredFiles：路径关键字 + 阅读状态/草稿过滤后的文件；
  // visibleFiles：再按文件排序（risk 使用 fileRisks 最高分降序，path 保持快照顺序）；
  // stale：当前阅读的版本不是已知最新版本（work.latestSnapshotId !== version），用于提示用户复核新版本。
  const readPercent = live.totalFiles ? Math.round((readCount / live.totalFiles) * 100) : 0
  const needle = filter.trim().toLowerCase()
  const scoredCommits = live.commits.filter(commit => commitRisks[commit.sha]?.risk != null).length
  const selectedFiles = selectedCommit ? commitRisks[selectedCommit]?.files ?? [] : null
  const scopedFiles = selectedFiles && selectedFiles.length ? live.files.filter(file => selectedFiles.includes(file.path)) : live.files
  const filesWithDrafts = new Set(round.questions.filter(q => q.status === 'open' || q.requiresRecheck)
    .flatMap(q => [...q.relatedFiles, ...q.evidence.filter(e => e.snapshotId === version).map(e => e.path)]))
  const filteredFiles = scopedFiles.filter(file => file.path.toLowerCase().includes(needle)
    && (fileStateFilter === 'all' || (fileStateFilter === 'draft' ? filesWithDrafts.has(file.path)
      : (round.progress[file.path]?.state ?? 'unread') === fileStateFilter)))
  const visibleFiles = fileOrder === 'path' ? filteredFiles : [...filteredFiles].sort((a, b) => (fileRisks[b.path] ?? -1) - (fileRisks[a.path] ?? -1))
  const stale = work.latestSnapshotId !== version
  // 复用的问题面板头部样式类（不需每次渲染重建多个相同 Tailwind 串）。
  const paneHead = 'flex items-center justify-between gap-2 border-b border-border-soft px-3 py-2'
  // drafts 是嵌在 ReviewCode 右侧“问题草稿”页签（或没有文件时直接展示）的整块问题区域：
  // 上半部分是当前版本的问题列表（摘要、状态、待复核、证据数），中部是 QuestionEditor
  // （通过 onJump 处理证据跳转：原版本 round 不存在时只报错；否则 switchVersion 到证据原版本与原行），
  // 底部是 round.scratch 个人笔记 textarea：按版本保存且不会导出到对外意见里；
  // 如果笔记继承自旧版本，会显示 scratchOriginSnapshotId 的前 12 位提示核对。
  // 该常量是 JSX 片段，因此说明统一写在这里，不在 JSX 内部插入注释。
  const drafts = <section className="flex min-h-0 min-w-0 flex-1 flex-col" aria-label="问题与人工记录">
    <div className={paneHead}><h2 className="text-sm font-semibold text-foreground">问题</h2><Button aria-label="新建" size="sm" variant="ghost" onClick={() => { const next = question(live); changeRound(r => ({ ...r, questions: [...r.questions, next], selectedQuestionId: next.id })); setSelectedId(next.id) }} type="button">{<Plus aria-hidden="true" focusable="false" strokeWidth={1.5} />}新建</Button></div>
    <div className="max-h-32 shrink-0 overflow-auto border-b border-border-soft p-1.5">
      {round.questions.map(q => <Button variant="ghost" key={q.id} className={cn('h-auto min-w-0 block w-full whitespace-normal rounded-sm border-0 bg-transparent px-2 py-1.5 text-left text-xs', selected?.id === q.id ? 'bg-accent-soft text-foreground' : 'text-foreground-2 hover:bg-hover')} aria-pressed={selected?.id === q.id} onClick={() => { setSelectedId(q.id); changeRound(r => ({ ...r, selectedQuestionId: q.id })) }}>
        <span className="block truncate font-medium">{q.body.slice(0, 60) || '未填写的问题'}</span>
        <span className="block text-[11px] text-foreground-4">{reviewStatusLabels[q.status]}{q.requiresRecheck ? ' · 代码变化待复核' : ''}{q.evidence.length ? ` · ${q.evidence.length} 条证据` : ''}</span>
      </Button>)}
      {!round.questions.length ? <p className="py-3 text-center text-xs text-foreground-3">还没有问题记录。新建一条，或点击代码行把位置关联进来。</p> : null}
    </div>
    <div className="min-h-0 flex-1 overflow-auto p-3">
      {selected ? <QuestionEditor key={selected.id + version} value={selected} source={live} onChange={updateQuestion} onJump={anchor => { if (!work.rounds[anchor.snapshotId]) { setEvidenceError('原版本无法读取，原位置已保留'); return } switchVersion(anchor.snapshotId, anchor.path, anchor.line ? { side: anchor.side, line: anchor.line } : undefined, { evidence: true }) }} work={work}/> : null}
    </div>
    <label className="grid shrink-0 gap-1 border-t border-border-soft p-3">
      <span className="text-xs text-foreground-2">个人笔记{round.scratchOriginSnapshotId ? <small className="ml-1 text-foreground-4">沿用原版本 {round.scratchOriginSnapshotId.slice(0, 12)} 的笔记，请结合当前代码核对。</small> : null}</span>
      <Textarea className="min-h-16 w-full rounded-sm border border-input bg-card p-2 text-xs text-foreground placeholder:text-foreground-4" aria-label="个人笔记" value={round.scratch} onChange={e => changeRound(r => ({ ...r, scratch: e.target.value, scratchOriginSnapshotId: undefined }))} placeholder="读到哪里、还待核对什么；不会附到对外意见里。"/>
    </label>
  </section>
  // 工作台主渲染结构（为保持 TSX 可读，不在 JSX 内插注释，整体说明放这里）：
  // 1. header：返回项目 PR/我的审查的入口、owner/name#number 与远端状态 Badge、PR 标题与作者、
  //    阅读进度统计（已读/待复核/待处理）与草稿保存时间（saveError 时红字提示“草稿尚未保存”）。
  // 2. 操作条：查看只读版本（navigate 带 mode: 'preview'）、检查 PR 更新（check）、个人关注状态
  //    （active/paused/ended，纯本地工作单字段）、版本与说明抽屉、输出意见抽屉；
  //    下方进度条宽度 = readPercent。
  // 3. 提醒区：恢复副本、保存失败（重试/导出）、读取失败（重新读取）、上次检查失败、
  //    远端 PR 已非 open、当前不是最新版本的 stale 提示（开始复核新版本）、版本迁移 historyNotice。
  // 4. ReviewSyncNotice（服务端草稿同步状态与冲突处理）。
  // 5. PRModelClues：当前版本的提交级模型线索摘要；selectedCommit 时 CommitPrediction 展示该提交的
  //    预测说明/行级证据；提交视图显示 ReviewCommitTable，文件视图显示左侧文件列表 + 右侧 ReviewCode。
  // 6. 三个 Sheet 抽屉：
  //    - source：当前阅读版本选择（switchVersion）、基准/目标 SHA 与分支、捕获/检查时间、
  //      涉及提交的 GitHub 链接、跳转项目分析与备份抽屉入口；
  //    - delivery：DeliveryForm（结论草稿）→ 预览与确认 checkbox → 已保存 conclusion 的下载/复制/查看；
  //    - backup：WorkBackup（导出、导入预览合并）与 FeedbackCases（选中反馈案例导出）。
  return <section className="grid gap-3">
    <header className="grid min-w-0 gap-3 border-b border-border-soft pb-4">
      <div className="grid min-w-0 gap-3">
        <div className="grid min-w-0 gap-1.5 [overflow-wrap:anywhere]">
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-foreground-3">
            <Button aria-label={repositoryId ? '返回项目 PR 审查' : '我的审查'} variant="ghost" size="sm" onClick={() => navigate(repositoryId ? repositoryRoute(repositoryId, 'prs') : { name: 'my-reviews' })} type="button">{<ArrowLeft aria-hidden="true" focusable="false" strokeWidth={1.5} />}{repositoryId ? '返回项目 PR 审查' : '我的审查'}</Button>
            <span aria-hidden="true">/</span>
            <span>{owner}/{repositoryName}</span>
            <span aria-hidden="true">·</span>
            <span>#{number}</span>
            <Badge variant="secondary">{remoteLabel[work.remoteState]}</Badge>
          </div>
          <h1 className="font-sans text-xl font-semibold leading-title tracking-tight text-foreground sm:text-2xl" title={round.source.title}>{round.source.title}</h1>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-foreground-3">
            <span>{round.source.author}</span>
            <span aria-hidden="true">·</span>
            <span>已读 <b className="text-foreground">{readCount}</b>/{live.totalFiles}</span>
            <span aria-hidden="true">·</span>
            <span>待复核 <b className="text-foreground">{recheckCount}</b></span>
            <span aria-hidden="true">·</span>
            <span>待处理问题 <b className="text-foreground">{pendingCount}</b></span>
            <span aria-hidden="true">·</span>
            <span className={saveError ? 'text-rose' : 'text-foreground-4'}>{saveError ? '草稿尚未保存' : work.savedAt ? `草稿已保存 ${displayTime(work.savedAt)}` : '草稿尚未保存'}</span>
          </div>
        </div>
        <div role="group" aria-label="审查操作" className="flex min-w-0 flex-wrap items-center gap-1.5 rounded-lg bg-sunken p-1.5">
          <Button size="sm" onClick={() => navigate({ name: 'pr-work', repositoryId, owner, repositoryName, number, mode: 'preview' })} aria-label="查看只读版本" variant="ghost" type="button">{<Eye aria-hidden="true" focusable="false" strokeWidth={1.5} />}查看只读版本</Button>
          <Button size="sm" onClick={() => void check()} aria-label="检查 PR 更新" variant="ghost" disabled={Boolean(busy)} type="button">{busy ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : <RefreshCw aria-hidden="true" focusable="false" strokeWidth={1.5} />}检查 PR 更新</Button>
          <Select value={work.interest == null ? '' : String(work.interest)} onValueChange={nextValue => (value => commit({ ...current.current!, interest: value as PRWork['interest'] }))(nextValue === '__jit_empty__' ? '' : nextValue)}><SelectTrigger aria-label="个人关注状态" size="sm" className="w-28"><SelectValue placeholder={"请选择"}/></SelectTrigger><SelectContent>{([{ value: 'active', label: '关注中' }, { value: 'paused', label: '已暂停' }, { value: 'ended', label: '已结束' }]).map(option => <SelectItem key={String(option.value)} value={String(option.value) || '__jit_empty__'} disabled={'disabled' in option && option.disabled === true}>{option.label}</SelectItem>)}</SelectContent></Select>
          <Button size="sm" onClick={() => setDrawer('source')} aria-label="版本与说明" variant="ghost" type="button">{<FileText aria-hidden="true" focusable="false" strokeWidth={1.5} />}版本与说明</Button>
          <Button size="sm" onClick={() => setDrawer('delivery')} aria-label="输出意见" className="sm:ml-auto" type="button">{<ExternalLink aria-hidden="true" focusable="false" strokeWidth={1.5} />}输出意见</Button>
        </div>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-strong" aria-hidden="true"><span className="block h-full rounded-full bg-accent" style={{ width: `${readPercent}%` }}/></div>
    </header>

    {(saveError || readError || recovery || work.checkError || work.remoteState !== 'open' || stale) ? <div className="grid gap-2">
      {recovery ? <Alert variant="default"><AlertTitle>{`账户 ${account} 有未保存的恢复副本`}</AlertTitle><div className="col-start-2 flex flex-wrap gap-2">{<div className="flex items-center flex-nowrap gap-2" style={{gap: 4}}><Button size="sm" onClick={restoreRecovery} variant="outline" type="button">恢复</Button><Button size="sm" onClick={dismissRecovery} variant="outline" type="button">忽略</Button></div>}</div></Alert> : null}
      {saveError ? <Alert variant="default"><AlertTitle>{saveError}</AlertTitle><div className="col-start-2 flex flex-wrap gap-2">{<div className="flex items-center flex-nowrap gap-2" style={{gap: 4}}><Button size="sm" onClick={() => commit(current.current!)} variant="outline" type="button">重试保存</Button><Button size="sm" onClick={() => backup(work, account)} variant="outline" type="button">导出草稿</Button></div>}</div></Alert> : null}
      {readError ? <Alert variant="destructive"><AlertTitle>{message(readError)}</AlertTitle><div className="col-start-2 flex flex-wrap gap-2">{<Button size="sm" onClick={() => setAttempt(v => v + 1)} variant="outline" type="button">重新读取</Button>}</div></Alert> : null}
      {work.checkError ? <Alert variant="default"><AlertTitle>{`上次检查失败：${work.checkError}。仍保留此前版本，最近成功检查 ${displayTime(work.checkedAt)}。`}</AlertTitle></Alert> : null}
      {work.remoteState !== 'open' ? <Alert variant="default"><AlertTitle>{`远端 PR ${remoteLabel[work.remoteState]}，当前为历史审查；个人草稿和原结论保留。`}</AlertTitle></Alert> : null}
      {stale ? <Alert variant="default"><AlertTitle>{"代码基准或目标版本已有变化，当前仍阅读原版本；旧意见不会自动解决。"}</AlertTitle><div className="col-start-2 flex flex-wrap gap-2">{<Button size="sm" variant='default' onClick={() => switchVersion(work.latestSnapshotId)} type="button">开始复核新版本</Button>}</div></Alert> : null}
      {round.historyNotice ? <Alert variant="default"><AlertTitle>{round.historyNotice}</AlertTitle></Alert> : null}
    </div> : null}

    <ReviewSyncNotice account={account}/>

    <PRModelClues key={`model:${version}`} analysis={analysis}/>

    {selectedCommit ? <CommitPrediction source={live} analysis={analysis} commitId={selectedCommit}
      suggestionPath={path && selectedFiles?.includes(path) ? path : null}/> : null}

    {reviewView === 'commits' ? <ReviewCommitTable commits={live.commits} commitRisks={commitRisks} order={commitOrder} onOrder={setCommitOrder} onSelect={selectCommit} commitsComplete={live.commitsComplete} totalCommits={live.totalCommits}/> : null}

    {reviewView === 'files' && evidenceError ? <Alert variant="destructive"><AlertTitle>{evidenceError}</AlertTitle></Alert> : null}
    {reviewView === 'files' ? <section aria-label="文件审查工作区" className="grid min-w-0 overflow-hidden rounded-lg border border-border-strong bg-card lg:grid-cols-[minmax(156px,18%)_minmax(0,1fr)] xl:h-[clamp(436px,calc(100dvh-280px),790px)]">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 border-b border-border-soft px-3 py-2 lg:hidden">
        <Button type="button" size="sm" variant="outline" aria-expanded={filesOpen} aria-controls={filesPanelId} onClick={() => setFilesOpen(open => !open)}>
          {filesOpen ? '收起文件列表' : '文件列表'}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={showCommitList}>返回提交列表</Button>
      </div>
      <aside id={filesPanelId} className={cn('min-h-0 flex-col border-b border-border-soft lg:flex lg:border-r lg:border-b-0', filesOpen ? 'flex' : 'hidden')} aria-label="提交与文件">
        <div className={paneHead}><h2 className="text-sm font-semibold text-foreground">文件</h2><span className="text-xs text-foreground-3">{selectedCommit ? `${scopedFiles.length} 个文件` : `${live.files.length}/${live.totalFiles}`}</span></div>
        <div className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs">
          <Button size="sm" onClick={showCommitList} variant="ghost" type="button">{<ArrowLeft aria-hidden="true" focusable="false" strokeWidth={1.5} />}提交列表</Button>
          {selectedCommit ? <><code className="font-mono text-foreground-3">{selectedCommit.slice(0, 12)}</code><Button variant="link" size="sm" onClick={() => selectCommit(null)} type="button">全部文件</Button></> : <span className="text-foreground-3">全部文件</span>}
        </div>
        {selectedCommit && !(commitRisks[selectedCommit]?.files.length) ? <p className="px-3 pb-2 text-xs text-amber-deep">{scoredCommits === 0 ? '此版本尚未分析，无法按提交筛选文件；下方显示全部文件。' : '这条提交没有文件映射（旧分析），下方仍显示全部文件。'}</p> : null}
        <div className="grid gap-2 px-3 pb-2">
          <div className="relative"><span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground">{<Search aria-hidden="true" focusable="false" strokeWidth={1.5} />}</span><Input placeholder="筛选路径" value={filter} onChange={e => setFilter(e.target.value)} aria-label="筛选文件路径" className={["h-8", "pl-9 pr-9"].filter(Boolean).join(' ')}/>{filter ? <Button type="button" variant="ghost" size="icon-xs" aria-label="清除" className="absolute right-1 top-1/2 -translate-y-1/2" onClick={() => setFilter('')}><X aria-hidden="true"/></Button> : null}</div>
          <NativeSelect aria-label="文件阅读筛选" size="sm" value={fileStateFilter} onChange={event => setFileStateFilter(event.currentTarget.value)}>
            <option value="all">全部阅读状态</option>
            <option value="unread">未阅读</option>
            <option value="read">已阅读</option>
            <option value="recheck">待复核</option>
            <option value="draft">有草稿</option>
          </NativeSelect>
          <ToggleGroup type="single" value={String(fileOrder)} onValueChange={nextValue => { if (nextValue) (value => setFileOrder(value as 'risk' | 'path'))(nextValue as typeof fileOrder); }} aria-label="文件排序">{([{ label: '按风险', value: 'risk' }, { label: '按路径', value: 'path' }]).map(option => <ToggleGroupItem key={String(option.value)} value={String(option.value)} disabled={'disabled' in option && option.disabled === true}>{option.label}</ToggleGroupItem>) }</ToggleGroup>
        </div>
        <div className="max-h-44 min-h-0 flex-1 overflow-auto px-2 pb-2 lg:max-h-none" role="listbox" aria-label="改动文件">
          {visibleFiles.map(f => {
            const state = round.progress[f.path]?.state ?? 'unread'
            const { dir, name } = splitPath(f.path)
            return <Button variant="ghost" key={f.path} role="option" aria-selected={path === f.path} className={cn('h-auto min-w-0 flex w-full items-start gap-1.5 whitespace-normal rounded-sm border-0 bg-transparent px-1.5 py-1.5 text-left text-xs transition-colors', path === f.path ? 'bg-accent-soft text-foreground' : 'text-foreground-2 hover:bg-hover')} onClick={() => chooseFile(f.path)}>
              <span className={cn('mt-1 size-1.5 shrink-0 rounded-full', FILE_FLAG[f.status] ?? 'bg-foreground-4')} aria-hidden="true"/>
              <span className="min-w-0 flex-1" title={f.path}><span className="block truncate font-medium">{name}</span><span className="block truncate text-[11px] text-foreground-4">{dir}</span></span>
              <span className="flex shrink-0 flex-col items-end gap-0.5 text-[11px] tabular-nums">
                <span className="flex gap-1">{f.additions ? <em className="not-italic text-teal-deep">+{f.additions}</em> : null}{f.deletions ? <em className="not-italic text-rose-deep">−{f.deletions}</em> : null}{fileRisks[f.path] != null ? <em className="not-italic text-foreground-3" title="该文件涉及提交的最高模型分数；排序参考">{fileRisks[f.path].toFixed(3)}</em> : null}</span>
                <span className={cn(state === 'read' ? 'text-teal-deep' : state === 'recheck' ? 'text-amber-deep' : 'text-foreground-4')}>{fileLabel[state]}</span>
                {filesWithDrafts.has(f.path) ? <span className="font-medium text-accent">有草稿</span> : null}
                {checks.fileResult(f.path).label ? <span className="text-amber-deep">{checks.fileResult(f.path).label}</span> : null}
              </span>
            </Button>
          })}
          {!visibleFiles.length ? <p className="py-4 text-center text-xs text-foreground-3">没有匹配的文件。</p> : null}
        </div>
        {!live.filesComplete ? <p className="border-t border-border-soft px-3 py-2 text-xs text-amber-deep">还有 {live.totalFiles - live.files.length} 个文件未覆盖，请在 GitHub 核对超出接口上限的范围。</p> : null}
      </aside>

      <section className="pr-code flex min-h-0 min-w-0 flex-col" aria-label="PR 代码阅读">
        {file ? <ReviewCode key={JSON.stringify([version, file.path])} source={live} file={file} checks={checks}
          analyses={analysis.analyses} selectedCommit={selectedCommit}
          view={diffView} onViewChange={setDiffView} drafts={drafts} compactInspector
          location={round.location} locationRequest={locationRequest} onAnchor={anchor} onAdd={addCandidate}
          onAddAi={addAiQuestion} aiViewSyncId={analysis.primary?.sync.syncId ?? null}
          onOpenProfile={requestProfile} onOpenLocation={openLocation}
          decisions={round.candidateDecisions}
          onDecision={(key, decision) => changeRound(r => ({ ...r, candidateDecisions: { ...r.candidateDecisions, [key]: decision } }))}
          actions={readable => <>
            <Button size="sm" variant="ghost" disabled={!readable}
              onClick={() => commit(setFileState(current.current!, version, path, 'read', readable))} type="button">标记已阅读</Button>
            <Select value={round.progress[path]?.state ?? 'unread'}
              onValueChange={value => commit(setFileState(current.current!, version, path, value as FileState, readable))}>
              <SelectTrigger aria-label="文件阅读状态" className="w-28" size="sm"><SelectValue/></SelectTrigger>
              <SelectContent>
                <SelectItem value="unread">未阅读</SelectItem>
                <SelectItem value="read" disabled={!readable}>已阅读</SelectItem>
                <SelectItem value="recheck">需要复查</SelectItem>
                <SelectItem value="uncovered">暂未覆盖</SelectItem>
              </SelectContent>
            </Select>
          </>}/> : <><p className="p-4 text-sm text-foreground-3">这个版本没有可展示的文件。</p>{drafts}</>}
      </section>
    </section> : null}

    <Sheet open={drawer === 'source'} onOpenChange={next => {  if (!next) (() => setDrawer(null))(); }}><SheetContent side="right" aria-describedby={undefined} className="max-h-[90vh] overflow-auto h-full max-h-none" style={{width: `min(100vw, ${600}px)`, maxWidth: 'none'}}><SheetHeader><SheetTitle>{"代码版本与作者说明"}</SheetTitle></SheetHeader><div className="grid gap-3">
        <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">正在阅读的版本</span>
          <Select value={version == null ? '' : String(version)} onValueChange={nextValue => (value => switchVersion(value))(nextValue === '__jit_empty__' ? '' : nextValue)}><SelectTrigger aria-label="审查代码版本"><SelectValue placeholder={"请选择"}/></SelectTrigger><SelectContent>{(Object.values(work.rounds).map(r => ({ value: r.source.snapshotId, label: `${r.source.headSha.slice(0, 12)} · ${displayTime(r.source.capturedAt)}` }))).map(option => <SelectItem key={String(option.value)} value={String(option.value) || '__jit_empty__'} disabled={'disabled' in option && option.disabled === true}>{option.label}</SelectItem>)}</SelectContent></Select>
        </label>
        <dl className="grid gap-1 text-sm">
          <div className="grid grid-cols-[96px_minmax(0,1fr)] gap-2 border-t border-border-soft pt-1.5"><dt className="text-xs text-foreground-3">基准</dt><dd className="m-0 break-words">{live.baseBranch} · {live.baseSha.slice(0, 12)}</dd></div>
          <div className="grid grid-cols-[96px_minmax(0,1fr)] gap-2 border-t border-border-soft pt-1.5"><dt className="text-xs text-foreground-3">目标</dt><dd className="m-0 break-words">{live.headBranch} · {live.headSha.slice(0, 12)}</dd></div>
          <div className="grid grid-cols-[96px_minmax(0,1fr)] gap-2 border-t border-border-soft pt-1.5"><dt className="text-xs text-foreground-3">代码读取于</dt><dd className="m-0 break-words">{displayTime(live.capturedAt)}</dd></div>
          <div className="grid grid-cols-[96px_minmax(0,1fr)] gap-2 border-t border-border-soft pt-1.5"><dt className="text-xs text-foreground-3">最近检查</dt><dd className="m-0 break-words">{displayTime(work.checkedAt)}</dd></div>
        </dl>
        <details className="rounded-sm border border-border-soft" open>
          <summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-2">涉及提交（已加载 {live.commits.length}/{live.totalCommits}）</summary>
          <ul className="grid gap-1 border-t border-border-soft p-2.5 text-xs">{live.commits.map(c => <li key={c.sha} className="flex gap-2"><a className="shrink-0 font-mono text-accent underline-offset-2 hover:underline" href={`https://github.com/${live.headRepository ?? live.baseRepository}/commit/${c.sha}`} target="_blank" rel="noreferrer">{c.sha.slice(0, 12)}</a> <span className="min-w-0 truncate text-foreground-3">{c.message.split('\n')[0]}</span></li>)}</ul>
          {!live.commitsComplete ? <p className="border-t border-border-soft p-2.5 text-xs text-amber-deep">提交列表未完整加载，请在 GitHub 核对其余提交；文件阅读不依赖模型。</p> : null}
        </details>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" asChild><a href={live.url} target="_blank" aria-label="在 GitHub 核对 PR">{<ExternalLink aria-hidden="true" focusable="false" strokeWidth={1.5} />}在 GitHub 核对 PR</a></Button>
          <Button size="sm" onClick={() => navigate(repositoryRoute(live.repositoryId))} variant="outline" type="button">项目分析与模型线索</Button>
          <Button size="sm" onClick={() => setDrawer('backup')} aria-label="草稿备份与反馈" variant="outline" type="button">{<Save aria-hidden="true" focusable="false" strokeWidth={1.5} />}草稿备份与反馈</Button>
        </div>
      </div></SheetContent></Sheet>
    <Sheet open={drawer === 'delivery'} onOpenChange={next => {  if (!next) (() => setDrawer(null))(); }}><SheetContent side="right" aria-describedby={undefined} className="max-h-[90vh] overflow-auto h-full max-h-none" style={{width: `min(100vw, ${680}px)`, maxWidth: 'none'}}><SheetHeader><SheetTitle>{"输出本轮审查意见"}</SheetTitle></SheetHeader><div className="grid gap-3">
        <p className="text-xs leading-body text-foreground-3">尚需处理：{live.totalFiles - readCount} 个未完整阅读文件、{pendingCount} 个未关闭或待复核问题。可继续阅读，或在结论中明确保留。</p>
        <DeliveryForm busy={busy} draft={round.deliveryDraft} onDraft={deliveryDraft => changeRound(r => ({ ...r, deliveryDraft }))} onPrepare={prepareDelivery}/>
        {delivery ? <div className="grid gap-2 rounded-sm border border-border-soft p-3">
          <h3 className="text-sm font-semibold text-foreground">审查意见预览</h3>
          {!delivery.checked || work.latestSnapshotId !== version ? <label className="flex items-start gap-2 text-xs text-foreground-2"><Checkbox className="mt-0.5" checked={delivery.oldConfirmed} onCheckedChange={checked => setDelivery({ ...delivery, oldConfirmed: checked === true })}/>确认按当前旧版本交付，并保留版本和未覆盖事项说明</label> : null}
          <Textarea className="min-h-40 w-full rounded-sm border border-input bg-sunken p-2 font-mono text-[11px] text-foreground-2" readOnly aria-label="审查意见预览" value={delivery.preview}/>
          <div className="flex items-center flex-wrap gap-2" style={{gap: 8}}><Button variant='default' disabled={busy || ((!delivery.checked || work.latestSnapshotId !== version) && !delivery.oldConfirmed)} onClick={() => void confirmDelivery()} type="button">确认保存本轮结论</Button><Button onClick={() => setDelivery(null)} variant="outline" type="button">继续审查</Button></div>
        </div> : null}
        {round.conclusion ? <div className="grid gap-2 rounded-sm border border-border-soft p-3">
          <h3 className="text-sm font-semibold text-foreground">{conclusionLabels[round.conclusion.kind]} · {displayTime(round.conclusion.createdAt)}</h3>
          <p className="text-xs text-foreground-3">意见属于 {live.headSha.slice(0, 12)}，尚未发送到 GitHub。</p>
          <div className="flex items-center flex-wrap gap-2" style={{gap: 8}}><Button size="sm" onClick={() => downloadText(`review-${number}-${live.headSha.slice(0, 8)}.md`, round.conclusion!.markdown, 'text/markdown')} variant="outline" type="button">下载 Markdown 意见</Button><Button size="sm" onClick={() => navigator.clipboard.writeText(round.conclusion!.markdown).catch(error => setReadError(error))} variant="outline" type="button">复制审查意见</Button></div>
          <details className="rounded-sm border border-border-soft"><summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-2">查看已保存意见</summary><div className="border-t border-border-soft p-2.5"><Markdown>{round.conclusion.markdown}</Markdown></div></details>
        </div> : null}
      </div></SheetContent></Sheet>
    <Sheet open={drawer === 'backup'} onOpenChange={next => {  if (!next) (() => setDrawer(null))(); }}><SheetContent side="right" aria-describedby={undefined} className="max-h-[90vh] overflow-auto h-full max-h-none" style={{width: `min(100vw, ${620}px)`, maxWidth: 'none'}}><SheetHeader><SheetTitle>{"个人草稿备份"}</SheetTitle></SheetHeader><WorkBackup work={work} onMerge={commit} account={account}/><FeedbackCases key={`feedback:${version}`} work={work} version={version}/></SheetContent></Sheet>
  </section>
}
