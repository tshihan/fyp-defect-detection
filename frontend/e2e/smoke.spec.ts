import { expect, test, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const ROOT = path.resolve(import.meta.dirname, '..', '..')
const STEEL_INPUT = path.join(ROOT, 'data', 'input_images', 'steel')

/** Collects everything that would show up as a red flag in the browser console or network tab. */
function watch(page: Page) {
  const problems: string[] = []
  page.on('console', (m) => { if (['error', 'warning'].includes(m.type())) problems.push(`[console.${m.type()}] ${m.text()}`) })
  page.on('pageerror', (e) => problems.push(`[pageerror] ${e.message}`))
  page.on('requestfailed', (r) => problems.push(`[requestfailed] ${r.url()}`))
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`[http ${r.status()}] ${r.url()}`) })
  return problems
}

const ROUTES = [
  ['/inspect', 'Inspect'],
  ['/inspect/conveyor', 'Conveyor demo'],
  ['/review/queue', 'Review queue'],
  ['/review/progress', 'Review inbox'],
  ['/review/retrain', 'Retrain'],
  ['/audit/quality', ''],
  ['/audit/history', ''],
  ['/audit/reviews', ''],
  ['/audit/reports', 'Reports'],
] as const

test.describe('every page loads cleanly', () => {
  for (const product of ['steel', 'pcb']) {
    for (const [route, heading] of ROUTES) {
      test(`${product} ${route}`, async ({ page }) => {
        const problems = watch(page)
        await page.goto(`${route}?product=${product}`)
        await page.waitForLoadState('networkidle')
        await expect(page.locator('main, #root').first()).toBeVisible()
        if (heading) await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
        await expect(page.getByTestId('model-chip')).toBeVisible()
        expect(problems, problems.join('\n')).toEqual([])
      })
    }
  }

  test('unknown routes show a not-found page, not a blank screen', async ({ page }) => {
    await page.goto('/no/such/page')
    await expect(page.getByText('Not found')).toBeVisible()
  })
})

test('context bar: switching product keeps the page and resets folder and threshold', async ({ page }) => {
  await page.goto('/inspect?product=steel&conf=0.7')
  await expect(page.getByTestId('conf-value')).toHaveText('0.70')
  await page.getByLabel('Product').selectOption('pcb')
  await expect(page).toHaveURL(/product=pcb/)
  await expect(page).not.toHaveURL(/conf=/)
  await expect(page.getByTestId('model-chip')).toContainText('pcb')
})

