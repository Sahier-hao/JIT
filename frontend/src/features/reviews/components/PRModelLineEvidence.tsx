import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/native-select'
import type { SnapshotAnalysis } from '@/features/projects/useSnapshotAnalyses'
import type { PRCandidate, PRSnapshot } from '@/features/reviews/prReviewClient'
import {
  TIER_LABELS, formatLineScore, formatScoreNumber, formatSignedScore,
  highestPositiveLine, lineScoreLegend, positiveLinesByFile, type PRLineRanking, type PRLineRankingLine,
} from '@/features/reviews/lineRanking'
import {
  EXPLANATION_LABELS, readModelLineEvidence,
  type ModelLineEvidenceLine,
} from '@/features/reviews/modelLineEvidence'
import { useReviewAccount } from '@/features/reviews/reviewAccount'

const gapLabels: Record<string, string> = {
  truncated: '输入截断',
  'ambiguous-token-boundary': '词元边界无法映射',
  'no-token-contribution': '无词元贡献',
}

const skipLabels: Record<string, string> = {
  'unsupported-language': '模型未声明此语言',
  'generated-or-skipped-path': '测试、文档或生成路径',
  binary: '二进制文件',
  'merge-commit': '合并提交',
  'no-added-code': '没有新增代码',
  'header-language-ambiguous': 'C/C++ 头文件无法判定',
  'header-language-unknown': 'C/C++ 头文件缺少语言提示',
}

const hintLabels: Record<string, string> = {
  'source-extension': '按本次改动的源文件后缀判定',
  'model-declared-language': '按模型声明的唯一 C/C++ 语言判定',
  'ambiguous-source-extensions': '同时出现 C 与 C++ 源文件，头文件不猜测',
  'no-source-hint': '没有 C/C++ 源文件可判定',
}

