/**
 * 项目图表的共享封装：ECharts 模块按需注册、SVG 渲染、主题令牌与尺寸管理。
 * 页面只负责把数据编译成 option，并补充各自的键盘与下钻行为。
 */
import { useEffect, useRef, useState } from 'react'
import { BarChart, LineChart, PieChart, type BarSeriesOption, type LineSeriesOption, type PieSeriesOption } from 'echarts/charts'
import { AxisPointerComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, MarkPointComponent, TooltipComponent, type AxisPointerComponentOption, type GridComponentOption, type LegendComponentOption, type TooltipComponentOption } from 'echarts/components'
import { init, use as registerCharts, type ComposeOption, type ECharts } from 'echarts/core'
import { SVGRenderer } from 'echarts/renderers'

registerCharts([BarChart, LineChart, PieChart, GridComponent, TooltipComponent, AxisPointerComponent, MarkAreaComponent, MarkLineComponent, MarkPointComponent, LegendComponent, SVGRenderer])

export type ChartOption = ComposeOption<BarSeriesOption | LineSeriesOption | PieSeriesOption | GridComponentOption | TooltipComponentOption | AxisPointerComponentOption | LegendComponentOption>

export interface ChartColors {
  series: string
  seriesInk: string
  grid: string
  axis: string
  text: string
  textStrong: string
  surface: string
  border: string
  categorical: string[]
  other: string
}

// 分类色来自数据可视化规范的已验证顺序；浅色下部分色相低于 3:1，由可见图例与等价表格提供补偿。
const LIGHT_CATEGORICAL = ['#1F5D4C', '#8A6524', '#5E7A39', '#9E4550', '#414946', '#88908D']
const DARK_CATEGORICAL = ['#86C4AD', '#D8B071', '#B5C889', '#E79398', '#A9B4B0', '#A0A9A6']
const LIGHT: ChartColors = { series: '#1F5D4C', seriesInk: '#164537', grid: '#E4E7E5', axis: '#BDC4C1', text: '#5F6865', textStrong: '#101413', surface: '#FFFFFF', border: '#BDC4C1', categorical: LIGHT_CATEGORICAL, other: '#88908D' }
const DARK: ChartColors = { series: '#86C4AD', seriesInk: '#B7DFD0', grid: '#232927', axis: '#323A38', text: '#A0A9A6', textStrong: '#EDF1EF', surface: '#0E1211', border: '#323A38', categorical: DARK_CATEGORICAL, other: '#A0A9A6' }

function readColors(): ChartColors {
  const fallback = document.documentElement.dataset.theme === 'charcoal' ? DARK : LIGHT
  const style = getComputedStyle(document.documentElement)
  const token = (name: string, value: string) => style.getPropertyValue(name).trim() || value
  return {
    series: token('--project-series', fallback.series),
    seriesInk: token('--project-series-ink', fallback.seriesInk),
    grid: token('--line', fallback.grid),
    axis: token('--line-strong', fallback.axis),
    text: token('--fg-3', fallback.text),
    textStrong: token('--fg', fallback.textStrong),
    surface: token('--card', fallback.surface),
    border: token('--line-strong', fallback.border),
    categorical: fallback.categorical,
    other: fallback.other,
  }
}

/** 跟随 html[data-theme] 重建图表配色；主题令牌是唯一来源。 */
export function useChartColors(): ChartColors {
  const [colors, setColors] = useState<ChartColors>(readColors)
  useEffect(() => {
    const observer = new MutationObserver(() => setColors(readColors()))
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => observer.disconnect()
  }, [])
  return colors
}

export function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char] ?? char))
}

export function EChartCanvas({ option, height = 240, label, onChart, className = 'ui-chart' }: {
  option: ChartOption
  height?: number
  label: string
  onChart?: (chart: ECharts) => void
  className?: string
}) {
  const host = useRef<HTMLDivElement>(null)
  const instance = useRef<ECharts | null>(null)
  const ready = useRef(onChart)
  useEffect(() => { ready.current = onChart }, [onChart])
  useEffect(() => {
    const element = host.current
    if (!element) return
    // 量图表自身：父元素可能是整个栅格容器（例如 160px 图表列旁边还有图例），按其宽度会把图画到列外。
    // 容器自带 min-w-0 与 overflow-hidden，窗口变窄时自身宽度会跟着布局变化。
    const measure = () => Math.max(160, Math.round(element.getBoundingClientRect().width) || 640)
    const width = measure()
    const chart = init(element, undefined, { renderer: 'svg', width, height })
    instance.current = chart
    ready.current?.(chart)
    const resize = () => {
      const next = measure()
      chart.resize({ width: next, height })
    }
    window.addEventListener('resize', resize)
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(resize)
    observer?.observe(element)
    return () => { observer?.disconnect(); window.removeEventListener('resize', resize); chart.dispose(); instance.current = null }
  }, [height])
  useEffect(() => { instance.current?.setOption(option, { notMerge: true }) }, [option])
  return <div ref={host} className={`${className} min-w-0 overflow-hidden`} style={{ height }} role="img" aria-label={label}/>
}

/** 提示框与坐标轴共用同一套主题；只接受已校验的数字与日期文本。 */
export function chartTooltip(colors: ChartColors): ChartOption['tooltip'] {
  return {
    trigger: 'axis',
    confine: true,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    padding: [8, 10],
    textStyle: { color: colors.textStrong, fontSize: 12, lineHeight: 19 },
    extraCssText: 'border-radius:8px;box-shadow:0 8px 24px rgba(15,23,42,.12);',
    axisPointer: { type: 'line', lineStyle: { color: colors.axis, width: 1 } },
  }
}
