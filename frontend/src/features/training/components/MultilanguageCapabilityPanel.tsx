import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { FailureNotice, LoadingNotice } from '@/components/shared/Feedback'
import { multilanguageCapabilities, type MultilanguageCapabilities } from '@/features/training/multilanguageClient'
import { BookOpenText } from 'lucide-react'
import { useEffect, useState } from 'react'

const LANGUAGE_STATUS: Record<string, string> = {
  exploratory: '探索性',
  'single-repository-research': '单仓库研究',
  insufficient: '样本不足',
}

const METHOD_STATUS: Record<string, string> = {
  'research-baseline': '研究基线',
  'author-input-only': '仅作者输入',
  'research-preview': '研究预览',
}

const EVIDENCE_STATUS: Record<string, string> = {
  completed: '已完成',
  failed: '失败',
  'not-run': '未运行',
}

const QUALITY_STATUS: Record<string, string> = {
  pass: '通过',
  attention: '注意',
  problem: '问题',
  'not-recorded': '未记录',
}

const number = new Intl.NumberFormat('zh-CN')

function metric(value: number | null): string {
  return value === null ? '—' : value.toFixed(4)
}

export function MultilanguageCapabilityPanel() {
  const [data, setData] = useState<MultilanguageCapabilities | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    multilanguageCapabilities(controller.signal).then(result => {
      if (controller.signal.aborted) return
      setData(result)
      setError(null)
    }).catch(failure => {
      if (controller.signal.aborted) return
      setError(failure)
    })
    return () => controller.abort()
  }, [reload])

  if (error !== null) return <section className="grid gap-3" aria-labelledby="multilanguage-evidence">
    <h2 id="multilanguage-evidence" className="text-base font-semibold text-foreground">多语言证据</h2>
    <FailureNotice error={error} onRetry={() => setReload(value => value + 1)}/>
  </section>

  if (data === null) return <section className="grid gap-3" aria-labelledby="multilanguage-evidence">
    <h2 id="multilanguage-evidence" className="text-base font-semibold text-foreground">多语言证据</h2>
    <LoadingNotice label="正在读取七语言能力摘要"/>
  </section>

  return <section className="grid gap-4 rounded-lg border border-border-soft bg-card p-4 sm:p-5" aria-labelledby="multilanguage-evidence">
    <header className="flex min-w-0 flex-wrap items-start justify-between gap-3">
      <div className="grid min-w-0 gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="multilanguage-evidence" className="text-base font-semibold text-foreground">多语言证据</h2>
          <Badge variant="outline" className="border-amber/30 bg-amber-soft text-amber-deep">研究与试用</Badge>
        </div>
      </div>
      <Button asChild size="sm" variant="outline">
        <a href="#/docs/multilanguage-capabilities?section=unified-intersection-validation"><BookOpenText aria-hidden="true"/>查看证据</a>
      </Button>
    </header>

    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4" aria-label="七语言证据">
      {data.languages.map(language => <article key={language.id} className="grid min-w-0 content-start gap-2 rounded-md border border-border-soft p-3">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-medium text-foreground">{language.label}</h3>
          <Badge variant="outline" className="border-amber/25 bg-amber-soft text-amber-deep">{LANGUAGE_STATUS[language.status] ?? language.status}</Badge>
        </div>
        <p className="truncate text-[11px] text-foreground-3" title={language.repository}>{language.repository}</p>
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] [&>div]:grid [&>div]:min-w-0 [&_dt]:text-foreground-4 [&_dd]:m-0 [&_dd]:break-words [&_dd]:font-mono [&_dd]:text-foreground-2">
          <div><dt>成熟记录</dt><dd>{number.format(language.records)}</dd></div>
          <div><dt>测试正例</dt><dd>{number.format(language.testPositives)}</dd></div>
          <div><dt>AP</dt><dd>{metric(language.commitAveragePrecision)}</dd></div>
          <div><dt>ROC-AUC</dt><dd>{metric(language.commitRocAuc)}</dd></div>
          <div><dt>候选行</dt><dd>{number.format(language.candidateLines)}</dd></div>
          <div><dt>含正例提交</dt><dd>{number.format(language.commitsWithCandidatesPositive)}</dd></div>
        </dl>
        <p className="text-[11px] leading-4 text-foreground-3">{language.reason}</p>
      </article>)}
    </div>

    <div className="grid gap-2">
      <h3 className="text-xs font-medium text-foreground-2">方法能力</h3>
      <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
        {data.methods.map(method => {
          const line = method.id === 'kamei' || method.id === 'deepjit'
            ? '不提供'
            : method.lineLanguages.length ? `${method.lineLanguages.length} 种语言` : '未覆盖'
          return <div key={method.id} className="grid min-w-0 content-start gap-1 rounded-md border border-border-soft px-3 py-2.5">
            <div className="flex min-w-0 flex-wrap items-center justify-between gap-1.5">
              <strong className="text-xs font-medium text-foreground">{method.label}</strong>
              <span className="text-[10px] text-amber-deep">{METHOD_STATUS[method.status] ?? method.status}</span>
            </div>
            <p className="text-[11px] text-foreground-3">提交级：{method.commitLanguages.length ? `${method.commitLanguages.length} 种语言` : '未覆盖'} · 行级：{line}</p>
            <p className="text-[11px] leading-4 text-foreground-4">{method.reason}</p>
            {method.trainingInput && method.workspaceAccess ? <dl className="mt-1 grid gap-1 border-t border-border-soft pt-1.5 text-[11px] leading-4">
              <div><dt className="font-medium">训练所需数据</dt><dd className="m-0 text-foreground-3">{method.trainingInput}</dd></div>
              <div><dt className="font-medium">使用入口</dt><dd className="m-0 text-foreground-3">{method.workspaceAccess}</dd></div>
            </dl> : null}
          </div>
        })}
      </div>
    </div>

    <ul className="grid gap-1 border-t border-border-soft pt-3 text-[11px] leading-4 text-foreground-3">
      {data.boundaries.map(item => <li key={item}>{item}</li>)}
    </ul>

    {data.endToEndEvidence ? <div className="grid gap-2 border-t border-border-soft pt-3" aria-label="端到端验证">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-medium text-foreground-2">端到端验证</h3>
        <span className="text-[11px] text-foreground-4">{data.endToEndEvidence.validatedAt} · {data.endToEndEvidence.protocol}</span>
      </div>
      <div className="grid gap-2 xl:grid-cols-3">
        {data.endToEndEvidence.repositories.map(repo => <article key={repo.id} className="grid min-w-0 content-start gap-2 rounded-md border border-border-soft p-3">
          <header className="grid min-w-0 gap-0.5">
            <div className="flex min-w-0 flex-wrap items-center justify-between gap-1.5">
              <strong className="text-sm font-medium text-foreground">{repo.language}</strong>
              <span className="text-[10px] text-foreground-4">{repo.revision.slice(0, 12)}</span>
            </div>
            <span className="truncate text-[11px] text-foreground-3" title={repo.repository}>{repo.repository}</span>
            <span className="text-[11px] text-foreground-4">{repo.window} · {repo.datasetVersion}</span>
          </header>
          <dl className="grid grid-cols-3 gap-x-3 gap-y-1 text-[11px] [&>div]:grid [&>div]:min-w-0 [&_dt]:text-foreground-4 [&_dd]:m-0 [&_dd]:font-mono [&_dd]:text-foreground-2">
            <div><dt>样本</dt><dd>{number.format(repo.records)}</dd></div>
            <div><dt>正例</dt><dd>{number.format(repo.positives)}</dd></div>
            <div><dt>成熟</dt><dd>{number.format(repo.eligibleRecords)}</dd></div>
            <div><dt>测试成员</dt><dd>{number.format(repo.testMembers)}</dd></div>
            <div><dt>测试正例</dt><dd>{number.format(repo.testPositives)}</dd></div>
            <div><dt>文本/截断</dt><dd>{number.format(repo.textRecords)} / {number.format(repo.textTruncated)}</dd></div>
          </dl>
          <span className="text-[10px] text-foreground-4">质量 完整性 {QUALITY_STATUS[repo.quality.completeness] ?? repo.quality.completeness} · 一致性 {QUALITY_STATUS[repo.quality.consistency] ?? repo.quality.consistency} · 准确性 {QUALITY_STATUS[repo.quality.accuracy] ?? repo.quality.accuracy}</span>
          <span className="text-[10px] text-foreground-4">PR #{repo.pr.number} · {repo.pr.headSha.slice(0, 12)} · 提交 {number.format(repo.pr.scoredCommits)}/{number.format(repo.pr.totalCommits)} · 行 {number.format(repo.pr.scoredLines)}</span>
          {(repo.branchAnalysis || repo.predictionEvaluation) ? <div className="grid gap-0.5 text-[11px] leading-4 text-foreground-3">
            {repo.branchAnalysis ? <span>分支分析：{repo.branchAnalysis}</span> : null}
            {repo.predictionEvaluation ? <span>预测评估：{repo.predictionEvaluation}</span> : null}
          </div> : null}
          <div className="grid gap-1.5">
            {repo.methods.map(method => <div key={method.method} className="grid gap-1 rounded-sm border border-border-soft/70 px-2 py-1.5">
              <div className="flex min-w-0 flex-wrap items-center justify-between gap-1.5">
                <span className="text-[11px] font-medium text-foreground">{method.label}</span>
                <span className="text-[10px] text-foreground-4">{EVIDENCE_STATUS[method.status] ?? method.status}{method.seconds === null ? '' : ` · ${method.seconds.toFixed(1)} s`}</span>
              </div>
              {method.status === 'completed' ? <div className="grid gap-0.5">
                <dl className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[11px] [&>div]:grid [&>div]:min-w-0 [&_dt]:text-foreground-4 [&_dd]:m-0 [&_dd]:font-mono [&_dd]:text-foreground-2">
                  <div><dt>AP</dt><dd>{metric(method.averagePrecision)}</dd></div>
                  <div><dt>ROC-AUC</dt><dd>{metric(method.rocAuc)}</dd></div>
                  <div><dt>Recall@20%</dt><dd>{metric(method.recall20Loc)}</dd></div>
                  <div><dt>Popt</dt><dd>{metric(method.popt)}</dd></div>
                </dl>
                <span className="text-[10px] text-foreground-4">样本 {method.records === null ? '未记录' : number.format(method.records)} · 正例 {method.positives === null ? '未记录' : number.format(method.positives)}</span>
              </div> : <p className="m-0 text-[11px] leading-4 text-foreground-3">{method.reason ?? '未运行'}</p>}
            </div>)}
          </div>
          {repo.rigor ? <div className="grid gap-1 rounded-sm border border-border-soft/70 px-2 py-1.5" aria-label="统一交集与区间">
            <span className="text-[11px] text-foreground-3">统一交集 {number.format(repo.rigor.intersection.members)} 条 / {number.format(repo.rigor.intersection.positives)} 正例 · {number.format(repo.rigor.bootstrap.runs)} 次 · 种子 {repo.rigor.bootstrap.seed}</span>
            {repo.methods.map(method => {
              const item = repo.rigor?.methods[method.method]
              if (!item) return null
              return <div key={method.method} className="grid gap-0.5">
                <span className="text-[11px] font-medium text-foreground">{method.label}</span>
                <span className="text-[11px] text-foreground-3">AP {metric(item.metrics.averagePrecision)} [{metric(item.intervals.averagePrecision.low)}, {metric(item.intervals.averagePrecision.high)}] · Recall@20% {metric(item.metrics.recall20Loc)} [{metric(item.intervals.recall20Loc.low)}, {metric(item.intervals.recall20Loc.high)}]</span>
                {item.comparisonSummary ? <span className="text-[10px] text-foreground-4">{item.comparisonSummary}</span> : null}
              </div>
            })}
          </div> : null}
          {repo.limitations.length ? <ul className="grid gap-0.5 border-t border-border-soft pt-1.5 text-[11px] leading-4 text-foreground-4">
            {repo.limitations.map(item => <li key={item}>{item}</li>)}
          </ul> : null}
        </article>)}
      </div>
      <ul className="grid gap-1 text-[11px] leading-4 text-foreground-3">
        {data.endToEndEvidence.boundaries.map(item => <li key={item}>{item}</li>)}
      </ul>
    </div> : null}
  </section>
}
