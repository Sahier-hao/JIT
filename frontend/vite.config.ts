import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'

// 端口与 `/api` 代理目标参数化（任务 1.2，设计 D8）。
// 默认仍是历史行为：前端 4173、代理 127.0.0.1:8000。
// 隔离浏览器验收入口通过 JIT_FRONTEND_PORT / JIT_API_PROXY_TARGET 把代理指向自有后端，
// 因此隔离运行既不复用、也不会停止正在运行的默认预览或开发服务。
const port = Number(process.env.JIT_FRONTEND_PORT ?? 4173)
const apiTarget = process.env.JIT_API_PROXY_TARGET ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: {
    rolldownOptions: {
      output: {
        // 图标按单个文件拆包会产生几十个 200B 请求，在慢网下放大了延迟；合并为一个图标分块。
        codeSplitting: {
          groups: [
            // 首屏入口直接使用的图标与运行时单独成组，其余页面的图标随各页面分块按需加载。
            {
              name: 'icons-core',
              test: /node_modules[\\/]lucide-react[\\/]dist[\\/]esm[\\/](icons[\\/](bell|book-open-text|chart-no-axes-combined|clipboard-check|code-xml|database|folder|menu|palette|scan-search|sparkles|trending-up|sliders-horizontal|chevron-down|chevron-left|chevron-right|user-round|loader-circle|circle-alert|inbox|eye|eye-off|triangle-alert|circle-check|clock-3|download|refresh-cw|search|shield-alert|table-2|trash|upload|git-branch|gauge|calendar-days|check|copy|info|list-checks|shield-check|x|external-link|file-archive|circle-question-mark)\.mjs|Icon\.mjs|createLucideIcon\.mjs|context\.mjs|shared[\\/])/,
              priority: 20,
            },
            { name: 'icons', test: /node_modules[\\/]lucide-react/, priority: 10 },
          ],
        },
      },
    },
  },
  server: { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': apiTarget } },
  preview: { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': apiTarget } },
})
