import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { RepositoryExplanation } from '@/features/projects/components/RepositoryExplanation'
import type { SnapshotAnalyses, SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import {
  EXPLANATION_LABELS, readModelLineEvidence,
  type LineExplanationKind, type ModelLineEvidenceLine,
} from '@/features/reviews/modelLineEvidence'
import { usePRLineRanking } from '@/features/reviews/usePRLineRanking'
import { formatScoreNumber, formatSignedScore } from '@/features/reviews/lineRanking'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

/** 提交级预测说明入口：表格/语义模型沿用已保存解释，行级研究模型汇总已保存的行级证据。 */
export function CommitPrediction({ source, analysis, commitId, suggestionPath = null, showCommit = false }: {
  source: PRSnapshot
  analysis: SnapshotAnalyses
  commitId: string | null
  suggestionPath?: string | null
  showCommit?: boolean
}) {
  const [open, setOpen] = useState(false)
  if (!commitId) return null
  const risk = analysis.commitRisks[commitId]?.risk
  const primary = analysis.primary
  if (risk == null || !primary) return null
  const calibrated = analysis.calibrated
  const label = calibrated ? '校准后概率' : '模型分数（未校准），不是缺陷概率'
  const lineEvidence = Boolean(primary.hasModelEvidence && !analysis.canExplainCommit)
  const repositoryId = primary.sync.repositoryId ?? source.repositoryId ?? null
  const modelName = analysis.modelName ?? primary.sync.modelId
  return <>
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-sm border border-border-soft bg-soft px-3 py-2 text-xs" data-testid="commit-prediction-summary">
      <span className="font-medium text-foreground">预测说明</span>
      {showCommit ? <code className="font-mono text-foreground-3">{commitId.slice(0, 12)}</code> : null}
      <span className="text-foreground-3">{label}</span>
      <span className="tabular-nums font-medium text-foreground">{risk.toFixed(3)}</span>
      {modelName ? <span className="text-foreground-3">{modelName}</span> : null}
      {lineEvidence ? <span className="text-foreground-3">逐行证据见右侧行级排序</span> : null}
      <Button type="button" size="sm" variant="outline" className="ml-auto" onClick={() => setOpen(true)}>
        {lineEvidence ? '查看预测说明' : '查看模型解释'}
      </Button>
    </div>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent aria-describedby={undefined} className="max-h-[90vh] overflow-auto" style={{ width: 'min(92vw, 560px)', maxWidth: 'none' }}>
        <DialogHeader><DialogTitle>{lineEvidence ? '预测说明' : '模型解释'}</DialogTitle></DialogHeader>
        {lineEvidence
          ? <LineEvidencePrediction source={source} primary={primary} commitId={commitId} risk={risk}
              path={suggestionPath} calibrated={calibrated} modelName={modelName}/>
          : repositoryId
            ? <RepositoryExplanation heading={false} suggestionPath={suggestionPath} context={{
                repositoryId, viewSyncId: primary.sync.syncId, commitId, risk,
                modelId: primary.sync.modelId, runId: primary.sync.runId, datasetVersion: primary.sync.datasetVersion,
              }}/>
            : <p role="status" className="text-xs text-foreground-3">当前提交没有可用的模型解释来源。</p>}
      </DialogContent>
    </Dialog>
  </>
}

function LineEvidencePrediction({ source, primary, commitId, risk, path, calibrated, modelName }: {
  source: PRSnapshot
  primary: SnapshotAnalysis
  commitId: string
  risk: number
  path: string | null
  calibrated: boolean
  modelName: string | null
}) {
  const schema = primary.sync.featureSchemaVersion ?? ''
  if (schema.startsWith('deepjit-message-')) {
    return <section className="grid gap-2 text-xs leading-5 text-foreground-2" aria-label="预测说明">
      <p className="text-sm font-medium text-foreground">{calibrated ? '校准后概率' : '模型分数（未校准），不是缺陷概率'}：<span className="tabular-nums">{risk.toFixed(3)}</span></p>
      {modelName ? <p className="text-foreground-3">模型 {modelName}</p> : null}
      <p>该模型读取提交说明（commit message）提供提交分，没有代码行级证据。</p>
      <p>文件列表的分数取该文件涉及提交的最高分；没有单独的文件级模型或文件级概率。</p>
      <p className="text-foreground-3">逐行证据见文件阅读区右侧「行级排序」。</p>
    </section>
  }
  return <RankedLinePrediction source={source} primary={primary} commitId={commitId} risk={risk}
    path={path} calibrated={calibrated} modelName={modelName}/>
}

function RankedLinePrediction({ source, primary, commitId, risk, path, calibrated, modelName }: {
  source: PRSnapshot
  primary: SnapshotAnalysis
  commitId: string
  risk: number
  path: string | null
  calibrated: boolean
  modelName: string | null
}) {
  const account = useReviewAccount()
  const runId = primary.sync.syncId
  const ranking = usePRLineRanking(source, runId)
  const data = ranking.data
  const rankedCommitLines = (data?.lines ?? []).filter(line => line.commitId === commitId)
  const topRanked = rankedCommitLines[0]
  const evidencePath = topRanked?.path ?? path ?? null
  const evidence = useQuery({
    queryKey: ['pr-model-line-evidence', account.account, account.generation, source.snapshotId, source.headSha, runId, evidencePath, commitId],
    queryFn: ({ signal }) => readModelLineEvidence(source, evidencePath!, runId, commitId, signal),
    enabled: Boolean(evidencePath) && !ranking.isPending,
    retry: false,
  })
  const evidenceCommit = evidence.data?.commits.find(commit => commit.sha === commitId) ?? evidence.data?.commits[0]
  const kind = (data?.explanationKind || evidence.data?.kind || '') as LineExplanationKind | ''
  const isLime = kind === 'lime-token-contribution'
  const evidenceCandidates = (evidenceCommit?.lines ?? [])
    .filter((line): line is ModelLineEvidenceLine & { mapped: number; score: number } => line.mapped !== null && line.score !== null)
  const sortedEvidence = [...evidenceCandidates].sort((left, right) => right.score - left.score || left.mapped - right.mapped)
  const ranked = data
    ? (isLime ? rankedCommitLines.find(line => line.score > 0) : topRanked)
    : undefined
  const fallback = !data ? (isLime ? sortedEvidence.find(line => line.score > 0) : sortedEvidence[0]) : undefined
  const best = ranked
    ? { path: ranked.path, line: ranked.line, score: ranked.score, text: ranked.text, shareTotal: rankedCommitLines.filter(line => line.score > 0).reduce((sum, line) => sum + line.score, 0) }
    : fallback
      ? { path: evidencePath ?? '', line: fallback.mapped, score: fallback.score, text: fallback.source, shareTotal: sortedEvidence.filter(line => line.score > 0).reduce((sum, line) => sum + line.score, 0) }
      : undefined
  const evidenceRow = best && evidenceCommit
    ? evidenceCommit.lines.find(line => line.mapped === best.line)
    : undefined
  const tokens = (evidenceRow?.tokens ?? [])
    .filter(token => !isLime || token.weight > 0)
    .slice()
    .sort((left, right) => Math.abs(right.weight) - Math.abs(left.weight))
    .slice(0, 4)
  const coverage = evidenceCommit?.coverage
  const displayName = data?.model.name ?? evidence.data?.model.name ?? modelName ?? primary.sync.modelId
  const method = (data?.model.method ?? '').toLowerCase()
  const isJitline = method.includes('jitline')
    || (displayName ?? '').toLowerCase().includes('jitline')
    || (primary.sync.featureSchemaVersion ?? '').toLowerCase().includes('jitline')
  const explanationLabel = kind ? EXPLANATION_LABELS[kind] : null
  const coverageText = coverage?.covered != null && coverage.candidates != null
    ? `${coverage.covered}/${coverage.candidates} ${isLime ? '行有词元贡献并参与排序' : '行已覆盖并参与排序'}`
    : null
  return <section className="grid gap-2.5 text-xs leading-5 text-foreground-2" aria-label="预测说明">
    <div className="grid gap-0.5">
      <p className="text-sm font-medium text-foreground">{calibrated ? '校准后概率' : '模型分数（未校准），不是缺陷概率'}：<span className="tabular-nums">{risk.toFixed(3)}</span></p>
      <p className="text-foreground-3">{displayName ? `模型 ${displayName}` : null}{displayName && explanationLabel ? ' · ' : ''}{explanationLabel ? `解释方式 ${explanationLabel}` : ''}</p>
    </div>
    {isJitline ? <p>提交分 = 300 棵随机森林的正类投票比例（未做概率校准），特征为新增/删除代码词袋（最多 1024 个词元）与 14 项提交特征；平台仅对合格表格模型提供校准后概率。</p> : null}
    {isLime
      ? <p>行分 = 该行正向 LIME 词元贡献之和，用于比较同一提交内哪一行更值得先看；没有行级训练标签，不是缺陷概率，0 分也不代表该行没有缺陷。</p>
      : kind === 'cls-attention'
        ? <p>行分 = 最后一层 CLS 注意力之和，仅用于行级排序；不是缺陷概率。</p>
        : kind === 'line-classifier-score'
          ? <p>行分 = HAN 行分类分，仅用于行级排序；不是缺陷概率。</p>
          : null}
    <p>文件列表的分数取该文件涉及提交的最高分；没有单独的文件级模型或文件级概率。</p>
    {kind === 'line-classifier-score' || kind === 'cls-attention'
      ? <p>遮挡均值特征解释仅适用于使用 14 项提交特征的表格模型（如逻辑回归、随机森林、MLP 等）；当前模型提供行级排序分。</p>
      : null}
    {ranking.isPending ? <p role="status" className="text-foreground-3">正在读取已保存的行级排序…</p> : null}
    {ranking.error ? <div role="alert" className="grid gap-1.5">
      <p className="text-rose-deep">{ranking.error.message}</p>
      <Button type="button" size="xs" variant="outline" className="justify-self-start" onClick={() => void ranking.refetch()}>重试</Button>
    </div> : null}
    {evidence.isPending && evidencePath && !ranking.isPending ? <p role="status" className="text-foreground-3">正在读取词元证据…</p> : null}
    {evidence.error ? <p role="alert" className="text-rose-deep">词元证据读取失败：{evidence.error.message}</p> : null}
    {coverageText ? <p>本次覆盖：{coverageText}{coverage?.truncated ? `；其中 ${coverage.truncated} 行超出模型输入上限` : ''}</p> : null}
    {data || evidence.isSuccess ? <>
      {isLime
        ? best
          ? <p>正向贡献最高行：<code>{best.path}:{best.line}</code>（行分 {formatScoreNumber(best.score)}{best.shareTotal > 0 && best.score > 0 ? `，占本提交正分合计 ${Math.round(best.score / best.shareTotal * 100)}%` : ''}）</p>
          : <p role="status">该提交没有正向词元贡献。</p>
        : best
          ? <p>最高分行：<code>{best.path}:{best.line}</code>（行分 {formatScoreNumber(best.score)}）</p>
          : <p role="status">该提交在保存的行级证据中没有行分。</p>}
      {best?.text ? <code className="block break-all whitespace-pre-wrap rounded-sm bg-sunken px-2 py-1 text-[11px] text-foreground-2">{best.text}</code> : null}
      {tokens.length ? <p className="break-all text-foreground-3">
        {isLime ? '主要正向词元' : kind === 'cls-attention' ? '注意力较高词元' : '词元'}：{tokens.map(token => `${token.token} ${formatSignedScore(token.weight)}`).join(' · ')}
      </p> : null}
    </> : null}
    <p className="text-foreground-3">逐行证据见文件阅读区右侧「行级排序」。</p>
  </section>
}
