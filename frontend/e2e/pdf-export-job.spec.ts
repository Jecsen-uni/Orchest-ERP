import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'

test('a prepared purchase order PDF survives a page reload and downloads', async ({ page }) => {
  await page.goto('/login')
  await page.getByRole('button', { name: /Procurement/i }).click()
  await page.getByRole('link', { name: 'Purchase Orders', exact: true }).click()
  await page.getByRole('combobox', { name: 'Order status' }).selectOption('all')
  await page.getByRole('link', { name: 'PO-20261201-A104', exact: true }).click()
  const order = page.getByRole('dialog', { name: 'Purchase Order PO-20261201-A104' })
  const background = order.getByRole('region', { name: 'Background PDF export' })
  const queued = page.waitForResponse((response) => response.url().endsWith('/pdf-jobs')
    && response.request().method() === 'POST' && response.status() === 202)
  await background.getByRole('button', { name: /Prepare (PDF in background|new PDF)/ }).click()
  const job = await (await queued).json()
  expect(job.status).toBe('QUEUED')

  await page.reload()
  await expect(background.getByRole('status')).toContainText('PDF ready.', { timeout: 20_000 })
  const download = page.waitForEvent('download')
  await background.getByRole('button', { name: 'Download prepared PDF' }).click()
  const file = await download
  expect(file.suggestedFilename()).toBe('PO-20261201-A104.pdf')
  expect((await readFile(await file.path())).subarray(0, 5).toString()).toBe('%PDF-')
})
