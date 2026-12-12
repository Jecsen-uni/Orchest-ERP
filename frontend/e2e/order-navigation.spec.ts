import { expect, test } from '@playwright/test'

const orderNumber = 'SO-20261201-S901'

test('sales order links survive reload and preserve navigation through the filtered list', async ({ page, browser }) => {
  await page.goto('/login')
  await page.getByRole('button', { name: /Procurement/i }).click()
  await page.getByRole('link', { name: 'Sales Orders' }).click()

  const status = page.getByRole('combobox', { name: 'Order status' })
  await status.selectOption('SHIPPED')
  const sort = page.getByRole('columnheader', { name: 'SO Number' })
  await sort.getByRole('button').click()
  await expect(page).toHaveURL(/status=SHIPPED&sort=so_number&direction=asc$/)
  const listUrl = page.url()

  const order = page.getByRole('link', { name: orderNumber, exact: true })
  await expect(order).toHaveAttribute('href', /status=SHIPPED&sort=so_number&direction=asc&order=/)
  await order.focus()
  await page.keyboard.press('Enter')
  const detail = page.getByRole('dialog', { name: `Sales Order ${orderNumber}` })
  await expect(detail.getByText('Northstar Cloud Corp', { exact: false })).toBeVisible()
  const sharedUrl = page.url()
  expect(new URL(sharedUrl).searchParams.get('order')).toMatch(/^[\da-f-]{36}$/)

  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(listUrl)
  await expect(order).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(detail).toBeVisible()
  await page.reload()
  await expect(detail).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(listUrl)
  await expect(detail).toBeHidden()
  await expect(status).toHaveValue('SHIPPED')
  await expect(sort).toHaveAttribute('aria-sort', 'ascending')
  await page.goForward()
  await expect(detail).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(listUrl)

  const directUrl = new URL(sharedUrl)
  directUrl.searchParams.set('status', 'CONFIRMED')
  directUrl.searchParams.set('page', '2')
  const context = await browser.newContext()
  try {
    const recipient = await context.newPage()
    await recipient.goto(directUrl.toString())
    await recipient.getByRole('button', { name: /Warehouse/i }).click()
    const linkedOrder = recipient.getByRole('dialog', { name: `Sales Order ${orderNumber}` })
    await expect(linkedOrder).toBeVisible()
    await expect(linkedOrder.getByText('Northstar Cloud Corp', { exact: false })).toBeVisible()
    await linkedOrder.getByRole('button', { name: 'Close modal' }).click()
    directUrl.searchParams.delete('order')
    await expect(recipient).toHaveURL(directUrl.toString())
    await expect(recipient.getByRole('combobox', { name: 'Order status' })).toHaveValue('CONFIRMED')
    await expect(recipient.getByText(/Page 2 of/)).toBeVisible()
  } finally {
    await context.close()
  }
})

test('a sales order link handles temporary errors and missing orders', async ({ page }) => {
  await page.goto('/login')
  await page.getByRole('button', { name: /Procurement/i }).click()
  await page.getByRole('link', { name: 'Sales Orders' }).click()
  const detailRoute = /\/api\/v1\/sales-orders\/[\da-f-]{36}$/
  let fail = true
  await page.route(detailRoute, (route) => fail ? route.abort('failed') : route.continue())
  await page.getByRole('link', { name: orderNumber, exact: true }).click()
  const loadingOrder = page.getByRole('dialog', { name: 'Sales Order', exact: true })
  await expect(loadingOrder.getByRole('alert')).toHaveText('Could not load sales order.')
  fail = false
  await loadingOrder.getByRole('button', { name: 'Retry sales order' }).click()
  await expect(page.getByRole('dialog', { name: `Sales Order ${orderNumber}` })).toBeVisible()

  await page.goto('/sales-orders?status=SHIPPED&order=00000000-0000-0000-0000-000000000000')
  await expect(loadingOrder.getByRole('alert')).toHaveText('Sales order not found.')
  await loadingOrder.getByRole('button', { name: 'Close modal' }).click()
  await expect(page).toHaveURL(/sales-orders\?status=SHIPPED$/)
  await expect(page.getByRole('link', { name: orderNumber, exact: true })).toBeVisible()
})
