import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/lib/apiContract'
import { apiRequest, apiRequestWithStatus } from '@/lib/apiClient'
import { accountWorkKey, createWork, readWorks, saveWork, type PRWork } from '@/features/reviews/prReview'
import {
  enqueueReviewWork, flushReviewOutbox, importReviewWorks, pendingReviewWorks,
  pullReviewWorks, resolveReviewSyncConflict, reviewSyncConflicts,
} from '@/features/reviews/reviewSync'

vi.mock('@/lib/apiClient', () => ({ apiRequest: vi.fn(), apiRequestWithStatus: vi.fn() }))
const request = vi.mocked(apiRequest)
const requestStatus = vi.mocked(apiRequestWithStatus)

const snapshotFor = (owner = 'example', name = 'project', number = 12, headSha = 'b'.repeat(40)) => ({
  snapshotId: 'snapshot-1', repositoryId: 'repo-1', owner, name, number,
  title: '标题', author: '作者', url: `https://github.com/${owner}/${name}/pull/${number}`,
  updatedAt: '2026-12-09T00:00:00Z',
  body: '', baseSha: 'a'.repeat(40), headSha, baseBranch: 'main', headBranch: 'feature',
  baseRepository: `${owner}/${name}`, headRepository: `${owner}/${name}`,
  capturedAt: '2026-12-09T00:00:00Z', files: [], totalFiles: 0, filesComplete: true,
  commits: [], totalCommits: 0, commitsComplete: true, remoteState: 'open' as const,
})

function localWork(scratch = '本机笔记') {
  const work = createWork(snapshotFor())
  work.rounds[work.viewedSnapshotId].scratch = scratch
  work.revision = 0
  return saveWork('reviewer', work)
}

function otherWork() {
  const work = createWork(snapshotFor('other', 'other', 3))
  work.revision = 0
  return work
}

function envelope(work: PRWork, revision: number) {
  return { key: work.key, revision, savedAt: '2026-12-09T01:00:00Z', work: { ...work, savedAt: '2026-12-09T01:00:00Z' } }
}

beforeEach(() => {
  localStorage.clear()
  request.mockReset()
  requestStatus.mockReset()
})

describe('review work server sync', () => {
  it('queues local saves and clears them after a successful push', async () => {
    const work = localWork()
    enqueueReviewWork('reviewer', work)
    expect(pendingReviewWorks('reviewer')).toHaveLength(1)
    requestStatus.mockResolvedValue({ status: 200, body: { revision: 1, savedAt: 'now', work } })
    await flushReviewOutbox('reviewer')
    expect(pendingReviewWorks('reviewer')).toHaveLength(0)
    expect(readWorks('reviewer')[0].key).toBe(work.key)
  })

  it('keeps the local copy and records a conflict on 409', async () => {
    const work = localWork('本机')
    enqueueReviewWork('reviewer', work)
    requestStatus.mockRejectedValue(new ApiError({ status: 409, code: 'REVIEW_WORK_CONFLICT', message: 'conflict', requestId: 'r' }))
    const server = { ...work, rounds: { ...work.rounds, [work.viewedSnapshotId]: { ...work.rounds[work.viewedSnapshotId], scratch: '服务端' } } }
    request.mockResolvedValue({ works: [envelope(server, 2)] })
    await expect(flushReviewOutbox('reviewer')).rejects.toBeInstanceOf(ApiError)
    const conflicts = reviewSyncConflicts('reviewer')
    expect(conflicts).toHaveLength(1)
    expect(conflicts[0].local.rounds[work.viewedSnapshotId].scratch).toBe('本机')
    expect(conflicts[0].server.work.rounds[work.viewedSnapshotId].scratch).toBe('服务端')
    expect(readWorks('reviewer')[0].rounds[work.viewedSnapshotId].scratch).toBe('本机')
  })

  it('keeps dirty local work and replaces clean work from the server', async () => {
    const dirty = localWork('待同步')
    enqueueReviewWork('reviewer', dirty)
    const clean = otherWork()
    request.mockResolvedValue({ works: [
      envelope({ ...dirty, rounds: { ...dirty.rounds, [dirty.viewedSnapshotId]: { ...dirty.rounds[dirty.viewedSnapshotId], scratch: '服务端待同步' } } }, 1),
      envelope(clean, 1),
    ] })
    await pullReviewWorks('reviewer')
    const works = readWorks('reviewer')
    expect(works.find(work => work.key === dirty.key)?.rounds[dirty.viewedSnapshotId].scratch).toBe('待同步')
    expect(works.some(work => work.key === clean.key)).toBe(true)
    expect(reviewSyncConflicts('reviewer')).toHaveLength(1)
  })

  it('resolves a conflict with either the local or the server copy', async () => {
    const work = localWork('本机')
    enqueueReviewWork('reviewer', work)
    requestStatus.mockRejectedValueOnce(new ApiError({ status: 409, code: 'REVIEW_WORK_CONFLICT', message: 'conflict', requestId: 'r' }))
    const server = { ...work, rounds: { ...work.rounds, [work.viewedSnapshotId]: { ...work.rounds[work.viewedSnapshotId], scratch: '服务端' } } }
    request.mockResolvedValue({ works: [envelope(server, 2)] })
    await expect(flushReviewOutbox('reviewer')).rejects.toBeInstanceOf(ApiError)

    requestStatus.mockResolvedValue({ status: 200, body: { revision: 3, savedAt: 'now', work } })
    await resolveReviewSyncConflict('reviewer', work.key, 'local')
    expect(reviewSyncConflicts('reviewer')).toHaveLength(0)
    expect(pendingReviewWorks('reviewer')).toHaveLength(0)
  })

  it('imports local works explicitly and reports created keys', async () => {
    const other = otherWork()
    request.mockResolvedValue({ created: [{ key: other.key, revision: 1 }], skipped: [] })
    const result = await importReviewWorks('reviewer', [other])
    expect(result.created).toEqual([other.key])
    expect(request.mock.calls[0][0].path).toBe('/api/v1/user/review-works/import')
  })

  it('keeps outboxes scoped to the account', () => {
    enqueueReviewWork('reviewer-a', localWork())
    expect(pendingReviewWorks('reviewer-a')).toHaveLength(1)
    expect(pendingReviewWorks('reviewer-b')).toHaveLength(0)
    expect(localStorage.getItem(accountWorkKey('reviewer-b'))).toBeNull()
  })
})

describe('in-flight review work revision', () => {
  it('keeps the new server revision on a queued change that arrived during push', async () => {
    const work = localWork('第一次')
    enqueueReviewWork('reviewer', work)
    let finish: ((value: { body: unknown; status: number }) => void) | undefined
    requestStatus.mockReturnValue(new Promise(resolve => { finish = resolve }))
    const first = flushReviewOutbox('reviewer')
    await Promise.resolve()
    await Promise.resolve()
    const second = { ...work, revision: work.revision + 1 }
    enqueueReviewWork('reviewer', second)
    finish?.({ status: 200, body: { revision: 1, savedAt: 'now', work } })
    await first
    expect(pendingReviewWorks('reviewer')).toHaveLength(1)
    expect(pendingReviewWorks('reviewer')[0].baseRevision).toBe(1)
    requestStatus.mockResolvedValue({ status: 200, body: { revision: 2, savedAt: 'now', work: second } })
    await flushReviewOutbox('reviewer')
    expect(pendingReviewWorks('reviewer')).toHaveLength(0)
  })
})
