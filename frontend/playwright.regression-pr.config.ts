import { defineConfig } from '@playwright/test'
import { delimiter } from 'node:path'

/** 持续回归专用：真实隔离服务 + 两个账户的 PR 续审旅程；shadcn 旅程复用同一隔离服务。 */
const python = process.env.JIT_PYTHON ?? '.venv\\Scripts\\python.exe'
const apiPort = Number(process.env.JIT_REGRESSION_API_PORT ?? 18860)
const webPort = Number(process.env.JIT_REGRESSION_WEB_PORT ?? 18861)
const apiOrigin = `http://127.0.0.1:${apiPort}`
process.env.JIT_REGRESSION_API = apiOrigin

export default defineConfig({
  testDir: './e2e',
  outputDir: '../docs/evidence/_run/regression-pr/results',
  timeout: 180_000,
  workers: 1,
  retries: 0,
  reporter: [
    ['list'],
    ['json', { outputFile: '../docs/evidence/_run/regression-pr/results.json' }],
  ],
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    browserName: 'chromium',
    channel: 'msedge',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'pr-account', testMatch: 'pr-account-continuation.spec.ts' },
    { name: 'guided-evidence', testMatch: 'guided-model-review-evidence.spec.ts' },
    { name: 'java-rules-suggestions', testMatch: 'java-rules-template-suggestions.spec.ts', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'line-ranking', testMatch: 'pr-line-ranking-highlight.spec.ts' },
    { name: 'deepseek-ai', testMatch: 'deepseek-ai-suggestions.spec.ts', use: { viewport: { width: 1440, height: 900 } } },
    {
      name: 'shadcn',
      testMatch: 'shadcn-workspaces.spec.ts',
      outputDir: '../docs/evidence/_run/shadcn-ui/results',
    },
  ],
  webServer: [
    {
      command: `${python} tests/project_review_preview.py --port ${apiPort}`,
      cwd: '../backend',
      env: {
        JIT_FRONTEND_PORT: String(webPort),
        JIT_REGRESSION_API: apiOrigin,
        PYTHONPATH: ['.', process.env.PYTHONPATH].filter(Boolean).join(delimiter),
        ...(process.env.JIT_PREVIEW_BASELINE ? { JIT_PREVIEW_BASELINE: process.env.JIT_PREVIEW_BASELINE } : {}),
      },
      port: apiPort,
      reuseExistingServer: false,
      timeout: 240_000,
    },
    {
      command: `node node_modules/vite/bin/vite.js --config vite.config.ts${process.env.JIT_VITE_BYPASS_LOCK === '1' ? ' --bypass-lock' : ''} .`,
      cwd: '.',
      env: {
        JIT_API_PROXY_TARGET: apiOrigin,
        JIT_FRONTEND_PORT: String(webPort),
      },
      port: webPort,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
})
