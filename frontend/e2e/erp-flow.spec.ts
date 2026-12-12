import { expect, test, type Page } from '@playwright/test'
import { chooseCatalogRecord, pickerTrigger } from './catalog-picker'

const apiBase = process.env.E2E_API_URL ?? process.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

async function login(page: Page, role: 'Admin' | 'Procurement' | 'Warehouse') {
  await page.goto('/login')
  await page.getByRole('button', { name: new RegExp(role, 'i') }).click()
  await expect(page.getByRole('heading', { name: /Operations Overview/i })).toBeVisible()
}

async function apiGet(page: Page, path: string) {
  const token = await page.evaluate(() => localStorage.getItem('erp_access_token'))
  const response = await page.request.get(apiBase + path, { headers: { Authorization: 'Bearer ' + token } })
  expect(response.ok()).toBeTruthy()
  return response.json()
}

test('buyer and warehouse complete a 100-unit PO after a lost receipt response', async ({ page, browser }) => {
  await login(page, 'Procurement')
  await page.getByRole('link', { name: 'Purchase Orders', exact: true }).click()
  await page.getByRole('button', { name: 'New Purchase Order' }).click()
  const draft = page.getByRole('dialog', { name: 'Create purchase order' })
  await expect(pickerTrigger(draft, 'Supplier')).toHaveText('Select supplier')
  await expect(pickerTrigger(draft, 'Destination warehouse')).toHaveText('Select warehouse')
  await expect(draft.getByLabel(/Quantity/)).toHaveValue('')
  await expect(draft.getByLabel(/Unit cost/)).toHaveValue('')
  await chooseCatalogRecord(draft, 'Supplier', 'Apex MicroSystems Supply')
  await chooseCatalogRecord(draft, 'Destination warehouse', 'WH-NYC — Newark East Hub')
  await chooseCatalogRecord(draft, 'Product', 'SKU-SRV-100 — Rackmount Server Chassis 2U')
  await draft.getByLabel(/Quantity/).fill('90')
  await draft.getByLabel(/Unit cost/).fill('890.00')
  const created = page.waitForResponse((response) => response.url() === apiBase + '/purchase-orders'
    && response.request().method() === 'POST' && response.status() === 201)
  await draft.getByRole('button', { name: 'Create draft PO' }).click()
  const { warehouse_id: warehouseId, items } = await (await created).json()
  const productId = items[0].product_id

  const order = page.getByRole('dialog', { name: /Purchase Order PO-/ })
  await order.getByRole('button', { name: 'Submit for approval' }).click()
  await order.getByRole('button', { name: 'Return to draft' }).click()
  await order.getByRole('button', { name: 'Edit draft' }).click()
  const edit = page.getByRole('dialog', { name: /Edit purchase order/ })
  await expect(edit.getByLabel(/Quantity/)).toHaveValue('90')
  await edit.getByLabel(/Quantity/).fill('100')
  await edit.getByRole('button', { name: 'Save draft' }).click()
  await order.getByRole('button', { name: 'Submit for approval' }).click()
  await order.getByRole('button', { name: 'Approve PO' }).click()
  await expect(order.getByText('APPROVED', { exact: true })).toBeVisible()

  const orderUrl = page.url()
  const orderId = new URL(orderUrl).searchParams.get('order')
  expect(orderId).toBeTruthy()
  const number = (await order.getByRole('heading', { level: 2 }).innerText()).replace('Purchase Order ', '')
  const stock = async () => {
    const balances = await apiGet(page, '/inventory/balances?warehouse_id=' + warehouseId + '&search=SKU-SRV-100')
    return balances.items.find((balance: { product_id: string }) => balance.product_id === productId)?.qty_on_hand ?? 0
  }
  const before = await stock()

  const mobile = await browser.newContext({
    baseURL: new URL(orderUrl).origin,
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  })
  try {
    const receiving = await mobile.newPage()
    await login(receiving, 'Warehouse')
    const payloads: unknown[] = []
    await receiving.route('**/purchase-orders/' + orderId + '/receive', async (route) => {
      payloads.push(route.request().postDataJSON())
      if (payloads.length === 1) {
        const committed = await route.fetch()
        expect(committed.status()).toBe(200)
        await route.abort('failed')
      } else {
        await route.continue()
      }
    })
    await receiving.goto(orderUrl)
    const receiptDialog = receiving.getByRole('dialog', { name: /Purchase Order PO-/ })
    const quantity = receiptDialog.getByRole('spinbutton', { name: 'Receive now for SKU-SRV-100' })
    await quantity.fill('60')
    await receiptDialog.getByRole('button', { name: 'Confirm stock receipt' }).click()
    await expect(receiptDialog.getByRole('button', { name: 'Retry receipt' })).toBeVisible()

    // Reload after the server has applied the delivery and the browser has lost the response.
    await receiving.reload()
    await expect(quantity).toHaveValue('60')
    await expect(quantity).toBeDisabled()
    await receiptDialog.getByRole('button', { name: 'Retry receipt' }).click()
    await expect(receiptDialog.getByRole('button', { name: 'Retry receipt' })).toBeHidden()
    expect(payloads).toHaveLength(2)
    expect(payloads[1]).toEqual(payloads[0])
    const history = receiptDialog.getByRole('region', { name: 'Receipt history' })
    await expect(history.getByRole('listitem')).toHaveCount(1)
    await expect(history.getByText('SKU-SRV-100 · 60 units')).toBeVisible()
  } finally {
    await mobile.close()
  }

  await page.reload()
  await expect(order.getByText('PARTIALLY RECEIVED', { exact: true })).toBeVisible()
  await order.getByRole('button', { name: 'Close remaining quantity' }).click()
  await order.getByLabel(/Reason for closing/).fill('Supplier discontinued the remaining units.')
  await order.getByRole('button', { name: 'Confirm closure' }).click()
  await expect(order.getByText('CLOSED', { exact: true })).toBeVisible()
  await expect(order.getByText('Supplier discontinued the remaining units.')).toBeVisible()
  const lines = order.getByRole('list', { name: 'Purchase order lines' })
  await expect(lines.getByText('60', { exact: true })).toBeVisible()
  await expect(lines.getByText('40', { exact: true })).toBeVisible()
  expect(await stock()).toBe(before + 60)
  const audit = await apiGet(page, '/audit-logs?action=PO_ITEMS_RECEIVED&resource_id=' + orderId)
  expect(audit.total).toBe(1)
  expect(audit.items[0].actor_email).toBe('warehouse@supplychainos.dev')
  expect(audit.items[0].operation_id).toBeTruthy()

  await page.keyboard.press('Escape')
  await expect(order).toBeHidden()
  await expect(page.getByLabel('Order status')).toHaveValue('open')
  await expect(page.getByRole('link', { name: number })).toHaveCount(0)
  await page.getByLabel('Order status').selectOption('CLOSED')
  const closedLink = page.getByRole('link', { name: number })
  await closedLink.click()
  await expect(order).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(closedLink).toBeFocused()
})

