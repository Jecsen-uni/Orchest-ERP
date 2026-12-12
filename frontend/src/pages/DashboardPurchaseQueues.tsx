import { Link } from 'react-router-dom'
import { Card } from '@/components/ui/Primitives'
import { purchaseOrderQueues, purchaseOrderQueueUrl } from '@/lib/purchaseOrderQueues'
import { formatCalendarDate } from '@/lib/utils'
import type { DashboardSummary } from '@/types/erp'

export function DashboardPurchaseQueues({ queues, stale }: {
  queues: DashboardSummary['purchase_order_queues']
  stale: boolean
}) {
  return (
    <section aria-labelledby="po-queues" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="po-queues" className="text-base font-semibold text-slate-900">Purchase order queues</h2>
        <a href="#reorder-alerts" className="text-sm font-medium text-blue-700 hover:underline">Go to Reorder Alerts</a>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {purchaseOrderQueues.map(({ id, title, empty }) => {
          const queue = queues[id]
          return (
            <Card key={id} className="p-4">
              <section aria-labelledby={'queue-' + id}>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 id={'queue-' + id} className="text-sm font-semibold text-slate-900">
                    {title} <span className="ml-1 font-normal tabular-nums text-slate-600">({queue.total})</span>
                  </h3>
                  <Link to={purchaseOrderQueueUrl(id)} aria-label={'View all ' + title.toLowerCase()}
                    className="text-sm font-medium text-blue-700 hover:underline">View all</Link>
                </div>
                {queue.items.length === 0 ? (
                  <p className="mt-3 text-sm text-slate-600">{stale ? 'No orders in the last update.' : empty}</p>
                ) : (
                  <ul className="mt-2 divide-y divide-slate-100">
                    {queue.items.map((order) => (
                      <li key={order.id} className="py-2 last:pb-0">
                        <Link to={purchaseOrderQueueUrl(id, order.id)}
                          className="break-all font-mono text-sm font-semibold text-blue-700 hover:underline">{order.po_number}</Link>
                        <p className="break-words text-xs text-slate-600">{order.warehouse_code} · {order.supplier_name}</p>
                        <p className="text-xs text-slate-600">
                          {order.expected_date ? 'Due ' + formatCalendarDate(order.expected_date) : 'No delivery date'}
                          {id !== 'approvals' && ` · ${order.qty_remaining} ${order.qty_remaining === 1 ? 'unit' : 'units'} remaining`}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </Card>
          )
        })}
      </div>
    </section>
  )
}
