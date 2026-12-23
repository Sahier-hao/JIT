// ───────────────────────────────────────────────────────────────────────────
// 文件职责：PR 工作单的四个“草稿与交付”编辑面板，全部是受控组件（不直接读写 localStorage）：
// - QuestionEditor：编辑一条 ReviewQuestion（正文/类型/关联文件/判断/处理理由/状态/证据/反馈）；
//   状态离开 open 时必须填写处理理由，requiresRecheck 必须人工确认理由后才能解除，证据可跳回原版本原行；
// - DeliveryForm：编辑本轮结论草稿（kind 与 note），提交时触发父组件 onPrepare 做版本检查与意见预览；
// - WorkBackup：导出完整草稿 JSON、选择备份文件导入；
//   导入前做大小/格式/PR key 检查与 verifyBackupSources（固定来源逐版本比对），
//   然后逐项预览 mergeBackup 冲突，用户选择后通过 onMerge 写回；备份账户归属不同还要 ConfirmDialog 确认；
// - FeedbackCases：从当前版本中挑出带 feedback 的问题，导出仅含所选问题的反馈 JSON（不自动上传）。
//
// 调用链：
// PullRequestWork（或调用方）持有 work 与 commit/changeRound；
// - QuestionEditor 的 onChange 更新 question → 父组件 updateQuestion → changeRound → commit 保存；
//   onJump(evidence) → 父组件 switchVersion(evidence.snapshotId, path, line, {evidence:true})；
// - DeliveryForm 的 onDraft 写 round.deliveryDraft；onPrepare 调父组件 check → 预览；
// - WorkBackup 的 onMerge 把合并后的 work 交给父组件 commit；
// - FeedbackCases 只读取 work.rounds[version].questions 并在浏览器内生成下载文件。
//
// 异步状态：
// WorkBackup.apply 先 await verifyBackupSources 才展示冲突预览，pick/confirmPending 捕获错误到本地 error；
// QuestionEditor 只有字段级 error 提示（状态变更缺理由）；FeedbackCases 的导出为纯同步状态切换。
// ───────────────────────────────────────────────────────────────────────────
import { Input } from '@/components/ui/input'
import { Download, Upload } from 'lucide-react'
import { Textarea } from '@/components/ui/textarea'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { NativeSelect } from '@/components/ui/native-select'
import { ConfirmDialog } from '@/components/shared/ConfirmDialog'

import { useRef, useState } from 'react'


import { backupText, downloadText, evidenceURL, mergeBackup, parseBackupInfo, type Conclusion, type Evidence, type PRWork, type ReviewQuestion } from '@/features/reviews/prReview'
import { verifyBackupSources, type PRSnapshot } from '@/features/reviews/prReviewClient'

// 统一的错误信息提取、草稿备份下载与表单样式常量。
// 注意这里的局部 backup 与 pages/reviewShared.ts 的导出函数功能相同（下载 JSON 备份），
// 它闭包调用 downloadText，不访问服务器。
const message = (error: unknown) => error instanceof Error ? error.message : '读取失败，请重试'
function backup(work: PRWork, account: string | null) { downloadText(`review-${work.owner}-${work.name}-${work.number}.json`, backupText(work, account), 'application/json') }
const field = 'grid gap-1.5'
const fieldLabel = 'text-xs font-medium text-foreground-2'

