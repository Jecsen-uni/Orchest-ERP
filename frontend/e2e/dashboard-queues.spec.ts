import { expect, test } from '@playwright/test'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

test('dashboard queues open filtered order lists and update after an approval', async ({ page }) => {
  await page.goto('/login')
  await page.getByRole('button', { name: /Procurement/i }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()
  const token = await page.evaluate(() => localStorage.getItem('erp_access_token'))
  const headers = { Authorization: 'Bearer ' + token }
  const find = async (path: string) => {
    const result = await page.request.get(apiBase + path, { headers })
    expect(result.ok()).toBe(true)
    return (await result.json()).items[0].id
  }
  const [warehouse, supplier, product] = await Promise.all([
    find('/warehouses?search=WH-NYC'), find('/suppliers?search=Apex'), find('/products?search=SKU-SRV-100'),
  ])
  const created = await page.request.post(apiBase + '/purchase-orders', { headers, data: {
    warehouse_id: warehouse, supplier_id: supplier, expected_date: '2024-01-15',
    items: [{ product_id: product, ordered_qty: 7, unit_cost: '100.00' }],
  } })
  expect(created.status()).toBe(201)
  const order = await created.json()
  const number = order.po_number
  expect((await page.request.post(apiBase + `/purchase-orders/${order.id}/submit`, { headers })).ok()).toBe(true)
  await page.reload()

  const approvals = page.getByRole('region', { name: /Awaiting approval/ })
  await approvals.getByRole('link', { name: number }).click()
  await expect(page).toHaveURL(/status=approvals&order=/)
  const detail = page.getByRole('dialog', { name: `Purchase Order ${number}` })
  await expect(detail.getByText('Due Jan 15, 2024')).toBeVisible()
  await detail.getByRole('button', { name: 'Approve PO' }).click()
  await expect(detail.getByText('APPROVED', { exact: true })).toBeVisible()
  await detail.getByRole('button', { name: 'Close modal' }).click()
  await expect(page.getByRole('combobox', { name: 'Order status' })).toHaveValue('approvals')
  await expect(page.getByRole('link', { name: number })).toHaveCount(0)

  await page.getByRole('link', { name: 'Dashboard' }).click()
  const overdue = page.getByRole('region', { name: /Overdue purchase orders/ })
  const incoming = page.getByRole('region', { name: /Incoming receipts/ })
  await expect(overdue.getByRole('link', { name: number })).toBeVisible()
  await expect(incoming.getByRole('listitem').filter({ hasText: number })).toContainText('7 units remaining')
  await expect(approvals.getByRole('link', { name: number })).toHaveCount(0)
  await incoming.getByRole('link', { name: 'View all incoming receipts' }).click()
  await expect(page.getByRole('combobox', { name: 'Order status' })).toHaveValue('incoming')
  await expect(page.getByRole('link', { name: number })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('combobox', { name: 'Order status' })).toHaveValue('incoming')
  await expect(page.getByRole('link', { name: number })).toBeVisible()
})
