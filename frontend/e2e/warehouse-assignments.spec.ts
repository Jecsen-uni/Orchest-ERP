import { expect, test } from '@playwright/test'
import { chooseCatalogRecord } from './catalog-picker'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

test('an assigned zero-stock SKU shows its incoming PO quantity only at the assigned warehouse', async ({ page }) => {
  const sku = 'SKU-NET-204'
  const login = await page.request.post(apiBase + '/auth/login', {
    data: { email: 'procurement@supplychainos.dev', password: 'DemoUser123!' },
  })
  expect(login.ok()).toBe(true)
  const headers = { Authorization: 'Bearer ' + (await login.json()).access_token }
  const getCatalog = async (path: string) => {
    const response = await page.request.get(apiBase + path, { headers })
    expect(response.ok()).toBe(true)
    return (await response.json()).items[0].id
  }
  const [warehouseId, productId, supplierId] = await Promise.all([
    getCatalog('/warehouses?search=WH-LAX'), getCatalog('/products?search=' + sku),
    getCatalog('/suppliers?search=Pacific'),
  ])
  const created = await page.request.post(apiBase + '/purchase-orders', { headers, data: {
    warehouse_id: warehouseId, supplier_id: supplierId,
    items: [{ product_id: productId, ordered_qty: 14, unit_cost: '45.00' }],
  } })
  expect(created.status()).toBe(201)
  const po = apiBase + '/purchase-orders/' + (await created.json()).id
  expect((await page.request.post(po + '/submit', { headers })).ok()).toBe(true)
  expect((await page.request.post(po + '/approve', { headers })).ok()).toBe(true)

  await page.goto('/login')
  await page.getByRole('button', { name: /Warehouse/i }).click()
  const alerts = page.getByRole('list', { name: 'Low-stock alerts' })
  const zeroStock = alerts.getByRole('listitem').filter({ hasText: sku }).filter({ hasText: 'WH-LAX' })
  await expect(alerts).toBeVisible()
  await expect(zeroStock).toHaveCount(0)

  async function openAssignments() {
    await page.getByRole('link', { name: 'Warehouses', exact: true }).click()
    await page.getByRole('button', { name: 'Edit warehouse WH-LAX' }).click()
    await page.getByRole('dialog', { name: 'Edit Facility WH-LAX' })
      .getByRole('button', { name: 'Manage SKU assignments' }).click()
    return page.getByRole('dialog', { name: 'SKU assignments for WH-LAX' })
  }

  const assignments = await openAssignments()
  await chooseCatalogRecord(assignments, 'SKU to assign', `${sku} — Managed 48-Port SFP+ Switch`)
  await assignments.getByRole('button', { name: 'Assign SKU', exact: true }).click()
  await expect(assignments.getByRole('list', { name: 'Assigned SKUs' }).getByText(sku, { exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.keyboard.press('Escape')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(zeroStock.getByText('0 avail', { exact: true })).toBeVisible()
  await expect(zeroStock.getByText('14 incoming', { exact: true })).toBeVisible()

  await openAssignments()
  const remove = assignments.getByRole('button', { name: 'Remove assignment for ' + sku })
  await remove.click()
  await expect(remove).toBeHidden()
  await page.keyboard.press('Escape')
  await page.keyboard.press('Escape')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(alerts).toBeVisible()
  await expect(zeroStock).toHaveCount(0)
  expect((await page.request.post(po + '/cancel', { headers })).ok()).toBe(true)
})