// QuestionEditor：单条问题的编辑表单。
// props.value 是问题记录，source 是当前固定快照（用于列出可关联文件并展示证据原版本），
// work 用于查 evidence 所属版本 source 生成 GitHub 链接，onChange 交回新草稿，
// onJump 交回被点击的证据（父组件据此切换版本/定位行）。
// 渲染说明（不在 JSX 内插注释）：顶部显示来源说明与原版本号；requiresRecheck 时显示黄色提示；
// 依次是问题正文 textarea、记录类型 select、可展开的关联文件多选清单、
// 人工判断/处理理由 textarea、处理状态 select（非 open 且无理由时报错阻止）、
// requiresRecheck 时的“已人工复核当前版本”按钮（需先填理由）、证据列表（每条可跳转/删除/编辑说明 note）、
// 线索反馈 select 与反馈理由输入框。
export function QuestionEditor({ value: q, source, onChange, onJump, work }: { value: ReviewQuestion; source: PRSnapshot; onChange: (value: ReviewQuestion) => void; onJump: (e: Evidence) => void; work: PRWork }) {
  // error 只用于本地校验提示（“先填写处理理由”），不写入工作单，也不影响父组件保存。
  const [error, setError] = useState('')
  return <div className="grid gap-3">
    <p className="text-xs text-foreground-3">来源：{q.source === 'author' ? '作者原始说明中的核对目标' : q.source === 'change' ? '已加载文件事实，规则生成的核对问题' : '人工提出'} · 原版本 {q.originSnapshotId.slice(0, 12)}</p>
    {q.requiresRecheck ? <p className="text-xs text-amber-deep">相关代码已变化，旧证据可能过期。原问题和判断保留，请人工核对。</p> : null}
    <label className={field}><span className={fieldLabel}>问题、疑问或建议</span><Textarea aria-label="审查问题内容" value={q.body} onChange={e => onChange({ ...q, body: e.target.value })}/></label>
    <label className={field}><span className={fieldLabel}>记录类型</span><NativeSelect aria-label="审查记录类型" value={q.kind} onChange={e => onChange({ ...q, kind: e.target.value as ReviewQuestion['kind'] })}><option value="question">待确认的问题</option><option value="finding">人工确认的问题</option><option value="suggestion">一般建议</option></NativeSelect></label>
    <details className="rounded-sm border border-border-soft">
      <summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-2">关联实现与测试文件（{q.relatedFiles.length}）</summary>
      <div className="grid max-h-40 gap-1 overflow-auto border-t border-border-soft p-2.5">{source.files.map(f => <label key={f.path} className="inline-flex items-start gap-2 text-sm"><Checkbox  checked={q.relatedFiles.includes(f.path)} onCheckedChange={checked => (checked => onChange({ ...q, relatedFiles: checked ? [...q.relatedFiles, f.path] : q.relatedFiles.filter(p => p !== f.path) }))(checked === true)}/><span>{f.path}</span></label>)}</div>
    </details>
    <label className={field}><span className={fieldLabel}>人工判断</span><Textarea aria-label="人工判断" value={q.judgment} onChange={e => onChange({ ...q, judgment: e.target.value })}/></label>
    <label className={field}><span className={fieldLabel}>处理理由</span><Textarea aria-label="问题处理理由" value={q.reason} onChange={e => onChange({ ...q, reason: e.target.value })}/></label>
    <label className={field}><span className={fieldLabel}>处理状态</span><NativeSelect aria-label="问题处理状态" value={q.status} onChange={e => { const status = e.target.value as ReviewQuestion['status']; if (status !== 'open' && !q.reason.trim()) { setError('先填写处理理由，原内容会保留'); return } setError(''); onChange({ ...q, status }) }}><option value="open">待核对 / 重新打开</option><option value="resolved">人工标记已解决</option><option value="deferred">暂不处理</option><option value="withdrawn">撤回记录（保留原文）</option></NativeSelect></label>
    {error ? <p className="text-xs text-rose">{error}</p> : null}
    {q.requiresRecheck ? <Button size="sm" className="justify-self-start" disabled={!q.reason.trim()} onClick={() => onChange({ ...q, requiresRecheck: false })} variant="outline" type="button">已人工复核当前版本</Button> : null}
    <h3 className="text-sm font-semibold text-foreground">位置与证据（{q.evidence.length}）</h3>
    <div className="grid gap-1.5">{q.evidence.map((e, index) => <article key={index} className="grid gap-1 rounded-sm border border-border-soft p-2 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="link" size="sm" onClick={() => onJump(e)} type="button">{e.path}:{e.line ?? '整体'} · {e.side === 'head' ? '目标' : '基准'} · 原版本</Button>
        <a className="text-accent underline-offset-2 hover:underline" href={evidenceURL(work.rounds[e.snapshotId]?.source ?? source, e)} target="_blank" rel="noreferrer">核对原代码</a>
      </div>
      <Input className="h-8 w-full rounded-sm border border-input bg-card px-2 text-xs text-foreground" aria-label={`证据说明 ${index + 1}`} value={e.note} placeholder="已核对什么，还缺什么证据" onChange={event => onChange({ ...q, evidence: q.evidence.map((a, i) => i === index ? { ...a, note: event.target.value } : a) })}/>
      <Button variant="link" size="sm" className="justify-self-start" onClick={() => onChange({ ...q, evidence: q.evidence.filter((_, i) => i !== index) })} type="button">移除此证据</Button>
    </article>)}</div>
    <label className={field}><span className={fieldLabel}>对线索的反馈</span><NativeSelect aria-label="线索反馈" value={q.feedback} onChange={e => onChange({ ...q, feedback: e.target.value as ReviewQuestion['feedback'] })}><option value="">尚未反馈</option><option value="helpful">有帮助</option><option value="irrelevant">无关</option><option value="more-evidence">需要更多证据</option></NativeSelect></label>
    <Input className="h-8 w-full rounded-sm border border-input bg-card px-2 text-xs text-foreground" aria-label="线索反馈理由" value={q.feedbackReason} onChange={e => onChange({ ...q, feedbackReason: e.target.value })} placeholder="反馈理由（仅保存在当前浏览器）"/>
  </div>
}

