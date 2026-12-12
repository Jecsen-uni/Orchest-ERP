import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { Plus } from 'lucide-react'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { QueryTable } from '@/components/ui/DataTable'
import { Button, ErrorBanner, Modal, Select } from '@/components/ui/Primitives'
import { ApiError, apiFetch } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { setSortParams, type ServerSort } from '@/lib/listSorting'
import { purchaseOrderQueues } from '@/lib/purchaseOrderQueues'
import { formatCalendarDate, formatCurrency, formatDateTime } from '@/lib/utils'
import type { POStatus, PaginatedResponse, PurchaseOrder } from '@/types/erp'
import { PurchaseOrderDetail } from './PurchaseOrderDetail'
import { PurchaseOrderDraft, type ReorderDetails } from './PurchaseOrderDraft'

const statuses: POStatus[] = [
  'DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIALLY_RECEIVED', 'RECEIVED', 'CLOSED', 'CANCELLED',
]

function orderParams(params: URLSearchParams, id: string) {
  const next = new URLSearchParams(params)
  next.delete('productId')
  next.delete('warehouseId')
  next.delete('qty')
  next.delete('new')
  next.set('order', id)
  return next
}

function OrderLink({ order, compact = false }: { order: PurchaseOrder; compact?: boolean }) {
  const [params] = useSearchParams()
  return (
    <Link className={compact
      ? 'inline-flex min-h-11 items-center break-all font-mono text-sm font-bold text-blue-700 hover:underline'
      : 'font-mono text-xs font-bold text-blue-700 hover:underline'}
      to={{ search: orderParams(params, order.id).toString() }}>
      {order.po_number}
    </Link>
  )
}

const columns: ColumnDef<PurchaseOrder, unknown>[] = [
  {
    accessorKey: 'po_number',
    header: 'PO number',
    cell: ({ row }) => <OrderLink order={row.original} />,
  },
  { accessorKey: 'supplier_name', header: 'Supplier' },
  { accessorKey: 'warehouse_code', header: 'Destination' },
  {
    accessorKey: 'expected_date', header: 'Expected delivery',
    cell: ({ row }) => row.original.expected_date ? formatCalendarDate(row.original.expected_date) : '—',
  },
  {
    accessorKey: 'status', header: 'Status',
    cell: ({ row }) => <StatusBadge value={row.original.status} />,
  },
  {
    accessorKey: 'total_amount', header: 'Total',
    cell: ({ row }) => <span className="font-semibold">{formatCurrency(row.original.total_amount)}</span>,
  },
  {
    accessorKey: 'created_at', header: 'Created',
    cell: ({ row }) => <span className="text-xs">{formatDateTime(row.original.created_at)}</span>,
  },
]

