// ───────────────────────────────────────────────────────────────────────────
// 文件职责：PR 个人审查工作单的领域模型、本地持久化、恢复副本、备份合并与意见导出。
// 这是整个 PR 审查草稿的“纯函数/存储层”，不含 React 组件；页面只通过这里读写工作单。
//
// 数据模型：
// - PRWork：一个 PR 的个人工作单。latestSnapshotId 是最新已知远端版本；viewedSnapshotId 是当前
//   正在阅读的固定版本；rounds 按不可变 snapshotId 保存每一轮草稿；revision 是本地乐观锁版本号；
//   savedAt 最近保存时间；remoteState/checkedAt/checkError 记录远端检查状态；interest 是个人关注状态。
// - ReviewRound：某个固定版本的草稿。source 保存去掉 patch 的本地来源快照（localSource 降低体积，
//   真正展示时再向服务端读完整快照）；progress 是每文件阅读状态及其来源版本 originSnapshotId；
//   questions 是问题/建议记录；currentFile/location/reviewView/selectedQuestionId 是阅读位置与视角；
//   scratch 是个人笔记（不导出到对外意见）；conclusion 是已保存的本轮结论；
//   deliveryDraft 是未完成的结论草稿；candidateDecisions 是候选判断；
//   modelId 记录当前轮选择的模型；historyNotice 提示版本迁移/强制推送等历史关系说明。
// - ReviewQuestion：问题记录（question/finding/suggestion），status 只有 open/resolved/deferred/withdrawn；
//   requiresRecheck 表示旧证据涉及代码变化需要人工复核，adoptVersion 永远不会自动把它解决；
//   evidence 每条绑定 snapshotId+path+side+line+blobSha（固定版本证据，不随新版本漂移）；
//   ai 记录 AI 建议来源 requestId/suggestionIndex/model/templateVersion/evidenceUrl。
//
// 存储布局（localStorage）：
// - jit:pr-review:works:v2:<encodeURIComponent(account)>：每个账户独立的工作单 map[key -> PRWork]；
//   workKey(owner, name, number) = `${owner.toLowerCase()}/${name.toLowerCase()}#${number}`；
// - jit:pr-review:recovery:v1:<account>：保存失败时的恢复副本 map[workKey -> PRWork]；
// - jit:pr-review:works:v1：旧版单账户存储，仅由显式“导入旧工作单”入口读取，不自动迁移；
// - jit:pr-review:legacy-import:v1:<account>：旧数据导入回执（记录已导入的旧数据哈希）。
//
// 调用链：
// - PullRequestWork：readWorks/readRecovery 初始化 → commit 调 saveWork/saveRecovery；
//   createWork、openReviewVersion、adoptVersion、setFileState、addCandidateToRound、addAiToRound、
//   question、exportReview、downloadText 等贯穿工作台；WorkPanels QuestionEditor 更新 ReviewQuestion；
//   DeliveryForm / WorkBackup / PersonalWorks 使用 backupText/parseBackupInfo/mergeBackup。
// - prReviewClient.verifyBackupSources 在合并恢复前校验备份里的每个固定来源。
//
// 并发与失败语义：
// - saveWork 采用 revision 乐观锁：读取到的旧 revision 与当前存储不同则抛错，绝不覆盖新内容；
// - saveRecovery/clearRecovery 捕获存储异常（配额等）但不影响主流程，恢复副本是尽力而为；
// - parseBackupInfo 限制 1 MiB，并校验格式、work.key；mergeBackup 以当前内容为准，
//   只追加备份中新增的项，冲突项逐条由 choices 决定是否采用备份值；
// - adoptVersion 仅继承未变化文件/问题的状态，受影响项标记 recheck/requiresRecheck，旧问题和旧版本保留。
// ───────────────────────────────────────────────────────────────────────────
import { parseSnapshot, type PRCandidate, type PRSnapshot } from '@/features/reviews/prReviewClient'