test('admin can open inventory, team and audit screens', async ({ page }) => {
  await login(page, 'Admin')
  await expect(page.getByText('Inventory at current item cost (USD)')).toBeVisible()
  await page.getByRole('link', { name: /Inventory & Ledger/i }).click()
  await expect(page.getByRole('heading', { name: /Inventory & Stock Ledger/i })).toBeVisible()
  const skuHistory = page.getByRole('button', { name: 'SKU-SRV-100 stock history at WH-NYC' })
  await skuHistory.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'SKU-SRV-100 @ WH-NYC' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(skuHistory).toBeFocused()

  await page.getByRole('link', { name: /Team & Roles/i }).click()
  await expect(page.getByRole('heading', { name: /Team & RBAC Roles/i })).toBeVisible()
  await expect(page.getByText('procurement@supplychainos.dev')).toBeVisible()

  await page.getByRole('link', { name: /Audit Trail/i }).click()
  await expect(page.getByRole('heading', { name: /Compliance Audit Trail/i })).toBeVisible()
})

test('warehouse retries stock changes and traces the transfer to its audit event', async ({ page }) => {
  await login(page, 'Warehouse')
  await page.getByRole('link', { name: /Inventory & Ledger/i }).click()

  const adjustments: unknown[] = []
  const transfers: unknown[] = []
  let transferId = ''
  await page.route('**/inventory/adjustments', async (route) => {
    adjustments.push(route.request().postDataJSON())
    if (adjustments.length > 1) return route.continue()
    const committed = await route.fetch()
    expect(committed.status()).toBe(201)
    await route.abort('failed')
  })
  await page.route('**/inventory/transfers', async (route) => {
    transfers.push(route.request().postDataJSON())
    if (transfers.length > 1) return route.continue()
    const committed = await route.fetch()
    expect(committed.status()).toBe(201)
    transferId = (await committed.json())[0].operation_id
    await route.abort('failed')
  })

  const onHand = async () => {
    const balances = await apiGet(page, '/inventory/balances?search=SKU-SRV-100')
    return Object.fromEntries(balances.items.map(
      (balance: { warehouse_code: string; qty_on_hand: number }) => [balance.warehouse_code, balance.qty_on_hand],
    ))
  }
  const before = await onHand()
  await page.getByRole('button', { name: 'Adjust Stock' }).click()
  const adjustment = page.getByRole('dialog', { name: 'Manual Stock Adjustment' })
  await chooseCatalogRecord(adjustment, 'Warehouse', 'WH-NYC — Newark East Hub')
  await chooseCatalogRecord(adjustment, 'Product SKU', 'SKU-SRV-100 — Rackmount Server Chassis 2U')
  await adjustment.getByLabel(/Quantity Delta/).fill('7')
  await adjustment.getByLabel(/Reason/).fill('Counted seven additional units')
  await adjustment.getByRole('button', { name: 'Record Adjustment' }).click()
  await expect(adjustment.getByRole('button', { name: 'Retry adjustment' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Resume adjustment' }).click()
  await expect(adjustment.getByLabel(/Quantity Delta/)).toHaveValue('7')
  await expect(adjustment.getByLabel(/Quantity Delta/)).toBeDisabled()
  await adjustment.getByRole('button', { name: 'Retry adjustment' }).click()
  await expect(adjustment).toBeHidden()
  expect(adjustments).toHaveLength(2)
  expect(adjustments[1]).toEqual(adjustments[0])

  await page.getByRole('button', { name: 'Transfer Stock' }).click()
  const transfer = page.getByRole('dialog', { name: 'Inter-Warehouse Stock Transfer' })
  await chooseCatalogRecord(transfer, 'From warehouse', 'WH-NYC — Newark East Hub')
  await chooseCatalogRecord(transfer, 'To warehouse', 'WH-LAX — Pacific Gateway DC')
  await chooseCatalogRecord(transfer, 'Product SKU', 'SKU-SRV-100 — Rackmount Server Chassis 2U')
  await transfer.getByLabel('Quantity').fill('5')
  await transfer.getByRole('button', { name: 'Execute Transfer' }).click()
  await expect(transfer.getByRole('button', { name: 'Retry transfer' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Resume transfer' }).click()
  await expect(transfer.getByLabel('Quantity')).toHaveValue('5')
  await expect(transfer.getByLabel('Quantity')).toBeDisabled()
  await transfer.getByRole('button', { name: 'Retry transfer' }).click()
  await expect(transfer).toBeHidden()
  expect(transfers).toHaveLength(2)
  expect(transfers[1]).toEqual(transfers[0])
  const after = await onHand()
  expect(after['WH-NYC']).toBe(before['WH-NYC'] + 7 - 5)
  expect(after['WH-LAX']).toBe(before['WH-LAX'] + 5)

  await page.getByRole('button', { name: 'Stock Movements' }).click()
  await page.locator('a[href="/audit-logs?operation_id=' + transferId + '"]').first().click()
  await expect(page.getByText('STOCK_TRANSFERRED', { exact: true })).toHaveCount(1)
  await expect(page.getByRole('row').filter({ hasText: 'STOCK_TRANSFERRED' }))
    .toContainText('warehouse@supplychainos.dev')

  await page.getByRole('link', { name: /Inventory & Ledger/i }).click()
  await page.getByRole('button', { name: 'Check inventory' }).click()
  const report = page.getByRole('dialog', { name: 'Inventory reconciliation' })
  await expect(report.getByText('No discrepancies found.')).toBeVisible()
})
