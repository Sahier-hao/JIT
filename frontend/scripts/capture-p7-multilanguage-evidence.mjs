/**
 * Capture P7 end-to-end evidence screenshots from an isolated frontend/backend pair.
 *
 * Required env: P7_E2E_USERNAME, P7_E2E_PASSWORD.
 * Optional: P7_FRONTEND_URL (default http://127.0.0.1:4174),
 *           P7_EVIDENCE_DIR (default ../docs/evidence/add-multilanguage-end-to-end-evidence/screenshots),
 *           P7_PROJECT_ID, P7_SNAPSHOT_ID, P7_BATCH_ID, P7_EXPERIMENT_ID.
 */
import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const base = process.env.P7_FRONTEND_URL ?? 'http://127.0.0.1:4174'
const out = resolve(here, process.env.P7_EVIDENCE_DIR
  ?? '../../docs/evidence/add-multilanguage-end-to-end-evidence/screenshots')
const username = process.env.P7_E2E_USERNAME
const password = process.env.P7_E2E_PASSWORD
if (!username || !password) throw new Error('需要 P7_E2E_USERNAME 和 P7_E2E_PASSWORD')

async function login(page) {
  await page.goto(`${base}/#/login?role=user`)
  await page.getByLabel('用户账户名').fill(username)
  await page.getByLabel('用户密码').fill(password)
  await page.getByRole('button', { name: '登录' }).click()
  await page.getByRole('heading', { name: '项目', level: 1 }).waitFor({ timeout: 30000 })
}

async function shot(page, name, locator) {
  const target = resolve(out, `${name}.png`)
  if (locator) {
    await locator.scrollIntoViewIfNeeded()
    await locator.screenshot({ path: target })
  } else {
    await page.screenshot({ path: target, fullPage: false })
  }
  console.log(`captured ${target}`)
}

async function main() {
  await mkdir(out, { recursive: true })
  const browser = await chromium.launch()
  try {
    for (const theme of ['concrete', 'charcoal']) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
      await context.addInitScript(value => localStorage.setItem('jit.theme', value), theme)
      const page = await context.newPage()
      await login(page)
      await page.goto(`${base}/#/algorithms`)
      const panel = page.locator('[aria-label="端到端验证"]')
      await panel.waitFor({ timeout: 30000 })
      await shot(page, `algorithms-end-to-end-${theme}`, panel)
      await page.goto(`${base}/#/my-training`)
      await page.getByRole('heading', { name: '我的训练', level: 1 }).waitFor({ timeout: 30000 })
      await page.getByText('逻辑回归', { exact: false }).first().waitFor({ timeout: 30000 })
      await page.waitForTimeout(1000)
      await shot(page, `my-training-${theme}`)
      await page.goto(`${base}/#/my-models`)
      await page.getByRole('heading', { name: '模型库', level: 1 }).waitFor({ timeout: 30000 })
      await page.getByText('逻辑回归 · kamei14-git-v2').first().waitFor({ timeout: 30000 })
      await page.waitForTimeout(1000)
      await shot(page, `my-models-${theme}`)
      if (process.env.P7_PROJECT_ID) {
        await page.goto(`${base}/#/projects/${process.env.P7_PROJECT_ID}/analyses`)
        await page.waitForTimeout(5000)
        await shot(page, `branch-analysis-${theme}`)
      }
      if (process.env.P7_SNAPSHOT_ID && process.env.P7_PROJECT_ID
          && process.env.P7_PR_OWNER && process.env.P7_PR_NAME && process.env.P7_PR_NUMBER) {
        await page.goto(`${base}/#/projects/${process.env.P7_PROJECT_ID}/prs/${process.env.P7_PR_OWNER}/${process.env.P7_PR_NAME}/${process.env.P7_PR_NUMBER}?snapshotId=${process.env.P7_SNAPSHOT_ID}&mode=preview`)
        const lineButton = page.getByRole('button', { name: '行级排序', exact: true }).first()
        await lineButton.waitFor({ timeout: 30000 })
        await lineButton.click()
        await page.waitForTimeout(2500)
        await shot(page, `pr-line-ranking-${theme}`)
      }
      if (process.env.P7_BATCH_ID) {
        await page.goto(`${base}/#/my-evaluation?batchId=${process.env.P7_BATCH_ID}&source=prediction&partition=test&splitPreset=temporal-70-15-15`)
        await page.getByRole('heading').first().waitFor({ timeout: 30000 })
        await shot(page, `prediction-evaluation-${theme}`)
      }
      await context.close()
    }
  } finally {
    await browser.close()
  }
}

main().catch(error => { console.error(error); process.exit(1) })
