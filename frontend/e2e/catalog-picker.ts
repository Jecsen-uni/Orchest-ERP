import { expect, type Locator } from '@playwright/test'

export function pickerTrigger(scope: Locator, field: string) {
  return scope.getByRole('button', { name: new RegExp('^' + field + ': ', 'i') })
}

export async function chooseCatalogRecord(scope: Locator, field: string, record: string) {
  const trigger = pickerTrigger(scope, field)
  await trigger.click()
  await scope.getByRole('list', { name: field + ' results', exact: false })
    .getByRole('button', { name: record, exact: true }).click()
  await expect(trigger).toHaveAccessibleName(new RegExp('^' + field + ': ', 'i'))
  await expect(trigger).toContainText(record)
}
