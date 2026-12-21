// ───────────────────────────────────────────────────────────────────────────
// 文件职责：PR 审查的客户端请求与响应契约解析层。
// 这里集中定义 PR 快照/文件/候选/修复建议等 DTO，并把所有后端 JSON 先校验再交给 UI 使用；
// 任何字段缺失或来源不一致都通过 contractFailed 抛 ContractError，绝不把半截数据当成有效结果。
//
// 调用链：
// - PullRequestWork / FixedPRSnapshot：refreshPR（POST 刷新 PR → PRPrepared，含 snapshot+checkedAt+remoteState）、
//   getPRSnapshot（GET 读取某个不可变 snapshotId 的完整文件与提交）、samePRSource（校验返回快照与草稿固定版本一致）。
// - PullRequestPreview：PullRequestWork 传入的 source 即来自这里。
// - usePRCandidateChecks / ReviewCode：getPRCandidates（GET 读取已保存规则结果）、
//   analyzePRCandidates（POST 对指定路径按需分析）；PRCodeLocation 等类型贯穿证据定位。
// - ReviewCode：getPRContext(source, path, side) 按需求取 base/head 单侧完整源码与总行数。
// - WorkPanels / PersonalWorks：verifyBackupSources 在导入备份前逐个重新读取固定快照并比对来源，
//   不一致则拒绝恢复任何内容。
//
// 固定快照不变量：
// - parseSnapshot 要求 url === https://github.com/{owner}/{name}/pull/{number}，顺便约束 DTO 自洽；
// - getPRSnapshot 要求服务端返回的 snapshotId 必须等于请求 id；
// - refreshPR 要求返回的 repositoryId（若指定）以及 owner/name/number 与请求一致（owner/name 大小写不敏感）；
// - samePRSource 只比较不可变身份字段（snapshotId/owner/name/number/headSha/baseSha/repositoryId）
//   和文件列表的 path/blobSha/status；用于保证草稿固定版本、备份和远端快照指向同一份代码；
// - getPRContext 要求返回的 snapshotId/path/side/ref 与请求及固定 sha 对应。
//
// 异步说明：本文件不持有 React 状态，所有网络函数都是 Promise；支持 signal 的调用可被
// AbortController 取消。错误统一由 apiRequest（API/网络错误）或 ContractError（契约错误）传播。
// ───────────────────────────────────────────────────────────────────────────
import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, flag, record, recordList, text, textOrNull } from '@/lib/apiContract'

