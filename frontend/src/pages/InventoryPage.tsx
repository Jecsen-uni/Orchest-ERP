import { useCallback, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { ArrowLeftRight, Download, History, SlidersHorizontal } from 'lucide-react'
import { Link } from 'react-router-dom'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { CatalogPicker } from '@/components/ui/CatalogPicker'
import { QueryTable } from '@/components/ui/DataTable'
import {
  Button,
  ErrorBanner,
  FieldLabel,
  Input,
  Modal,
} from '@/components/ui/Primitives'
import { ApiError, apiDownload, apiFetch } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { useCatalogPage } from '@/lib/catalog'
import { setSortParams, useServerSort } from '@/lib/listSorting'
import { useInventoryOperation } from '@/lib/useInventoryOperation'
import { formatDateTime } from '@/lib/utils'
import type {
  InventoryBalance,
  InventoryMovement,
  PaginatedResponse,
} from '@/types/erp'
import { InventoryReconciliation } from './InventoryReconciliation'
import { StockBalances } from './StockBalances'

interface AdjustmentInput {
  warehouse_id: string
  product_id: string
  delta_qty: number
  notes: string
}

interface TransferInput {
  from_warehouse_id: string
  to_warehouse_id: string
  product_id: string
  qty: number
  notes: string | null
}

export function InventoryPage() {
  const { hasRole, user, canSeeFinancials, canReadStockAudit } = useAuth()
  const canMutate = hasRole('admin', 'warehouse')
  const queryClient = useQueryClient()

  const [tab, setTab] = useState<'balances' | 'movements'>('balances')
  const [warehouseFilter, setWarehouseFilter] = useState('')
  const [lowStockOnly, setLowStockOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [balancePage, setBalancePage] = useState(1)
  const [movementPage, setMovementPage] = useState(1)
  const [historyPage, setHistoryPage] = useState(1)
  const balanceSort = useServerSort(setBalancePage)
  const movementSort = useServerSort(setMovementPage)
  const historySort = useServerSort(setHistoryPage)

  const [adjustOpen, setAdjustOpen] = useState(false)
  const [transferOpen, setTransferOpen] = useState(false)
  const [reconciliationOpen, setReconciliationOpen] = useState(false)
  const [selectedBalance, setSelectedBalance] = useState<InventoryBalance | null>(null)

  const [adjWarehouseId, setAdjWarehouseId] = useState('')
  const [adjProductId, setAdjProductId] = useState('')
  const [adjDelta, setAdjDelta] = useState('10')
  const [adjNotes, setAdjNotes] = useState('')

  const [trFromWh, setTrFromWh] = useState('')
  const [trToWh, setTrToWh] = useState('')
  const [trProductId, setTrProductId] = useState('')
  const [trQty, setTrQty] = useState('5')
  const [trNotes, setTrNotes] = useState('')

  const { data: warehouses } = useCatalogPage('warehouses', { enabled: canMutate })
  const { data: products } = useCatalogPage('products', { enabled: canMutate })

  function balanceParams(params = new URLSearchParams()) {
    if (warehouseFilter) params.set('warehouse_id', warehouseFilter)
    if (lowStockOnly) params.set('low_stock_only', 'true')
    if (search.trim()) params.set('search', search.trim())
    return setSortParams(params, balanceSort.value)
  }

  const exportCsv = useMutation({
    mutationFn: (query: string) =>
      apiDownload('/inventory/export.csv' + (query ? '?' + query : ''), 'inventory-balances.csv'),
  })

  const balancesQuery = useQuery({
    queryKey: ['inventory-balances', warehouseFilter, lowStockOnly, search, balancePage, balanceSort.value],
    enabled: tab === 'balances',
    queryFn: () => {
      const params = balanceParams(new URLSearchParams({ page: String(balancePage), page_size: '20' }))
      return apiFetch<PaginatedResponse<InventoryBalance>>(`/inventory/balances?${params}`)
    },
  })

  const movementsQuery = useQuery({
    queryKey: ['inventory-movements', warehouseFilter, movementPage, movementSort.value],
    enabled: tab === 'movements',
    queryFn: () => {
      const params = setSortParams(
        new URLSearchParams({ page: String(movementPage), page_size: '25' }), movementSort.value,
      )
      if (warehouseFilter) params.set('warehouse_id', warehouseFilter)
      return apiFetch<PaginatedResponse<InventoryMovement>>(`/inventory/movements?${params}`)
    },
  })

  const skuHistoryQuery = useQuery({
    queryKey: ['sku-history', selectedBalance?.warehouse_id, selectedBalance?.product_id, historyPage, historySort.value],
    enabled: Boolean(selectedBalance),
    queryFn: () => {
      const params = setSortParams(new URLSearchParams({
        warehouse_id: selectedBalance!.warehouse_id,
        product_id: selectedBalance!.product_id,
        page: String(historyPage),
        page_size: '25',
      }), historySort.value)
      return apiFetch<PaginatedResponse<InventoryMovement>>(`/inventory/movements?${params}`)
    },
  })

  function refreshStock() {
    for (const key of [
      'inventory-balances', 'inventory-movements', 'sku-history', 'inventory-reconciliation',
      'audit-logs', 'dashboard-summary',
    ]) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }

  const adjustment = useInventoryOperation<AdjustmentInput>('adjustments', user?.id ?? '', () => {
    setAdjustOpen(false)
    refreshStock()
  })

  const transfer = useInventoryOperation<TransferInput>('transfers', user?.id ?? '', () => {
    setTransferOpen(false)
    refreshStock()
  })

  const canAdjust = Boolean(adjustment.pending || (adjWarehouseId && adjProductId))
  const canTransfer = Boolean(transfer.pending || (trFromWh && trToWh && trProductId))

  const openStockHistory = useCallback((balance: InventoryBalance) => {
    setHistoryPage(1)
    setSelectedBalance(balance)
  }, [])

  const movementColumns: ColumnDef<InventoryMovement, unknown>[] = [
    {
      accessorKey: 'created_at',
      header: 'Timestamp',
      cell: ({ row }) => <span className="text-xs">{formatDateTime(row.original.created_at)}</span>,
    },
    {
      accessorKey: 'movement_type',
      header: 'Type',
      cell: ({ row }) => <StatusBadge value={row.original.movement_type} />,
    },
    { accessorKey: 'warehouse_code', header: 'Warehouse' },
    {
      accessorKey: 'sku',
      header: 'SKU',
      cell: ({ row }) => (
        <div>
          <span className="font-mono text-xs font-semibold">{row.original.sku}</span>
          <div className="text-xs text-slate-500">{row.original.product_name}</div>
        </div>
      ),
    },
    {
      accessorKey: 'delta_qty',
      header: 'Delta',
      cell: ({ row }) => (
        <span
          className={
            row.original.delta_qty > 0
              ? 'font-bold text-emerald-600'
              : 'font-bold text-rose-600'
          }
        >
          {row.original.delta_qty > 0 ? `+${row.original.delta_qty}` : row.original.delta_qty}
        </span>
      ),
    },
    {
      accessorKey: 'balance_after',
      header: 'Balance After',
      cell: ({ row }) => <span className="font-semibold">{row.original.balance_after}</span>,
    },
    {
      accessorKey: 'reference_id',
      header: 'Reference',
      cell: ({ row }) => (
        <div>
          <span className="font-mono text-xs text-slate-600">
            {row.original.reference_id || row.original.reference_type}
          </span>
          {canReadStockAudit && row.original.operation_id && (
            <Link to={'/audit-logs?operation_id=' + row.original.operation_id}
              className="block text-xs font-semibold text-blue-700 hover:underline">
              Audit event
            </Link>
          )}
        </div>
      ),
    },
    { accessorKey: 'actor_email', header: 'Actor' },
  ]

  function openAdjustModal(balance?: InventoryBalance) {
    const pending = adjustment.pending
    setAdjWarehouseId(pending?.warehouse_id ?? balance?.warehouse_id ?? warehouses?.items[0]?.id ?? '')
    setAdjProductId(pending?.product_id ?? balance?.product_id ?? products?.items[0]?.id ?? '')
    setAdjDelta(String(pending?.delta_qty ?? 10))
    setAdjNotes(pending?.notes ?? '')
    setAdjustOpen(true)
  }

  function openTransferModal() {
    const pending = transfer.pending
    setTrFromWh(pending?.from_warehouse_id ?? warehouses?.items[0]?.id ?? '')
    setTrToWh(pending?.to_warehouse_id ?? warehouses?.items[1]?.id ?? warehouses?.items[0]?.id ?? '')
    setTrProductId(pending?.product_id ?? products?.items[0]?.id ?? '')
    setTrQty(String(pending?.qty ?? 5))
    setTrNotes(pending?.notes ?? '')
    setTransferOpen(true)
  }

  function handleAdjustSubmit(e: FormEvent) {
    e.preventDefault()
    if (!canAdjust) return
    adjustment.submit({
      warehouse_id: adjWarehouseId,
      product_id: adjProductId,
      delta_qty: Number(adjDelta),
      notes: adjNotes,
    })
  }

  function handleTransferSubmit(e: FormEvent) {
    e.preventDefault()
    if (!canTransfer) return
    transfer.submit({
      from_warehouse_id: trFromWh,
      to_warehouse_id: trToWh,
      product_id: trProductId,
      qty: Number(trQty),
      notes: trNotes || null,
    })
  }

  function filterByWarehouse(id: string) {
    setWarehouseFilter(id)
    setBalancePage(1)
    setMovementPage(1)
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Inventory &amp; Stock Ledger
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canSeeFinancials && tab === 'balances' && <Button
            variant="outline"
            aria-describedby="inventory-csv-scope"
            onClick={() => exportCsv.mutate(balanceParams().toString())}
            disabled={exportCsv.isPending}
          >
            <Download className="h-4 w-4" />
            {exportCsv.isPending ? 'Exporting CSV…' : 'Export CSV'}
          </Button>}
          {canMutate && (
            <>
              <Button variant="outline" onClick={() => setReconciliationOpen(true)}>
                Check inventory
              </Button>
              <Button variant="outline" onClick={() => openAdjustModal()}>
                <SlidersHorizontal className="h-4 w-4" />
                {adjustment.pending ? 'Resume adjustment' : 'Adjust Stock'}
              </Button>
              <Button onClick={openTransferModal}>
                <ArrowLeftRight className="h-4 w-4" />
                {transfer.pending ? 'Resume transfer' : 'Transfer Stock'}
              </Button>
            </>
          )}
        </div>
      </div>

      {canSeeFinancials && tab === 'balances' && (
        <p id="inventory-csv-scope" className="text-xs text-slate-600">CSV includes all balances that match the current filters.</p>
      )}
      <ErrorBanner message={exportCsv.error instanceof ApiError ? exportCsv.error.message
        : exportCsv.error && 'Could not download the CSV. Try again.'} />
      {/* Tabs + Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3">
        <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => {
              setTab('balances')
              setBalancePage(1)
            }}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
              tab === 'balances' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
            }`}
          >
            Warehouse Balances
          </button>
          <button
            type="button"
            onClick={() => {
              setTab('movements')
              setMovementPage(1)
            }}
            className={`inline-flex items-center gap-1 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
              tab === 'movements' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
            }`}
          >
            <History className="h-3.5 w-3.5" />
            Stock Movements
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {tab === 'balances' && (
            <>
              <Input
                aria-label="Search SKU or product"
                type="search"
                placeholder="Search SKU or product..."
                maxLength={100}
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setBalancePage(1)
                }}
                className="min-h-11 w-full text-base sm:min-h-0 sm:w-52 sm:text-sm"
              />
              <label className="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={lowStockOnly}
                  onChange={(e) => {
                    setLowStockOnly(e.target.checked)
                    setBalancePage(1)
                  }}
                  className="rounded border-slate-300 text-blue-600"
                />
                Low Stock Only
              </label>
            </>
          )}
          <div className="w-full sm:w-56">
            <CatalogPicker kind="warehouses" label="Warehouse" value={warehouseFilter}
              placeholder="All warehouses" onSelect={(record) => filterByWarehouse(record.id)}
              onClear={() => filterByWarehouse('')} />
          </div>
        </div>
      </div>

      {tab === 'balances' ? (
        <StockBalances
          query={balancesQuery}
          serverSort={balanceSort}
          onPageChange={setBalancePage}
          canSeeFinancials={canSeeFinancials}
          onOpenHistory={openStockHistory}
        />
      ) : (
        <QueryTable
          columns={movementColumns}
          query={movementsQuery}
          label="stock movements"
          serverSort={movementSort}
          onPageChange={setMovementPage}
        />
      )}

      <Modal open={reconciliationOpen} onClose={() => setReconciliationOpen(false)}
        title="Inventory reconciliation" maxWidth="max-w-4xl">
        {reconciliationOpen && <InventoryReconciliation />}
      </Modal>

      {/* Adjust Stock Modal */}
      <Modal
        open={adjustOpen}
        onClose={() => setAdjustOpen(false)}
        title="Manual Stock Adjustment"
        subtitle="Creates an audited cycle-count delta entry in the ledger."
      >
        <form onSubmit={handleAdjustSubmit} className="space-y-4">
          <ErrorBanner message={adjustment.error} />
          {adjustment.pending && !adjustment.busy && (
            <p role="status" className="text-sm text-slate-700">Retry to check the original adjustment.</p>
          )}
          <fieldset disabled={adjustment.pending !== null} className="space-y-4">
            <CatalogPicker kind="warehouses" label="Warehouse" value={adjWarehouseId} required
              onSelect={(record) => setAdjWarehouseId(record.id)} />
            <CatalogPicker kind="products" label="Product SKU" value={adjProductId} required
              onSelect={(record) => setAdjProductId(record.id)} />
            <div>
              <FieldLabel htmlFor="adjust-quantity" required>Quantity Delta (positive or negative)</FieldLabel>
              <Input
                id="adjust-quantity"
                type="number"
                value={adjDelta}
                onChange={(e) => setAdjDelta(e.target.value)}
                required
              />
            </div>
            <div>
              <FieldLabel htmlFor="adjust-notes" required>Reason / Cycle Count Notes</FieldLabel>
              <Input
                id="adjust-notes"
                value={adjNotes}
                onChange={(e) => setAdjNotes(e.target.value)}
                placeholder="e.g., Physical cycle count reconciliation"
                minLength={3}
                maxLength={500}
                required
              />
            </div>
          </fieldset>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setAdjustOpen(false)}>
              Close
            </Button>
            <Button type="submit" disabled={adjustment.busy || !canAdjust}>
              {adjustment.busy ? 'Recording…' : adjustment.pending ? 'Retry adjustment' : 'Record Adjustment'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Transfer Stock Modal */}
      <Modal
        open={transferOpen}
        onClose={() => setTransferOpen(false)}
        title="Inter-Warehouse Stock Transfer"
      >
        <form onSubmit={handleTransferSubmit} className="space-y-4">
          <ErrorBanner message={transfer.error} />
          {transfer.pending && !transfer.busy && (
            <p role="status" className="text-sm text-slate-700">Retry to check the original transfer.</p>
          )}
          <fieldset disabled={transfer.pending !== null} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <CatalogPicker kind="warehouses" label="From warehouse" value={trFromWh} required
                onSelect={(record) => setTrFromWh(record.id)} />
              <CatalogPicker kind="warehouses" label="To warehouse" value={trToWh} required
                onSelect={(record) => setTrToWh(record.id)} />
            </div>
            <CatalogPicker kind="products" label="Product SKU" value={trProductId} required
              onSelect={(record) => setTrProductId(record.id)} />
            <div>
              <FieldLabel htmlFor="transfer-quantity" required>Quantity</FieldLabel>
              <Input
                id="transfer-quantity"
                type="number"
                min={1}
                value={trQty}
                onChange={(e) => setTrQty(e.target.value)}
                required
              />
            </div>
            <div>
              <FieldLabel htmlFor="transfer-notes">Transfer Notes</FieldLabel>
              <Input
                id="transfer-notes"
                value={trNotes}
                onChange={(e) => setTrNotes(e.target.value)}
                placeholder="Optional shipment/manifest reference"
                maxLength={500}
              />
            </div>
          </fieldset>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setTransferOpen(false)}>
              Close
            </Button>
            <Button type="submit" disabled={transfer.busy || !canTransfer}>
              {transfer.busy ? 'Transferring…' : transfer.pending ? 'Retry transfer' : 'Execute Transfer'}
            </Button>
          </div>
        </form>
      </Modal>
      {/* SKU Movement History Drawer Modal */}
      <Modal
        open={Boolean(selectedBalance)}
        onClose={() => setSelectedBalance(null)}
        title={
          selectedBalance
            ? `${selectedBalance.sku} @ ${selectedBalance.warehouse_code}`
            : ''
        }
        subtitle={
          selectedBalance
            ? `${selectedBalance.product_name} · On hand: ${selectedBalance.qty_on_hand}, Reserved: ${selectedBalance.qty_reserved}, Available: ${selectedBalance.qty_available}`
            : ''
        }
        maxWidth="max-w-3xl"
      >
        {selectedBalance && (
          <div className="space-y-4">
            {canMutate && (
              <div className="flex justify-end gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setSelectedBalance(null)
                    openAdjustModal(selectedBalance)
                  }}
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                  Adjust This SKU
                </Button>
              </div>
            )}
            <QueryTable
              columns={movementColumns}
              query={skuHistoryQuery}
              label="SKU movement history"
              serverSort={historySort}
              onPageChange={setHistoryPage}
              emptyMessage="No movement entries recorded for this SKU at this warehouse."
            />
          </div>
        )}
      </Modal>
    </div>
  )
}
