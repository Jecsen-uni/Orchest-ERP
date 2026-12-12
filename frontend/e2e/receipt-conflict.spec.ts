import { expect, test } from '@playwright/test'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

test('a receipt conflict refreshes the remaining quantity and preserves the typed count', async ({ page }) => {
  const auth = async (role: 'procurement' | 'warehouse') => {
    const response = await page.request.post(apiBase + '/auth/login', { data: {
      email: `${role}@supplychainos.dev`, password: 'DemoUser123!',
    } })
    expect(response.ok()).toBe(true)
    return { Authorization: 'Bearer ' + (await response.json()).access_token }
  }
  const buyer = await auth('procurement')
  const receiver = await auth('warehouse')
  const catalogRecord = async (path: string) => {
    const response = await page.request.get(apiBase + path, { headers: buyer })
    expect(response.ok()).toBe(true)
    return (await response.json()).items[0].id
  }
  const [warehouse, supplier] = await Promise.all([
    catalogRecord('/warehouses?search=WH-ORD'), catalogRecord('/suppliers?search=Apex'),
  ])
  const sku = 'SKU-RECEIVE-' + Date.now()
  const item = await page.request.post(apiBase + '/products', { headers: buyer, data: {
    sku, name: 'Inventory receipt review', category: 'Synthetic', unit_cost: '1.00',
  } })
  expect(item.status()).toBe(201)
  const productId = (await item.json()).id
  const created = await page.request.post(apiBase + '/purchase-orders', { headers: buyer, data: {
    warehouse_id: warehouse, supplier_id: supplier,
    items: [{ product_id: productId, ordered_qty: 20, unit_cost: '1.00' }],
  } })
  expect(created.status()).toBe(201)
  const order = await created.json()
  const path = apiBase + '/purchase-orders/' + order.id
  for (const action of ['submit', 'approve']) {
    expect((await page.request.post(path + '/' + action, { headers: buyer })).ok()).toBe(true)
  }

  await page.goto('/purchase-orders?order=' + order.id)
  await page.getByRole('button', { name: /Warehouse/i }).click()
  const detail = page.getByRole('dialog', { name: 'Purchase Order ' + order.po_number })
  const field = detail.getByRole('spinbutton', { name: 'Receive now for ' + sku })
  await expect(field).toHaveAttribute('max', '20')
  await field.fill('15')
  const external = await page.request.post(path + '/receive', { headers: receiver, data: {
    idempotency_key: 'outside-browser-' + sku,
    items: [{ product_id: productId, qty_received: 8 }],
  } })
  expect(external.ok()).toBe(true)

  const confirm = detail.getByRole('button', { name: 'Confirm stock receipt' })
  await confirm.click()
  await expect(detail.getByRole('alert')).toContainText('remaining=12')
  await expect(field).toHaveAttribute('max', '12')
  await expect(field).toHaveValue('15')
  await field.fill('12')
  await confirm.click()
  await expect(detail.getByText('RECEIVED', { exact: true }).first()).toBeVisible()
  await expect(detail.getByRole('region', { name: 'Receipt history' }).getByRole('listitem')).toHaveCount(2)
})