// 以下为页面使用的数据结构定义：
// PRItem：PR 列表/快照共用的基础字段；PRFile：单个变更文件及 patch 完整标记；
// PRSnapshot：某一固定检查版本（不可变 snapshotId）的全部代码和上下文；
// PRPrepared：refreshPR 的返回包装（固定快照 + 检查时间 + 远端状态）；
// PRList：PR 来源/列表接口结果；
// PRContext：读取 base/head 单侧源码的返回（content/complete/absent/totalLines）；
// PRSuggestion / PRCandidate / PRFileCoverage / PRRuleSet / PRCandidates：规则候选、修复建议与覆盖范围。
export interface PRItem { number: number; title: string; author: string; url: string; updatedAt: string; remoteState: 'open' | 'closed' | 'merged' }
export interface PRFile { path: string; previousPath: string | null; blobSha: string; status: string; additions: number; deletions: number; patch: string | null; patchComplete: boolean }
export interface PRSnapshot extends PRItem {
  snapshotId: string; repositoryId: string; owner: string; name: string; body: string; baseSha: string; headSha: string
  baseBranch: string; headBranch: string; baseRepository: string; headRepository: string | null; capturedAt: string
  files: PRFile[]; totalFiles: number; filesComplete: boolean; commits: { sha: string; message: string }[]; totalCommits: number; commitsComplete: boolean
  previousSnapshotId?: string | null; historyRelation?: string
}
export interface PRPrepared { snapshot: PRSnapshot; checkedAt: string; remoteState: PRItem['remoteState'] }
export interface PRList { owner: string; name: string; repositoryId: string; repositoryUrl: string; pullRequests: PRItem[]; page: number; hasMore: boolean; checkedAt: string; state: string }
export interface PRContext { snapshotId: string; path: string; side: 'base' | 'head'; ref: string; content: string; complete: boolean; absent: boolean; totalLines: number }
export interface PRSuggestion {
  ruleId: string
  ruleVersion: string
  title: string
  rationale: string
  location: { path: string; line: number; side: 'base' | 'head' }
  manualChecks: string[]
  example: { before: string; after: string } | null
}
export interface PRCandidate { side: 'base' | 'head'; path: string; line: number; ruleId: string; ruleVersion: string; message: string; evidence: string; suggestion?: PRSuggestion | null; evidenceKind?: 'model-line' }
export type PRCodeLocation = Pick<PRCandidate, 'side' | 'line'>
export interface PRFileCoverage {
  path: string
  side: PRCandidate['side']
  reason: string | null
  analyzerVersion?: string
  ruleVersion?: string
  status?: 'current' | 'legacy'
  language?: 'python' | 'java' | null
}
export interface PRCandidates {
  snapshotId: string
  coverage: { files: PRFileCoverage[]; analyzerVersion?: string } | null
  candidates: PRCandidate[]
  ruleSets: PRRuleSet[]
}
export interface PRRuleSet {
  analyzerVersion: string
  ruleVersion: string
  status: 'current' | 'legacy'
  language?: 'python' | 'java' | null
}
// 基础解析原语：任何类型不符都直接判为不可用（contractFailed），
// 避免把 undefined/NaN/负数/不支持的枚举悄悄带进界面或 localStorage 草稿。
// integer 只接受非负安全整数（文件数、行数、提交数等计数）。
// string 只接受非空字符串；textOrNull 允许 null/undefined 转成 null。
const string = (v: unknown) => typeof v === 'string' ? v : contractFailed()
const integer = (v: unknown) => { const n = finiteNumber(v); if (!Number.isSafeInteger(n) || n < 0) contractFailed(); return n }
// parseItem 解析 PR 列表中的单个 PR 摘要，并校验 remoteState 枚举只可能是 open/closed/merged。
export function parseItem(raw: unknown): PRItem {
  const b = record(raw), state = text(b.remoteState)
  if (!['open', 'closed', 'merged'].includes(state)) contractFailed()
  return { number: integer(b.number), title: string(b.title), author: text(b.author), url: text(b.url), updatedAt: text(b.updatedAt), remoteState: state as PRItem['remoteState'] }
}
// parseSnapshot 解析固定 PR 快照的核心契约：
// 1. 先校验 GitHub PR URL 必须与 owner/name/number 拼出的标准 URL 完全一致；
// 2. 复用 parseItem 校验 PR 基本字段；
// 3. 校验 snapshotId/repositoryId/baseSha/headSha/分支、文件与提交计数及其 complete 标记；
// 4. 兼容旧响应没有 historyRelation 时落成 'unknown'，避免把未知历史关系误判为正常；
// 5. 递归校验 commits/files 数组每一项，files[].patch 允许 null（无 patch 或二进制）。
export function parseSnapshot(raw: unknown): PRSnapshot {
  const b = record(raw)
  if (b.url !== `https://github.com/${b.owner}/${b.name}/pull/${b.number}`) contractFailed('PR 地址与来源不一致')
  return { ...parseItem(b), snapshotId: text(b.snapshotId), repositoryId: text(b.repositoryId), owner: text(b.owner), name: text(b.name), body: string(b.body),
    baseSha: text(b.baseSha), headSha: text(b.headSha), baseBranch: text(b.baseBranch), headBranch: text(b.headBranch), baseRepository: text(b.baseRepository), headRepository: textOrNull(b.headRepository), capturedAt: text(b.capturedAt),
    totalFiles: integer(b.totalFiles), filesComplete: flag(b.filesComplete), totalCommits: integer(b.totalCommits), commitsComplete: flag(b.commitsComplete),
    previousSnapshotId: textOrNull(b.previousSnapshotId), historyRelation: b.historyRelation === undefined ? 'unknown' : text(b.historyRelation),
    commits: recordList(b.commits).map(c => ({ sha: text(c.sha), message: string(c.message) })),
    files: recordList(b.files).map(f => ({ path: text(f.path), previousPath: textOrNull(f.previousPath), blobSha: text(f.blobSha), status: text(f.status), additions: integer(f.additions), deletions: integer(f.deletions), patch: textOrNull(f.patch), patchComplete: flag(f.patchComplete) })) }
}
// prepared 解析“刷新/提交 PR 来源”的统一响应：包含固定快照、检查时间与远端状态。
// remoteState 同样只允许 open/closed/merged；checkedAt 记录本次远端检查时间，供草稿显示。
export function prepared(raw: unknown): PRPrepared {
  const b = record(raw), snapshot = parseSnapshot(b.snapshot)
  const state = text(b.remoteState)
  if (!['open', 'closed', 'merged'].includes(state)) contractFailed()
  return { snapshot, checkedAt: text(b.checkedAt), remoteState: state as PRItem['remoteState'] }
}
// intakePR（POST /api/v1/review-sources）：提交 PR 链接并解析来源；
// 响应若是带 snapshot 的 PRPrepared 直接返回，否则解析为 PR 列表（支持 state/page 分页）。
export async function intakePR(url: string, state = 'open', page = 1): Promise<PRList | PRPrepared> {
  const raw = record(await apiRequest({ path: '/api/v1/review-sources', method: 'POST', body: { url: url.trim(), state, page } }))
  if (raw.snapshot) return prepared(raw)
  return { owner: text(raw.owner), name: text(raw.name), repositoryId: text(raw.repositoryId), repositoryUrl: text(raw.repositoryUrl), pullRequests: recordList(raw.pullRequests).map(parseItem), page: integer(raw.page), hasMore: flag(raw.hasMore), checkedAt: text(raw.checkedAt), state: text(raw.state) }
}
// refreshPR（POST .../refresh）：让服务端重新检查远端并返回对应固定快照。
// 关键校验：
// - 若调用方从项目进入并传了 repositoryId，快照的 repositoryId 必须一致，防止跨项目拉取；
// - 返回快照的 owner/name/number 必须与请求上下文一致（owner/name 用 toLowerCase 比较，
//   与 GitHub 大小写不敏感一致）；number 严格相等。任一不符都抛 ContractError，不采纳响应。
export async function refreshPR(owner: string, name: string, number: number, repositoryId?: string): Promise<PRPrepared> {
  const result = prepared(await apiRequest({ path: `/api/v1/pr-sources/${encodeURIComponent(owner)}/${encodeURIComponent(name)}/${number}/refresh`, method: 'POST', ...(repositoryId ? { body: { repositoryId } } : {}) }))
  if (repositoryId && result.snapshot.repositoryId !== repositoryId) contractFailed('PR 基项目与当前项目不一致')
  if (result.snapshot.owner.toLowerCase() !== owner.toLowerCase() || result.snapshot.name.toLowerCase() !== name.toLowerCase() || result.snapshot.number !== number) contractFailed('PR 来源不一致')
  return result
}
// getPRSnapshot（GET /api/v1/pr-snapshots/:id）：按不可变 snapshotId 读取固定版本快照。
// 返回的 snapshotId 必须与请求 id 完全相同，否则契约失败。
export async function getPRSnapshot(snapshotId: string, signal?: AbortSignal): Promise<PRSnapshot> {
  const source = parseSnapshot(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}`, method: 'GET', signal }))
  if (source.snapshotId !== snapshotId) contractFailed('PR 版本不一致')
  return source
}
// samePRSource 比较两份快照是否指向同一固定来源：
// 仅比较不可变身份字段与文件身份（path/blobSha/status），不比较 patch、commits 等可重新生成的展示详情。
// 用途：草稿 round.source 与服务端重新读取的固定快照比对（防止版本错配），以及备份导入前的来源校验。
export function samePRSource(a: PRSnapshot, b: PRSnapshot): boolean {
  return a.snapshotId === b.snapshotId && a.owner === b.owner && a.name === b.name && a.number === b.number && a.headSha === b.headSha && a.baseSha === b.baseSha && a.repositoryId === b.repositoryId
    && JSON.stringify(a.files.map(f => [f.path, f.blobSha, f.status])) === JSON.stringify(b.files.map(f => [f.path, f.blobSha, f.status]))
}
// verifyBackupSources：恢复/合并备份前的异步校验。
// 遍历备份中每个版本的 round.source，按 snapshotId 重新从服务端读取固定快照，
// 并与备份里的来源做 samePRSource 比较；只要任一版本不一致就抛错，调用方不得恢复任何内容。
export async function verifyBackupSources(work: { rounds: Record<string, { source: PRSnapshot }> }): Promise<void> {
  for (const round of Object.values(work.rounds)) {
    if (!samePRSource(round.source, await getPRSnapshot(round.source.snapshotId))) contractFailed('备份的代码来源与保存版本不一致，未恢复任何内容')
  }
}
// getPRContext：按需读取某固定快照中某个文件在 base/head 一侧的完整源码（ReviewCode 在非 patch 完整或
// 需要按行定位/行级排序时调用）。返回前校验 snapshotId、path、side 一致，并且 ref 必须等于快照对应侧的 sha
// （head 用 headSha，base 用 baseSha）；content 允许空串，complete/absent/totalLines 描述覆盖范围。
export async function getPRContext(source: PRSnapshot, path: string, side: 'base' | 'head', signal?: AbortSignal): Promise<PRContext> {
  const b = record(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(source.snapshotId)}/context?path=${encodeURIComponent(path)}&side=${side}`, method: 'GET', signal }))
  if (b.snapshotId !== source.snapshotId || b.path !== path || b.side !== side || b.ref !== source[side === 'head' ? 'headSha' : 'baseSha']) contractFailed('代码上下文来源不一致')
  return { snapshotId: source.snapshotId, path, side, ref: text(b.ref), content: string(b.content), complete: flag(b.complete), absent: flag(b.absent), totalLines: integer(b.totalLines) }
}

