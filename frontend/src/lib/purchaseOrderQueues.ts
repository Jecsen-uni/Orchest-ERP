import type { PurchaseOrderQueue } from '@/types/erp'

export const purchaseOrderQueues = [
  { id: 'overdue', title: 'Overdue purchase orders', empty: 'No overdue deliveries.' },
  { id: 'approvals', title: 'Awaiting approval', empty: 'No orders awaiting approval.' },
  { id: 'incoming', title: 'Incoming receipts', empty: 'No orders ready to receive.' },
] as const

export function purchaseOrderQueueUrl(queue: PurchaseOrderQueue, orderId?: string) {
  const params = new URLSearchParams({ status: queue })
  if (orderId) params.set('order', orderId)
  return '/purchase-orders?' + params
}
