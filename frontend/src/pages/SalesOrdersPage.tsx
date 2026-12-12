import { useEffect, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { CheckCircle2, Plus, Trash2, Truck, XCircle } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { CatalogPicker } from '@/components/ui/CatalogPicker'
import { QueryTable } from '@/components/ui/DataTable'
import {
  Button,
  ErrorBanner,
  FieldLabel,
  Input,
  Modal,
  Select,
} from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { ApiError, apiFetch } from '@/lib/api'
import { setSortParams, type ServerSort } from '@/lib/listSorting'
import { useAuth } from '@/lib/auth'
import { useCatalogPage } from '@/lib/catalog'
import { formatCurrency, formatDateTime } from '@/lib/utils'
import type {
  PaginatedResponse,
  Product,
  SOStatus,
  SalesOrder,
} from '@/types/erp'

interface DraftSOLine {
  key: number
  product_id: string
  qty: string
  unit_price: string
}

const statuses: SOStatus[] = ['DRAFT', 'CONFIRMED', 'SHIPPED', 'CANCELLED']

function orderParams(params: URLSearchParams, orderId: string | null) {
  const next = new URLSearchParams(params)
  if (orderId) next.set('order', orderId)
  else next.delete('order')
  return next
}

function SalesOrderLink({ order }: { order: SalesOrder }) {
  const [params] = useSearchParams()
  return (
    <Link className="font-mono text-xs font-bold text-blue-700 hover:underline"
      to={{ search: orderParams(params, order.id).toString() }}
      onClick={(event) => event.stopPropagation()}>
      {order.so_number}
    </Link>
  )
}

const columns: ColumnDef<SalesOrder, unknown>[] = [
  { accessorKey: 'so_number', header: 'SO Number', cell: ({ row }) => <SalesOrderLink order={row.original} /> },
  { accessorKey: 'customer_name', header: 'Customer' },
  { accessorKey: 'warehouse_code', header: 'Fulfillment Hub' },
  {
    accessorKey: 'status',
    header: 'Status',
    cell: ({ row }) => <StatusBadge value={row.original.status} />,
  },
  {
    accessorKey: 'total_amount',
    header: 'Total',
    cell: ({ row }) => <span className="font-semibold">{formatCurrency(row.original.total_amount)}</span>,
  },
  {
    accessorKey: 'created_at',
    header: 'Created',
    cell: ({ row }) => <span className="text-xs">{formatDateTime(row.original.created_at)}</span>,
  },
]

function salesLine(key: number, qty: string, product?: Product): DraftSOLine {
  return {
    key, qty, product_id: product?.id ?? '',
    unit_price: product?.unit_cost == null ? '' : (Number(product.unit_cost) * 1.35).toFixed(2),
  }
}

export function SalesOrdersPage() {
  const { hasRole, canSeeFinancials } = useAuth()
  const canManage = hasRole('admin', 'procurement', 'warehouse')
  const canEditDraft = canSeeFinancials && canManage
  const canShip = hasRole('admin', 'warehouse')
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()

  const statusFilter = statuses.find((status) => status === params.get('status')) ?? ''
  const requestedPage = Number(params.get('page'))
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1
  const orderId = params.get('order')
  const [draft, setDraft] = useState<{ order?: SalesOrder } | null>(null)

  const [warehouseId, setWarehouseId] = useState('')
  const [customerName, setCustomerName] = useState('')
  const [customerEmail, setCustomerEmail] = useState('')
  const [notes, setNotes] = useState('')
  const [lines, setLines] = useState<DraftSOLine[]>([])

  const { data: warehouses } = useCatalogPage('warehouses', { enabled: canEditDraft, activeOnly: true })
  const { data: products } = useCatalogPage('products', { enabled: canEditDraft, activeOnly: true })
  const canSave = Boolean(warehouseId && lines.length && lines.every((line) => line.product_id))

  function invalidateAll(updated: SalesOrder) {
    queryClient.setQueryData(['sales-orders', 'detail', updated.id], updated)
    void queryClient.invalidateQueries({ queryKey: ['sales-orders'] })
    void queryClient.invalidateQueries({ queryKey: ['inventory-balances'] })
    void queryClient.invalidateQueries({ queryKey: ['inventory-movements'] })
    void queryClient.invalidateQueries({ queryKey: ['inventory-reconciliation'] })
    void queryClient.invalidateQueries({ queryKey: ['audit-logs'] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] })
  }

  const saveDraft = useMutation({
    mutationFn: () =>
      apiFetch<SalesOrder>(draft?.order ? `/sales-orders/${draft.order.id}` : '/sales-orders', {
        method: draft?.order ? 'PUT' : 'POST',
        body: JSON.stringify({
          warehouse_id: warehouseId,
          customer_name: customerName,
          customer_email: customerEmail || null,
          notes: notes || null,
          items: lines.map(({ product_id, qty, unit_price }) => ({ product_id, qty: Number(qty), unit_price })),
        }),
      }),
    onSuccess: (saved) => {
      setDraft(null)
      invalidateAll(saved)
      if (!draft?.order) setParams(orderParams(params, saved.id))
    },
  })

  const transitionMutation = useMutation({
    mutationFn: ({ soId, action }: { soId: string; action: 'confirm' | 'ship' | 'cancel' }) =>
      apiFetch<SalesOrder>(`/sales-orders/${soId}/${action}`, { method: 'POST' }),
    onSuccess: invalidateAll,
    onError: (error, { soId, action }) => {
      if (action === 'confirm' && error instanceof ApiError && error.status === 409) {
        void queryClient.invalidateQueries({ queryKey: ['sales-orders', 'detail', soId] })
        void queryClient.invalidateQueries({ queryKey: ['sales-orders', 'availability', soId] })
      }
    },
  })

  function openDraft(order?: SalesOrder) {
    saveDraft.reset()
    setWarehouseId(order?.warehouse_id ?? warehouses?.items[0]?.id ?? '')
    setCustomerName(order?.customer_name ?? '')
    setCustomerEmail(order?.customer_email ?? '')
    setNotes(order?.notes ?? '')
    setLines(order?.items.map((line, key) => ({
      key, product_id: line.product_id, qty: String(line.qty), unit_price: line.unit_price ?? '',
    })) ?? [salesLine(0, '2', products?.items[0])])
    setDraft({ order })
  }

  useEffect(() => {
    if (!draft || draft.order) return
    if (!warehouseId && warehouses?.items[0]) setWarehouseId(warehouses.items[0].id)
  }, [draft, warehouseId, warehouses])

  const visibleColumns = canSeeFinancials ? columns : columns.filter((column) =>
    !('accessorKey' in column && column.accessorKey === 'total_amount'))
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

  const soQuery = useQuery({
    queryKey: ['sales-orders', 'list', statusFilter, page, serverSort.value],
    queryFn: () => {
      const query = setSortParams(new URLSearchParams({ page: String(page), page_size: '20' }), serverSort.value)
      if (statusFilter) query.set('status', statusFilter)
      return apiFetch<PaginatedResponse<SalesOrder>>(`/sales-orders?${query}`)
    },
  })
  const detail = useQuery({
    queryKey: ['sales-orders', 'detail', orderId],
    queryFn: ({ signal }) => apiFetch<SalesOrder>(`/sales-orders/${encodeURIComponent(orderId ?? '')}`, { signal }),
    enabled: Boolean(orderId),
  })
  const unavailableOrder = detail.error instanceof ApiError && [404, 422].includes(detail.error.status)
  const selectedSo = unavailableOrder ? undefined : detail.data
  const showAvailability = selectedSo?.status === 'DRAFT'
  const availability = useQuery({
    queryKey: ['sales-orders', 'availability', orderId, selectedSo?.updated_at],
    queryFn: ({ signal }) => apiFetch<Record<string, number>>(`/sales-orders/${orderId}/availability`, { signal }),
    enabled: showAvailability && !draft,
    staleTime: 0,
  })
  const canReserve = availability.isSuccess && !availability.isFetching
    && selectedSo?.items.every((item) => (availability.data[item.product_id] ?? -1) >= item.qty)
  const actionsUnavailable = detail.isFetching || detail.isError || transitionMutation.isPending
  const actionError = transitionMutation.variables?.soId === orderId ? transitionMutation.error : null

  function handleDraftSubmit(e: FormEvent) {
    e.preventDefault()
    if (canSave && !saveDraft.isPending) saveDraft.mutate()
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Sales Orders</h1>
          <p className="text-sm text-slate-500">
            Confirmation reserves warehouse stock. Shipments cover the full order.
          </p>
        </div>
        {canEditDraft && (
          <Button onClick={() => openDraft()}>
            <Plus className="h-4 w-4" />
            New Sales Order
          </Button>
        )}
      </div>

      <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-3">
        <span className="text-xs font-medium text-slate-500">
          Open an order to confirm (reserve stock), ship, or cancel.
        </span>
        <Select
          aria-label="Order status"
          value={statusFilter}
          onChange={(e) => {
            const next = new URLSearchParams(params)
            if (e.target.value) next.set('status', e.target.value)
            else next.delete('status')
            next.delete('page')
            setParams(next)
          }}
          className="w-48"
        >
          <option value="">All Statuses</option>
          {statuses.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </Select>
      </div>

      <QueryTable
        columns={visibleColumns}
        serverSort={serverSort}
        query={soQuery}
        label="sales orders"
        onPageChange={(nextPage) => {
          const next = new URLSearchParams(params)
          next.set('page', String(nextPage))
          setParams(next)
        }}
        onRowClick={(so) => setParams(orderParams(params, so.id))}
      />

      {/* Create SO Modal */}
      <Modal
        open={Boolean(draft)}
        onClose={() => { if (!saveDraft.isPending) setDraft(null) }}
        title={draft?.order ? 'Edit Sales Order ' + draft.order.so_number : 'Create Sales Order'}
        maxWidth="max-w-2xl"
      >
        <form onSubmit={handleDraftSubmit} className="space-y-4">
          <ErrorBanner message={saveDraft.error instanceof ApiError
            ? saveDraft.error.message : saveDraft.error && 'Could not save this sales order.'} />
          <div className="grid gap-3 sm:grid-cols-3">
            <CatalogPicker kind="warehouses" label="Fulfillment warehouse" value={warehouseId} required activeOnly
              onSelect={(record) => setWarehouseId(record.id)} />
            <div>
              <FieldLabel htmlFor="so-customer" required>Customer Name</FieldLabel>
              <Input
                id="so-customer"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                required
                minLength={2}
                maxLength={180}
                placeholder="Acme Cloud Corp"
              />
            </div>
            <div>
              <FieldLabel htmlFor="so-email">Customer Email</FieldLabel>
              <Input
                id="so-email"
                type="email"
                value={customerEmail}
                onChange={(e) => setCustomerEmail(e.target.value)}
                placeholder="ops@acme.example.com"
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <FieldLabel required>Line Items</FieldLabel>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setLines((current) => [
                  ...current, salesLine(Math.max(...current.map((line) => line.key)) + 1, '1', products?.items[0]),
                ])}
              >
                <Plus className="h-3.5 w-3.5" />
                Add Line
              </Button>
            </div>

            {lines.map((line, idx) => (
              <fieldset key={line.key} className="grid items-start gap-2 sm:grid-cols-12">
                <legend className="sr-only">Line {idx + 1}</legend>
                <div className="sm:col-span-6">
                  <CatalogPicker kind="products" label="Product" value={line.product_id} required activeOnly
                    onSelect={(product) => {
                      if (product.id !== line.product_id) {
                        setLines((current) => current.map((item) =>
                          item.key === line.key ? salesLine(item.key, item.qty, product) : item,
                        ))
                      }
                    }} />
                </div>
                <div className="sm:col-span-2">
                  <FieldLabel htmlFor={'so-qty-' + line.key} required>Quantity</FieldLabel>
                  <Input
                    id={'so-qty-' + line.key}
                    type="number"
                    min={1}
                    max={2147483647}
                    required
                    value={line.qty}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((l, i) =>
                          i === idx
                            ? { ...l, qty: e.target.value }
                            : l,
                        ),
                      )
                    }
                  />
                </div>
                <div className="sm:col-span-3">
                  <FieldLabel htmlFor={'so-price-' + line.key} required>Unit price</FieldLabel>
                  <Input
                    id={'so-price-' + line.key}
                    type="number"
                    step="0.01"
                    min={0}
                    max={9999999999.99}
                    required
                    value={line.unit_price}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((l, i) =>
                          i === idx ? { ...l, unit_price: e.target.value } : l,
                        ),
                      )
                    }
                  />
                </div>
                <div className="sm:col-span-1">
                  {lines.length > 1 && (
                    <button
                      type="button"
                      aria-label={'Remove line ' + (idx + 1)}
                      onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}
                      className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 sm:mt-5"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </fieldset>
            ))}
          </div>

          <div>
            <FieldLabel htmlFor="so-notes">Notes</FieldLabel>
            <Input id="so-notes" value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" disabled={saveDraft.isPending} onClick={() => setDraft(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveDraft.isPending || !canSave}>
              {saveDraft.isPending ? 'Saving…' : draft?.order ? 'Save draft' : 'Create Draft SO'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* SO Detail Modal */}
      <Modal
        open={Boolean(orderId) && !draft}
        onClose={() => {
          if (!transitionMutation.isPending) transitionMutation.reset()
          setParams(orderParams(params, null), { replace: true })
        }}
        title={selectedSo ? `Sales Order ${selectedSo.so_number}` : 'Sales Order'}
        subtitle={
          selectedSo
            ? `${selectedSo.customer_name} · Hub ${selectedSo.warehouse_code}`
            : ''
        }
        maxWidth="max-w-2xl"
      >
        {detail.isLoading && <p role="status" className="text-sm text-slate-600">Loading order…</p>}
        {unavailableOrder ? <ErrorBanner message="Sales order not found." /> : (
          <QueryFailure query={detail} label="sales order" />
        )}
        {selectedSo && (
          <div className="space-y-4">
            <ErrorBanner message={actionError instanceof ApiError ? actionError.message : actionError && 'Action failed'} />
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-slate-50 p-4">
              <div className="flex items-center gap-3">
                <StatusBadge value={selectedSo.status} />
                {canSeeFinancials && <span className="text-sm font-semibold">
                  Total: {formatCurrency(selectedSo.total_amount)}
                </span>}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {canEditDraft && selectedSo.status === 'DRAFT' && (
                  <Button size="sm" variant="outline" disabled={actionsUnavailable}
                    onClick={() => openDraft(selectedSo)}>Edit draft</Button>
                )}
                {canManage && selectedSo.status === 'DRAFT' && (
                  <Button
                    size="sm"
                    disabled={actionsUnavailable || !canReserve}
                    onClick={() =>
                      transitionMutation.mutate({ soId: selectedSo.id, action: 'confirm' })
                    }
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Confirm &amp; Reserve Stock
                  </Button>
                )}
                {canShip && selectedSo.status === 'CONFIRMED' && (
                  <Button
                    size="sm"
                    disabled={actionsUnavailable}
                    onClick={() =>
                      transitionMutation.mutate({ soId: selectedSo.id, action: 'ship' })
                    }
                  >
                    <Truck className="h-3.5 w-3.5" />
                    Mark Shipped
                  </Button>
                )}
                {canManage && ['DRAFT', 'CONFIRMED'].includes(selectedSo.status) && (
                  <Button
                    variant="danger"
                    size="sm"
                    disabled={actionsUnavailable}
                    onClick={() =>
                      transitionMutation.mutate({ soId: selectedSo.id, action: 'cancel' })
                    }
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Cancel
                  </Button>
                )}
              </div>
            </div>

            {showAvailability && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-medium">Stock at {selectedSo.warehouse_code}</span>
                  {!availability.isError && <Button size="sm" variant="outline" disabled={availability.isFetching}
                    onClick={() => void availability.refetch()}>Refresh stock</Button>}
                </div>
                {availability.isFetching && <p role="status" className="text-sm text-slate-600">Checking available stock…</p>}
                <QueryFailure query={availability} label="stock availability" />
              </div>
            )}

            <div className="overflow-x-auto rounded-xl border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5 text-left">SKU / Product</th>
                    <th className="px-4 py-2.5 text-right">Qty</th>
                    {showAvailability && <th className="px-4 py-2.5 text-right">Available</th>}
                    {canSeeFinancials && <th className="px-4 py-2.5 text-right">Unit Price</th>}
                    {canSeeFinancials && <th className="px-4 py-2.5 text-right">Subtotal</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {selectedSo.items.map((item) => {
                    const available = availability.data?.[item.product_id]
                    return (
                    <tr key={item.id}>
                      <td className="px-4 py-2.5">
                        <div className="font-mono text-xs font-semibold text-blue-700">
                          {item.sku}
                        </div>
                        <div className="text-xs text-slate-600">{item.product_name}</div>
                      </td>
                      <td className="px-4 py-2.5 text-right">{item.qty}</td>
                      {showAvailability && <td className="px-4 py-2.5 text-right tabular-nums">
                        {available ?? '—'}
                        {available !== undefined && available < item.qty && (
                          <span className="block whitespace-nowrap text-xs font-semibold text-rose-700">Short by {item.qty - available}</span>
                        )}
                      </td>}
                      {canSeeFinancials && <td className="px-4 py-2.5 text-right">{formatCurrency(item.unit_price)}</td>}
                      {canSeeFinancials && <td className="px-4 py-2.5 text-right font-semibold">
                        {formatCurrency(item.line_total)}
                      </td>}
                    </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
