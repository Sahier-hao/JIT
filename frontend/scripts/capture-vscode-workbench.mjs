import { chromium } from '@playwright/test'
import { createRequire } from 'node:module'
import { mkdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '..', '..')
const { parseReport } = require(path.join(root, 'vscode-extension', 'out', 'report.js'))
const { renderWorkbench } = require(path.join(root, 'vscode-extension', 'out', 'workbench.js'))
const fixture = JSON.parse(readFileSync(
  path.join(root, 'vscode-extension', 'scripts', 'fixtures', 'sample-report-v2.json'),
  'utf8',
))
const report = parseReport(fixture)
const output = path.join(
  root, 'docs', 'evidence', 'upgrade-xai-and-ide-review-workbench', 'screenshots',
)
mkdirSync(output, { recursive: true })
const browser = await chromium.launch({ channel: 'msedge' })
const page = await browser.newPage({ viewport: { width: 1180, height: 900 } })
await page.addInitScript(() => {
  globalThis.acquireVsCodeApi = () => ({ postMessage() {} })
})
const preview = renderWorkbench(report, {
  state: 'match',
  message: '报告提交与当前 HEAD 一致。',
}, 'workbench-preview').replace(
  ':root { color-scheme: light dark; }',
  `:root {
    color-scheme: light;
    --vscode-foreground: #24292f; --vscode-sideBar-background: #f6f8fa;
    --vscode-editorWidget-background: #ffffff; --vscode-widget-border: #d0d7de;
    --vscode-descriptionForeground: #57606a; --vscode-focusBorder: #0969da;
    --vscode-button-background: #0969da; --vscode-button-foreground: #ffffff;
    --vscode-button-hoverBackground: #0757ba; --vscode-dropdown-background: #ffffff;
    --vscode-dropdown-foreground: #24292f; --vscode-dropdown-border: #d0d7de;
    --vscode-notifications-background: #ddf4ff; --vscode-notificationsInfoIcon-foreground: #0969da;
    --vscode-notificationsWarningIcon-foreground: #9a6700; --vscode-progressBar-background: #eaeef2;
    --vscode-charts-red: #cf222e; --vscode-charts-blue: #0969da;
    --vscode-textLink-foreground: #0969da; --vscode-textBlockQuote-background: #f6f8fa;
  }`,
)
await page.setContent(preview, { waitUntil: 'load' })
await page.screenshot({ path: path.join(output, 'workbench-desktop.png'), fullPage: true })
const desktopOverflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
await page.locator('.method-select').selectOption('linear-logodds-v1')
await page.screenshot({ path: path.join(output, 'workbench-multi-method.png'), fullPage: true })
await page.setViewportSize({ width: 390, height: 844 })
await page.screenshot({ path: path.join(output, 'workbench-narrow.png'), fullPage: true })
const narrowOverflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
await browser.close()
if (desktopOverflow > 0 || narrowOverflow > 0) {
  throw new Error(`工作台截图出现页面级横向溢出：desktop=${desktopOverflow}, narrow=${narrowOverflow}`)
}
process.stdout.write(JSON.stringify({ desktopOverflow, narrowOverflow, output }, null, 2))
