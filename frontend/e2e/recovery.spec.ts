import { readFile } from 'node:fs/promises'
import { expect, test, type Page, type Route } from '@playwright/test'
import { chooseCatalogRecord, pickerTrigger } from './catalog-picker'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

async function signIn(page: Page, account: 'Admin' | 'Procurement') {
  await page.goto('/login')
  await page.getByRole('button', { name: new RegExp(account, 'i') }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()
}

async function reject(route: Route, status: number, detail: string) {
  await route.fulfill({
    status,
    json: { detail },
    headers: { 'access-control-allow-origin': new URL(route.request().frame().url()).origin },
  })
}

test('catalog distinguishes an initial failure, a stale result, and a genuinely empty search', async ({ page }) => {
  await page.clock.install()
  await signIn(page, 'Admin')
  const product = page.getByText('SKU-SRV-100', { exact: true })
  const productFailure = page.getByRole('alert')
  let unavailable = true
  await page.route(apiBase + '/products?*', (route) =>
    unavailable ? reject(route, 503, 'Catalog temporarily unavailable') : route.continue(),
  )

  await page.getByRole('link', { name: /Products/ }).click()
  await expect(productFailure).toHaveText('Could not load products.')
  await expect(page.getByText('No records found.')).toBeHidden()

  unavailable = false
  await page.getByRole('button', { name: 'Retry products' }).click()
  await expect(product).toBeVisible()
  await expect(productFailure).toBeHidden()

  unavailable = true
  await page.clock.fastForward(16_000)
  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')))
  await expect(productFailure).toHaveText('Could not refresh products. Showing the last successful result.')
  await expect(product).toBeVisible()

  unavailable = false
  await page.getByRole('button', { name: 'Retry products' }).click()
  await expect(productFailure).toBeHidden()
  await page.getByPlaceholder('Search SKU, name, or category...').fill('sku-with-no-match-recovery')
  await expect(page.getByText('No records found.')).toBeVisible()
  await expect(productFailure).toBeHidden()
})

test('dashboard failure never shows healthy reorder alerts', async ({ page }) => {
  await page.route(apiBase + '/dashboard/summary', (route) => reject(route, 503, 'Offline'))
  await signIn(page, 'Admin')
  await expect(page.getByRole('alert')).toHaveText('Could not load operations overview.')
  await expect(page.getByText('No assigned SKUs are at or below their reorder points.')).toBeHidden()
  await page.unroute(apiBase + '/dashboard/summary')
  await page.getByRole('button', { name: 'Retry operations overview' }).click()
  await expect(page.getByRole('heading', { name: 'Reorder Alerts' })).toBeVisible()
})

test('profile recovery distinguishes a temporary failure from an expired access token', async ({ page }) => {
  await signIn(page, 'Admin')
  const credentials = () => page.evaluate(() => ({
    access: localStorage.getItem('erp_access_token'),
    refresh: localStorage.getItem('erp_refresh_token'),
  }))
  const initial = await credentials()
  await page.route(apiBase + '/auth/me', (route) => reject(route, 503, 'Profile temporarily unavailable'))
  await page.reload()
  await expect(page.getByRole('alert')).toHaveText('Could not load your workspace session.')
  expect(await credentials()).toEqual(initial)
  await page.unroute(apiBase + '/auth/me')
  await page.getByRole('button', { name: 'Retry session' }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()

  await page.evaluate(() => localStorage.setItem('erp_access_token', 'expired-access-token'))
  const refreshed = page.waitForResponse((response) =>
    response.url() === apiBase + '/auth/refresh' && response.status() === 200,
  )
  await page.reload()
  await refreshed
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()
  expect((await credentials()).access).not.toBe('expired-access-token')
})

test('a download and a data request share one session refresh', async ({ page }) => {
  await signIn(page, 'Admin')
  await page.getByRole('link', { name: 'Inventory & Ledger' }).click()
  const stock = page.getByRole('button', { name: 'SKU-SRV-100 stock history at WH-NYC' })
  await expect(stock).toBeVisible()

  const delayed = new Set<string>()
  let release!: () => void
  const bothStarted = new Promise<void>((resolve) => { release = resolve })
  async function requireRefresh(route: Route) {
    const path = new URL(route.request().url()).pathname
    if (delayed.has(path)) return route.continue()
    delayed.add(path)
    if (delayed.size === 2) release()
    await bothStarted
    await reject(route, 401, 'Expired access token')
  }
  await page.route(apiBase + '/inventory/export.csv?*search=SKU-SRV-100', requireRefresh)
  await page.route(apiBase + '/inventory/balances?*search=SKU-SRV-100', requireRefresh)
  let refreshCount = 0
  await page.route(apiBase + '/auth/refresh', async (route) => {
    refreshCount++
    await route.continue()
  })

  const download = page.waitForEvent('download')
  await page.getByPlaceholder('Search SKU or product...').fill('SKU-SRV-100')
  await page.getByRole('button', { name: 'Export CSV' }).click()
  const csv = await download
  expect(csv.suggestedFilename()).toBe('inventory-balances.csv')
  const exported = await readFile(await csv.path(), 'utf8')
  expect(exported).toContain('Unit Cost (USD)')
  expect(exported).toContain('SKU-SRV-100')
  expect(exported).not.toContain('SKU-PDU-012')
  await expect(stock).toBeVisible()
  expect(refreshCount).toBe(1)
  await expect(page.getByRole('dialog', { name: 'Session expired' })).toBeHidden()
})

test('a PDF download can retry after a temporary session refresh failure', async ({ page }) => {
  await signIn(page, 'Procurement')
  await page.getByRole('link', { name: 'Purchase Orders', exact: true }).click()
  await page.getByRole('link', { name: 'PO-20261202-B208' }).click()
  const order = page.getByRole('dialog', { name: 'Purchase Order PO-20261202-B208' })
  const downloadButton = order.getByRole('button', { name: 'Download PDF' })
  let failRefresh = true
  let downloads = 0
  await page.route(apiBase + '/purchase-orders/*/pdf', (route) => {
    downloads++
    return downloads <= 2 ? reject(route, 401, 'Expired access token') : route.continue()
  })
  await page.route(apiBase + '/auth/refresh', (route) =>
    failRefresh ? reject(route, 503, 'Token renewal temporarily unavailable') : route.continue(),
  )

  const token = await page.evaluate(() => localStorage.getItem('erp_refresh_token'))
  await downloadButton.click()
  await expect(order.getByRole('alert')).toHaveText('Token renewal temporarily unavailable')
  await expect(page.getByRole('dialog', { name: 'Session expired' })).toBeHidden()
  expect(await page.evaluate(() => localStorage.getItem('erp_refresh_token'))).toBe(token)

  failRefresh = false
  const download = page.waitForEvent('download')
  await downloadButton.click()
  expect((await download).suggestedFilename()).toBe('PO-20261202-B208.pdf')
  await expect(order.getByRole('alert')).toBeHidden()
})

test('a failed save and re-login preserve the purchase order draft', async ({ page }) => {
  await signIn(page, 'Procurement')
  await page.getByRole('link', { name: 'Purchase Orders', exact: true }).click()
  await page.getByRole('button', { name: 'New Purchase Order' }).click()
  const draft = page.getByRole('dialog', { name: 'Create purchase order' })
  await chooseCatalogRecord(draft, 'Supplier', 'Apex MicroSystems Supply')
  await chooseCatalogRecord(draft, 'Destination warehouse', 'WH-NYC — Newark East Hub')
  await chooseCatalogRecord(draft, 'Product', 'SKU-SRV-100 — Rackmount Server Chassis 2U')
  await draft.getByLabel(/Quantity/).fill('37')
  await draft.getByLabel(/Unit cost/).fill('890.25')
  await draft.getByLabel('Notes').fill('Keep this note through re-login')

  let saveAttempts = 0
  let firstSubmission: { supplier_id: string; warehouse_id: string; items: { product_id: string }[] } | undefined
  await page.route(apiBase + '/purchase-orders', async (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    saveAttempts++
    if (saveAttempts === 1) {
      firstSubmission = route.request().postDataJSON()
      return reject(route, 503, 'Draft service unavailable')
    }
    if (saveAttempts === 2) return reject(route, 401, 'Expired access token')
    return route.continue()
  })
  await page.route(apiBase + '/auth/refresh', (route) => reject(route, 401, 'Expired refresh token'))

  const save = draft.getByRole('button', { name: 'Create draft PO' })
  await save.click()
  await expect(draft.getByRole('alert')).toHaveText('Draft service unavailable')
  await expect(draft.getByLabel(/Quantity/)).toHaveValue('37')

  await save.click()
  const expiry = page.getByRole('dialog', { name: 'Session expired' })
  await expect(expiry.getByText(/procurement@supplychainos.dev/)).toBeVisible()
  await expiry.getByLabel('Password').fill('DemoUser123!')
  await expiry.getByRole('button', { name: 'Sign in again' }).click()
  await expect(expiry).toBeHidden()

  await expect(pickerTrigger(draft, 'Supplier')).toContainText('Apex MicroSystems Supply')
  await expect(pickerTrigger(draft, 'Destination warehouse')).toContainText('WH-NYC')
  await expect(pickerTrigger(draft, 'Product')).toContainText('SKU-SRV-100')
  await expect(draft.getByLabel(/Quantity/)).toHaveValue('37')
  await expect(draft.getByLabel(/Unit cost/)).toHaveValue('890.25')
  await expect(draft.getByLabel('Notes')).toHaveValue('Keep this note through re-login')
  expect(saveAttempts).toBe(2)

  const posted = page.waitForResponse((response) => response.url() === apiBase + '/purchase-orders'
    && response.request().method() === 'POST' && response.status() === 201)
  await save.click()
  const order = page.getByRole('dialog', { name: /Purchase Order PO-/ })
  await expect(order.getByText('DRAFT', { exact: true })).toBeVisible()
  expect(await (await posted).json()).toMatchObject({
    supplier_id: firstSubmission?.supplier_id,
    warehouse_id: firstSubmission?.warehouse_id,
    notes: 'Keep this note through re-login',
    items: [{ product_id: firstSubmission?.items[0].product_id, ordered_qty: 37, unit_cost: '890.25' }],
  })
})