// 阅读状态与展示标签：unread/read/recheck/uncovered；labels 用于列表与导出。
export type FileState = 'unread' | 'read' | 'recheck' | 'uncovered'
export const readStatusLabels: Record<FileState, string> = { unread: '未阅读', read: '已阅读', recheck: '需要复核', uncovered: '暂未覆盖' }
export const remoteStateLabels = { open: '开放中', closed: '已关闭', merged: '已合并' }
export const codeSideLabels = { base: '基准', head: '目标' } as const
export const reviewStatusLabels = { open: '待核对', resolved: '人工标记已解决', deferred: '暂不处理', withdrawn: '已撤回' }
// parsePatchLines 把 GitHub 统一 diff patch 切成逐行结构：
// old/next 分别跟踪基准侧与目标侧当前行号；遇到 @@ -a,b +c,d @@ 块头时重置两侧起始行号
// 并产出 kind='hunk' 行（不参与行号证据）；删除行 '-' 归属于 base 侧并使用 old 行号，
// 新增行 '+' 与上下文行归属于 head 侧并使用 next 行号；空行/块头等不会推进错误侧计数。
// 返回的 side+line 是 anchor/证据行号的基础（base 删除行、head 新增/上下文行）。
export function parsePatchLines(patch: string): { text: string; side: 'base' | 'head'; line: number | null; kind: 'hunk' | 'add' | 'delete' | 'context' }[] {
  let old = 0, next = 0
  const result: ReturnType<typeof parsePatchLines> = []
  for (const text of patch.split('\n')) {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(text)
    if (hunk) { old = Number(hunk[1]); next = Number(hunk[2]); result.push({ text, side: 'head', line: null, kind: 'hunk' }); continue }
    const side = text.startsWith('-') ? 'base' : 'head', line = side === 'base' ? old : next
    result.push({ text, side, line: line > 0 ? line : null, kind: text.startsWith('-') ? 'delete' : text.startsWith('+') ? 'add' : 'context' })
    if (text.startsWith('-')) old++; else if (text.startsWith('+')) next++; else if (text.startsWith(' ')) { old++; next++ }
  }
  return result
}
export interface Evidence { snapshotId: string; path: string; side: 'base' | 'head'; line: number | null; blobSha: string; note: string }
export interface AiQuestionSource {
  requestId: string
  suggestionIndex: number
  model: string
  templateVersion: string
  generatedAt: string
  snapshotId: string
  path: string
  side: 'base' | 'head'
  line: number
  evidenceUrl: string
}
// 问题来源（AI 建议的内部追溯信息，不进对外正文的字段校验仍按结构逐项校验）。
export interface ReviewQuestion {
  id: string; body: string; kind: 'question' | 'finding' | 'suggestion'; source: 'author' | 'change' | 'manual'
  originSnapshotId: string; relatedFiles: string[]; evidence: Evidence[]; status: 'open' | 'resolved' | 'deferred' | 'withdrawn'
  judgment: string; reason: string; requiresRecheck: boolean; feedback: '' | 'helpful' | 'irrelevant' | 'more-evidence'; feedbackReason: string
  candidateKey?: string
  ai?: AiQuestionSource
}
// CandidateDecision 记录用户对规则/模型候选的显式判断（确认/驳回/暂缓）及理由，
// 按 candidateKey 存放在 round.candidateDecisions 中；不直接影响问题状态。
export type CandidateDecision = { status: 'confirmed' | 'rejected' | 'deferred'; reason: string }
// ReviewRound 描述“一个固定版本”的全部本地草稿状态：
// progress 的 originSnapshotId 记录该阅读状态最初来自哪个版本；
// location 是最后查看的 base/head 行；modelId 记录当前轮选用的模型；
// candidateDecisions 与 deliveryDraft 都是可选字段，backward-compatible。
export interface ReviewRound {
  source: PRSnapshot; progress: Record<string, { state: FileState; originSnapshotId: string }>; questions: ReviewQuestion[]
  currentFile: string; scratch: string; conclusion: { kind: Conclusion; note: string; markdown: string; createdAt: string } | null
  reviewView?: 'commits' | 'files'
  location?: { side: 'base' | 'head'; line: number }
  modelId?: string
  historyNotice?: string
  scratchOriginSnapshotId?: string
  selectedQuestionId?: string
  deliveryDraft?: { kind: Conclusion; note: string }
  candidateDecisions?: Record<string, CandidateDecision>
}
export type Conclusion = 'changes' | 'complete' | 'defer'
// PRWork 是一个 PR 的完整个人工作单：
// - latestSnapshotId：最近一次检查/已知的最新快照（stale 提示与 adoptVersion 基准）；
// - viewedSnapshotId：当前正在阅读的固定版本（必须存在于 rounds）；
// - rounds：key 为不可变 snapshotId，历史版本不会被删除；
// - revision/savedAt：本地乐观锁与最近成功保存时间；
// - remoteState/checkedAt/checkError：最近远端检查状态；
// - interest：个人关注状态（只影响“我的审查”分组，不改变远端 PR）。
export interface PRWork {
  key: string; owner: string; name: string; number: number; latestSnapshotId: string; viewedSnapshotId: string
  remoteState: 'open' | 'closed' | 'merged'; checkedAt: string; checkError: string; interest: 'active' | 'paused' | 'ended'
  rounds: Record<string, ReviewRound>; revision: number; savedAt: string
}
export const WORK_KEY = 'jit:pr-review:works:v1'
export const ACCOUNT_KEY_PREFIX = 'jit:pr-review:works:v2:'
export const RECOVERY_KEY_PREFIX = 'jit:pr-review:recovery:v1:'
export const IMPORT_RECEIPT_PREFIX = 'jit:pr-review:legacy-import:v1:'
// accountWorkKey 构造账户级工作单存储键：账户身份必须非空（trim 后），并做 URI 编码避免特殊字符破坏分隔；
// 空账户直接抛错，防止所有未确认身份共用同一个“空账本”并互相覆盖。
export function accountWorkKey(account: string): string {
  const value = account.trim()
  if (!value) throw new Error('账户身份尚未确认，不能读取个人工作单')
  return `${ACCOUNT_KEY_PREFIX}${encodeURIComponent(value)}`
}
// workKey 是工作单在 map 中的标识：owner/name 统一小写（GitHub 大小写不敏感），number 保持数字。
export const workKey = (owner: string, name: string, number: number) => `${owner.toLowerCase()}/${name.toLowerCase()}#${number}`
// copy 用 JSON 序列化做深拷贝，切断嵌套对象/数组的共享引用，
// 保证所有状态更新都是不可变写入（旧 round、旧证据不会被新版本修改污染）。
const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value))
// question 创建一条新的 ReviewQuestion：默认 status='open'、kind='question'、source='manual'，
// id 使用 crypto.randomUUID()；originSnapshotId 记录问题最初产生的固定版本。
export function question(source: PRSnapshot, body = '', origin: ReviewQuestion['source'] = 'manual'): ReviewQuestion {
  return { id: crypto.randomUUID(), body, source: origin, kind: 'question', originSnapshotId: source.snapshotId, relatedFiles: [], evidence: [], status: 'open', judgment: '', reason: '', requiresRecheck: false, feedback: '', feedbackReason: '' }
}

// candidateKey 为一条规则候选生成稳定去重键：side/path/line/ruleId/ruleVersion。
// 相同位置、相同规则与规则版本只对应一条建议草稿；后续同键候选复用既有问题并补充证据。
export function candidateKey(candidate: PRCandidate): string {
  return `${candidate.side}:${candidate.path}:${candidate.line}:${candidate.ruleId}:${candidate.ruleVersion}`
}

// candidateLocationText 生成候选的统一位置描述，写入问题正文与旧数据兼容匹配。
// evidenceKind==='model-line' 标为“模型”，其他标为“规则”。
const candidateLocationText = (candidate: PRCandidate) =>
  `位置：${candidate.path}:${candidate.line}（${candidate.evidenceKind === 'model-line' ? '模型' : '规则'} ${candidate.ruleId}@${candidate.ruleVersion}）`

