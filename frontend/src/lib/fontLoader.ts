/**
 * 仓库内置 Inter 字体属于非关键资源：首屏使用系统字族完成内容绘制，
 * 页面主要内容就绪并绘制后（不由任何性能观察指标触发）再启用内置字体。
 */
let activated = false

export function activateWebFont(): void {
  if (activated || typeof document === 'undefined') return
  activated = true
  document.documentElement.classList.add('jit-fonts-ready')
}
