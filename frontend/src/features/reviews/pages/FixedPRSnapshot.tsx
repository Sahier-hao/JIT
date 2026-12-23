// ───────────────────────────────────────────────────────────────────────────
// 文件职责：只读的“固定 PR 快照”页面（FixedPRSnapshot）。
// 用于站内提醒/固定来源链接（路由 pr-work?snapshotId=...）打开某个历史保存版本：
// 1. 先按 snapshotId 读取固定版本快照，并校验来源与当前项目/PR 上下文一致；
// 2. 只读展示 PR 标题、基准/目标 SHA、固定版本的模型线索、提交预测、文件列表与 ReviewCode；
// 3. 在用户明确点击“开始审查/明确进入…”之前，绝不创建或修改个人工作单（不写 localStorage）；
//    也支持在固定快照上点“加入问题草稿”时由 enter(candidate) 明确写入对应版本轮次。
//
// 调用链：
//   路由 route.name==='pr-work' 且带 snapshotId
//     → FixedPRSnapshot（本文件）
//       → getPRSnapshot(snapshotId)（prReviewClient.ts）→ validateProjectSource（reviewShared.ts）
//       → useSnapshotAnalyses(snapshotId) / usePRCandidateChecks(source.snapshotId) 读取只读分析结果
//       → ReviewCode（只读查看代码，onAdd=enter 把候选写成问题草稿）
//       → enter() → requireAccount → readWorks → openReviewVersion → saveWork → navigate(pr-work)
//
// 固定快照与版本隔离：
//   snapshotId 来自路由参数，getPRSnapshot 返回后必须与请求 snapshotId 完全一致；
//   validateProjectSource 再校验 owner/repositoryName/number/repositoryId 与当前路由上下文匹配，
//   防止把别的项目/PR 的快照误当本页内容展示。
//   页面上的分析/候选/行级证据查询都以这个固定 snapshotId 为 key，不会混入其他版本。
//
// 异步状态：
//   source/error/attempt：读取固定快照的加载、失败与手动重试（AbortController 取消过期请求）；
//   personal：仅在挂载时尝试读取当前账户已有工作单，用于按钮文案与“本浏览器原阅读轮次”提示；
//   analysis/checks：React Query 管理的加载/错误/重试状态，由子组件展示。
// ───────────────────────────────────────────────────────────────────────────
import { WorkspacePageHeader } from '@/components/layout/WorkspacePageHeader'
import { Button } from '@/components/ui/button'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { ArrowLeft } from 'lucide-react'
import { useEffect, useState } from 'react'
import { NativeSelect } from '@/components/ui/native-select'
import { repositoryRoute } from '@/app/navigation'
import { ReviewCode } from '@/features/reviews/components/ReviewCode'
import { LoadingNotice } from '@/components/shared/Feedback'
import { PRModelClues } from '@/features/reviews/components/PRModelClues'
import { CommitPrediction } from '@/features/reviews/components/CommitPrediction'
import { useSnapshotAnalyses } from '@/features/projects/useSnapshotAnalyses'
import { displayTime } from '@/lib/domain'
import { getPRSnapshot, type PRCandidate, type PRSnapshot } from '@/features/reviews/prReviewClient'
import { addCandidateToRound, openReviewVersion, readWorks, saveWork, workKey } from '@/features/reviews/prReview'
import { requireAccount, useReviewAccount } from '@/features/reviews/reviewAccount'
import { usePRCandidateChecks } from '@/features/reviews/usePRCandidateChecks'
import { message, validateProjectSource, type Navigate } from '@/features/reviews/pages/reviewShared'