// candidateQuestion 把一条规则/模型候选转换为 ReviewQuestion 草稿：
// - 先确认候选所在文件属于当前快照（不属于则抛错，避免悬空引用）；
// - 正文按 标题/位置/理由/证据/人工确认项/示例 拼接，便于导出与复查；
// - kind 固定 suggestion、source 为 manual（人工决定是否保留），candidateKey 用于去重；
// - evidence 绑定快照、路径、侧别、行号与文件 blobSha，附候选原始 evidence 文本。
export function candidateQuestion(source: PRSnapshot, candidate: PRCandidate): ReviewQuestion {
  const file = source.files.find(item => item.path === candidate.path)
  if (!file) throw new Error('可疑行所在文件不属于此审查版本')
  const suggestion = candidate.suggestion
  const parts = [
    suggestion?.title ?? (candidate.evidenceKind === 'model-line' ? candidate.message : `处理候选 ${candidate.ruleId}`),
    candidateLocationText(candidate),
    suggestion?.rationale ?? (candidate.evidenceKind === 'model-line' ? '' : candidate.message),
    candidate.evidence ? `证据：${candidate.evidence}` : '',
    suggestion?.manualChecks.length ? `人工确认：${suggestion.manualChecks.join('；')}` : '',
    suggestion?.example ? `示例（不自动应用）：\n${suggestion.example.before}\n→\n${suggestion.example.after}` : '',
  ].filter(Boolean)
  const created = question(source, parts.join('\n\n'), 'manual')
  created.kind = 'suggestion'
  created.relatedFiles = [candidate.path]
  created.candidateKey = candidateKey(candidate)
  created.evidence = [{ snapshotId: source.snapshotId, path: candidate.path, side: candidate.side,
    line: candidate.line, blobSha: file.blobSha, note: candidate.evidence }]
  return created
}

// githubLineUrl 构造 GitHub 固定版本代码行链接：path 逐段 encodeURIComponent（保留斜杠），
// repository 用于 fork PR 时选择 baseRepository 或 headRepository，sha 为该侧固定 sha。
export function githubLineUrl(repository: string, headSha: string, path: string, line: number): string {
  const encoded = path.split('/').map(encodeURIComponent).join('/')
  return `https://github.com/${repository}/blob/${headSha}/${encoded}#L${line}`
}

// aiSuggestionQuestion 把 AI 修复建议转换为问题草稿：
// - 正文标记“AI 生成 · DeepSeek · model · 未验证”，附问题/建议/可选 patch/证据 URL/请求 ID 与模板版本；
// - evidence 的 blobSha 仅 head 侧填写（base 侧没有该文件 head blob 语义，留空），note 标记未验证；
// - ai 字段保存来源定位（requestId+suggestionIndex 用于去重，snapshotId/path/side/line/evidenceUrl）；
// - repository/sha 按 side 取 base/head 对应仓库与提交（fork 场景下 base 读上游、head 读 fork）。
export function aiSuggestionQuestion(source: PRSnapshot, file: PRSnapshot['files'][number],
  suggestion: { line: number; problem: string; suggestion: string; patch: string | null; risk: string },
  request: { requestId: string; model: string; templateVersion: string; completedAt: string | null;
    side: 'base' | 'head'; baseSha: string; headSha: string },
  suggestionIndex: number): ReviewQuestion {
  const sha = request.side === 'base' ? request.baseSha : request.headSha
  const repository = request.side === 'base'
    ? source.baseRepository
    : source.headRepository ?? source.baseRepository
  const evidenceUrl = githubLineUrl(repository, sha, file.path, suggestion.line)
  const body = [
    `AI 生成 · DeepSeek · ${request.model} · 未验证`,
    `问题：${suggestion.problem}`,
    `建议：${suggestion.suggestion}`,
    suggestion.patch ? `可选补丁：\n${suggestion.patch}` : '',
    `证据：${evidenceUrl}`,
    `请求：${request.requestId} · ${request.templateVersion}`,
  ].filter(Boolean).join('\n\n')
  const created = question(source, body, 'manual')
  created.kind = 'suggestion'
  created.relatedFiles = [file.path]
  created.evidence = [{
    snapshotId: source.snapshotId, path: file.path, side: request.side, line: suggestion.line,
    blobSha: request.side === 'head' ? file.blobSha : '',
    note: `AI 生成 · ${request.model} · 未验证`,
  }]
  created.ai = {
    requestId: request.requestId, suggestionIndex, model: request.model,
    templateVersion: request.templateVersion,
    generatedAt: request.completedAt ?? new Date().toISOString(),
    snapshotId: source.snapshotId, path: file.path, side: request.side,
    line: suggestion.line, evidenceUrl,
  }
  return created
}

// addAiToRound 将 AI 建议问题加入当前轮次：
// 先按 ai.requestId + suggestionIndex 查找已有问题；若同一建议已加入过，只切换选中项和定位，
// 不重复新增；否则追加新问题并同步 currentFile/location。返回新的 round（不可变更新）。
export function addAiToRound(round: ReviewRound, created: ReviewQuestion): ReviewRound {
  const previous = round.questions.find(item => item.ai?.requestId === created.ai?.requestId
    && item.ai?.suggestionIndex === created.ai?.suggestionIndex)
  if (previous) {
    return { ...round, selectedQuestionId: previous.id, currentFile: created.relatedFiles[0] ?? round.currentFile,
      location: created.evidence[0] ? { side: created.evidence[0].side, line: created.evidence[0].line ?? 1 } : round.location }
  }
  return { ...round, questions: [...round.questions, created], selectedQuestionId: created.id,
    currentFile: created.relatedFiles[0] ?? round.currentFile,
    location: created.evidence[0] ? { side: created.evidence[0].side, line: created.evidence[0].line ?? 1 } : round.location }
}