// suggestion 解析规则修复建议：source 若出现必须是 'rule'（防止非规则来源冒充可展示建议）；
// location 必须带 path/line/side；manualChecks 数组逐项转字符串，example 允许 null。
function suggestion(raw: unknown): PRSuggestion | null {
  if (raw == null) return null
  const value = record(raw)
  if (value.source != null && value.source !== 'rule') contractFailed('规则建议来源不一致')
  const location = record(value.location)
  const example = value.example == null ? null : record(value.example)
  return {
    ruleId: text(value.ruleId), ruleVersion: text(value.ruleVersion),
    title: text(value.title), rationale: text(value.rationale),
    location: { path: text(location.path), line: integer(location.line), side: text(location.side) as 'base' | 'head' },
    manualChecks: Array.isArray(value.manualChecks) ? value.manualChecks.map(item => text(item)) : [],
    example: example ? { before: text(example.before), after: text(example.after) } : null,
  }
}

// candidateSide 将候选侧别限制为 base/head；其他值说明接口契约不符，直接失败。
function candidateSide(value: unknown): PRCandidate['side'] {
  if (value !== 'base' && value !== 'head') contractFailed('无法识别候选代码侧别')
  return value as PRCandidate['side']
}

// parseRuleSet 解析规则集合元数据：status 只能是 current/legacy；
// language 允许 null，否则只能是 python/java，避免未知语言被当成可检查。
function parseRuleSet(value: unknown): PRRuleSet {
  const item = record(value)
  const status = text(item.status)
  if (status !== 'current' && status !== 'legacy') contractFailed('候选规则版本状态无效')
  const language = item.language == null ? null : text(item.language)
  if (language !== null && language !== 'python' && language !== 'java') contractFailed('候选规则语言无法识别')
  return {
    analyzerVersion: text(item.analyzerVersion),
    ruleVersion: text(item.ruleVersion),
    status,
    language: language as PRRuleSet['language'],
  }
}

