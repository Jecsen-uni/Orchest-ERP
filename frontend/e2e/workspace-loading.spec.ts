import { expect, test } from '@playwright/test'

test('sign-in loads page code on navigation and defers the stock chart on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 720 })
  const scripts = new Set<string>()
  page.on('request', (request) => {
    const { pathname } = new URL(request.url())
    if (pathname.startsWith('/assets/') && pathname.endsWith('.js')) {
      scripts.add(pathname.split('/').at(-1) ?? '')
    }
  })
  const loaded = (name: string) => [...scripts].some((script) => script.startsWith(name + '-'))

  await page.goto('/login')
  await expect(page).toHaveTitle(/Orchest ERP/)
  await expect(page.getByRole('heading', { name: 'Orchest ERP', exact: true })).toBeVisible()
  expect(loaded('DashboardPage')).toBe(false)
  expect(loaded('PurchaseOrdersPage')).toBe(false)
  expect(loaded('StockMovementChart')).toBe(false)

  await page.getByRole('button', { name: /Procurement/i }).click()
  await expect(page.getByRole('heading', { name: 'Purchase order queues' })).toBeVisible()
  expect(loaded('DashboardPage')).toBe(true)
  expect(loaded('PurchaseOrdersPage')).toBe(false)
  expect(loaded('StockMovementChart')).toBe(false)

  const movements = page.getByRole('region', { name: 'Stock movements (14 days)' })
  await movements.scrollIntoViewIfNeeded()
  await expect(movements.locator('svg.recharts-surface').first()).toBeVisible()
  expect(loaded('StockMovementChart')).toBe(true)

  await page.getByRole('button', { name: 'New Purchase Order', exact: true }).click()
  const draft = page.getByRole('dialog', { name: 'Create purchase order' })
  await expect(draft).toBeVisible()
  expect(loaded('PurchaseOrdersPage')).toBe(true)
  await expect(page).toHaveURL(/\/purchase-orders\?new=1$/)
  await draft.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(page).toHaveURL(/\/purchase-orders$/)
  await expect(draft).toBeHidden()
})
