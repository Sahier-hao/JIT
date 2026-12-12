import { expect, test, type Page } from '@playwright/test'
import { ensureDir, runEvidenceDir, runScreenshotDir } from '../evidence.ts'
import { loginOrCreateUser } from './support/user-session.ts'

const api = process.env.JIT_REGRESSION_API ?? 'http://127.0.0.1:18860'

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

test('PR diff uses PR-wide line tiers, toggles and locates the ranking panel', async ({ page }, info) => {
  test.setTimeout(180_000)
  await loginOrCreateUser(page)
  const seeded = await page.request.post(`${api}/__test/seed-line-ranking`)
  expect(seeded.ok()).toBeTruthy()
  const fixture = await seeded.json()
  const snapshot = await (await page.request.get(
    `/api/v1/pr-snapshots/${fixture.snapshotId}`,
  )).json()
  expect(fixture.scoredLines).toBeGreaterThan(10)
  expect(fixture.syncId).toBeTruthy()
  expect(snapshot.headSha).toBeTruthy()

  await page.goto(`/#/reviews/preview/project/2?snapshotId=${snapshot.snapshotId}&mode=preview`)
  const toggle = page.getByRole('switch', { name: '行级排序高亮' })
  await expect(toggle).toBeVisible()
  await expect(toggle).toBeChecked()
  const legend = page.getByLabel('行级研究排序图例')
  await expect(legend).toBeVisible()
  await expect(legend).toContainText('前 10%')
  await expect(legend).toContainText('10–30%')

  const top = page.getByRole('button', { name: /行级研究排序 前 10%/ }).first()
  await expect(top).toBeVisible()
  const line = Number((await top.getAttribute('aria-label'))?.match(/目标第 (\d+) 行/)?.[1])
  expect(Number.isSafeInteger(line)).toBe(true)
  await top.click()
  await expect(page.getByRole('tab', { name: '行级排序' })).toHaveAttribute('data-state', 'active')
  await expect(page.locator(`[data-ranking-line="head:${line}"][data-focused="true"]`)).toBeVisible()
  await page.getByRole('button', { name: `定位第 ${line} 行` }).click()
  await expect(page.locator('.is-focused').first()).toBeVisible()

  await page.getByRole('radio', { name: '并排' }).click()
  const paired = page.locator('tr[class*="wb-line-tier-"]:has(.diff-code-delete):has(.diff-code-insert)').first()
  await expect(paired).toBeVisible()
  const anchor = await paired.locator('.diff-gutter-insert [data-code-line]').getAttribute('data-code-line')
  expect(anchor).toMatch(/^head:[0-9]+$/)
  const comparison = page.locator(`[data-code-line="${anchor}"]`).locator('xpath=ancestor::tr')
  const oldCell = comparison.locator('.diff-code-delete')
  const newCell = comparison.locator('.diff-code-insert')
  const oldBackground = await oldCell.evaluate(cell => getComputedStyle(cell).backgroundColor)
  const newBackground = await newCell.evaluate(cell => getComputedStyle(cell).backgroundColor)

  await toggle.click()
  await expect(page.getByRole('button', { name: /行级研究排序/ })).toHaveCount(0)
  expect(await oldCell.evaluate(cell => getComputedStyle(cell).backgroundColor)).toBe(oldBackground)
  expect(await newCell.evaluate(cell => getComputedStyle(cell).backgroundColor)).not.toBe(newBackground)
  await toggle.click()
  await page.getByRole('radio', { name: '统一' }).click()
  await expect(page.getByRole('button', { name: /行级研究排序/ }).first()).toBeVisible()

  await page.getByLabel('固定快照预览文件').selectOption('review2.ts')
  await expect(page.getByRole('button', { name: /行级研究排序 前 10%/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /行级研究排序 其余已评分/ }).first()).toBeVisible()
  await noOverflow(page)

  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/pr-line-ranking-narrow-${info.project.name}.png`, fullPage: false })
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/#/reviews/preview/project/2?snapshotId=${snapshot.snapshotId}&mode=preview`)
  await expect(page.getByLabel('行级研究排序图例')).toBeVisible()
  await page.screenshot({ path: `${ensureDir(runScreenshotDir)}/pr-line-ranking-${info.project.name}.png`, fullPage: false })

  const summary = {
    snapshotId: snapshot.snapshotId, syncId: fixture.syncId, scoredLines: fixture.scoredLines,
    topLine: line, baseSha: snapshot.baseSha, headSha: snapshot.headSha,
  }
  const { writeFileSync } = await import('node:fs')
  writeFileSync(`${ensureDir(runEvidenceDir)}/pr-line-ranking.json`, `${JSON.stringify(summary, null, 2)}\n`, 'utf-8')
})