// DeliveryForm：结论草稿表单（受控）。
// draft 是 round.deliveryDraft（可能 undefined，默认 changes/空说明）；
// onDraft 每次选择结论类型或输入说明时把草稿写回 round（父组件 changeRound → commit 持久化）；
// 表单提交阻止默认刷新并调用 onPrepare(kind, note)：父组件先检查远端版本再生成 Markdown 预览，
// busy 为 true（检查中）时禁用提交按钮。默认 kind='changes' 而不是常驻在状态里，避免未编辑就写脏数据。
// 具体 JSX 结构：本轮结论 NativeSelect、说明与未完成事项 Textarea、提交按钮“检查版本并预览意见”。
export function DeliveryForm({ onPrepare, busy, draft, onDraft }: { onPrepare: (kind: Conclusion, note: string) => Promise<void>; busy: boolean; draft?: { kind: Conclusion; note: string }; onDraft: (value: { kind: Conclusion; note: string }) => void }) {
  const kind = draft?.kind ?? 'changes', note = draft?.note ?? ''
  return <form className="grid gap-3" onSubmit={event => { event.preventDefault(); void onPrepare(kind, note) }}>
    <div className={field}>
      <span className={fieldLabel}>本轮结论</span>
      <NativeSelect aria-label="本轮结论" value={kind} onChange={event => onDraft({ kind: event.target.value as Conclusion, note })}><option value="changes">建议修改</option><option value="complete">本轮审查完成</option><option value="defer">暂缓并说明原因</option></NativeSelect>
    </div>
    <div className={field}>
      <span className={fieldLabel}>说明与未完成事项</span>
      <Textarea aria-label="本轮结论说明" value={note} onChange={event => onDraft({ kind, note: event.target.value })}/>
    </div>
    <Button variant='default' type="submit" className="justify-self-start" disabled={busy}>检查版本并预览意见</Button>
  </form>
}
// WorkBackup：完整草稿的本地备份导出与合并恢复面板。
// 状态：
// - incoming：通过来源校验的备份 work（非空时展示合并预览）；
// - choices：冲突 key -> 是否采用备份内容（仅勾选后 mergeBackup 才覆盖当前项）；
// - error：文件读取/解析/verifyBackupSources/合并失败的中文提示；
// - accountHint：备份记录的账户提示，用于告知导入目标与备份归属；
// - pending：备份归属与当前账户不一致时待确认的解析结果（ConfirmDialog）；
// - file：隐藏的 file input ref，按钮触发选择文件。
// preview 每次都基于当前 work、incoming 与 choices 重新计算 mergeBackup 结果（不修改 work）；
// 注意 mergeBackup 可能在 render 抛错，所以只有 apply() 先校验过的 incoming 才会进入此分支。
export function WorkBackup({ work, onMerge, account }: { work: PRWork; onMerge: (work: PRWork) => unknown; account: string | null }) {
  const [incoming, setIncoming] = useState<PRWork | null>(null), [choices, setChoices] = useState<Record<string, boolean>>({}), [error, setError] = useState('')
  const [accountHint, setAccountHint] = useState<string | null>(null)
  const [pending, setPending] = useState<ReturnType<typeof parseBackupInfo> | null>(null)
  const file = useRef<HTMLInputElement | null>(null)
  const preview = incoming ? mergeBackup(work, incoming, choices) : null
  // apply：备份预览前的异步校验步骤。
  // verifyBackupSources 会按 snapshotId 向服务端重新读取每个版本的固定快照并与备份来源比对，
  // 不一致直接抛错（由 pick/confirmPending 捕获显示），不会进入预览，也不会改动当前草稿；
  // 校验通过后再用 mergeBackup(work, incoming, {}) 做一次无选择合并以确认结构可合并，
  // 然后设置 incoming/accountHint 并清空 choices。
  async function apply(info: ReturnType<typeof parseBackupInfo>) {
    await verifyBackupSources(info.work)
    mergeBackup(work, info.work, {})
    setIncoming(info.work); setAccountHint(info.accountHint); setChoices({}); setError('')
  }
  // pick：用户选择文件后的解析流程。
  // 先限制文件大小 <= 1 MiB，读取文本后 parseBackupInfo(text, work.key) 校验格式/结构与 PR 归属；
  // 若备份有 accountHint 且与当前账户 account 不同，先进入 pending 弹确认框（避免跨账户误导入），
  // 否则直接 apply 做来源校验并进入合并预览。所有错误统一写入 error。
  async function pick(picked: File) {
    try {
      if (picked.size > 1024 * 1024) throw new Error('备份超过 1 MiB')
      const info = parseBackupInfo(await picked.text(), work.key)
      if (info.accountHint && info.accountHint !== account) {
        setPending(info)
        return
      }
      await apply(info)
    } catch (failure) { setError(message(failure)) }
  }
  // confirmPending：用户确认“仍要导入不同归属备份”后关闭确认框，再异步执行 apply；
  // apply 失败通过 catch 写入 error，不让未校验的备份进入预览。
  function confirmPending() {
    const info = pending
    setPending(null)
    if (info) void apply(info).catch(failure => setError(message(failure)))
  }
  // 渲染结构（不在 JSX 内放注释）：
  // 顶部标题/说明 + 导出完整草稿（backup(work, account)）/选择备份以预览合并按钮 + 隐藏 file input；
  // error 提示 Alert；若有 preview 则显示“备份合并预览 · N 处差异”、导入目标/备份归属、
  // 冲突列表（每条 details 展示当前内容与备份内容，并提供“对此项采用备份内容”勾选框）、
  // “确认合并草稿”（调用 onMerge(mergeBackup(work, incoming!, choices).work) 并通过父组件 commit 保存）/取消恢复；
  // 最后是账户归属不同时的 ConfirmDialog。
  return <section className="grid gap-3">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-foreground">个人草稿备份</h3>
        <p className="mt-0.5 text-xs leading-body text-foreground-3">包含此 PR 各版本的个人笔记、问题、反馈和结论。仅在你选择导出时生成本地文件，不上传。</p>
      </div>
      <div className="flex items-center flex-wrap gap-2" style={{gap: 8}}><Button aria-label="导出完整草稿" onClick={() => backup(work, account)} variant="outline" type="button">{<Download aria-hidden="true" focusable="false" strokeWidth={1.5} />}导出完整草稿</Button><Button aria-label="选择备份以预览合并" onClick={() => file.current?.click()} variant="outline" type="button">{<Upload aria-hidden="true" focusable="false" strokeWidth={1.5} />}选择备份以预览合并</Button></div>
      <input ref={file} type="file" hidden accept=".json,application/json" aria-label="导入完整草稿" onChange={event => { const picked = event.target.files?.[0]; event.target.value = ''; if (picked) void pick(picked) }}/>
    </div>
    {error ? <Alert variant="default"><AlertTitle>{error}</AlertTitle></Alert> : null}
    {preview ? <div className="grid gap-2 rounded-sm border border-border-soft p-3">
      <h4 className="text-sm font-semibold text-foreground">备份合并预览 · {preview.conflicts.length} 处差异</h4>
      <p className="text-xs text-foreground-3">导入目标：{account ?? '身份尚未确认'}；备份归属：{accountHint ?? '未知'}。</p>
      <p className="text-xs leading-body text-foreground-3">默认保留当前判断；备份缺少的笔记和问题不会清空当前记录。新增条目会追加。</p>
      <div className="grid gap-1.5">
        {preview.conflicts.map(c => <details key={c.key} className="rounded-sm border border-border-soft">
          <summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-2">{c.label}</summary>
          <div className="grid gap-1.5 border-t border-border-soft p-2.5 text-xs">
            <p className="text-foreground-3">当前内容</p><pre className="overflow-auto rounded-sm bg-soft p-2 font-mono text-[11px] text-foreground-2">{c.current}</pre>
            <p className="text-foreground-3">备份内容</p><pre className="overflow-auto rounded-sm bg-soft p-2 font-mono text-[11px] text-foreground-2">{c.incoming}</pre>
            <label className="inline-flex items-start gap-2 text-sm"><Checkbox checked={choices[c.key] ?? false} onCheckedChange={checked => (checked => setChoices({ ...choices, [c.key]: checked }))(checked === true)}/><span>对此项采用备份内容</span></label>
          </div>
        </details>)}
      </div>
      <div className="flex items-center flex-wrap gap-2" style={{gap: 8}}><Button variant='default' onClick={() => { onMerge(mergeBackup(work, incoming!, choices).work); setIncoming(null) }} type="button">确认合并草稿</Button><Button onClick={() => setIncoming(null)} variant="outline" type="button">取消恢复</Button></div>
    </div> : null}
    <ConfirmDialog open={pending !== null} title="备份归属不同"
      description={pending ? `备份归属 ${pending.accountHint}，将导入当前账户 ${account ?? '未登录'}。继续？` : ''}
      confirmLabel="继续导入" onCancel={() => setPending(null)} onConfirm={confirmPending}/>
  </section>
}

