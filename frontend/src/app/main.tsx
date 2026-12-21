// 网页启动入口。index.html 提供空的 root 节点，这里把 React 组件树挂进去。
// 第一次读可以从最下面的 App 开始，沿着 App → Workspace → WorkspaceRoutes 找页面。
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../index.css'
import App from '@/app/App'
import { parseHash } from '@/app/navigation'
import { preloadRoutePage } from '@/app/routePages'
import { adoptBootPrefetch } from '@/lib/bootPrefetch'

// 先接管入口 HTML 的首屏预取，再并行加载当前路由页面分块与渲染应用。
adoptBootPrefetch()
// 刷新详情页时，地址里已经有目标页面。提前下载它的代码，可以和确认登录状态同时进行。
preloadRoutePage(parseHash(window.location.hash || '#/').name)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