// candidates 解析 PR 规则候选响应（GET/POST 共用），是行级/规则结果进入 UI 前的最后一道契约：
// - snapshotId 必须与请求快照一致，避免把别的版本候选显示到当前草稿版本；
// - 每个候选项校验 side/path/line（line 不能为 0/负数）、ruleId/ruleVersion、message/evidence；
//   若带 suggestion，建议的 side/path/line/ruleId/ruleVersion 必须与该候选完全一致，
//   防止“建议明明指向另一行却被当成当前行修复”；
// - coverage 兼容两种结构：旧版 analyzed/skipped 列表（按 ruleSets[0] 补齐元数据）与
//   新版 files 列表（按 analyzerVersion 匹配对应 ruleSet，单独解析每个文件的 status/language）；
// - ruleSets 优先取新字段数组，否则退回单个 ruleSet 包装成一项，供 UI 显示旧规则警告与元数据。
function candidates(raw: unknown, snapshotId: string): PRCandidates {
  const b = record(raw)
  if (b.snapshotId !== snapshotId) contractFailed('候选位置不属于当前快照')
  const coverage = b.coverage == null ? null : record(b.coverage)
  const ruleSetValue = b.ruleSet == null ? null : record(b.ruleSet)
  const ruleSets = Array.isArray(b.ruleSets)
    ? recordList(b.ruleSets).map(parseRuleSet)
    : ruleSetValue ? [parseRuleSet(ruleSetValue)] : []
  const items = recordList(b.candidates).map(item => {
    const side = candidateSide(item.side), path = text(item.path), line = integer(item.line)
    const ruleId = text(item.ruleId), ruleVersion = text(item.ruleVersion), advice = suggestion(item.suggestion)
    if (line === 0 || advice && (advice.location.side !== side || advice.location.path !== path || advice.location.line !== line
      || advice.ruleId !== ruleId || advice.ruleVersion !== ruleVersion)) contractFailed('修复建议与候选位置不一致')
    return { side, path, line, ruleId, ruleVersion, message: text(item.message), evidence: text(item.evidence), suggestion: advice }
  })
  if (!coverage) return { snapshotId, coverage: null, candidates: items, ruleSets }
  const fallbackVersion = coverage.analyzerVersion == null ? undefined : text(coverage.analyzerVersion)
  const files = coverage.files === undefined ? [
    ...(Array.isArray(coverage.analyzed) ? coverage.analyzed.map(path => ({ path: text(path), side: candidateSide(coverage.side), reason: null })) : []),
    ...recordList(coverage.skipped).map(item => ({ path: text(item.path), side: candidateSide(coverage.side), reason: text(item.reason) })),
  ].map(item => ({
    ...item,
    analyzerVersion: fallbackVersion,
    ruleVersion: ruleSets[0]?.ruleVersion,
    status: ruleSets[0]?.status,
    language: ruleSets[0]?.language ?? null,
  })) : recordList(coverage.files).map(item => {
    const analyzerVersion = item.analyzerVersion == null ? fallbackVersion : text(item.analyzerVersion)
    const ruleSet = analyzerVersion
      ? ruleSets.find(entry => entry.analyzerVersion === analyzerVersion)
      : ruleSets.length === 1 ? ruleSets[0] : undefined
    const status = item.status == null ? ruleSet?.status : text(item.status)
    if (status !== undefined && status !== 'current' && status !== 'legacy') contractFailed('候选覆盖状态无效')
    const language = item.language == null ? (ruleSet?.language ?? null) : text(item.language)
    if (language !== null && language !== 'python' && language !== 'java') contractFailed('候选覆盖语言无法识别')
    return {
      path: text(item.path),
      side: candidateSide(item.side),
      reason: textOrNull(item.reason),
      analyzerVersion,
      ruleVersion: analyzerVersion === 'rule-coverage-v1' ? undefined
        : item.ruleVersion == null ? ruleSet?.ruleVersion : text(item.ruleVersion),
      status: status as PRFileCoverage['status'],
      language: language as PRFileCoverage['language'],
    }
  })
  return { snapshotId, coverage: { files, analyzerVersion: fallbackVersion }, candidates: items, ruleSets }
}

// getPRCandidates（GET /api/v1/pr-snapshots/:id/candidates）：读取该快照已保存的规则候选与覆盖范围。
// 由 usePRCandidateChecks 的 useQuery 调用，可传入 AbortSignal 在切文件/卸载时取消。
export async function getPRCandidates(snapshotId: string, signal?: AbortSignal): Promise<PRCandidates> {
  return candidates(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/candidates`, method: 'GET', signal }), snapshotId)
}

// analyzePRCandidates（POST 同路径）：对指定 snapshotId 的若干目标侧路径按需运行规则检查。
// 当前 UI 用 usePRCandidateChecks.run(path) 从一个文件触发，响应仍按 candidates() 解析并校验一致性。
export async function analyzePRCandidates(snapshotId: string, paths: string[], side: 'base' | 'head' = 'head'): Promise<PRCandidates> {
  return candidates(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/candidates`, method: 'POST', body: { paths, side } }), snapshotId)
}
