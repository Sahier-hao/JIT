import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../index.css'
import App from '@/app/App'
import { parseHash } from '@/app/navigation'
import { preloadRoutePage } from '@/app/routePages'
import { adoptBootPrefetch } from '@/lib/bootPrefetch'

// 先接管入口 HTML 的首屏预取，再并行加载当前路由页面分块与渲染应用。
adoptBootPrefetch()
preloadRoutePage(parseHash(window.location.hash || '#/').name)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
