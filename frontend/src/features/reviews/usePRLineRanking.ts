import { useQuery } from '@tanstack/react-query'
import { apiRequest } from '@/lib/apiClient'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'
import { parseLineRanking } from '@/features/reviews/lineRanking'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

export async function getPRLineRanking(source: PRSnapshot, syncId: string, signal?: AbortSignal) {
  const params = new URLSearchParams({ syncId })
  const body = await apiRequest({
    path: `/api/v1/pr-snapshots/${encodeURIComponent(source.snapshotId)}/line-ranking?${params}`,
    method: 'GET', signal,
  })
  return parseLineRanking(body, source, syncId)
}

/** 档位按快照、分析运行和账户隔离；key 变化时不沿用旧结果。 */
export function usePRLineRanking(source: PRSnapshot, syncId: string | undefined) {
  const account = useReviewAccount()
  return useQuery({
    queryKey: ['pr-line-ranking', account.account, account.generation, source.snapshotId,
      source.baseSha, source.headSha, syncId],
    queryFn: ({ signal }) => getPRLineRanking(source, syncId!, signal),
    enabled: Boolean(syncId),
    retry: false,
  })
}
