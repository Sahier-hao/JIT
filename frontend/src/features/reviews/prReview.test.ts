import { afterEach, expect, it, vi } from 'vitest'
import { adoptVersion, aiSuggestionQuestion, backupText, candidateQuestion, createWork, evidenceURL, exportReview, hasLegacyWorks, legacyImportReceipt, legacyWorksHash, markLegacyImported, mergeBackup, parseBackup, parseBackupInfo, readLegacyWorks, readWorks, saveWork, setFileState, parsePatchLines } from '@/features/reviews/prReview'
import { snapshot } from '@/features/reviews/prReview.fixture'
import { getPRCandidates } from '@/features/reviews/prReviewClient'
const ACCOUNT = 'alice'


afterEach(() => { localStorage.clear(); vi.restoreAllMocks() })
it('anchors deletions to base lines and additions to head lines across hunks', () => {
  const lines = parsePatchLines('@@ -10,2 +10,2 @@\n-old\n+new\n same\n@@ -99 +100 @@\n-end\n+done')
  expect(lines[1]).toMatchObject({ side: 'base', line: 10 })
  expect(lines[2]).toMatchObject({ side: 'head', line: 10 })
  expect(lines[6]).toMatchObject({ side: 'head', line: 100 })
})
it('persists separate work and detects a newer tab instead of losing changes', () => {
  const original = createWork(snapshot())
  const saved = saveWork(ACCOUNT, original)
  expect(readWorks(ACCOUNT)[0].latestSnapshotId).toBe('v1')
  expect(() => saveWork(ACCOUNT, original)).toThrow(/其他页面/)
  expect(saveWork(ACCOUNT, { ...saved, interest: 'paused' }).interest).toBe('paused')
})
it('carries unchanged reading provenance, flags changed evidence and never resolves a question', () => {
  let work = createWork(snapshot())
  work = setFileState(work, 'v1', 'src/token.py', 'read', true)
  work = setFileState(work, 'v1', 'tests/token.py', 'read', true)
  work.rounds.v1.modelId = 'explicit-selected-model'
  work.rounds.v1.questions[0].evidence.push({ snapshotId: 'v1', path: 'src/token.py', side: 'head', line: 1, blobSha: 'c'.repeat(40), note: 'expiry branch' })
  const next = snapshot('v2', 'e'.repeat(40)); next.files[0].blobSha = 'f'.repeat(40)
  const updated = adoptVersion(work, next)
  expect(updated.rounds.v2.progress['src/token.py'].state).toBe('recheck')
  expect(updated.rounds.v2.progress['tests/token.py'].originSnapshotId).toBe('v1')
  expect(updated.rounds.v2.questions[0].requiresRecheck).toBe(true)
  expect(updated.rounds.v2.questions[0].status).toBe('open')
  expect(updated.rounds.v2.modelId).toBe('explicit-selected-model')
  expect(updated.rounds.v1.questions[0].evidence[0].snapshotId).toBe('v1')
  expect(adoptVersion(updated, next)).toBe(updated)
})
it('cannot mark unavailable code as read and reports uncovered content in output', () => {
  const work = createWork(snapshot())
  expect(() => setFileState(work, 'v1', 'src/token.py', 'read', false)).toThrow()
  const text = exportReview(work, 'v1', 'changes', 'Keep expiry handling explicit')
  expect(text).toContain('尚未覆盖')
  expect(text).toContain('尚未发送到 GitHub')
  expect(text).toContain('b'.repeat(40))
})
it('recognizes a second rename from the same baseline as needing review', () => {
  const first = snapshot(); first.files[0] = { ...first.files[0], path: 'src/first-name.py', previousPath: 'src/original.py', status: 'renamed' }
  const work = setFileState(createWork(first), 'v1', 'src/first-name.py', 'read', true)
  const next = snapshot('v2', 'f'.repeat(40)); next.files[0] = { ...next.files[0], path: 'src/next-name.py', previousPath: 'src/original.py', status: 'renamed' }
  expect(adoptVersion(work, next).rounds.v2.progress['src/next-name.py'].state).toBe('recheck')
})
it('backup preserves missing notes and requires conflict choices', () => {
  const current = createWork(snapshot())
  const backup = structuredClone(current)
  current.rounds.v1.scratch = 'newer private note'
  current.rounds.v1.deliveryDraft = { kind: 'defer', note: 'unfinished current conclusion' }
  backup.rounds.v1.deliveryDraft = { kind: 'changes', note: 'backup conclusion draft' }
  backup.rounds.v1.questions[0].body = 'different judgment'
  const parsed = parseBackup(JSON.stringify({ format: 'jit-pr-review-v1', work: backup }), current.key)
  const merged = mergeBackup(current, parsed, {})
  expect(merged.work.rounds.v1.scratch).toBe('newer private note')
  expect(merged.work.rounds.v1.deliveryDraft).toEqual(current.rounds.v1.deliveryDraft)
  expect(merged.conflicts).toContainEqual(expect.objectContaining({ key: 'v1:deliveryDraft' }))
  expect(mergeBackup(current, parsed, { 'v1:deliveryDraft': true }).work.rounds.v1.deliveryDraft).toEqual(backup.rounds.v1.deliveryDraft)
  delete parsed.rounds.v1.deliveryDraft
  expect(mergeBackup(current, parsed, {}).work.rounds.v1.deliveryDraft).toEqual(current.rounds.v1.deliveryDraft)
  expect(merged.conflicts.length).toBeGreaterThan(0)
  expect(() => parseBackup(JSON.stringify({ format: 'jit-pr-review-v1', work: backup }), 'other/pr#1')).toThrow()
})
it('keeps a candidate suggestion bound to its original snapshot when a new version arrives', () => {
  const work = createWork(snapshot())
  const suggestion = candidateQuestion(work.rounds.v1.source, {
    path: 'src/token.py', side: 'head', line: 12, ruleId: 'py-bare-except', ruleVersion: '1',
    message: '裸 except 会吞掉所有异常', evidence: 'except:',
    suggestion: { ruleId: 'py-bare-except', ruleVersion: '1', location: { path: 'src/token.py', side: 'head', line: 12 },
      title: '指明需要捕获的异常类型', rationale: '吞掉异常', manualChecks: ['确认范围'], example: null },
  })
  work.rounds.v1.questions.push(suggestion)
  const next = snapshot('v2', 'e'.repeat(40))
  const updated = adoptVersion(work, next)
  const kept = updated.rounds.v1.questions.find(item => item.kind === 'suggestion')
  expect(kept?.body).toContain('src/token.py:12')
  expect(kept?.originSnapshotId).toBe('v1')
  const carried = updated.rounds.v2.questions.find(item => item.kind === 'suggestion')
  expect(carried?.originSnapshotId).toBe('v1')
  expect(carried?.body).toContain('src/token.py:12')
  expect(carried?.evidence).toMatchObject([{ snapshotId: 'v1', path: 'src/token.py', side: 'head', line: 12 }])
})

