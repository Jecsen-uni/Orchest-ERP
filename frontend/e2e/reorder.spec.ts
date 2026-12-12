import { expect, test, type Page } from '@playwright/test'
import { chooseCatalogRecord, pickerTrigger } from './catalog-picker'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

async function signInAsBuyer(page: Page) {
  await page.goto('/login')
  await page.getByRole('button', { name: /Procurement/i }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()
}

test('buyer sets a preferred vendor and confirms reorder terms from a low-stock alert', async ({ page }) => {
  await signInAsBuyer(page)
  await page.getByRole('link', { name: /Products/ }).click()
  await page.getByText('SKU-NET-204', { exact: true }).click()
  const product = page.getByRole('dialog', { name: 'Edit SKU SKU-NET-204' })
  await product.getByRole('button', { name: 'Reorder defaults' }).click()
  const defaults = page.getByRole('dialog', { name: 'Reorder defaults for SKU-NET-204' })
  await chooseCatalogRecord(defaults, 'Preferred supplier', 'Apex MicroSystems Supply')
  await defaults.getByLabel('Suggested quantity').fill('42')
  await defaults.getByLabel(/Suggested unit cost/).fill('321.45')
  await defaults.getByRole('button', { name: 'Save reorder default' }).click()
  await expect(defaults).toBeHidden()
  await product.getByRole('button', { name: 'Reorder defaults' }).click()
  await expect(pickerTrigger(defaults, 'Preferred supplier')).toContainText('Apex MicroSystems Supply')
  await expect(defaults.getByLabel('Suggested quantity')).toHaveValue('42')
  await expect(defaults.getByLabel(/Suggested unit cost/)).toHaveValue('321.45')
  await page.keyboard.press('Escape')
  await expect(product).toBeVisible()
  await product.getByRole('button', { name: 'Close modal' }).click()

  await page.getByRole('link', { name: 'Dashboard' }).click()
  await page.getByRole('button', { name: 'Reorder SKU-NET-204 at WH-NYC' }).click()
  const draft = page.getByRole('dialog', { name: 'Create purchase order' })
  const suggestion = draft.getByRole('region', { name: 'Reorder suggestion' })
  const apply = suggestion.getByRole('button', { name: 'Use suggested terms' })
  const save = draft.getByRole('button', { name: 'Create draft PO' })

  await expect(suggestion).toContainText('Apex MicroSystems Supply')
  await expect(suggestion).toContainText('42')
  await expect(suggestion).toContainText('$321.45')
  await expect(suggestion).toContainText('$13,500.90')
  await expect(pickerTrigger(draft, 'Destination warehouse')).toContainText('WH-NYC')
  await expect(pickerTrigger(draft, 'Product')).toContainText('SKU-NET-204')
  await expect(pickerTrigger(draft, 'Supplier')).toHaveText('Select supplier')
  await expect(draft.getByLabel('Quantity')).toHaveValue('')
  await expect(draft.getByLabel(/Unit cost/)).toHaveValue('')
  await expect(save).toBeDisabled()

  await apply.click()
  await expect(pickerTrigger(draft, 'Supplier')).toContainText('Apex MicroSystems Supply')
  await expect(draft.getByLabel('Quantity')).toHaveValue('42')
  await expect(draft.getByLabel(/Unit cost/)).toHaveValue('321.45')
  await expect(draft.getByText('Order total $13,500.90', { exact: true })).toBeVisible()

  await chooseCatalogRecord(draft, 'Supplier', 'Pacific Fiber & Optics Co.')
  await expect(draft.getByLabel('Quantity')).toHaveValue('')
  await expect(draft.getByLabel(/Unit cost/)).toHaveValue('')
  await apply.click()
  await draft.getByLabel('Quantity').fill('43')
  await draft.getByLabel(/Unit cost/).fill('320.25')
  await expect(draft.getByText('Order total $13,770.75', { exact: true })).toBeVisible()

  const posted = page.waitForResponse((response) => response.url() === apiBase + '/purchase-orders'
    && response.request().method() === 'POST' && response.status() === 201)
  await save.click()
  expect(await (await posted).json()).toMatchObject({
    status: 'DRAFT',
    supplier_name: 'Apex MicroSystems Supply',
    warehouse_code: 'WH-NYC',
    items: [{ sku: 'SKU-NET-204', ordered_qty: 43, unit_cost: '320.25' }],
  })
})

test('reorder with no preferred supplier leaves vendor and price open for the buyer', async ({ page }) => {
  await signInAsBuyer(page)
  await page.getByRole('button', { name: 'Reorder SKU-SRV-100 at WH-LAX' }).click()
  const draft = page.getByRole('dialog', { name: 'Create purchase order' })
  const suggestion = draft.getByRole('region', { name: 'Reorder suggestion' })
  await expect(suggestion).toContainText('This SKU has no preferred supplier.')
  await expect(suggestion.getByRole('button', { name: 'Use suggested terms' })).toHaveCount(0)
  await suggestion.getByRole('button', { name: 'Use catalog quantity (30)' }).click()
  await expect(draft.getByLabel('Quantity')).toHaveValue('30')
  await expect(draft.getByLabel(/Unit cost/)).toHaveValue('')
  await expect(pickerTrigger(draft, 'Supplier')).toHaveText('Select supplier')
  await expect(draft.getByRole('button', { name: 'Create draft PO' })).toBeDisabled()
})