// addCandidateToRound 将规则/模型候选加入轮次（带去重与证据补全）：
// - 生成标准问题 created；查找同版本同候选键的既有问题；
//   也兼容旧数据：没有 candidateKey 的 suggestion 且正文位置行相同（且候选在 head 侧）视为同一问题；
// - 对既有问题只补充 candidateKey 和尚未存在的证据锚点（相同 snapshotId/path/side/line 不重复追加）；
// - 不覆盖人工已经编辑过的正文/理由/状态——候选只是建议，决策权在用户；
// - 最终返回的 round 选中对应问题并定位到候选行。
export function addCandidateToRound(round: ReviewRound, candidate: PRCandidate): ReviewRound {
  const created = candidateQuestion(round.source, candidate)
  const previous = round.questions.find(item => item.kind === 'suggestion' && item.originSnapshotId === round.source.snapshotId
    && (item.candidateKey === created.candidateKey || !item.candidateKey && candidate.side === 'head'
      && item.body.split('\n').includes(candidateLocationText(candidate))))
  const evidence = created.evidence[0]
  const questions = previous ? round.questions.map(item => {
    if (item.id !== previous.id) return item
    const anchored = item.evidence.some(anchor => anchor.path === evidence.path && anchor.side === evidence.side
      && anchor.line === evidence.line && anchor.snapshotId === evidence.snapshotId)
    return { ...item, candidateKey: created.candidateKey, evidence: anchored ? item.evidence : [...item.evidence, evidence] }
  }) : [...round.questions, created]
  return { ...round, questions, selectedQuestionId: previous?.id ?? created.id, currentFile: candidate.path,
    location: { side: candidate.side, line: candidate.line } }
}

// localSource 生成本地保存用的来源副本：去掉每个文件的 patch 并标记 patchComplete=false，
// 以减少 localStorage 体积；浏览器需要显示代码时再用 snapshotId 从服务端读取完整 patch/源码。
function localSource(source: PRSnapshot): PRSnapshot { return { ...source, files: source.files.map(file => ({ ...file, patch: null, patchComplete: false })) } }
// round 初始化一个固定版本的默认轮次：
// - source 为 localSource 本地快照；
// - progress 给每个文件初始化 unread，并记住 originSnapshotId=当前版本；
// - 默认问题包含一条“作者说明目标”（如有 body）和一条实现/测试一致性检查；
// - currentFile 指向第一个文件；scratch 空；conclusion 空；candidateDecisions 空对象。
function round(source: PRSnapshot): ReviewRound {
  const questions = [question(source, `这次改动在实现和相关测试中是否保持一致？（${source.files.length} 个已加载文件，请补充具体核对目标）`, 'change')]
  if (source.body.trim()) questions.unshift(question(source, `核对作者说明中的目标：${source.body.slice(0, 500)}`, 'author'))
  return { source: localSource(source), progress: Object.fromEntries(source.files.map(file => [file.path, { state: 'unread', originSnapshotId: source.snapshotId }])), currentFile: source.files[0]?.path ?? '', scratch: '', questions, conclusion: null, candidateDecisions: {} }
}
// createWork 为某个 PR 创建初始工作单：
// latestSnapshotId 与 viewedSnapshotId 都是第一个快照；rounds 仅含该快照的初始 round；
// revision=0（首次 saveWork 会变成 1）；savedAt='' 表示尚未保存。
export function createWork(source: PRSnapshot): PRWork {
  return { key: workKey(source.owner, source.name, source.number), owner: source.owner, name: source.name, number: source.number, latestSnapshotId: source.snapshotId, viewedSnapshotId: source.snapshotId,
    remoteState: source.remoteState, checkedAt: source.capturedAt, checkError: '', interest: 'active', rounds: { [source.snapshotId]: round(source) }, revision: 0, savedAt: '' }
}