/** 提醒只读打开固定快照，进入工作必须由用户明确执行。 */
// 属性 snapshotId 指定要打开的固定版本；repositoryId 可选，从项目入口进入时用于来源校验。
// 本组件自身没有草稿保存副作用，除 enter() 外不写 localStorage。
export function FixedPRSnapshot({ owner, repositoryName, number, repositoryId, snapshotId, navigate }: { owner: string; repositoryName: string; number: number; repositoryId?: string; snapshotId: string; navigate: Navigate }) {
  const reviewAccount = useReviewAccount()
  const account = reviewAccount.account
  // 读取状态：source 为固定快照数据；error 保存读取/校验错误；attempt 递增触发重试；
  // fileIndex 是“预览文件”下拉框选中的文件下标；diffView 控制统一/并排 Diff。
  // jumpLocation 用于把 ReviewCode 跳到目标文件的具体目标侧行（path+line+递增 request）。
  // analysis / checks 分别读取该快照已保存的模型分析和规则候选（只读展示）。
  // personal 只在首次渲染读取一次当前账户的工作单，计算 existing 用于按钮文案：
  // 已有轮次/历史版本/全新版本/首次审查；若存储损坏只显示错误提示，不清空存储。
  const [source, setSource] = useState<PRSnapshot | null>(null), [error, setError] = useState<unknown>(null), [attempt, setAttempt] = useState(0), [fileIndex, setFileIndex] = useState(0)
  const [diffView, setDiffView] = useState<'unified' | 'split'>('unified')
  const [jumpLocation, setJumpLocation] = useState<{ path: string; line: number; request: number }>()
  const analysis = useSnapshotAnalyses(snapshotId)
  const checks = usePRCandidateChecks(source?.snapshotId ?? '')
  const [personal] = useState(() => { try { return { works: account ? readWorks(account) : [], error: '' } } catch (failure) { return { works: [], error: message(failure) } } })
  const existing = personal.works.find(w => w.key === workKey(owner, repositoryName, number))
  // 读取固定快照：每次 snapshotId/上下文/attempt 变化时重建 AbortController，
  // 先清空 source/error/jumpLocation 再请求 getPRSnapshot；响应先检查是否被取消，
  // 再做 validateProjectSource（不一致会抛错进入 catch），全部通过才 setSource。
  // 组件卸载或依赖变化会 abort 旧请求，避免旧响应覆盖新快照。
  useEffect(() => {
    const controller = new AbortController()
    setSource(null); setError(null); setJumpLocation(undefined)
    getPRSnapshot(snapshotId, controller.signal).then(value => { if (controller.signal.aborted) return; validateProjectSource(value, owner, repositoryName, number, repositoryId); setSource(value) }).catch(failure => { if (!controller.signal.aborted) setError(failure) })
    return () => controller.abort()
  }, [snapshotId, owner, repositoryName, number, repositoryId, attempt])
  // enter：唯一会把固定快照写入个人工作单的入口，必须由用户显式点击触发。
  // 步骤：requireAccount 要求已确认登录身份 → 读取当前账户已有工作单 →
  // openReviewVersion 在不移动 latestSnapshotId 的前提下打开/新建该固定版本轮次 →
  // 如果来自候选“加入问题草稿”，把候选追加到该版本 round（addCandidateToRound）→
  // saveWork 落盘 → 跳转到 pr-work 工作台。
  // 任一步失败都停留在本页 setError 显示，不导航。
  function enter(candidate?: PRCandidate) {
    if (!source) return
    try {
      const account = requireAccount(reviewAccount)
      const current = readWorks(account).find(w => w.key === workKey(owner, repositoryName, number))
      const next = openReviewVersion(current, source)
      if (candidate) next.rounds = { ...next.rounds, [snapshotId]: addCandidateToRound(next.rounds[snapshotId], candidate) }
      saveWork(account, next)
      navigate({ name: 'pr-work', repositoryId: repositoryId ?? source.repositoryId, owner, repositoryName, number })
    } catch (failure) { setError(failure) }
  }
  // 以下派生数据：
  // file：当前预览的文件；topScoredCommit：本快照已加载分析中有最高提交分的 sha（用于展示该提交的预测说明）；
  // 若没有分数或分析未完成则为 null，不显示 CommitPrediction。
  // openLocation：ReviewCode 请求跳转到某文件某目标侧行时，切换文件下标并递增 jumpLocation.request；
  // 仅当目标路径在当前快照 files 中才执行，定位参数由 ReviewCode 的 location/locationRequest 接收。
  const file = source?.files[fileIndex]
  const topScoredCommit = source ? source.commits
    .map(commit => ({ sha: commit.sha, risk: analysis.commitRisks[commit.sha]?.risk }))
    .filter((item): item is { sha: string; risk: number } => item.risk != null)
    .sort((left, right) => right.risk - left.risk)[0]?.sha ?? null : null
  // openLocation：ReviewCode 里点击行级证据/最高正分行入口时调用，
  // 先确认目标路径存在于当前快照，再切换文件并递增 request 让 ReviewCode 滚动并高亮目标行。
  function openLocation(nextPath: string, line: number) {
    if (!source) return
    const index = source.files.findIndex(item => item.path === nextPath)
    if (index < 0) return
    setFileIndex(index)
    setJumpLocation({ path: nextPath, line, request: (jumpLocation?.request ?? 0) + 1 })
  }
  // 主渲染结构说明（不在 JSX 内放注释）：
  // - 顶部返回按钮回到项目 PR 审查或站内提醒；WorkspacePageHeader 显示“固定快照 · PR #号”和版本号；
  // - 黄色提示条说明本页只读、开始审查/加入草稿后才会进入该版本个人工作单，并显示该 PR 已有轮次；
  // - 读取失败 Alert + 重新读取；加载中显示 LoadingNotice；
  // - 读取成功后展示标题、作者、保存时间、基准/目标 SHA、进入按钮（文案取决于已有轮次与新旧）、
  //   “返回原阅读轮次”按钮（若已有工作单）、GitHub 原 PR 链接；
  // - PRModelClues、topScoredCommit 的 CommitPrediction（showCommit 显示 top commit）、
  //   预览文件下拉框、ReviewCode（只读 source/file/checks，onAdd=enter 把候选写入草稿）、
  //   文件列表不完整提示。
  // 所有展示都来自当前固定 snapshotId，不会写入其他版本。
  return <section className="grid gap-4 pr-fixed-preview" data-testid="pr-fixed-preview">
    <Button variant="ghost" size="sm" className="justify-self-start" onClick={() => navigate(repositoryId ? repositoryRoute(repositoryId, 'prs') : { name: 'notifications' })} type="button">{<ArrowLeft aria-hidden="true" focusable="false" strokeWidth={1.5} />}返回{repositoryId ? '项目 PR' : '站内提醒'}</Button>
    <WorkspacePageHeader title={`固定快照 · PR #${number}`} meta={`${owner}/${repositoryName} · 版本 ${snapshotId}`}/>
    <div className="grid gap-1 rounded-sm border border-amber/30 bg-amber-soft p-3 text-xs text-amber-deep">
      <strong className="text-sm">固定来源只读预览</strong>
      <p>开始审查或加入问题草稿后，进入此版本的个人工作单。</p>
      {existing ? <p>本浏览器原阅读轮次 {existing.viewedSnapshotId.slice(0, 12)}；最近已知轮次 {existing.latestSnapshotId.slice(0, 12)}。</p> : null}
    </div>
    {personal.error ? <p className="text-xs text-rose" role="alert">{personal.error}；现有存储未清空。</p> : null}
    {error ? <Alert variant="destructive"><AlertTitle>{message(error)}</AlertTitle><div className="col-start-2 flex flex-wrap gap-2">{<Button size="sm" onClick={() => setAttempt(v => v + 1)} variant="outline" type="button">重新读取</Button>}</div></Alert> : null}
    {!source && !error ? <LoadingNotice label="读取提醒绑定的固定快照"/> : null}
    {source ? <>
      <h2 className="text-base font-semibold text-foreground">{source.title}</h2>
      <p className="text-xs text-foreground-3">{source.author} · 保存于 {displayTime(source.capturedAt)} · 基准 {source.baseSha.slice(0, 12)} / 目标 {source.headSha.slice(0, 12)}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant='default' disabled={Boolean(personal.error)} onClick={() => enter()} type="button">{existing ? existing.rounds[snapshotId] ? '明确进入此保存轮次' : Date.parse(source.capturedAt) < Date.parse(existing.rounds[existing.latestSnapshotId].source.capturedAt) ? '明确进入历史复盘轮次' : '明确开始此版本新一轮' : '开始审查此固定版本'}</Button>
        {existing ? <Button onClick={() => navigate({ name: 'pr-work', repositoryId, owner, repositoryName, number })} variant="outline" type="button">返回原阅读轮次</Button> : null}
        <a className="text-xs text-accent underline-offset-2 hover:underline" href={source.url} target="_blank" rel="noreferrer">核对远端 PR</a>
      </div>
      <PRModelClues analysis={analysis} exportSnapshotId={source.snapshotId}/>
      {topScoredCommit ? <CommitPrediction source={source} analysis={analysis} commitId={topScoredCommit}
        suggestionPath={file && analysis.commitRisks[topScoredCommit]?.files.includes(file.path) ? file.path : null} showCommit/> : null}
      <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">预览文件</span><NativeSelect aria-label="固定快照预览文件" value={fileIndex} onChange={e => { setFileIndex(Number(e.target.value)); setJumpLocation(undefined) }}>{source.files.map((f, i) => <option key={f.path} value={i}>{f.path}</option>)}</NativeSelect></label>
      {file ? <div className="flex min-w-0 flex-col overflow-hidden rounded-lg border border-border-soft bg-card xl:h-[clamp(436px,calc(100dvh-280px),790px)]">
        <ReviewCode key={JSON.stringify([snapshotId, file.path])} source={source} file={file} checks={checks}
          view={diffView} onViewChange={setDiffView} onAdd={enter} analyses={analysis.analyses}
          location={jumpLocation?.path === file.path ? { side: 'head', line: jumpLocation.line } : undefined}
          locationRequest={jumpLocation?.request ?? 0} onOpenLocation={openLocation}/>
      </div> : <p className="text-xs text-foreground-3">此版本没有可展示的文件。</p>}
      {!source.filesComplete ? <p className="text-xs text-amber-deep">文件范围未完整加载，已获取 {source.files.length}/{source.totalFiles}；未覆盖不等于没有问题。</p> : null}
    </> : null}
  </section>
}
