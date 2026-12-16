import { defineConfig } from '@playwright/test'

// 课程验收专用：连接由 acceptance_test/scripts/run_acceptance.mjs 启动的
// 生产构建（vite preview）与隔离 FastAPI，不使用 Vite dev。
const frontendPort = Number(process.env.JIT_ACCEPTANCE_FRONTEND_PORT ?? 4283)
const servicePort = Number(process.env.JIT_ACCEPTANCE_SERVICE_PORT ?? 4284)

export default defineConfig({
  testDir: './e2e/acceptance',
  globalSetup: './e2e/repository-setup.ts',
  outputDir: '../acceptance_test/execution_records/traces',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 30_000 },
  reporter: [
    ['list'],
    ['json', { outputFile: '../acceptance_test/execution_records/playwright-results.json' }],
  ],
  use: {
    baseURL: `http://127.0.0.1:${frontendPort}`,
    browserName: 'chromium',
    channel: 'msedge',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'acceptance' }],
  metadata: {
    servicePort,
    frontendPort,
    mode: 'production-preview',
  },
})
