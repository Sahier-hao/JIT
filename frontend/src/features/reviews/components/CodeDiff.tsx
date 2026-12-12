import { useMemo, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Diff, parseDiff, tokenize, type ChangeData, type GutterOptions } from 'react-diff-view'
import 'react-diff-view/style/index.css'
import { refractor } from 'refractor'
import jsx from 'refractor/jsx'
import tsx from 'refractor/tsx'
import docker from 'refractor/docker'

import type { PRFile } from '@/features/reviews/prReviewClient'
import { TIER_LABELS, TIER_SHORT, type LineTier } from '@/features/reviews/lineRanking'
import { cn } from '@/lib/utils'

/* refractor 默认只注册基础语言集，tsx / jsx / docker 这类要显式登记，
 * 否则 languageOf 会退回 markup，代码就变成单色。 */
for (const language of [jsx, tsx, docker]) {
  if (!refractor.registered(language.displayName)) refractor.register(language)
}

type Side = 'base' | 'head'

const LANGUAGES: Record<string, string> = {
  py: 'python', ts: 'typescript', tsx: 'typescript', js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript',
  json: 'json', css: 'css', scss: 'scss', html: 'markup', xml: 'markup', md: 'markdown', yml: 'yaml', yaml: 'yaml',
  sh: 'bash', bash: 'bash', sql: 'sql', toml: 'ini', ini: 'ini', c: 'c', h: 'c', cpp: 'cpp', go: 'go', rs: 'rust',
}

function languageOf(path: string) {
  const name = path.split('/').pop() ?? ''
  if (name === 'Dockerfile') return 'docker'
  const extension = name.includes('.') ? name.split('.').pop()!.toLowerCase() : ''
  const language = LANGUAGES[extension] ?? 'markup'
  return refractor.registered(language) ? language : 'markup'
}

/**
 * react-diff-view 的 tokenize 期望 `refractor.highlight()` 直接返回节点数组，
 * 而 refractor 5 返回的是 `{type: 'root', children}` 的 Root 节点，两者拼在一起会
 * 在 `for...of` 上抛 “Invalid attempt to iterate non-iterable instance”。
 * 这里只做一层适配，分词仍然交给 refractor（100+ 语言、Prism 语法）。
 */
const REFRACTOR_NODES = {
  highlight: (value: string, language: string) =>
    (refractor.highlight(value, language) as unknown as { children: unknown[] }).children,
} as unknown as typeof refractor

function diffText(file: PRFile) {
  const previous = file.previousPath ?? file.path
  const header = [
    `diff --git a/${previous} b/${file.path}`,
    file.status === 'added' ? 'new file mode 100644' : '',
    file.status === 'removed' ? 'deleted file mode 100644' : '',
    `--- ${file.status === 'added' ? '/dev/null' : `a/${previous}`}`,
    `+++ ${file.status === 'removed' ? '/dev/null' : `b/${file.path}`}`,
  ].filter(Boolean)
  const patch = file.patch ?? ''
  return `${header.join('\n')}\n${patch}${patch.endsWith('\n') ? '' : '\n'}`
}

const diffTypeOf = (file: PRFile) => file.status === 'added' ? 'add'
  : file.status === 'removed' ? 'delete'
  : file.status === 'renamed' ? 'rename'
  : file.status === 'copied' ? 'copy'
  : 'modify'

/** 基准侧行号：删除行用它自己那行的号，新增行在基准侧不存在。 */
function baseLine(change: ChangeData) {
  return change.type === 'insert' ? null : change.type === 'delete' ? change.lineNumber : change.oldLineNumber
}

/** 目标侧行号：新增行用它自己那行的号，删除行在目标侧不存在。 */
function headLine(change: ChangeData) {
  return change.type === 'delete' ? null : change.type === 'insert' ? change.lineNumber : change.newLineNumber
}