export function PRModelLineEvidence({ source, path, runs, selectedCommit, onLocate, onAdd, onAi, selectedRunId, onSelectRun, tierByLine, focusLine, ranking, onOpenLocation }: {
  source: PRSnapshot
  path: string
  runs: SnapshotAnalysis[]
  selectedCommit: string | null
  onLocate: (line: number) => void
  onAdd: (candidate: PRCandidate) => void
  onAi?: (line: number) => void
  selectedRunId?: string
  onSelectRun?: (runId: string) => void
  tierByLine?: ReadonlyMap<number, PRLineRankingLine>
  focusLine?: number | null
  ranking?: PRLineRanking
  onOpenLocation?: (path: string, line: number) => void
}) {
  const [internalRun, setInternalRun] = useState<string>()
  const run = runs.find(item => item.sync.syncId === (selectedRunId ?? internalRun)) ?? runs[0]
  const runId = run.sync.syncId
  const focusRef = useRef<HTMLLIElement>(null)
  const account = useReviewAccount()
  const evidence = useQuery({
    queryKey: ['pr-model-line-evidence', account.account, account.generation, source.snapshotId, source.headSha, runId, path, selectedCommit],
    queryFn: ({ signal }) => readModelLineEvidence(source, path, runId, selectedCommit, signal),
    retry: false,
  })
  const value = evidence.data
  useEffect(() => {
    if (focusLine == null) return
    const row = focusRef.current
    row?.focus({ preventScroll: true })
    row?.scrollIntoView({ block: 'center' })
  }, [focusLine, value])
  const bestPositive = highestPositiveLine(ranking)
  const currentFilePositive = positiveLinesByFile(ranking, path)
  const evidenceLines = value ? value.commits.flatMap(commit => commit.lines) : []
  const rankingHasCurrentFile = Boolean(ranking?.lines.some(line => line.path === path))
  const currentFileHasPositive = ranking ? currentFilePositive.length > 0 : evidenceLines.some(line => line.score !== null && line.score > 0)
  const hasCurrentFileLines = rankingHasCurrentFile || evidenceLines.length > 0
  const showNoPositive = Boolean(value && value.kind !== 'commit-message' && hasCurrentFileLines && !currentFileHasPositive)
  const legend = value ? lineScoreLegend(value.kind) : null
  return <div className="space-y-3 p-4" aria-label="已保存的模型行级排序">
    {runs.length > 1 ? <NativeSelect value={runId} onChange={event => {
      setInternalRun(event.target.value)
      onSelectRun?.(event.target.value)
    }} aria-label="行级分析记录">
      {runs.map(item => <option key={item.sync.syncId} value={item.sync.syncId}>{item.sync.createdAt} · {item.sync.syncId.slice(0, 8)}</option>)}
    </NativeSelect> : null}
    {evidence.isPending ? <p className="text-xs text-foreground-3" role="status">正在读取已保存的行级排序</p> : null}
    {evidence.error ? <div role="alert" className="space-y-2 text-xs"><p>{evidence.error.message}</p><Button size="sm" variant="outline" onClick={() => void evidence.refetch()}>重试</Button></div> : null}
    {value ? <>
      <div className="text-xs text-foreground-3"><b className="text-foreground">{value.model.name}</b> · {EXPLANATION_LABELS[value.kind]}<br/>
        <code title={value.model.sha256}>{value.model.sha256.slice(0, 12)}</code> · 运行 <code title={runId}>{runId.slice(0, 8)}</code>
      </div>
      {legend ? <p data-testid="line-score-legend" className="rounded-sm border border-border-soft bg-soft px-2.5 py-2 text-xs leading-5 text-foreground-2">{legend}</p> : null}
      {showNoPositive ? <div role="status" className="rounded-sm border border-amber/30 bg-amber-soft px-2.5 py-2 text-xs leading-5 text-amber-deep">
        当前文件没有正向贡献行{bestPositive ? `；本 PR 有正分的行在其他文件：${bestPositive.path}:${bestPositive.line} 最高（${formatScoreNumber(bestPositive.score)}）` : ''}。
        {bestPositive && onOpenLocation ? <Button type="button" size="xs" variant="outline" className="ml-2"
          onClick={() => onOpenLocation(bestPositive.path, bestPositive.line)}>打开 {bestPositive.path}:{bestPositive.line}</Button> : null}
      </div> : null}
      {value.headerHintState && value.headerHintState !== 'no-source-hint' ? <p className="text-xs text-foreground-3">
        C/C++ 头文件：{value.headerHint ? `${value.headerHint.toUpperCase()} · ` : ''}{hintLabels[value.headerHintState] ?? value.headerHintState}
      </p> : null}
      {value.kind === 'commit-message' ? <p className="text-xs text-foreground-3">该版本读取提交说明，提供提交分。</p> : null}
      {value.kind !== 'commit-message' && !value.commits.length ? <p className="text-xs text-foreground-3">这次运行未覆盖当前文件或提交。</p> : null}
      {value.kind !== 'commit-message' && value.commits.map(commit => {
        const entries = commit.lines.map((line, index) => ({ line, index }))
        const noTokenEntries = entries.filter(({ line }) => line.score === null && line.reason === 'no-token-contribution')
        const visibleEntries = entries.filter(({ line }) => !(line.score === null && line.reason === 'no-token-contribution'))
        const focusedInNoToken = noTokenEntries.some(({ line }) => line.mapped !== null && line.mapped === focusLine)
        const coverage = commit.coverage
        function renderLine({ line, index }: { line: ModelLineEvidenceLine; index: number }) {
          const rank = line.mapped === null ? undefined : tierByLine?.get(line.mapped)
          const tier = rank?.commitId === commit.sha && line.score !== null ? rank : undefined
          const focused = line.mapped !== null && focusLine === line.mapped
          const rankLabel = tier ? `PR 第 ${tier.rank} 位` : `本提交排序第 ${index + 1} 位`
          const summaryPrefix = line.score === null
            ? (line.reason === 'no-token-contribution' ? '未匹配到 LIME 词元' : (gapLabels[line.reason ?? ''] ?? '无行分'))
            : rankLabel
          return <li key={`${line.side}:${line.path}:${line.line}`} className="py-2 text-xs data-[focused=true]:bg-accent-soft"
            ref={focused ? focusRef : undefined} tabIndex={focused ? -1 : undefined}
            data-ranking-line={line.mapped === null ? undefined : `head:${line.mapped}`}
            data-focused={focused ? 'true' : undefined}>
            <details open={focused || undefined}>
              <summary className="cursor-pointer text-foreground-2">{summaryPrefix} · {line.mapped !== null ? `目标侧 ${line.mapped} 行` : `原${line.side === 'head' ? '提交' : '父提交'} ${line.line} 行`}{line.score === null ? null : ` · ${formatLineScore(line.score, value!.kind)}`}{tier ? ` · ${TIER_LABELS[tier.tier]}` : ''}</summary>
              <code className="my-1 block break-all whitespace-pre-wrap text-foreground-2">{line.source}</code>
              {line.mapped === null ? <p className="text-foreground-3">原始位置 <code>{line.revision.slice(0, 12)}:{line.path}:{line.line}</code></p> : null}
              {line.tokens.length ? <p className="break-all text-foreground-3">{line.tokens.map(token => `${token.token} ${formatSignedScore(token.weight)}`).join(' · ')}</p> : null}
            </details>
            {line.mapped !== null ? <div className="mt-1.5 flex flex-wrap gap-2">
              <Button size="xs" variant="outline" onClick={() => onLocate(line.mapped!)}>定位第 {line.mapped} 行</Button>
              {onAi ? <Button size="xs" variant="outline" onClick={() => onAi(line.mapped!)}>AI 修复建议</Button> : null}
              {line.score !== null ? <Button size="xs" variant="ghost" onClick={() => onAdd({ side: 'head', path, line: line.mapped!,
                ruleId: value!.model.id, ruleVersion: runId, evidenceKind: 'model-line', message: `${value!.model.name} · ${rankLabel}${tier ? ` · ${TIER_LABELS[tier.tier]}` : ''}`,
                evidence: `${commit.sha} · ${path}:${line.mapped} · ${EXPLANATION_LABELS[value!.kind]} ${line.score} · 权重 ${value!.model.sha256}\n${line.source}` })}>加入审查记录</Button> : null}
            </div> : null}
          </li>
        }
        return <section key={commit.sha}>
          <h3 className="mb-1 text-xs font-medium"><code>{commit.sha.slice(0, 12)}</code> · {commit.lines.filter(line => line.mapped !== null).length}/{commit.lines.length} 行可定位</h3>
          {coverage?.covered != null && coverage.candidates != null ? <p className="text-xs text-foreground-3">
            {coverage.covered}/{coverage.candidates} {value!.kind === 'lime-token-contribution' ? '行有词元贡献并参与排序' : '行已覆盖并参与排序'}
            {coverage.candidates > coverage.covered ? `（其余 ${coverage.candidates - coverage.covered} 行不计入排序）` : ''}
          </p> : null}
          {coverage?.truncated ? <p className="text-xs text-foreground-3">提交中 {coverage.truncated} 行超出模型输入上限</p> : null}
          {commit.skipped.length ? <details className="mb-2 text-xs text-foreground-3">
            <summary className="cursor-pointer">未纳入文件 {commit.skipped.length}</summary>
            <ul className="mt-1 grid gap-0.5">
              {commit.skipped.map(item => <li key={`${item.path}:${item.reason}`} className="break-all">
                <code>{item.path}</code> · {skipLabels[item.reason] ?? item.reason}
              </li>)}
            </ul>
          </details> : null}
          <ol className="max-h-96 divide-y divide-border-soft overflow-auto">
            {visibleEntries.map(renderLine)}
          </ol>
          {noTokenEntries.length ? <details className="mt-1 rounded-sm border border-border-soft" open={focusedInNoToken || undefined}>
            <summary className="cursor-pointer px-2.5 py-1.5 text-xs text-foreground-3">
              无词元贡献 {noTokenEntries.length} 行（该行没有出现在 LIME 解释中的词元，不计入排序）
            </summary>
            <ol className="divide-y divide-border-soft overflow-auto px-2.5">
              {noTokenEntries.map(renderLine)}
            </ol>
          </details> : null}
        </section>
      })}
    </> : null}
  </div>
}