it('keeps the same PR work separate for two confirmed accounts', () => {
  const work = createWork(snapshot())
  const savedA = saveWork('alice', work)
  expect(readWorks('alice')).toHaveLength(1)
  expect(readWorks('bob')).toHaveLength(0)
  const savedB = saveWork('bob', { ...work, revision: 0, rounds: { ...work.rounds, v1: { ...work.rounds.v1, scratch: 'B notes' } } })
  expect(readWorks('bob')[0].rounds.v1.scratch).toBe('B notes')
  expect(readWorks('alice')[0].rounds.v1.scratch).toBe('')
  expect(() => saveWork('bob', { ...savedA, revision: 0 })).toThrow(/其他页面/)
  expect(savedB.revision).toBe(1)
})

it('does not claim legacy work automatically and records an explicit import receipt', () => {
  const legacy = createWork(snapshot())
  localStorage.setItem('jit:pr-review:works:v1', JSON.stringify({ [legacy.key]: { ...legacy, revision: 1 } }))
  expect(readWorks('alice')).toEqual([])
  expect(hasLegacyWorks()).toBe(true)
  const hash = legacyWorksHash()
  markLegacyImported('alice', hash)
  expect(legacyImportReceipt('alice')).toBe(hash)
  expect(readLegacyWorks()).toHaveLength(1)
  expect(localStorage.getItem('jit:pr-review:works:v1')).toContain(legacy.key)
})

