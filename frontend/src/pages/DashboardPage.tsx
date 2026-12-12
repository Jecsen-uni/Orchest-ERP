import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  Building2,
  ClipboardCheck,
  DollarSign,
  Package,
  ShoppingCart,
} from 'lucide-react'
import { Button, Card } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { apiFetch } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { purchaseOrderQueueUrl } from '@/lib/purchaseOrderQueues'
import { formatCurrency } from '@/lib/utils'
import type { DashboardSummary } from '@/types/erp'
import { DashboardPurchaseQueues } from './DashboardPurchaseQueues'
import { StockMovementPanel } from './StockMovementPanel'

export function DashboardPage() {
  const navigate = useNavigate()
  const { hasRole, canSeeFinancials } = useAuth()
  const canProcure = hasRole('admin', 'procurement')
  const canReceive = hasRole('warehouse')
  const [alertPage, setAlertPage] = useState(1)
  const overview = useQuery({
    queryKey: ['dashboard-summary', alertPage],
    queryFn: ({ signal }) => apiFetch<DashboardSummary>(
      '/dashboard/summary' + (alertPage > 1 ? '?low_stock_page=' + alertPage : ''), { signal },
    ),
    placeholderData: keepPreviousData,
  })
  const { data, isLoading } = overview

  const kpis = [
    ...(canSeeFinancials ? [{
      label: 'Inventory at current item cost (USD)',
      value: data ? formatCurrency(data.total_inventory_value) : '—',
      icon: DollarSign,
      color: 'text-emerald-600 bg-emerald-50',
    }] : []),
    {
      label: 'Active SKUs',
      value: data ? String(data.total_skus) : '—',
      icon: Package,
      color: 'text-blue-600 bg-blue-50',
    },
    {
      label: 'Active Warehouses',
      value: data ? String(data.active_warehouses) : '—',
      icon: Building2,
      color: 'text-indigo-600 bg-indigo-50',
    },
    {
      label: 'Low-Stock Alerts',
      value: data ? String(data.low_stock_count) : '—',
      icon: AlertTriangle,
      color:
        data && data.low_stock_count > 0
          ? 'text-rose-600 bg-rose-50'
          : 'text-slate-600 bg-slate-100',
    },
    {
      label: 'Open Purchase Orders',
      value: data ? String(data.open_purchase_orders) : '—',
      icon: ClipboardCheck,
      color: 'text-amber-600 bg-amber-50',
    },
    {
      label: 'Pending Sales Orders',
      value: data ? String(data.pending_sales_orders) : '—',
      icon: ShoppingCart,
      color: 'text-cyan-600 bg-cyan-50',
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Operations Overview</h1>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => navigate('/inventory')}>
            View Stock Ledger
          </Button>
          {canProcure && <Button onClick={() => navigate('/purchase-orders?new=1')}>New Purchase Order</Button>}
          {canReceive && <Button onClick={() => navigate(purchaseOrderQueueUrl('incoming'))}>Receive purchase orders</Button>}
        </div>
      </div>

      <QueryFailure label="operations overview" query={overview} />
      {isLoading && <p role="status" className="text-sm text-slate-600">Loading operations overview…</p>}
      {data && <>
        <DashboardPurchaseQueues queues={data.purchase_order_queues} stale={overview.isError} />
        <div className="grid gap-6 lg:grid-cols-5">
          <Card className="p-5 lg:col-span-3">
            <div className="flex items-center justify-between">
              <div>
                <h2 id="reorder-alerts" className="scroll-mt-20 text-base font-semibold text-slate-900">Reorder Alerts</h2>
                <p className="text-xs text-slate-500">Assigned SKUs at or below reorder point</p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => navigate('/inventory')}>
                All Stock →
              </Button>
            </div>

            <div className="mt-4" aria-busy={overview.isFetching}>
              {!data.low_stock_items.length ? (
                <p className="py-8 text-center text-sm text-slate-600">
                  {overview.isError ? 'The last successful update had no reorder alerts.'
                    : 'No assigned SKUs are at or below their reorder points.'}
                </p>
              ) : (
                <ul aria-label="Low-stock alerts" className="divide-y divide-slate-100">
                  {data.low_stock_items.map((item) => (
                  <li
                    key={`${item.warehouse_id}-${item.product_id}`}
                    className="flex flex-wrap items-center justify-between gap-y-2 py-3 sm:flex-nowrap"
                  >
                    <div className="min-w-0 pr-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="break-all font-mono text-xs font-semibold text-slate-900">
                          {item.sku}
                        </span>
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
                          {item.warehouse_code}
                        </span>
                      </div>
                      <p className="truncate text-xs text-slate-500">{item.product_name}</p>
                    </div>
                    <div className="flex items-center gap-3 text-right">
                      <div>
                        <span className="text-sm font-bold text-rose-600">
                          {item.qty_available} avail
                        </span>
                        <p className="text-xs text-slate-600">{item.qty_incoming} incoming</p>
                        <p className="text-xs text-slate-500">Min {item.reorder_point}</p>
                      </div>
                      {canProcure && (
                        <Button
                          size="sm"
                          variant="outline"
                            aria-label={'Reorder ' + item.sku + ' at ' + item.warehouse_code}
                          onClick={() =>
                            navigate(
                              `/purchase-orders?warehouseId=${item.warehouse_id}&productId=${item.product_id}`,
                            )
                          }
                        >
                          Reorder
                        </Button>
                      )}
                    </div>
                  </li>
                  ))}
                </ul>
              )}
            </div>
            {(data.low_stock_pages > 1 || alertPage > 1) && (
              <nav aria-label="Low-stock alert pages" className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <span>Page {data.low_stock_page} of {data.low_stock_pages}</span>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" disabled={overview.isFetching || alertPage === 1}
                    onClick={() => setAlertPage(Math.max(1, data.low_stock_page - 1))}>Previous alerts</Button>
                  <Button size="sm" variant="outline" disabled={overview.isFetching || data.low_stock_page >= data.low_stock_pages}
                    onClick={() => setAlertPage(data.low_stock_page + 1)}>Next alerts</Button>
                </div>
              </nav>
            )}
          </Card>
          <div className="grid self-start gap-3 sm:grid-cols-2 lg:col-span-2">
            {kpis.map(({ label, value, icon: Icon, color }) => (
              <Card key={label} className="flex items-center justify-between gap-2 p-4">
                <div>
                  <p className="text-xs font-medium text-slate-600">{label}</p>
                  <p className="mt-1 text-xl font-semibold text-slate-900">{value}</p>
                </div>
                <div className={`shrink-0 rounded-lg p-2 ${color}`}><Icon className="h-4 w-4" /></div>
              </Card>
            ))}
          </div>
        </div>
        <StockMovementPanel data={data.movement_trend} />
      </>}
    </div>
  )
}
