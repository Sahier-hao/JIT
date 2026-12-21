import { useCallback, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { apiRequest } from '@/lib/apiClient'
import { contractFailed, finiteNumber, flag, record, recordList, riskNumber, text, textList } from '@/lib/apiContract'
import {
  ACTIVE_STATUSES, parseCommitLabelEvidence, parseSync,
  type CommitLabelEvidence, type SyncView,
} from '@/features/projects/repositoryContract'
import { useRepositoryModels } from '@/features/models/modelClient'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

export type BindingKind = 'snapshot-model-v1' | 'legacy-head-v1'
export interface CommitRisk {
  risk: number | null
  scoreStatus?: 'scored' | 'unscored'
  scoreReason?: string | null
  files: string[]
  addedLines?: number
  deletedLines?: number
  fileCount?: number
  labelEvidence?: CommitLabelEvidence[]
}
export interface SnapshotAnalysis {
  sync: SyncView
  contextValid: boolean
  scores: ({ commitId: string } & CommitRisk)[]
  fileRisks: { path: string; risk: number }[]
  bindingKind?: BindingKind
  bindingLimitations: string[]
  coverageComplete?: boolean
  scoredCommits?: number
  unscoredCommits?: number
  totalCommits?: number
  hasModelEvidence?: boolean
}

/** 只读详情与工作单共用的快照分析视图：一次读取，按提交派生风险映射。 */
export interface SnapshotAnalyses {
  analyses: SnapshotAnalysis[]
  primary: SnapshotAnalysis | null
  canExplainCommit: boolean
  topRisk: number | null
  coverage: string | null
  running: boolean
  fileRisks: Record<string, number>
  commitRisks: Record<string, CommitRisk>
  modelName: string | null
  calibrated: boolean
  loading: boolean
  error: unknown
  retry: () => void
}

function isRunning(items: SnapshotAnalysis[] | undefined): boolean {
  return Boolean(items?.some(item => (ACTIVE_STATUSES as readonly string[]).includes(item.sync.status)))
}

export function parseSnapshotAnalyses(raw: unknown, snapshotId: string): SnapshotAnalysis[] {
  const body = record(raw)
  if (body.snapshotId !== snapshotId) contractFailed('模型线索所属版本不一致')
  const analyses = recordList(body.analyses).map(item => {
    const bindingKind = item.bindingKind === undefined ? undefined : text(item.bindingKind)
    if (bindingKind && bindingKind !== 'snapshot-model-v1' && bindingKind !== 'legacy-head-v1') contractFailed('模型分析绑定口径无法识别')
    return {
      sync: parseSync(item.sync),
      contextValid: flag(item.contextValid),
      bindingKind: bindingKind as BindingKind | undefined,
      bindingLimitations: item.bindingLimitations === undefined ? [] : textList(item.bindingLimitations),
      coverageComplete: item.coverageComplete === undefined ? undefined : flag(item.coverageComplete),
      scoredCommits: item.scoredCommits === undefined ? undefined : finiteNumber(item.scoredCommits),
      unscoredCommits: item.unscoredCommits === undefined ? undefined : finiteNumber(item.unscoredCommits),
      totalCommits: item.totalCommits === undefined ? undefined : finiteNumber(item.totalCommits),
      hasModelEvidence: item.hasModelEvidence === undefined ? undefined : flag(item.hasModelEvidence),
      fileRisks: item.fileRisks === undefined ? [] : recordList(item.fileRisks).map(file => ({ path: text(file.path), risk: riskNumber(file.risk) })),
      scores: recordList(item.scores).map(score => ({
        commitId: text(score.commitId),
        risk: score.risk == null ? null : riskNumber(score.risk),
        scoreStatus: score.scoreStatus === 'unscored' ? 'unscored' as const : undefined,
        scoreReason: score.scoreReason == null ? null : text(score.scoreReason),
        files: score.files === undefined ? [] : textList(score.files),
        addedLines: score.addedLines === undefined ? undefined : finiteNumber(score.addedLines),
        deletedLines: score.deletedLines === undefined ? undefined : finiteNumber(score.deletedLines),
        fileCount: score.fileCount === undefined ? undefined : finiteNumber(score.fileCount),
        labelEvidence: score.labelEvidence === undefined
          ? []
          : recordList(score.labelEvidence).map(parseCommitLabelEvidence),
      })),
    }
  })
  if (analyses.some(item => item.sync.sourceSnapshotId && item.sync.sourceSnapshotId !== snapshotId)) contractFailed('分析与固定快照不一致')
  return analyses
}

export function useSnapshotAnalyses(snapshotId: string, fallbackTotalCommits = 0): SnapshotAnalyses {
  const account = useReviewAccount()
  const analysesQuery = useQuery({
    queryKey: ['pr-snapshot-analyses', snapshotId, account.account, account.generation],
    queryFn: async ({ signal }) => parseSnapshotAnalyses(
      await apiRequest({ path: `/api/v1/pr-snapshots/${encodeURIComponent(snapshotId)}/analyses`, method: 'GET', signal }),
      snapshotId,
    ),
    enabled: snapshotId !== '',
    refetchInterval: query => (isRunning(query.state.data) ? 2000 : false),
  })
  const modelsQuery = useRepositoryModels()
  const analyses = analysesQuery.data ?? []
  // 只取一条已完成且来源有效的分析；没有就如实说明，不把未分析当作低风险。
  const primary = analyses.find(item => item.contextValid && item.sync.status === 'completed' && item.scores.length) ?? null
  const scoredRisks = primary
    ? primary.scores.map(score => score.risk).filter((risk): risk is number => risk != null)
    : []
  const topRisk = scoredRisks.length ? Math.max(...scoredRisks) : null
  const coverage = primary ? `${primary.scoredCommits ?? primary.scores.filter(score => score.risk != null).length}/${primary.totalCommits ?? fallbackTotalCommits}` : null
  const fileRisks = useMemo(() => Object.fromEntries((primary?.fileRisks ?? []).map(item => [item.path, item.risk])), [primary])
  const commitRisks = useMemo(() => Object.fromEntries((primary?.scores ?? []).map(score => {
    const { commitId, ...risk } = score
    return [commitId, risk]
  })), [primary])
  const modelId = primary?.sync.modelId ?? primary?.sync.resolvedModelId ?? primary?.sync.requestedModelId ?? null
  const primaryModel = modelId ? modelsQuery.data?.find(model => model.modelId === modelId) : undefined
  const modelName = primaryModel?.name ?? null
  const retry = useCallback(() => { void analysesQuery.refetch() }, [analysesQuery])
  return {
    analyses,
    primary,
    // 行级研究模型走证据面板，CodeBERT 还支持提交级语义块解释。
    canExplainCommit: Boolean(primary && (!primary.hasModelEvidence || primary.sync.featureSchemaVersion === 'codebert-semantic-pr-v1')),
    topRisk,
    coverage,
    running: isRunning(analyses),
    fileRisks,
    commitRisks,
    modelName,
    calibrated: Boolean(primaryModel?.calibration),
    loading: analysesQuery.isPending,
    error: analysesQuery.error,
    retry,
  }
}
