import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { NativeSelect } from '@/components/ui/native-select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { featureLabel } from '@/features/predictions/featureLabels'
import {
  generatePredictionExplanation, predictionExplanationMethods, predictionExplanationNarrative, predictionExplanations,
  type PredictionExplanation, type PredictionExplanationMethod, type PredictionRecord,
} from '@/features/predictions/predictionClient'
import { useEffect, useRef, useState } from 'react'

function explanationUnitLabel(unit: PredictionExplanation['unit']): string {
  if (unit === 'probability') return '概率变化'
  if (unit === 'logit') return 'log-odds 变化'
  if (unit === 'local-weight') return '局部代理权重'
  return '梯度贡献'
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function PredictionExplanationBars({ explanation }: { explanation: PredictionExplanation }) {
  const max = Math.max(...explanation.items.map(item => Math.abs(item.delta)), 0)
  if (!max) return null
  return <ol className="grid gap-1.5" aria-label={`特征贡献图（${explanationUnitLabel(explanation.unit)}）`}>
    {explanation.items.map(item => {
      const half = Math.max(2, Math.round((Math.abs(item.delta) / max) * 50))
      return <li key={item.feature} className="grid grid-cols-[minmax(100px,150px)_minmax(0,1fr)_76px] items-center gap-2 text-xs">
        <span className="truncate" title={item.feature}>{featureLabel(item.feature)}（{item.feature}）</span>
        <span className="relative h-2 overflow-hidden rounded-sm bg-strong" aria-hidden="true">
          <i className="absolute inset-y-0 left-1/2 w-px bg-border-soft"/>
          <i className={cn('absolute inset-y-0', item.delta > 0 ? 'bg-rose' : 'bg-teal')}
            style={{ left: item.delta > 0 ? '50%' : `${50 - half}%`, width: `${half}%` }}/>
        </span>
        <span className={cn('text-right font-mono tabular-nums', item.delta > 0 ? 'text-rose-deep' : 'text-teal-deep')}>
          {item.delta > 0 ? '+' : ''}{item.delta.toFixed(5)}
        </span>
      </li>
    })}
  </ol>
}

function PredictionExplanationDialog({ batchId, record }: { batchId: string; record: PredictionRecord }) {
  const [loading, setLoading] = useState(true)
  const [methods, setMethods] = useState<PredictionExplanationMethod[]>([])
  const [saved, setSaved] = useState<PredictionExplanation[]>(record.explanations)
  const [selectedMethod, setSelectedMethod] = useState(record.explanations[0]?.method ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [llmEnabled, setLlmEnabled] = useState(false)
  const [narrative, setNarrative] = useState<{ fallback: boolean; reason: string | null; sentences: { text: string; evidenceIds: string[] }[] } | null>(null)
  const request = useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    Promise.all([
      predictionExplanationMethods(batchId, record.predictionId, controller.signal),
      predictionExplanations(batchId, record.predictionId, controller.signal),
    ]).then(([directory, items]) => {
      if (controller.signal.aborted) return
      setMethods(directory.methods)
      setSaved(items)
      const selected = items.find(item => item.status === 'supported')?.method
        ?? (directory.methods.some(item => item.method === directory.defaultMethod)
          ? directory.defaultMethod
          : directory.methods[0]?.method ?? '')
      setSelectedMethod(selected)
      setLoading(false)
    }).catch((failure) => {
      if (controller.signal.aborted) return
      setError(errorMessage(failure, '解释读取失败'))
      setLoading(false)
    })
    return () => {
      controller.abort()
      request.current?.abort()
      request.current = null
    }
  }, [batchId, record.predictionId])

  const selectedSaved = saved.find(item => item.method === selectedMethod)
  const selectedMeta = methods.find(item => item.method === selectedMethod)

  async function generate() {
    if (!selectedMethod || busy || !selectedMeta) return
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    try {
      const result = await generatePredictionExplanation(
        batchId, record.predictionId, selectedMethod, controller.signal,
      )
      if (controller.signal.aborted) return
      setSaved(previous => {
        const found = previous.some(item => item.method === result.method)
        return found
          ? previous.map(item => item.method === result.method ? result : item)
          : [...previous, result]
      })
    } catch (failure) {
      if (!controller.signal.aborted) setError(errorMessage(failure, '解释生成失败'))
    } finally {
      if (request.current === controller) request.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  async function loadNarrative() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      setNarrative(await predictionExplanationNarrative(
        batchId, record.predictionId, llmEnabled,
      ))
    } catch (failure) {
      setError(errorMessage(failure, '辅助叙述读取失败'))
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <p role="status">正在读取记录级解释方法…</p>
  if (error && !saved.length) return <div role="alert"><p>{error}</p><Button type="button" size="sm" variant="outline" onClick={generate}>重试</Button></div>

  const options = [...methods]
  for (const item of saved) {
    if (!options.some(option => option.method === item.method)) {
      options.push({
        method: item.method,
        name: item.method,
        unit: item.unit,
        baseline: item.baselineSource ?? '',
        cost: '历史保存',
        costClass: 'medium',
        deterministic: false,
        limitations: item.limitations,
      })
    }
  }

  return <div className="grid gap-3">
    <div className="grid gap-2 rounded-lg border border-border-soft bg-sunken/40 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs font-medium" htmlFor={`prediction-method-${record.predictionId}`}>解释方法</label>
        <NativeSelect
          id={`prediction-method-${record.predictionId}`}
          value={selectedMethod}
          disabled={busy}
          onChange={event => { setSelectedMethod(event.target.value); setNarrative(null) }}
        >
          {options.map(option => <option key={option.method} value={option.method}>
            {option.name}（{explanationUnitLabel(option.unit)}）
          </option>)}
        </NativeSelect>
        {!methods.length ? <Badge variant="outline">模型不可用 · 仅看已保存结果</Badge> : null}
      </div>
      {selectedMeta ? <div className="grid gap-1 text-[11px] text-foreground-3">
        <span>{selectedMeta.cost} · 成本 {selectedMeta.costClass} · {selectedMeta.deterministic ? '固定种子可复现' : '非确定近似'}</span>
        <span>基线：{selectedMeta.baseline}</span>
        <span>{selectedMeta.limitations.join('；')}</span>
      </div> : null}
    </div>

    {selectedSaved?.status === 'supported' ? <div className="grid gap-3">
      <p className="text-sm leading-6">{selectedSaved.featureSummary ?? selectedSaved.summary}</p>
      <PredictionExplanationBars explanation={selectedSaved}/>
      <Table>
        <caption className="sr-only">{selectedSaved.method} 的图表等价贡献表</caption>
        <TableHeader><TableRow>
          <TableHead>特征</TableHead><TableHead>本次值</TableHead><TableHead>基线</TableHead>
          <TableHead>带符号贡献（{explanationUnitLabel(selectedSaved.unit)}）</TableHead><TableHead>方向</TableHead>
        </TableRow></TableHeader>
        <TableBody>{selectedSaved.items.map(item => <TableRow key={item.feature}>
          <TableHead scope="row">{featureLabel(item.feature)} <code className="font-mono text-[10px]">{item.feature}</code></TableHead>
          <TableCell className="tabular-nums">{item.value.toFixed(4)}</TableCell>
          <TableCell className="tabular-nums">{item.baseline.toFixed(4)}</TableCell>
          <TableCell className="tabular-nums">{item.delta > 0 ? '+' : ''}{item.delta.toFixed(6)}</TableCell>
          <TableCell>{item.direction === 'increases' ? '推高' : '拉低'}</TableCell>
        </TableRow>)}</TableBody>
      </Table>
      <div className="grid gap-1 text-xs text-foreground-3">
        <span>基线口径：{selectedSaved.baselineSource ?? '未提供'}</span>
        {selectedSaved.contributionTotal != null ? <span>贡献合计：{selectedSaved.contributionTotal.toFixed(6)}（仅限当前方法单位）</span> : null}
        {selectedSaved.stability?.status === 'unstable' ? <span className="text-amber-deep">合法扰动下主要特征排序不稳定。</span> : null}
        <span>解释描述模型敏感度，不是缺陷原因、因果结论或代码定位。</span>
      </div>
    </div> : selectedSaved?.status === 'not-supported' ? <div role="status">
      <p>{selectedSaved.reason ?? '该方法当前不可用，原分数保持不变。'}</p>
      <Button type="button" size="sm" variant="outline" disabled={busy || !selectedMeta} onClick={() => void generate()}>
        {busy ? '正在生成…' : '重试生成'}
      </Button>
    </div> : selectedMeta ? <div>
      <p>尚未生成该方法。新方法会独立保存，不覆盖其他解释或原预测分数。</p>
      <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void generate()}>
        {busy ? '正在生成…' : '显式生成解释'}
      </Button>
    </div> : <p role="status">当前没有可选择或已保存的解释方法。</p>}

    {error ? <p role="alert" className="text-xs text-rose">{error}</p> : null}
    {saved.some(item => item.status === 'supported') ? <section className="grid gap-2 rounded-lg border border-border-soft p-3">
      <label className="flex items-center gap-2 text-xs">
        <input type="checkbox" checked={llmEnabled} onChange={event => { setLlmEnabled(event.target.checked); setNarrative(null) }}/>
        允许把已保存证据发送给已配置的语言模型
      </label>
      <Button type="button" size="sm" variant="outline" className="justify-self-start" disabled={busy} onClick={() => void loadNarrative()}>
        {llmEnabled ? '生成证据约束叙述' : '查看模板摘要'}
      </Button>
      {narrative ? <div className="grid gap-1 text-xs" role="status">
        <strong>{narrative.fallback ? '模板回退' : '辅助说明'}</strong>
        {narrative.reason ? <span>{narrative.reason}</span> : null}
        {narrative.sentences.map((sentence, index) => <p key={`${sentence.text}-${index}`} className="rounded-sm bg-sunken p-2">
          {sentence.text}<span className="mt-1 block break-all font-mono text-[10px] text-foreground-4">证据：{sentence.evidenceIds.join('、') || '模板摘要'}</span>
        </p>)}
      </div> : null}
    </section> : null}
  </div>
}

/** 记录级特征归因对话框：仅在打开解释时加载，避免首屏携带对话框运行时。 */
export function PredictionExplanationOverlay({ batchId, record, scoreLabel, onClose }: {
  batchId: string
  record: PredictionRecord
  scoreLabel: string
  onClose: () => void
}) {
  return <Dialog open onOpenChange={next => { if (!next) onClose() }}>
    <DialogContent className="max-w-2xl">
      <DialogHeader>
        <DialogTitle>特征归因</DialogTitle>
        <DialogDescription>
          {`${record.recordId} · ${scoreLabel} ${record.risk == null ? '未评分' : record.risk.toFixed(4)}`}
        </DialogDescription>
      </DialogHeader>
      <PredictionExplanationDialog key={record.predictionId} batchId={batchId} record={record}/>
    </DialogContent>
  </Dialog>
}
