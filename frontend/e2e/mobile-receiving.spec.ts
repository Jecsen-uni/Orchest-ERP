import { expect, test, type Page } from '@playwright/test'
import { chooseCatalogRecord } from './catalog-picker'

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

async function openSection(page: Page, name: string) {
  await page.getByRole('button', { name: 'Open navigation' }).tap()
  await page.getByRole('link', { name, exact: true }).tap()
}

test('warehouse sees available stock by SKU and receives part of a purchase order on a phone', async ({ page }) => {
  const sku = 'SKU-NET-204'
  const orderNumber = 'PO-20261202-B208'
  await page.goto('/login')
  await page.getByRole('button', { name: /Warehouse/i }).tap()

  await openSection(page, 'Inventory & Ledger')
  const main = page.getByRole('main')
  await chooseCatalogRecord(main, 'Warehouse', 'WH-NYC — Newark East Hub')
  await main.getByRole('combobox', { name: 'Sort results' }).selectOption('qty_available:asc')
  const search = main.getByRole('searchbox', { name: 'Search SKU or product' })
  await search.fill(sku)

  const balances = main.getByRole('list', { name: 'Stock balances' })
  const stockHistory = page.getByRole('button', { name: `${sku} stock history at WH-NYC` })
  const balance = balances.getByRole('listitem').filter({ has: stockHistory })
  const available = balance.locator('dl').filter({ hasText: 'Available' }).locator('dd')
  await expect(balance).toHaveCount(1)
  await expect(available).toHaveText(/^\d+$/)
  await expect(available).toBeInViewport({ ratio: 1 })
  await expect(stockHistory).toBeInViewport({ ratio: 1 })
  const availableBefore = Number(await available.innerText())

  await openSection(page, 'Dashboard')
  await page.getByRole('button', { name: 'Receive purchase orders', exact: true }).tap()
  await expect(page.getByRole('combobox', { name: 'Order status' })).toHaveValue('incoming')
  const purchaseOrders = page.getByRole('list', { name: 'Purchase orders' })
  const orderLink = purchaseOrders.getByRole('link', { name: orderNumber, exact: true })
  await orderLink.scrollIntoViewIfNeeded()
  await expect(orderLink).toBeInViewport({ ratio: 1 })
  await orderLink.tap()
  const order = page.getByRole('dialog', { name: `Purchase Order ${orderNumber}` })
  const quantity = order.getByRole('spinbutton', { name: 'Receive now for ' + sku })
  const otherQuantity = order.getByRole('spinbutton', { name: 'Receive now for SKU-OPT-10G' })
  const confirm = order.getByRole('button', { name: 'Confirm stock receipt' })

  await expect(confirm).toBeDisabled()
  await expect(quantity).toHaveAttribute('inputmode', 'numeric')
  await expect(quantity).toHaveAttribute('max', '25')
  await expect(quantity).toHaveValue('')
  expect((await quantity.boundingBox())?.height).toBeGreaterThanOrEqual(44)
  await quantity.tap()
  await quantity.fill('4')
  await expect(otherQuantity).toHaveValue('')

  await page.setViewportSize({ width: 390, height: 520 })
  await order.evaluate((dialog) => { dialog.scrollTop = 0 })
  await expect(confirm).toBeInViewport({ ratio: 1 })
  await expect(order.getByRole('button', { name: 'Close modal' })).toBeInViewport({ ratio: 1 })
  expect(await order.evaluate((dialog) => dialog.scrollWidth)).toBe(390)
  await confirm.tap()

  await expect(order.getByText('Receipt posted. 4 units received.')).toBeVisible()
  await expect(order.getByText('PARTIALLY RECEIVED', { exact: true })).toBeVisible()
  await expect(quantity).toHaveAttribute('max', '21')
  await expect(otherQuantity).toHaveAttribute('max', '100')
  const history = order.getByRole('region', { name: 'Receipt history' })
  await expect(history.getByText(`${sku} · 4 units`)).toBeVisible()
  await order.getByRole('button', { name: 'Close modal' }).tap()
  await expect(orderLink).toBeFocused()

  await page.setViewportSize({ width: 390, height: 844 })
  await openSection(page, 'Inventory & Ledger')
  await search.fill(sku)
  await expect(available).toHaveText(String(availableBefore + 4))
})
