import { contractFailed, finiteNumber, hexDigest, record, recordList, text } from '@/lib/apiContract'
import type { PRSnapshot } from '@/features/reviews/prReviewClient'

export type LineTier = 'top' | 'elevated' | 'baseline'

export const LINE_TIERS: LineTier[] = ['top', 'elevated', 'baseline']
export const TIER_LABELS: Record<LineTier, string> = {
  top: '前 10%',
  elevated: '10–30%',
  baseline: '其余已评分',
}
export const TIER_SHORT: Record<LineTier, string> = {
  top: '10%',
  elevated: '30%',
  baseline: '余',
}

export interface PRLineRankingLine {
  path: string
  line: number
  score: number
  rank: number
  tier: LineTier
  tieGroupSize: number
  commitId: string
  text: string
}

export interface PRLineRankingFile {
  path: string
  status: string
  reasonCodes: string[]
  scoredLines: number
  unscoredLines: number
  unmappedLines: number
  patchComplete: boolean
}

export interface PRLineRanking {
  snapshotId: string
  baseSha: string
  headSha: string
  syncId: string
  model: { modelId: string; name: string; method: string; sha256: string }
  explanationKind: string
  rule: { topPercent: number; elevatedPercent: number }
  population: { scoredLines: number; top: number; elevated: number; baseline: number; allTied: boolean }
  lines: PRLineRankingLine[]
  files: PRLineRankingFile[]
}

export const FILE_STATUS_LABELS: Record<string, string> = {
  scored: '已纳入 PR 行级排序',
  unscored: '行分不可用',
  'not-mapped': '新增行无法映射到目标侧',
  'not-in-analysis': '本次分析未覆盖此文件',
  'unsupported-language': '模型未声明此语言',
  'generated-or-skipped-path': '测试、文档或生成路径',
  binary: '二进制文件',
  deleted: '删除的文件',
  'patch-incomplete': '固定 patch 不完整',
  'no-added-lines': '没有新增或修改行',
  'not-in-fixed-patch': '不在固定 patch 的目标侧新增行',
}

export const REASON_LABELS: Record<string, string> = {
  truncated: '输入截断',
  'ambiguous-token-boundary': '词元边界无法映射',
  'no-token-contribution': '无词元贡献',
  rewritten: '目标行被后续提交改写',
  'absent-from-snapshot': '目标侧不存在',
  'not-in-fixed-patch': '不在固定 patch 的目标侧新增行',
  'no-added-code': '没有新增代码',
  'header-language-ambiguous': 'C/C++ 头文件无法判定',
  'header-language-unknown': 'C/C++ 头文件缺少语言提示',
  'merge-commit': '合并提交',
  'generated-or-skipped-path': '测试、文档或生成路径',
  'unsupported-language': '模型未声明此语言',
  binary: '二进制文件',
  deleted: '删除的文件',
  'patch-incomplete': '固定 patch 不完整',
  'no-added-lines': '没有新增或修改行',
}

function integer(value: unknown, message: string, minimum = 0): number {
  const parsed = finiteNumber(value, message)
  if (!Number.isSafeInteger(parsed) || parsed < minimum) contractFailed(message)
  return parsed
}

function tierOf(value: unknown): LineTier {
  if (value !== 'top' && value !== 'elevated' && value !== 'baseline') contractFailed('行级档位无法识别')
  return value
}