// openReviewVersion 在“打开某个固定版本”时确保该版本 round 存在并设 viewedSnapshotId：
// - 没有工作单：createWork；
// - 已存在该版本 round：只切换 viewedSnapshotId（不改 latestSnapshotId）；
// - 不存在：source.capturedAt 不早于当前 latest 时用 adoptVersion 合并成新最新轮次
//   （继承旧问题并标记复核），否则作为历史复盘轮次追加 round（latestSnapshotId 保持不动）。
export function openReviewVersion(work: PRWork | undefined, source: PRSnapshot): PRWork {
  if (!work) return createWork(source)
  if (work.rounds[source.snapshotId]) return { ...work, viewedSnapshotId: source.snapshotId }
  const latest = work.rounds[work.latestSnapshotId].source
  const next = Date.parse(source.capturedAt) >= Date.parse(latest.capturedAt) ? adoptVersion(work, source)
    : { ...work, rounds: { ...work.rounds, [source.snapshotId]: round(source) } }
  return { ...next, viewedSnapshotId: source.snapshotId }
}
// adoptVersion 是“发现新固定版本”时的合并核心，保证旧审查记录不丢、不被自动解决：
// 1. key 必须一致（防止把其他 PR 的快照合进本工作单）；若该 snapshotId 已有轮次则原样返回（幂等）；
// 2. 深拷贝 work 后基于旧 latest 版本生成 fresh round：继承 modelId/selectedQuestionId/scratch，
//    若旧版本有 scratch 则记录 scratchOriginSnapshotId 提示笔记来源版本；
// 3. 根据 baseSha 是否变化、previousSnapshotId 关系与 historyRelation(diverged/behind/unknown) 写入
//    historyNotice，提示基准变化/历史未知/强制推送/分叉回退等，避免把旧结论误当适用新代码；
// 4. 逐文件比较 progress：只有文件路径、blobSha、status 都未变且 base 未变才沿用旧阅读状态；
//    旧版本标记为 read/recheck 的文件若变化（或 base 变化/重命名）则在新轮次标为 recheck；
// 5. 逐个旧问题复制：保留原 id/状态/正文/证据，仅计算 requiresRecheck：
//    - 旧问题本来就 requiresRecheck；
//    - baseSha 变化；
//    - 问题没有 relatedFiles 也没有 evidence（无锚点无法判断受影响，需人工复核）；
//    - relatedFiles 中任一文件在旧/新版本缺失或 blobSha 变化；
//    - evidence 中任一锚点路径在新版本缺失或 blobSha 变化；
//    注意：不会自动把旧问题改为 resolved；除 requiresRecheck 外，原状态/判断/理由全部保留；
// 6. 新轮次写入 rounds[source.snapshotId]，latestSnapshotId 前移到新 snapshotId。
export function adoptVersion(work: PRWork, source: PRSnapshot): PRWork {
  if (work.key !== workKey(source.owner, source.name, source.number)) throw new Error('工作单来源不一致')
  if (work.rounds[source.snapshotId]) return work
  const next = copy(work), previous = work.rounds[work.latestSnapshotId], fresh = round(source)
  fresh.modelId = previous.modelId
  fresh.selectedQuestionId = previous.selectedQuestionId
  fresh.scratch = previous.scratch
  if (previous.scratch) fresh.scratchOriginSnapshotId = previous.scratchOriginSnapshotId ?? previous.source.snapshotId
  const baseChanged = previous.source.baseSha !== source.baseSha
  fresh.historyNotice = baseChanged ? 'PR 基准版本已变化，可能来自目标分支更新或历史改写；所有先前已读文件需要重新核对。'
    : source.previousSnapshotId !== previous.source.snapshotId || source.historyRelation === 'unknown' ? '两轮提交的继承关系尚未确认；可能存在强制推送。旧意见继续绑定原版本，不自动迁移或解决。'
      : source.historyRelation === 'diverged' || source.historyRelation === 'behind' ? '远端提交历史已分叉或回退，可能存在强制推送。请重新核对关联代码；旧版本和旧意见保留。'
        : '作者提交了新的代码版本；按文件内容核对变化，旧判断保留，未变化文件标明原阅读出处。'
  for (const file of source.files) {
    const old = previous.source.files.find(item => item.path === file.path || item.path === file.previousPath
      || item.status === 'renamed' && file.status === 'renamed' && item.previousPath && item.previousPath === file.previousPath)
    const oldProgress = previous.progress[old?.path ?? file.path]
    if (oldProgress && old && old.path === file.path && old.blobSha === file.blobSha && old.status === file.status && !baseChanged) fresh.progress[file.path] = copy(oldProgress)
    else if (oldProgress?.state === 'read' || oldProgress?.state === 'recheck') fresh.progress[file.path].state = 'recheck'
  }
  fresh.questions = previous.questions.map(item => ({ ...copy(item), requiresRecheck: item.requiresRecheck || baseChanged || !item.relatedFiles.length && !item.evidence.length || item.relatedFiles.some(path => {
    const old = previous.source.files.find(file => file.path === path), latest = source.files.find(file => file.path === path)
    return !old || !latest || old.blobSha !== latest.blobSha
  }) || item.evidence.some(anchor => {
    const file = source.files.find(file => file.path === anchor.path)
    return !file || file.blobSha !== anchor.blobSha
  }) }))
  next.rounds[source.snapshotId] = fresh
  next.latestSnapshotId = source.snapshotId
  return next
}
// setFileState 更新某个固定版本中文件的阅读状态：
// 校验该文件属于该版本；state==='read' 时要求 readable=true（文件内容未完整加载不能标已阅读）；
// 深拷贝 work 后写入 progress[path] = { state, originSnapshotId: version } 并返回新 work。
export function setFileState(work: PRWork, version: string, path: string, state: FileState, readable: boolean): PRWork {
  if (!work.rounds[version]?.source.files.some(file => file.path === path) || state === 'read' && !readable) throw new Error('文件未完整读取，不能标为已阅读')
  const result = copy(work)
  result.rounds[version].progress[path] = { state, originSnapshotId: version }
  return result
}
// validWork 是本地工作单/备份的严格结构校验器（readWorks、parseBackupInfo、parseWork 都经过它）：
// - 校验 key 与 owner/name/number 相符、revision 非负整数、interest/remoteState/latestSnapshotId/viewedSnapshotId 合法；
// - 每个 round 的 source 重新走 parseSnapshot 校验（防止本地被手改成非法/跨版本快照），版本键必须等于 source.snapshotId；
// - 校验 questions 的结构、id 唯一、kind/source/status/feedback 等枚举、relatedFiles/evidence 形状与 AI 来源字段；
// - 校验 progress 的文件存在/状态合法、conclusion/deliveryDraft/candidateDecisions 结构；
// - 对旧数据缺失 scratch 做兼容（补 ''），其他非法结构直接抛错，不返回半截工作单。
function validWork(raw: unknown): PRWork {
  const work = raw as PRWork
  if (!work || typeof work !== 'object' || work.key !== workKey(work.owner, work.name, work.number) || !Number.isInteger(work.revision) || work.revision < 0 || !['active', 'paused', 'ended'].includes(work.interest) || !work.rounds?.[work.latestSnapshotId] || !work.rounds[work.viewedSnapshotId]) throw new Error('工作单备份格式无效')
  for (const [id, item] of Object.entries(work.rounds)) {
    const source = parseSnapshot(item.source)
    if (item.modelId !== undefined && typeof item.modelId !== 'string') throw new Error('模型选择格式无效')
    if (item.scratch === undefined) item.scratch = ''
    if (item.selectedQuestionId !== undefined && typeof item.selectedQuestionId !== 'string' || item.historyNotice !== undefined && typeof item.historyNotice !== 'string'
      || item.scratchOriginSnapshotId !== undefined && typeof item.scratchOriginSnapshotId !== 'string'
      || item.reviewView !== undefined && !['commits', 'files'].includes(item.reviewView)
      || item.location && (!['base', 'head'].includes(item.location.side) || !Number.isInteger(item.location.line) || item.location.line < 1)) throw new Error('工作单位置或版本说明无效')
    if (id !== source.snapshotId || workKey(source.owner, source.name, source.number) !== work.key || typeof item.scratch !== 'string' || !Array.isArray(item.questions) || item.questions.length > 500) throw new Error('工作单版本或记录无效')
    const ids = new Set<string>()
    for (const q of item.questions) {
      if (!q.id || ids.has(q.id) || typeof q.body !== 'string' || typeof q.reason !== 'string' || typeof q.judgment !== 'string' || typeof q.feedbackReason !== 'string' || typeof q.requiresRecheck !== 'boolean' || !['question', 'finding', 'suggestion'].includes(q.kind) || !['author', 'change', 'manual'].includes(q.source) || !['open', 'resolved', 'deferred', 'withdrawn'].includes(q.status) || !['', 'helpful', 'irrelevant', 'more-evidence'].includes(q.feedback) || !Array.isArray(q.relatedFiles) || !q.relatedFiles.every(p => typeof p === 'string') || !Array.isArray(q.evidence) || q.candidateKey !== undefined && typeof q.candidateKey !== 'string') throw new Error('审查问题格式无效')
      ids.add(q.id)
      if (q.ai !== undefined) {
        if (!q.ai || typeof q.ai.requestId !== 'string' || typeof q.ai.model !== 'string'
          || typeof q.ai.templateVersion !== 'string' || typeof q.ai.generatedAt !== 'string'
          || typeof q.ai.snapshotId !== 'string' || typeof q.ai.path !== 'string'
          || !['base', 'head'].includes(q.ai.side)
          || typeof q.ai.evidenceUrl !== 'string' || !Number.isInteger(q.ai.line) || q.ai.line < 1
          || !Number.isInteger(q.ai.suggestionIndex) || q.ai.suggestionIndex < 0) throw new Error('AI 建议来源格式无效')
      }
      for (const e of q.evidence) if (typeof e.snapshotId !== 'string' || typeof e.path !== 'string' || !['base', 'head'].includes(e.side) || e.line !== null && (!Number.isInteger(e.line) || e.line < 1) || typeof e.note !== 'string' || typeof e.blobSha !== 'string') throw new Error('证据位置无效')
    }
    for (const [path, progress] of Object.entries(item.progress)) if (!source.files.some(f => f.path === path) || !['read', 'recheck', 'unread', 'uncovered'].includes(progress.state) || typeof progress.originSnapshotId !== 'string') throw new Error('阅读进度无效')
    if (item.conclusion && (typeof item.conclusion.markdown !== 'string' || typeof item.conclusion.note !== 'string' || !['changes', 'complete', 'defer'].includes(item.conclusion.kind))) throw new Error('结论格式无效')
    if (item.deliveryDraft && (typeof item.deliveryDraft.note !== 'string' || !['changes', 'complete', 'defer'].includes(item.deliveryDraft.kind))) throw new Error('结论草稿格式无效')
    if (item.candidateDecisions !== undefined) {
      if (!item.candidateDecisions || typeof item.candidateDecisions !== 'object' || Array.isArray(item.candidateDecisions)) throw new Error('候选判断格式无效')
      for (const decision of Object.values(item.candidateDecisions)) {
        if (!decision || !['confirmed', 'rejected', 'deferred'].includes(decision.status) || typeof decision.reason !== 'string') throw new Error('候选判断格式无效')
      }
    }
  }
  return work
}
// readKey 读取并校验某个 localStorage 键下的 { workKey: PRWork } map：
// 顶层必须是普通对象（null/数组视为损坏并抛明确中文错误），逐项经过 validWork；
// JSON.parse 的语法错误会向上传播（由调用方 message() 呈现）。
function readKey(key: string): PRWork[] {
  const raw = JSON.parse(localStorage.getItem(key) ?? '{}')
  if (!raw || Array.isArray(raw) || typeof raw !== 'object') throw new Error('个人工作单存储不可读，请先导出或恢复备份')
  return Object.values(raw).map(validWork)
}
// readWorks 读取指定账户命名空间下的所有工作单（账户隔离的核心入口）。
export function readWorks(account: string): PRWork[] {
  return readKey(accountWorkKey(account))
}
// parseWork 供 reviewSync.ts 校验服务端返回的工作单。
export function parseWork(raw: unknown): PRWork { return validWork(raw) }
// replaceLocalWork 用服务端同步下来的工作单替换本地同 key 记录（不增加 revision——revision 由服务端决定），
// 写回 localStorage 后派发 jit:pr-work-changed 且 source='server' 事件：
// PullRequestWork 监听该事件刷新当前打开的工作单；useReviewSync 则忽略 source='server' 避免再次入队。
export function replaceLocalWork(account: string, work: PRWork): PRWork {
  const key = accountWorkKey(account)
  const works = readKey(key)
  const next = { ...work }
  localStorage.setItem(key, JSON.stringify(Object.fromEntries([...works.filter(item => item.key !== next.key), next].map(item => [item.key, item]))))
  window.dispatchEvent(new CustomEvent('jit:pr-work-changed', { detail: { account, workKey: next.key, source: 'server' } }))
  return next
}
// saveWork 是页面编辑保存的唯一写入函数（带乐观锁）：
// 1. 读取当前账户下的全部工作单，若已存在同 key 且 revision 与传入值不同，说明其他页面/标签页已保存更新版本，
//    立即抛错拒绝覆盖；
// 2. 通过检查后把 revision+1、更新 savedAt，写回整个 map；
// 3. 保存成功会清除该 PR 的 recovery 副本，并派发 jit:pr-work-changed（无 source 字段=本地保存事件），
//    ReviewSyncNotice 监听后入队 outbox 做服务端同步。
export function saveWork(account: string, work: PRWork): PRWork {
  const key = accountWorkKey(account)
  const works = readKey(key), old = works.find(item => item.key === work.key)
  if (old && old.revision !== work.revision) throw new Error('其他页面已保存较新工作单，请导出当前草稿后通过备份合并，未覆盖任何记录')
  const next = { ...work, revision: work.revision + 1, savedAt: new Date().toISOString() }
  localStorage.setItem(key, JSON.stringify(Object.fromEntries([...works.filter(item => item.key !== work.key), next].map(item => [item.key, item]))))
  clearRecovery(account, work.key)
  window.dispatchEvent(new CustomEvent('jit:pr-work-changed', { detail: { account, workKey: work.key } }))
  return next
}