export function PurchaseOrdersPage() {
  const { user, hasRole, canSeeFinancials } = useAuth()
  const canProcure = hasRole('admin', 'procurement')
  const canReceive = hasRole('admin', 'warehouse')
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [draft, setDraft] = useState<{ order?: PurchaseOrder; reorder?: ReorderDetails } | null>(null)
  const status = params.get('status') ?? 'open'
  const queue = purchaseOrderQueues.find(({ id }) => id === status)
  const orderId = params.get('order')
  const productId = params.get('productId')
  const reorder = productId && canProcure ? {
    productId, warehouseId: params.get('warehouseId') ?? '',
  } : undefined
  const newDraft = params.get('new') === '1' && canProcure
  const openDraft = draft ?? (reorder || newDraft ? { reorder } : null)
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)
  const visibleColumns = canSeeFinancials
    ? columns : columns.filter((column) => !('accessorKey' in column && column.accessorKey === 'total_amount'))
  const sortField = params.get('sort')
  const serverSort: ServerSort = {
    value: sortField && visibleColumns.some((column) => 'accessorKey' in column && column.accessorKey === sortField)
      ? { id: sortField, desc: params.get('direction') === 'desc' } : undefined,
    onChange(sort) {
      const next = setSortParams(new URLSearchParams(params), sort)
      next.delete('page')
      setParams(next)
    },
  }

  const orders = useQuery({
    queryKey: ['purchase-orders', 'list', status, page, serverSort.value],
    queryFn: () => {
      const query = setSortParams(new URLSearchParams({ page: String(page), page_size: '20' }), serverSort.value)
      if (queue) query.set('queue', queue.id)
      else if (status === 'open') query.set('open_only', 'true')
      else if (status !== 'all') query.set('status', status)
      return apiFetch<PaginatedResponse<PurchaseOrder>>('/purchase-orders?' + query)
    },
  })
  const detail = useQuery({
    queryKey: ['purchase-orders', 'detail', orderId],
    queryFn: () => apiFetch<PurchaseOrder>('/purchase-orders/' + orderId),
    enabled: Boolean(orderId),
  })

  function closeDetail() {
    const next = new URLSearchParams(params)
    next.delete('order')
    setParams(next, { replace: true })
  }

  function closeDraft() {
    setDraft(null)
    if (reorder || newDraft) {
      const next = new URLSearchParams(params)
      next.delete('productId')
      next.delete('warehouseId')
      next.delete('qty')
      next.delete('new')
      setParams(next, { replace: true })
    }
  }

  async function refresh(updated?: PurchaseOrder) {
    if (updated) queryClient.setQueryData(['purchase-orders', 'detail', updated.id], updated)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['purchase-orders'] }),
      queryClient.invalidateQueries({ queryKey: ['po-receipt-history'] }),
      queryClient.invalidateQueries({ queryKey: ['inventory-balances'] }),
      queryClient.invalidateQueries({ queryKey: ['inventory-movements'] }),
      queryClient.invalidateQueries({ queryKey: ['inventory-reconciliation'] }),
      queryClient.invalidateQueries({ queryKey: ['audit-logs'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
    ])
  }

  function saveDraft(updated: PurchaseOrder) {
    setDraft(null)
    void refresh(updated)
    setParams(orderParams(params, updated.id))
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Purchase Orders</h1>
        {canProcure && (
          <Button onClick={() => setDraft({})}><Plus className="h-4 w-4" /> New Purchase Order</Button>
        )}
      </div>
      <div className="flex">
        <Select aria-label="Order status" value={status} className="min-h-11 w-full text-base sm:min-h-0 sm:w-auto sm:text-sm"
          onChange={(event) => {
            const next = new URLSearchParams(params)
            next.set('status', event.target.value)
            next.delete('page')
            setParams(next)
          }}>
          <option value="open">Open orders</option>
          <option value="all">All statuses</option>
          {purchaseOrderQueues.map(({ id, title }) => <option key={id} value={id}>{title}</option>)}
          {statuses.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
        </Select>
      </div>
      <QueryTable columns={visibleColumns} query={orders} label="purchase orders" serverSort={serverSort}
          emptyMessage={queue?.empty ?? (status === 'open' ? 'No open purchase orders.' : 'No purchase orders match this status.')}
          renderCompact={(rows) => (
            <ul aria-label="Purchase orders" className="divide-y divide-slate-200">
              {rows.map((order) => (
                <li key={order.id} className="space-y-1 px-3 pb-3 pt-1">
                  <OrderLink order={order} compact />
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 break-words text-sm">
                      <p>{order.supplier_name}</p>
                      <p className="text-xs text-slate-600">{order.warehouse_code} · {order.warehouse_name}</p>
                    </div>
                    <StatusBadge value={order.status} />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                    <div>
                      <p>{order.expected_date ? 'Due ' + formatCalendarDate(order.expected_date) : 'No delivery date'}</p>
                      <p>Created {formatDateTime(order.created_at)}</p>
                    </div>
                    {canSeeFinancials && <p className="font-semibold">{formatCurrency(order.total_amount)}</p>}
                  </div>
                </li>
              ))}
            </ul>
          )}
          onPageChange={(nextPage) => {
            const next = new URLSearchParams(params)
            next.set('page', String(nextPage))
            setParams(next)
          }} />

      <Modal open={Boolean(openDraft)} onClose={closeDraft}
        title={draft?.order ? 'Edit purchase order ' + draft.order.po_number : 'Create purchase order'}
        maxWidth="max-w-3xl">
        {openDraft && <PurchaseOrderDraft
          key={openDraft.order?.id ?? (openDraft.reorder
            ? openDraft.reorder.productId + ':' + openDraft.reorder.warehouseId : 'new')}
          {...openDraft} onSave={saveDraft} onClose={closeDraft} />}
      </Modal>

      <Modal open={Boolean(orderId) && !openDraft} onClose={closeDetail}
        title={detail.data ? 'Purchase Order ' + detail.data.po_number : 'Purchase Order'}
        subtitle={detail.data && (detail.data.supplier_name + ' → ' + detail.data.warehouse_code + ' · ' + detail.data.warehouse_name)}
        maxWidth="max-w-3xl" fullScreenOnMobile>
        {detail.isLoading && <p className="text-sm text-slate-600">Loading order…</p>}
        {detail.isError && (
          <div className="mb-3 space-y-2">
            <ErrorBanner message={detail.data ? 'Could not refresh this order. Showing the last result.'
              : detail.error instanceof ApiError ? detail.error.message : 'Could not load this order.'} />
            <Button variant="outline" disabled={detail.isFetching}
              onClick={() => void detail.refetch()}>Retry order</Button>
          </div>
        )}
        {detail.data && user && (
          <PurchaseOrderDetail key={detail.data.id + ':' + user.id} order={detail.data}
            userId={user.id} canProcure={canProcure} canReceive={canReceive}
            refreshing={detail.isError || detail.isFetching}
            onEdit={() => setDraft({ order: detail.data })} onChange={refresh} />
        )}
      </Modal>
    </div>
  )
}