/** 真实 GitHub patch 交给 react-diff-view：行号、语法高亮、统一/并排切换都由它负责。 */
export function CodeDiff({ file, view, onAnchor, location, renderMarker, tierOf, onTierClick }: {
  file: PRFile
  view: 'unified' | 'split'
  onAnchor?: (side: Side, line: number) => void
  location?: { side: Side; line: number }
  renderMarker?: (side: Side, line: number) => ReactNode
  tierOf?: (side: Side, line: number) => LineTier | undefined
  onTierClick?: (side: Side, line: number) => void
}) {
  const parsed = useMemo(() => {
    try {
      const [entry] = parseDiff(diffText(file), { nearbySequences: 'zip' })
      return entry ? { hunks: entry.hunks, type: diffTypeOf(file) as 'add' | 'delete' | 'modify' | 'rename' | 'copy' } : null
    } catch {
      return null
    }
  }, [file])
  const tokens = useMemo(() => {
    if (!parsed) return null
    try {
      // 语法着色交给 refractor（100+ 语言），行内增删由 react-diff-view 自带样式负责。
      return tokenize(parsed.hunks, {
        highlight: true,
        refractor: REFRACTOR_NODES,
        language: languageOf(file.path),
      })
    } catch {
      return null
    }
  }, [parsed, file.path])
  if (!parsed || !parsed.hunks.length) {
    return <p className="p-4 text-xs leading-body text-foreground-3">这个文件没有可解析的改动行（可能是二进制、重命名或超出接口上限）。请到 GitHub 核对原文件。</p>
  }
  const focused = (change: ChangeData) => {
    if (!location) return false
    return location.side === 'head' ? headLine(change) === location.line : baseLine(change) === location.line
  }
  const tierOfChange = (change: ChangeData) => {
    const line = headLine(change)
    return change.type !== 'insert' || line == null ? undefined : tierOf?.('head', line)
  }
  const tierOfChanges = (changes: ChangeData[]) =>
    changes.map(tierOfChange).find((value): value is LineTier => value !== undefined)
  const renderGutter = ({ change, side }: GutterOptions) => {
    const number = side === 'old' ? baseLine(change) : headLine(change)
    if (number == null) return null
    const target: 'base' | 'head' = side === 'old' ? 'base' : 'head'
    const active = location?.side === target && location.line === number
    const tier = target === 'head' && change.type === 'insert' ? tierOf?.('head', number) : undefined
    return <span className="flex items-center justify-end gap-1" data-code-line={`${target}:${number}`}>
      {renderMarker?.(target, number)}
      {tier ? <button type="button" data-tier={tier}
        className={cn('wb-line-tier-marker rounded-sm border px-1 font-mono text-[10px] leading-4 tabular-nums',
          tier === 'top' && 'border-rose/40 bg-rose-soft text-rose-deep',
          tier === 'elevated' && 'border-amber/40 bg-amber-soft text-amber-deep',
          tier === 'baseline' && 'border-accent/30 bg-accent-soft text-accent')}
        aria-label={`目标第 ${number} 行，行级研究排序 ${TIER_LABELS[tier]}`}
        title={`行级研究排序 ${TIER_LABELS[tier]}，不是缺陷概率`}
        aria-current={active ? 'location' : undefined}
        onClick={() => onTierClick?.('head', number)}>{TIER_SHORT[tier]}</button> : null}
      {onAnchor ? <Button variant="ghost"
        type="button"
        className="wb-gutter-number h-auto min-h-0 rounded-none border-0 bg-transparent px-1 text-right font-mono text-[11px] text-foreground-4 shadow-none hover:text-accent"
        data-focused={active ? 'true' : undefined}
        aria-label={`关联 ${file.path}:${target}:${number}`}
        onClick={() => onAnchor(target, number)}
      >{number}</Button> : <span className="px-1 font-mono text-[11px] text-foreground-4">{number}</span>}
    </span>
  }
  /* react-diff-view 不渲染 @@ 块头，也没有折叠区间；每块单独成表并在上面标出位置。 */
  return <div className="overflow-auto">
    {parsed.hunks.map((hunk, index) => <div className="wb-hunk border-b border-border-soft last:border-b-0" key={`${hunk.oldStart}-${hunk.newStart}-${index}`}>
      <div className="wb-hunk-head sticky top-0 z-10 flex items-center gap-2 border-b border-border-soft bg-sunken px-2 py-1 font-mono text-[11px] text-foreground-3">
        <code>{hunk.content.trim() || `@@ -${hunk.oldStart},${hunk.oldLines} +${hunk.newStart},${hunk.newLines} @@`}</code>
      </div>
      <Diff
        viewType={view}
        diffType={parsed.type}
        hunks={[hunk]}
        tokens={tokens}
        gutterType="default"
        renderGutter={renderGutter}
        generateAnchorID={change => {
          const head = headLine(change)
          if (head != null) return `line-head-${head}`
          const base = baseLine(change)
          return base == null ? undefined : `line-base-${base}`
        }}
        generateLineClassName={({ changes }) => cn(
          changes.some(change => focused(change)) && 'is-focused',
          tierOfChanges(changes) ? `wb-line-tier-${tierOfChanges(changes)}` : undefined,
        )}
      />
    </div>)}
  </div>
}
