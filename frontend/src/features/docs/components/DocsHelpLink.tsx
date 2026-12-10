import { BookOpenText } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { hashFor } from '@/app/navigation'
import { DOC_ARTICLES } from '@/features/docs/catalog'

interface HelpEntry { article: string; section: string; label: string }

const RELATED: Record<string, HelpEntry[]> = {
  'reading-results:commit-score': [
    { article: 'reading-results', section: 'commit-score', label: '提交级风险分是什么' },
    { article: 'reading-results', section: 'file-order', label: '文件阅读顺序怎么看' },
    { article: 'reading-results', section: 'explanation-and-evidence', label: '解释、修复证据和分数不要混在一起' },
    { article: 'reading-results', section: 'when-to-ignore', label: '什么时候应该忽略分数' },
    { article: 'labels-and-metrics', section: 'thresholds', label: '缺陷阈值与两个风险分档' },
  ],
  'reading-results:code-clues': [
    { article: 'reading-results', section: 'code-clues', label: '代码线索先看哪一层' },
    { article: 'reading-results', section: 'static-rules', label: '静态规则命中是什么' },
    { article: 'reading-results', section: 'line-research', label: '行级研究排序是什么' },
    { article: 'reading-results', section: 'explanation-and-evidence', label: '解释、修复证据和分数不要混在一起' },
  ],
  'labels-and-metrics:evaluation-metrics': [
    { article: 'labels-and-metrics', section: 'evaluation-metrics', label: '评估指标各自回答什么' },
    { article: 'labels-and-metrics', section: 'formal-vs-exploratory', label: '正式评估与探索性复核' },
    { article: 'labels-and-metrics', section: 'uncovered', label: '未覆盖、未评分和标签不足' },
    { article: 'labels-and-metrics', section: 'thresholds', label: '缺陷阈值与两个风险分档' },
  ],
  'references:commit-level-methods': [
    { article: 'references', section: 'commit-level-methods', label: '提交级方法论文与来源' },
    { article: 'reading-results', section: 'commit-score', label: '提交级风险分是什么' },
  ],
}

function articleTitle(slug: string): string {
  return DOC_ARTICLES.find(item => item.slug === slug)?.title ?? slug
}

export function DocsHelpLink({ article, section, label, newTab = true, className }: {
  article: string
  section: string
  label: string
  newTab?: boolean
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const primary: HelpEntry = { article, section, label }
  const entries = RELATED[`${article}:${section}`] ?? [primary]
  return <>
    <Button variant="link" size="sm" type="button" className={className} onClick={() => setOpen(true)}>
      <BookOpenText aria-hidden="true" size={14}/>{label}
    </Button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent aria-describedby={undefined} className="max-w-lg">
        <DialogHeader><DialogTitle>{label}</DialogTitle></DialogHeader>
        <ul className="grid gap-1" aria-label="相关文档">
          {entries.map(entry => <li key={`${entry.article}:${entry.section}`}>
            <a
              className="flex min-w-0 flex-col rounded-sm px-2 py-1.5 text-sm text-accent underline-offset-2 hover:bg-hover hover:underline"
              href={hashFor({ name: 'docs', slug: entry.article, section: entry.section })}
              target={newTab ? '_blank' : undefined}
              rel={newTab ? 'noopener noreferrer' : undefined}
              onClick={() => { if (!newTab) setOpen(false) }}
            >
              <span>{entry.label}</span>
              <span className="text-[11px] text-foreground-4">{articleTitle(entry.article)}</span>
            </a>
          </li>)}
        </ul>
        <a className="text-xs text-foreground-3 underline-offset-2 hover:text-foreground hover:underline"
          href={hashFor({ name: 'docs' })} target={newTab ? '_blank' : undefined}
          rel={newTab ? 'noopener noreferrer' : undefined}>全部文档</a>
      </DialogContent>
    </Dialog>
  </>
}