// ── 旧版单账户工作单（v1）兼容读取 ──
// 旧存储键 jit:pr-review:works:v1 不会被自动迁移/归属到某个账户；
// 只有用户显式导入时才由 PersonalWorks 调用 readLegacyWorks。
// hasLegacyWorks 只判断旧数据是否存在；legacyWorksHash 为旧数据生成轻量指纹（长度+哈希），
// 与 import receipt 对比避免重复提示导入。
export function hasLegacyWorks(): boolean {
  try {
    const raw = JSON.parse(localStorage.getItem(WORK_KEY) ?? '{}')
    return Boolean(raw && typeof raw === 'object' && !Array.isArray(raw) && Object.keys(raw).length)
  } catch { return false }
}
export function readLegacyWorks(): PRWork[] {
  return readKey(WORK_KEY)
}
export function legacyWorksHash(): string {
  const raw = localStorage.getItem(WORK_KEY) ?? ''
  let hash = 0
  for (let index = 0; index < raw.length; index++) hash = ((hash << 5) - hash + raw.charCodeAt(index)) | 0
  return `${raw.length}:${hash >>> 0}`
}
// legacyImportReceipt 读取某账户的旧数据导入回执；markLegacyImported 在成功导入后记录当前旧数据指纹。
export function legacyImportReceipt(account: string): string | null {
  return localStorage.getItem(`${IMPORT_RECEIPT_PREFIX}${encodeURIComponent(account.trim())}`)
}
export function markLegacyImported(account: string, hash: string): void {
  localStorage.setItem(`${IMPORT_RECEIPT_PREFIX}${encodeURIComponent(account.trim())}`, hash)
}

