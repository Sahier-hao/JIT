import { FailureNotice } from '@/components/shared/Feedback'
import { DocsHelpLink } from '@/features/docs/components/DocsHelpLink'
import type { SnapshotAnalyses } from '@/features/projects/useSnapshotAnalyses'
import { useReviewAccount } from '@/features/reviews/reviewAccount'
import { PRReportDownload } from '@/features/reviews/components/PRReportDownload'
import { cn } from '@/lib/utils'

/** 风险概览：一行摘要 + 旧版绑定说明；提交搜索与逐提交解释在只读详情内完成。 */
export function PRModelClues({ analysis, exportSnapshotId }: { analysis: SnapshotAnalyses; exportSnapshotId?: string }) {
  const { primary, topRisk, coverage, running, modelName, calibrated, error } = analysis
  const { account, generation } = useReviewAccount()
  const tone = primary ? 'bg-teal' : running ? 'bg-blue' : 'bg-foreground-4'
  return <div className="flex flex-wrap items-center gap-2 rounded-sm border border-border-soft bg-soft px-3 py-2 text-xs" data-testid="pr-risk-line" data-state={primary ? 'ready' : running ? 'running' : 'empty'}>
    <span className={cn('size-1.5 rounded-full', tone)} aria-hidden="true"/>
    <span className="text-foreground-3" title="提交分最高值；文件列表按文件涉及提交的最高分排序，没有单独的文件级模型">{calibrated ? '校准后概率' : '模型分数（未校准），不是缺陷概率'}</span>
    <span className="text-sm font-medium text-foreground" title="提交分最高值；文件列表按文件涉及提交的最高分排序，没有单独的文件级模型">{primary ? (topRisk == null ? `${coverage} 有分数 · 无可用分数` : `${coverage} 有分数 · 提交最高 ${topRisk.toFixed(3)}`) : running ? '分析中' : '尚无分数'}</span>
    {primary?.unscoredCommits ? <span className="text-foreground-3">{primary.unscoredCommits} 条未评分（缺少代码文本）</span> : null}
    {modelName ? <span className="text-foreground-3">{modelName}</span> : null}
    {primary?.sync.featureSchemaVersion?.startsWith('deepjit-message-') ? <span className="text-foreground-3">读取提交说明</span> : null}
    {primary?.sync.featureSchemaVersion === 'codebert-semantic-pr-v1' ? <span className="text-foreground-3">读取固定 patch 代码文本</span> : null}
    <DocsHelpLink article="reading-results" section="code-clues" label="怎么看代码线索" className="ml-auto h-auto px-0 text-xs"/>
    {primary?.sync.runId && primary.sync.modelId && exportSnapshotId ? <PRReportDownload
      key={JSON.stringify([exportSnapshotId, primary.sync.syncId, account, generation])}
      snapshotId={exportSnapshotId} syncId={primary.sync.syncId}/> : null}
    {error ? <span className="w-full" role="alert"><FailureNotice error={error}/></span> : null}
    {primary?.bindingKind === 'legacy-head-v1' ? <details className="w-full rounded-sm border border-border-soft">
      <summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-2">旧版 HEAD 绑定</summary>
      <div className="border-t border-border-soft p-2.5">
        <p className="text-xs leading-body text-foreground-3">可读取实际固定 HEAD 与已保存评分；不能据此认定具有新版任务的独占基准版本、提交前模型绑定。</p>
        {primary.bindingLimitations.length ? <ul className="mt-1 list-disc pl-5 text-xs text-foreground-3">{primary.bindingLimitations.map((limitation, index) => <li key={index}>{limitation}</li>)}</ul> : null}
      </div>
    </details> : null}
  </div>
}
