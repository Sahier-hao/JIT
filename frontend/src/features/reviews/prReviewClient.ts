import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, flag, record, recordList, text, textOrNull } from '@/lib/apiContract'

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
const string = (v: unknown) => typeof v === 'string' ? v : contractFailed()
const integer = (v: unknown) => { const n = finiteNumber(v); if (!Number.isSafeInteger(n) || n < 0) contractFailed(); return n }
export function parseItem(raw: unknown): PRItem {
  const b = record(raw), state = text(b.remoteState)
  if (!['open', 'closed', 'merged'].includes(state)) contractFailed()
  return { number: integer(b.number), title: string(b.title), author: text(b.author), url: text(b.url), updatedAt: text(b.updatedAt), remoteState: state as PRItem['remoteState'] }
}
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
export function prepared(raw: unknown): PRPrepared {
  const b = record(raw), snapshot = parseSnapshot(b.snapshot)
  const state = text(b.remoteState)
  if (!['open', 'closed', 'merged'].includes(state)) contractFailed()
  return { snapshot, checkedAt: text(b.checkedAt), remoteState: state as PRItem['remoteState'] }
}
export async function intakePR(url: string, state = 'open', page = 1): Promise<PRList | PRPrepared> {
  const raw = record(await apiRequest({ path: '/api/v1/review-sources', method: 'POST', body: { url: url.trim(), state, page } }))
  if (raw.snapshot) return prepared(raw)
  return { owner: text(raw.owner), name: text(raw.name), repositoryId: text(raw.repositoryId), repositoryUrl: text(raw.repositoryUrl), pullRequests: recordList(raw.pullRequests).map(parseItem), page: integer(raw.page), hasMore: flag(raw.hasMore), checkedAt: text(raw.checkedAt), state: text(raw.state) }
}
export async function refreshPR(owner: string, name: string, number: number, repositoryId?: string): Promise<PRPrepared> {
  const result = prepared(await apiRequest({ path: `/api/v1/pr-sources/${encodeURIComponent(owner)}/${encodeURIComponent(name)}/${number}/refresh`, method: 'POST', ...(repositoryId ? { body: { repositoryId } } : {}) }))
  if (repositoryId && result.snapshot.repositoryId !== repositoryId) contractFailed('PR 基项目与当前项目不一致')
  if (result.snapshot.owner.toLowerCase() !== owner.toLowerCase() || result.snapshot.name.toLowerCase() !== name.toLowerCase() || result.snapshot.number !== number) contractFailed('PR 来源不一致')
  return result
}
export async function getPRSnapshot(snapshotId: string, signal?: AbortSignal): Promise<PRSnapshot> {
  const source = parseSnapshot(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}`, method: 'GET', signal }))
  if (source.snapshotId !== snapshotId) contractFailed('PR 版本不一致')
  return source
}
export function samePRSource(a: PRSnapshot, b: PRSnapshot): boolean {
  return a.snapshotId === b.snapshotId && a.owner === b.owner && a.name === b.name && a.number === b.number && a.headSha === b.headSha && a.baseSha === b.baseSha && a.repositoryId === b.repositoryId
    && JSON.stringify(a.files.map(f => [f.path, f.blobSha, f.status])) === JSON.stringify(b.files.map(f => [f.path, f.blobSha, f.status]))
}
export async function verifyBackupSources(work: { rounds: Record<string, { source: PRSnapshot }> }): Promise<void> {
  for (const round of Object.values(work.rounds)) {
    if (!samePRSource(round.source, await getPRSnapshot(round.source.snapshotId))) contractFailed('备份的代码来源与保存版本不一致，未恢复任何内容')
  }
}
export async function getPRContext(source: PRSnapshot, path: string, side: 'base' | 'head', signal?: AbortSignal): Promise<PRContext> {
  const b = record(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(source.snapshotId)}/context?path=${encodeURIComponent(path)}&side=${side}`, method: 'GET', signal }))
  if (b.snapshotId !== source.snapshotId || b.path !== path || b.side !== side || b.ref !== source[side === 'head' ? 'headSha' : 'baseSha']) contractFailed('代码上下文来源不一致')
  return { snapshotId: source.snapshotId, path, side, ref: text(b.ref), content: string(b.content), complete: flag(b.complete), absent: flag(b.absent), totalLines: integer(b.totalLines) }
}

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

function candidateSide(value: unknown): PRCandidate['side'] {
  if (value !== 'base' && value !== 'head') contractFailed('无法识别候选代码侧别')
  return value as PRCandidate['side']
}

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

export async function getPRCandidates(snapshotId: string, signal?: AbortSignal): Promise<PRCandidates> {
  return candidates(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/candidates`, method: 'GET', signal }), snapshotId)
}

export async function analyzePRCandidates(snapshotId: string, paths: string[], side: 'base' | 'head' = 'head'): Promise<PRCandidates> {
  return candidates(await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/candidates`, method: 'POST', body: { paths, side } }), snapshotId)
}