// ── 保存失败的恢复副本（best effort） ──
// saveRecovery 在 saveWork 失败/不可写时尽量把最新内存工作单写入 recovery 存储键；
// 若 localStorage 配额不足或解析损坏，直接吞掉异常，不覆盖已有恢复内容也不影响页面继续编辑。
// readRecovery 读取并校验某账户某 PR 的恢复副本，损坏/不存在返回 null；
// clearRecovery 只删除指定 PR 的恢复副本，map 为空时删除整个 key。
export function saveRecovery(account: string, work: PRWork): void {
  if (!account.trim()) return
  const key = `${RECOVERY_KEY_PREFIX}${encodeURIComponent(account.trim())}`
  try {
    const raw = JSON.parse(localStorage.getItem(key) ?? '{}')
    const current = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {}
    localStorage.setItem(key, JSON.stringify({ ...current, [work.key]: work }))
  } catch { /* 配额或损坏时不覆盖已有恢复内容 */ }
}
export function readRecovery(account: string, workKeyValue: string): PRWork | null {
  try {
    const raw = JSON.parse(localStorage.getItem(`${RECOVERY_KEY_PREFIX}${encodeURIComponent(account.trim())}`) ?? '{}')
    const value = raw?.[workKeyValue]
    return value ? validWork(value) : null
  } catch { return null }
}
export function clearRecovery(account: string, workKeyValue: string): void {
  if (!account.trim()) return
  const key = `${RECOVERY_KEY_PREFIX}${encodeURIComponent(account.trim())}`
  try {
    const raw = JSON.parse(localStorage.getItem(key) ?? '{}')
    if (!raw || typeof raw !== 'object') return
    delete raw[workKeyValue]
    if (Object.keys(raw).length) localStorage.setItem(key, JSON.stringify(raw))
    else localStorage.removeItem(key)
  } catch { /* 恢复副本清理失败不影响已保存工作 */ }
}

