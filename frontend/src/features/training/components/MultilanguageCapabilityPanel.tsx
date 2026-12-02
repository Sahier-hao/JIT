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
        <p className="text-xs leading-5 text-foreground-3">项目的可选模型随任务、输入和管理员开放状态变化。</p>
      </div>
      <Button asChild size="sm" variant="outline">
        <a href="#/docs/multilanguage-capabilities?section=method-capabilities"><BookOpenText aria-hidden="true"/>模型与入口</a>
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
  </section>
}