/** 固定 PR 分析的 PR 范围档位；身份或计数不一致即拒绝展示。 */
export function parseLineRanking(raw: unknown, source: PRSnapshot, syncId: string): PRLineRanking {
  const body = record(raw)
  if (body.schema !== 'pr-line-ranking-v1' || body.snapshotId !== source.snapshotId ||
      body.baseSha !== source.baseSha || body.headSha !== source.headSha || body.syncId !== syncId) {
    contractFailed('行级排序所属快照、运行或分析不一致')
  }
  const model = record(body.model)
  const explanation = record(body.explanation)
  const rule = record(body.rule)
  const population = record(body.population)
  const paths = new Set(source.files.map(file => file.path))
  const scoredLines = integer(population.scoredLines, '行级排序母数无效')
  const top = integer(population.top, '行级排序前 10% 计数无效')
  const elevated = integer(population.elevated, '行级排序 10%–30% 计数无效')
  const baseline = integer(population.baseline, '行级排序其余计数无效')
  if (top + elevated + baseline !== scoredLines) contractFailed('行级排序档位计数与母数不一致')
  const topPercent = integer(rule.topPercent, '行级排序档位比例无效', 1)
  const elevatedPercent = integer(rule.elevatedPercent, '行级排序档位比例无效', 1)
  if (topPercent >= elevatedPercent) contractFailed('行级排序档位比例无效')
  const lines = recordList(body.lines).map(rawLine => {
    const line = record(rawLine)
    const path = text(line.path)
    if (!paths.has(path)) contractFailed('行级排序包含当前快照之外的文件')
    const value: PRLineRankingLine = {
      path,
      line: integer(line.line, '行级排序行号无效', 1),
      score: finiteNumber(line.score, '行级排序分数无效'),
      rank: integer(line.rank, '行级排序名次无效', 1),
      tier: tierOf(line.tier),
      tieGroupSize: integer(line.tieGroupSize, '行级排序并列数无效', 1),
      commitId: text(line.commitId),
      text: typeof line.text === 'string' ? line.text : '',
    }
    if (value.rank > scoredLines || value.tieGroupSize > scoredLines) contractFailed('行级排序名次超出母数')
    return value
  })
  if (lines.length !== scoredLines) contractFailed('行级排序母数与行列表不一致')
  const seen = new Set<string>()
  for (const line of lines) {
    const key = `${line.path}:${line.line}`
    if (seen.has(key)) contractFailed('行级排序包含重复目标行')
    seen.add(key)
  }
  const counts = lines.reduce<Record<LineTier, number>>((value, line) => {
    value[line.tier] += 1
    return value
  }, { top: 0, elevated: 0, baseline: 0 })
  if (counts.top !== top || counts.elevated !== elevated || counts.baseline !== baseline) {
    contractFailed('行级排序档位计数与行列表不一致')
  }
  const files = recordList(body.files).map(rawFile => {
    const file = record(rawFile)
    const path = text(file.path)
    if (!paths.has(path)) contractFailed('行级排序文件列表包含当前快照之外的文件')
    return {
      path,
      status: text(file.status),
      reasonCodes: Array.isArray(file.reasonCodes) ? file.reasonCodes.map(item => text(item)) : [],
      scoredLines: integer(file.scoredLines, '文件行级排序计数无效'),
      unscoredLines: integer(file.unscoredLines, '文件未评分计数无效'),
      unmappedLines: integer(file.unmappedLines, '文件未映射计数无效'),
      patchComplete: file.patchComplete === true,
    }
  })
  return {
    snapshotId: source.snapshotId,
    baseSha: source.baseSha,
    headSha: source.headSha,
    syncId,
    model: {
      modelId: text(model.modelId), name: text(model.name), method: text(model.method),
      sha256: hexDigest(model.sha256),
    },
    explanationKind: typeof explanation.kind === 'string' ? explanation.kind : '',
    rule: { topPercent, elevatedPercent },
    population: { scoredLines, top, elevated, baseline, allTied: population.allTied === true },
    lines,
    files,
  }
}

export function rankingFile(ranking: PRLineRanking | undefined, path: string): PRLineRankingFile | undefined {
  return ranking?.files.find(file => file.path === path)
}

/** 只返回目标侧有档位的行，供 Diff 与面板共享。 */
export function rankingLinesByFile(ranking: PRLineRanking | undefined, path: string): Map<number, PRLineRankingLine> {
  const result = new Map<number, PRLineRankingLine>()
  for (const line of ranking?.lines ?? []) {
    if (line.path === path) result.set(line.line, line)
  }
  return result
}

export function fileStatusText(file: PRLineRankingFile | undefined): string {
  if (!file) return '本次分析未覆盖此文件'
  const label = FILE_STATUS_LABELS[file.status] ?? REASON_LABELS[file.status] ?? file.status
  const reasons = [...new Set(file.reasonCodes.map(reason => REASON_LABELS[reason] ?? reason))]
    .filter(reason => reason !== label)
  return reasons.length ? `${label} · ${reasons.join('、')}` : label
}

/** 行分最多保留 3 位有效数字，避免 2.9e-5 这类小分被固定小数位截成 0。 */
export function formatScoreNumber(value: number): string {
  if (!Number.isFinite(value)) return '—'
  if (value === 0) return '0'
  const text = value.toPrecision(3)
  if (text.includes('e')) return text
  return text.includes('.') ? text.replace(/\.?0+$/, '') : text
}

export function formatSignedScore(value: number): string {
  if (!Number.isFinite(value)) return '—'
  return `${value > 0 ? '+' : ''}${formatScoreNumber(value)}`
}

/** LIME 词元贡献模型里 0 表示该行没有推高分数的正向词元，不是缺陷概率。 */
export function formatLineScore(score: number | null, kind?: string): string {
  if (score === null) return '无行分'
  if (score === 0 && kind === 'lime-token-contribution') return '0（无正向贡献）'
  return formatScoreNumber(score)
}

export function lineScoreLegend(kind: string): string | null {
  if (kind === 'lime-token-contribution') {
    return '行分 = 该行正向 LIME 词元贡献之和，用于比较同一提交内哪一行更值得先看；不是缺陷概率。0 表示没有正向贡献词元（不代表该行无缺陷）；没有 LIME 词元贡献的行不参与排序。'
  }
  if (kind === 'cls-attention') return '行分 = 最后一层 CLS 注意力之和，不是缺陷概率；无行分的行不参与排序。'
  if (kind === 'line-classifier-score') return '行分 = HAN 行分类分，不是缺陷概率；无行分的行不参与排序。'
  return null
}

/** 行级排序按名次排列，第一条正分即 PR 内最高正分行。 */
export function highestPositiveLine(ranking: PRLineRanking | undefined): PRLineRankingLine | undefined {
  if (!ranking) return undefined
  for (const line of ranking.lines) {
    if (line.score > 0) return line
  }
  return undefined
}

export function positiveLinesByFile(ranking: PRLineRanking | undefined, path: string): PRLineRankingLine[] {
  return (ranking?.lines ?? []).filter(line => line.path === path && line.score > 0)
}