test('inspect uploaded images → run page → lightbox', async ({ page }) => {
  const files = fs.readdirSync(STEEL_INPUT).filter((f) => /\.(jpe?g|png)$/i.test(f)).slice(0, 3)
  test.skip(files.length < 3, 'needs three images in data/input_images/steel')
  const problems = watch(page)
  let uploadedFolder: string | undefined
  let runId: string | undefined
  try {
    await page.goto('/inspect?product=steel')
    await page.getByRole('button', { name: 'Upload images', exact: true }).click()
    const upload = page.waitForResponse((r) => r.url().endsWith('/api/uploads') && r.request().method() === 'POST')
    await page.locator('input[type=file]').setInputFiles(files.map((f) => path.join(STEEL_INPUT, f)))
    await page.getByRole('button', { name: 'Inspect 3 images' }).click()
    uploadedFolder = ((await (await upload).json()) as { folder: string }).folder

    await page.waitForURL(/\/inspect\/runs\/[^/?]+/, { timeout: 60_000 })
    runId = new URL(page.url()).pathname.split('/').pop()
    await expect(page.getByText('Images inspected').locator('..')).toContainText('3')

    await page.getByRole('button', { name: 'All images (3)' }).click()
    await page.getByRole('button', { name: /^Open / }).first().click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await expect(dialog.locator('img')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(dialog).toBeHidden()
    expect(problems, problems.join('\n')).toEqual([])
  } finally {
    // Leave the repository's data as it was
    if (runId) fs.rmSync(path.join(ROOT, 'data', 'output_images', runId), { recursive: true, force: true })
    if (uploadedFolder) fs.rmSync(path.join(ROOT, 'data', 'input_images', 'uploads', path.basename(uploadedFolder)), { recursive: true, force: true })
  }
})

test('conveyor demo streams images and can be stopped', async ({ page }) => {
  await page.goto('/inspect/conveyor?product=steel')
  await page.getByRole('button', { name: 'Start conveyor' }).click()
  await expect(page.getByTestId('conveyor-stage')).toContainText(/[1-9]\d* \/ \d+/, { timeout: 30_000 })
  await page.getByRole('button', { name: 'Pause' }).click()
  await expect(page.getByRole('button', { name: 'Resume' })).toBeVisible()
  await page.getByRole('button', { name: 'Stop' }).click()
  await expect(page.getByTestId('conveyor-stage')).toContainText('images ready')
})

test('review queue: moving the doubtful range changes the preview', async ({ page }) => {
  await page.goto('/review/queue?product=steel')
  await page.waitForLoadState('networkidle')
  test.skip(await page.getByText(/No .* inspection runs yet/).isVisible(), 'no steel inspection run on disk')
  const again = page.getByRole('button', { name: 'Send again' })
  if (await again.isVisible()) await again.click() // already sent: show the queue without sending anything
  const flagged = page.getByText('Flagged for review').locator('xpath=following-sibling::*').first()
  await expect(flagged).toContainText('/')
  const before = await flagged.textContent()
  await page.getByText('Review settings', { exact: true }).click()
  await page.locator('[data-slot=slider-thumb] input').nth(1).focus()
  for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowLeft')
  await expect(page.getByTestId('band-value')).toContainText('0.25 – 0.35')
  await expect(flagged).not.toHaveText(before!)
  // Nothing is sent from a test: only open and cancel the confirmation
  await expect(page.getByRole('button', { name: 'Send & open in Label Studio' })).toBeEnabled()
  await page.getByRole('button', { name: 'Send only', exact: true }).click()
  await expect(page.getByRole('alertdialog')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel' }).click()
})

test('review progress and retrain show their status', async ({ page, request }) => {
  const ls = await request.get('/api/labelstudio/status').then((r) => r.json())
  await page.goto('/review/retrain?product=steel')
  await expect(page.getByText(/Model v\d+ in use/)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Training history' })).toBeVisible()
  test.skip(!ls.online, 'Label Studio is offline')
  await page.goto('/review/progress?product=steel')
  await expect(page.getByRole('heading', { name: 'Review inbox', level: 1 })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Inspections in review' }).or(page.getByText('No inspections in review', { exact: true }))).toBeVisible()
})

test('inspection history: picking another inspection updates the page', async ({ page }) => {
  await page.goto('/audit/history?product=steel')
  const links = page.getByRole('list', { name: 'Inspections' }).getByRole('link')
  await expect(links.first()).toBeVisible()
  test.skip((await links.count()) < 2, 'needs two inspections')
  const first = await page.getByRole('heading', { level: 1 }).textContent()
  await links.nth(1).click()
  await expect(page).toHaveURL(/\/audit\/history\/[^/?]+/)
  await expect(page.getByRole('heading', { level: 1 })).not.toHaveText(first!)
})

test('human review record: opening an image shows the AI and reviewer boxes', async ({ page }) => {
  await page.goto('/audit/reviews?product=steel')
  await page.waitForLoadState('networkidle')
  test.skip(await page.getByText(/No .* collected yet/).isVisible(), 'no review batch on disk')
  await page.getByRole('button', { name: /Boxes redrawn|Agreed with the AI|AI missed defects|AI marked non-defects/ }).first().click()
  await page.locator('button.rounded-full').first().click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('What the AI drew')).toBeVisible()
  await expect(dialog.getByText("Reviewer's final boxes")).toBeVisible()
})

test('reports page lists previous reports and offers the table export', async ({ page }) => {
  await page.goto('/audit/reports?product=steel')
  await expect(page.getByRole('heading', { name: 'Reports', level: 1 })).toBeVisible()
  await expect(page.getByText('Previous reports')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Export all tables (CSV / JSON)' })).toHaveAttribute('href', '/api/audit/exports.zip')
})