// backupText 生成下载的完整草稿备份 JSON（format jit-pr-review-v2）：
// 包含 accountHint（导出时的账户，null 表示未确认身份）与整个 work（所有版本轮次、笔记、问题、结论）。
export function backupText(work: PRWork, account: string | null): string {
  return JSON.stringify({ format: 'jit-pr-review-v2', accountHint: account ?? null, work }, null, 2)
}
// parseBackupInfo 解析并校验导入的备份文本：
// - 限制原始文本 UTF-8 字节数 <= 1 MiB（先于 JSON.parse 防止超大输入）；
// - format 只接受 v1/v2；work 走 validWork 严格校验；
// - 若传入 key（当前 PR 的 workKey），要求备份 work.key 完全一致，防止导入别的 PR 的备份覆盖/混入；
// - v2 才读取 accountHint，v1 返回 null（UI 据此判断是否提示归属不同）。
export function parseBackupInfo(text: string, key?: string): { work: PRWork; accountHint: string | null } {
  if (new Blob([text]).size > 1024 * 1024) throw new Error('备份不能超过 1 MiB')
  const parsed = JSON.parse(text)
  if (!['jit-pr-review-v1', 'jit-pr-review-v2'].includes(parsed.format)) throw new Error('不支持的工作单备份格式')
  const work = validWork(parsed.work)
  if (key && work.key !== key) throw new Error('备份不属于当前 PR')
  const accountHint = parsed.format === 'jit-pr-review-v2' && typeof parsed.accountHint === 'string'
    ? parsed.accountHint : null
  return { work, accountHint }
}
// parseBackup 是仅返回 work 的便捷包装。
export function parseBackup(text: string, key?: string): PRWork {
  return parseBackupInfo(text, key).work
}
// MergeConflict 描述合并预览中的一处差异及当前/备份两边的序列化文本。
export interface MergeConflict { key: string; label: string; current: string; incoming: string }
// mergeBackup 把备份工作单合并进当前工作单，遵循“当前优先、只增不删、冲突显式选择”：
// 1. 两边 key 必须一致；结果基于深拷贝的 current；
// 2. 逐个备份 round id：
//    - 当前没有该 round：整轮追加（例如备份包含当前缺失的历史版本）；
//    - 当前已有该 round：要求 baseSha/headSha 相同，否则抛来源冲突拒绝合并（防止同 id 不同代码）；
//      然后对比 scratch(个人笔记)/conclusion(本轮结论)/deliveryDraft(未完成结论草稿)：
//      · 备份为空或与当前相同：跳过（不会清空当前笔记/结论）；
//      · 当前为空且备份非空：直接采用备份值（无冲突）；
//      · 两边都非空且不同：记录 MergeConflict，默认保留当前，只有 choices[key] 为真才采用备份；
//    - questions：按 id 匹配；新增问题追加；同 id 内容不同记录冲突，由 choices 决定是否覆盖；
//    - progress：按文件路径匹配；新增进度追加；不同记录冲突，由 choices 决定是否覆盖。
// 3. 不修改 current 的头部元数据（latestSnapshotId/viewedSnapshotId/revision 等），只合并 rounds 内容。
export function mergeBackup(current: PRWork, incoming: PRWork, choices: Record<string, boolean>): { work: PRWork; conflicts: MergeConflict[] } {
  if (current.key !== incoming.key) throw new Error('备份来源不一致')
  const result = copy(current), conflicts: MergeConflict[] = []
  for (const [id, imported] of Object.entries(incoming.rounds)) {
    const old = result.rounds[id]
    if (!old) { result.rounds[id] = copy(imported); continue }
    if (old.source.baseSha !== imported.source.baseSha || old.source.headSha !== imported.source.headSha) throw new Error('同一版本的来源冲突，拒绝合并')
    for (const field of ['scratch', 'conclusion', 'deliveryDraft'] as const) {
      if (!imported[field] || JSON.stringify(old[field]) === JSON.stringify(imported[field])) continue
      const key = `${id}:${field}`
      if (old[field]) conflicts.push({ key, label: field === 'scratch' ? '个人笔记' : field === 'conclusion' ? '本轮结论' : '未完成的结论草稿', current: JSON.stringify(old[field]), incoming: JSON.stringify(imported[field]) })
      if (!old[field] || choices[key]) {
        if (field === 'scratch') old.scratch = imported.scratch
        else if (field === 'conclusion') old.conclusion = copy(imported.conclusion)
        else old.deliveryDraft = copy(imported.deliveryDraft)
      }
    }
    for (const q of imported.questions) {
      const index = old.questions.findIndex(item => item.id === q.id)
      if (index < 0) old.questions.push(copy(q))
      else if (JSON.stringify(old.questions[index]) !== JSON.stringify(q)) {
        const key = `${id}:question:${q.id}`
        conflicts.push({ key, label: q.body.slice(0, 50) || '审查问题', current: JSON.stringify(old.questions[index]), incoming: JSON.stringify(q) })
        if (choices[key]) old.questions[index] = copy(q)
      }
    }
    for (const [path, p] of Object.entries(imported.progress)) {
      const previous = old.progress[path]
      if (!previous) old.progress[path] = copy(p)
      else if (JSON.stringify(previous) !== JSON.stringify(p)) {
        const key = `${id}:progress:${path}`
        conflicts.push({ key, label: `阅读进度 ${path}`, current: JSON.stringify(previous), incoming: JSON.stringify(p) })
        if (choices[key]) old.progress[path] = copy(p)
      }
    }
  }
  return { work: result, conflicts }
}
export const conclusionLabels: Record<Conclusion, string> = { changes: '建议修改', complete: '本轮审查完成', defer: '暂缓审查' }
// evidenceURL 为一条 Evidence 生成 GitHub 固定版本链接：
// - side base 用 baseRepository + baseSha；side head 用 headRepository（为空回退 baseRepository）+ headSha；
// - base 侧文件路径优先使用当前快照记录的 previousPath（重命名前路径），否则用原 path；
// - path 逐段编码保留斜杠；有行号追加 #L<行>；用于问题证据“核对原代码”与导出 Markdown。
export function evidenceURL(source: PRSnapshot, e: Evidence): string {
  const repository = e.side === 'base' ? source.baseRepository : source.headRepository
  const ref = e.side === 'base' ? source.baseSha : source.headSha
  const path = e.side === 'base' ? source.files.find(f => f.path === e.path)?.previousPath ?? e.path : e.path
  return `https://github.com/${repository ?? source.baseRepository}/blob/${ref}/${path.split('/').map(encodeURIComponent).join('/')}${e.line ? '#L' + e.line : ''}`
}
// exportReview 生成对外“审查意见” Markdown（用于预览与保存 conclusion）：
// 只导出当前固定版本 version 的内容，包含：
// - 结论标题、PR 链接、基准/目标固定 sha、所属固定版本与最近检查时间，并明确“尚未发送到 GitHub、
//   个人完成状态不代表远端批准或合并”；
// - 本轮说明 note；
// - 已阅读范围（state==='read' 的文件及数量 / totalFiles，注意 totalFiles 是快照总文件数）；
// - 尚未覆盖范围（非 read 的已加载文件 + 状态标签，以及 filesComplete=false 时尚未加载的文件数）；
// - 人工记录与待核对问题：跳过 withdrawn 撤回记录，按 kind 输出不同类型标题、状态、正文、人工判断、
//   处理理由、requiresRecheck 提示；每条证据输出 GitHub 链接与证据说明 note。
// 注意个人笔记 scratch 与反馈 feedback 不会进入对外意见。
export function exportReview(work: PRWork, version: string, kind: Conclusion, note: string): string {
  const item = work.rounds[version], s = item.source, read = s.files.filter(f => item.progress[f.path]?.state === 'read'), unreviewed = s.files.filter(f => item.progress[f.path]?.state !== 'read')
  return [`# ${conclusionLabels[kind]}：${s.title}`, `PR：${s.url}`, `基准版本：${s.baseSha}\n目标版本：${s.headSha}`, `意见属于此固定版本；最近检查：${work.checkedAt}。尚未发送到 GitHub，个人完成状态不代表远端批准或合并。`,
    `## 本轮说明\n${note || '未补充'}`, `## 已阅读范围（${read.length}/${s.totalFiles}）\n${read.map(f => '- ' + f.path).join('\n') || '无'}`, `## 尚未覆盖\n${unreviewed.map(f => '- ' + f.path + ' · ' + readStatusLabels[item.progress[f.path]?.state ?? 'unread']).join('\n') || '无已加载文件待阅读'}${!s.filesComplete ? '\n- 尚有 ' + (s.totalFiles - s.files.length) + ' 个文件未加载' : ''}`,
    '## 人工记录与待核对问题', ...item.questions.filter(q => q.status !== 'withdrawn').map(q => `### ${q.kind === 'finding' ? '人工确认的问题' : q.kind === 'suggestion' ? '一般建议' : '待确认问题'} · ${reviewStatusLabels[q.status]}\n${q.body}\n人工判断：${q.judgment || '待核对'}\n处理理由：${q.reason || '未补充'}${q.requiresRecheck ? '\n旧证据涉及的代码变化，仍需复核。' : ''}\n${q.evidence.map(e => `- [${e.path}${e.line ? ':' + e.line : ''}](${evidenceURL(work.rounds[e.snapshotId]?.source ?? s, e)}) · ${e.note}`).join('\n')}`)].join('\n\n')
}
// downloadText 在浏览器内生成 Blob 下载：创建临时 a[download] 点击后移除，
// 延时 1 秒释放 object URL；type 会附加 charset=utf-8（中文内容不乱码）。
export function downloadText(name: string, text: string, type = 'text/plain') {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` })), link = document.createElement('a')
  link.href = url; link.download = name; document.body.append(link); link.click(); link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
