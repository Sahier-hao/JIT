import { onLcpSettled } from '@/lib/lcp'

/** LCP 稳定后再启用仓库内置 Inter，字体下载不进入首屏关键依赖图。 */
export function startWebFontActivation(): void {
  if (typeof document === 'undefined') return
  onLcpSettled(() => {
    window.setTimeout(() => { document.documentElement.classList.add('jit-fonts-ready') }, 16)
  })
}