it('exports a versioned backup with an account hint and still reads v1 backups', () => {
  const work = createWork(snapshot())
  const modern = parseBackupInfo(backupText(work, 'alice'))
  expect(modern.accountHint).toBe('alice')
  expect(modern.work.key).toBe(work.key)
  const legacy = parseBackupInfo(JSON.stringify({ format: 'jit-pr-review-v1', work }))
  expect(legacy.accountHint).toBeNull()
  expect(legacy.work.key).toBe(work.key)
})


it('links fork PR evidence to the repository that holds each side', () => {
  const source = snapshot()
  source.headRepository = 'contributor/fork'
  const file = source.files[0]
  const suggestion = { line: 3, problem: '问题', suggestion: '建议', patch: null, risk: 'medium' }
  const request = { requestId: 'request-1', model: 'deepseek-chat', templateVersion: 'fix-suggest-v1',
    completedAt: null, baseSha: source.baseSha, headSha: source.headSha }
  const head = aiSuggestionQuestion(source, file, suggestion, { ...request, side: 'head' }, 0)
  expect(head.ai?.evidenceUrl).toBe(`https://github.com/contributor/fork/blob/${source.headSha}/src/token.py#L3`)
  const base = aiSuggestionQuestion(source, file, suggestion, { ...request, side: 'base' }, 0)
  expect(base.ai?.evidenceUrl).toBe(`https://github.com/example/project/blob/${source.baseSha}/src/token.py#L3`)
  expect(evidenceURL(source, { snapshotId: 'v1', path: 'src/token.py', side: 'head', line: 3, blobSha: '', note: '' }))
    .toBe(`https://github.com/contributor/fork/blob/${source.headSha}/src/token.py#L3`)
  expect(evidenceURL(source, { snapshotId: 'v1', path: 'src/token.py', side: 'base', line: 3, blobSha: '', note: '' }))
    .toBe(`https://github.com/example/project/blob/${source.baseSha}/src/token.py#L3`)
})

it('falls back to the base repository when a fork has no head repository', () => {
  const source = snapshot()
  source.headRepository = null
  const head = aiSuggestionQuestion(source, source.files[0],
    { line: 3, problem: '问题', suggestion: '建议', patch: null, risk: 'medium' },
    { requestId: 'request-1', model: 'deepseek-chat', templateVersion: 'fix-suggest-v1',
      completedAt: null, side: 'head', baseSha: source.baseSha, headSha: source.headSha }, 0)
  expect(head.ai?.evidenceUrl).toBe(`https://github.com/example/project/blob/${source.headSha}/src/token.py#L3`)
})

it('keeps unsupported files separate from Java in a saved mixed-language snapshot', async () => {
  const java = { analyzerVersion: 'java-rules-v1', ruleVersion: '1', status: 'current', language: 'java' }
  for (const ruleVersion of ['', null]) {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({
      snapshotId: 'snapshot', candidates: [], ruleSets: [java],
      coverage: { files: [
        { ...java, path: 'Main.java', side: 'head', reason: null },
        { analyzerVersion: 'rule-coverage-v1', ruleVersion, language: null, path: 'notes.txt',
          side: 'head', reason: 'unsupported-language' },
      ] },
    })))
    const result = await getPRCandidates('snapshot')
    expect(result.coverage?.files[0]).toMatchObject(java)
    expect(result.coverage?.files[1]).toMatchObject({ language: null, ruleVersion: undefined, reason: 'unsupported-language' })
  }
})
