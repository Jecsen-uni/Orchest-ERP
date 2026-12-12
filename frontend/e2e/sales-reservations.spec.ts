import { expect, test } from '@playwright/test'
import { chooseCatalogRecord } from './catalog-picker'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

test('buyers can edit a draft and see the exact SKU when stock changes before confirmation', async ({ page }) => {
  const sku = 'SKU-CAT-6A'
  await page.goto('/login')
  await page.getByRole('button', { name: /Procurement/i }).click()
  await page.getByRole('link', { name: 'Sales Orders' }).click()
  await page.getByRole('button', { name: 'New Sales Order' }).click()
  const create = page.getByRole('dialog', { name: 'Create Sales Order' })
  await chooseCatalogRecord(create, 'Fulfillment warehouse', 'WH-LAX — Pacific Gateway DC')
  await chooseCatalogRecord(create, 'Product', `${sku} — Cat6A Shielded Patch Bundle (50pk)`)
  await create.getByLabel('Customer Name').fill('Reservation Test Customer')
  await create.getByLabel('Quantity').fill('1')
  const created = page.waitForResponse((response) => response.url() === apiBase + '/sales-orders'
    && response.request().method() === 'POST' && response.status() === 201)
  await create.getByRole('button', { name: 'Create Draft SO' }).click()
  const { so_number: number, warehouse_id: warehouseId, items } = await (await created).json()

  const detail = page.getByRole('dialog', { name: 'Sales Order ' + number })
  const line = detail.getByRole('row').filter({ hasText: sku })
  const confirm = detail.getByRole('button', { name: 'Confirm & Reserve Stock' })
  await expect(detail.getByRole('columnheader', { name: 'Available' })).toBeVisible()
  await expect(line.getByRole('cell').nth(2)).toHaveText('52')
  await detail.getByRole('button', { name: 'Edit draft' }).click()
  const edit = page.getByRole('dialog', { name: 'Edit Sales Order ' + number })
  await expect(edit.getByLabel('Quantity')).toHaveValue('1')
  await edit.getByLabel('Quantity').fill('2')
  await edit.getByRole('button', { name: 'Save draft' }).click()
  await expect(line.getByRole('cell').nth(1)).toHaveText('2')
  await expect(confirm).toBeEnabled()

  const token = await page.evaluate(() => localStorage.getItem('erp_access_token'))
  const headers = { Authorization: 'Bearer ' + token }
  const competing = await page.request.post(apiBase + '/sales-orders', { headers, data: {
    warehouse_id: warehouseId,
    customer_name: 'Concurrent Reservation Test',
    items: [{ product_id: items[0].product_id, qty: 51, unit_price: '15.00' }],
  } })
  expect(competing.status()).toBe(201)
  const competingPath = apiBase + '/sales-orders/' + (await competing.json()).id
  expect((await page.request.post(competingPath + '/confirm', { headers })).ok()).toBe(true)

  await confirm.click()
  await expect(detail.getByRole('alert')).toHaveText(`Insufficient stock for SKU ${sku}. Requested 2 units, with 1 available.`)
  await expect(line.getByText('Short by 1')).toBeVisible()
  await expect(confirm).toBeDisabled()

  expect((await page.request.post(competingPath + '/cancel', { headers })).ok()).toBe(true)
  await detail.getByRole('button', { name: 'Refresh stock' }).click()
  await expect(confirm).toBeEnabled()
  await confirm.click()
  await expect(detail.getByText('CONFIRMED', { exact: true })).toBeVisible()
  await expect(detail.getByRole('button', { name: 'Edit draft' })).toHaveCount(0)
  await detail.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(detail.getByText('CANCELLED', { exact: true })).toBeVisible()
})
