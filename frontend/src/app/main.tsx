import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../index.css'
import App from '@/app/App'
import { parseHash } from '@/app/navigation'
import { preloadRoutePage } from '@/app/routePages'
import { startLcpSettlement } from '@/lib/lcp'
import { startWebFontActivation } from '@/lib/fontLoader'

// 入口脚本执行时立即预取当前地址对应的页面分块，与登录校验并行。
preloadRoutePage(parseHash(window.location.hash || '#/').name)
startLcpSettlement()
startWebFontActivation()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