// FeedbackCases：反馈案例导出（私有、仅本地导出）。
// 只列出当前版本中 feedback 非空的问题（有 feedback 字段），勾选后点击“预览将导出的字段”
// 生成 jit-review-feedback-v1 JSON 文本；确认导出再下载 selected-review-feedback.json。
// 导出包含所选问题的紧凑字段（question/source/evidence/feedback/reason），
// 不包含个人笔记、未反馈问题或其他文件内容；不会上传、不成为训练标签、不修改模型。
// 状态：selected 选中问题 id 列表；preview JSON 字符串（变更选择会清空预览，要求重新确认）。
// 渲染说明（不在 JSX 内放注释）：标题/说明、问题多选列表、“预览将导出的字段”按钮、
// 有预览时出现“确认导出所选案例”按钮与只读 Textarea 预览。
export function FeedbackCases({ work, version }: { work: PRWork; version: string }) {
  const [selected, setSelected] = useState<string[]>([]), [preview, setPreview] = useState('')
  const questions = work.rounds[version].questions.filter(q => q.feedback)
  return <section className="grid gap-2 rounded-sm border border-border-soft p-3">
    <h3 className="text-sm font-semibold text-foreground">反馈案例导出</h3>
    <p className="text-xs leading-body text-foreground-3">反馈不会自动上传、公开给管理员、成为训练标签或修改模型。仅导出你选择的问题、位置、反馈与理由；不会附带个人笔记和其他问题。</p>
    <div className="grid gap-1">
      {questions.map(q => <label key={q.id} className="inline-flex items-start gap-2 text-sm"><Checkbox  checked={selected.includes(q.id)} onCheckedChange={checked => (checked => { setPreview(''); setSelected(checked ? [...selected, q.id] : selected.filter(id => id !== q.id)) })(checked === true)}/><span>{q.body.slice(0, 80)}</span></label>)}
    </div>
    <div className="flex items-center flex-wrap gap-2" style={{gap: 8}}><Button disabled={!selected.length} onClick={() => setPreview(JSON.stringify({ format: 'jit-review-feedback-v1', pr: work.rounds[version].source.url, headSha: work.rounds[version].source.headSha, cases: questions.filter(q => selected.includes(q.id)).map(q => ({ question: q.body, source: q.source, evidence: q.evidence, feedback: q.feedback, reason: q.feedbackReason })) }, null, 2))} variant="outline" type="button">预览将导出的字段</Button>{preview ? <Button variant='default' onClick={() => downloadText('selected-review-feedback.json', preview, 'application/json')} type="button">确认导出所选案例</Button> : null}</div>
    {preview ? <Textarea aria-label="反馈导出预览" value={preview} readOnly/> : null}
  </section>
}
