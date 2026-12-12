import { useMemo } from 'react'
import type { ColumnDef } from '@tanstack/react-table'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { QueryTable } from '@/components/ui/DataTable'
import type { QueryLoadState } from '@/components/ui/QueryFailure'
import type { ServerSort } from '@/lib/listSorting'
import { formatCurrency } from '@/lib/utils'
import type { InventoryBalance, PaginatedResponse } from '@/types/erp'

function StockHealth({ balance }: { balance: InventoryBalance }) {
  return <StatusBadge value={balance.is_low_stock ? 'LOW_STOCK' : 'HEALTHY'}
    label={balance.is_low_stock ? `Low (≤${balance.reorder_point})` : 'Healthy'} />
}

function StockHistoryButton({ balance, onOpen }: {
  balance: InventoryBalance
  onOpen: (balance: InventoryBalance) => void
}) {
  return (
    <button type="button" className="min-h-11 break-all text-left font-mono text-sm font-semibold text-blue-700 hover:underline md:min-h-0 md:text-xs"
      aria-label={balance.sku + ' stock history at ' + balance.warehouse_code}
      onClick={(event) => {
        event.stopPropagation()
        onOpen(balance)
      }}>
      {balance.sku}
    </button>
  )
}

const balanceValue = (balance: InventoryBalance) => Number(balance.unit_cost) * balance.qty_on_hand

export function StockBalances({ query, serverSort, onPageChange, canSeeFinancials, onOpenHistory }: {
  query: QueryLoadState<PaginatedResponse<InventoryBalance>> & { isLoading: boolean }
  serverSort: ServerSort
  onPageChange: (page: number) => void
  canSeeFinancials: boolean
  onOpenHistory: (balance: InventoryBalance) => void
}) {
  const columns = useMemo(() => {
    const tableColumns: ColumnDef<InventoryBalance, unknown>[] = [
      {
        accessorKey: 'warehouse_code',
        header: 'Warehouse',
        cell: ({ row }) => (
          <div>
            <span className="font-semibold text-slate-900">{row.original.warehouse_code}</span>
            <div className="text-xs text-slate-500">{row.original.warehouse_name}</div>
          </div>
        ),
      },
      {
        accessorKey: 'sku',
        header: 'SKU & Product',
        cell: ({ row }) => (
          <div>
            <StockHistoryButton balance={row.original} onOpen={onOpenHistory} />
            <div className="text-xs text-slate-700">{row.original.product_name}</div>
          </div>
        ),
      },
      { accessorKey: 'qty_on_hand', header: 'On hand' },
      { accessorKey: 'qty_reserved', header: 'Reserved' },
      {
        accessorKey: 'qty_available', header: 'Available',
        cell: ({ row }) => <strong>{row.original.qty_available}</strong>,
      },
      {
        id: 'value', accessorFn: balanceValue, header: 'At current item cost (USD)',
        cell: ({ row }) => formatCurrency(balanceValue(row.original)),
      },
      {
        accessorKey: 'is_low_stock', header: 'Health',
        cell: ({ row }) => <StockHealth balance={row.original} />,
      },
    ]
    return canSeeFinancials ? tableColumns : tableColumns.filter((column) => column.id !== 'value')
  }, [canSeeFinancials, onOpenHistory])

  return (
    <QueryTable columns={columns} query={query} label="stock balances" serverSort={serverSort}
      onPageChange={onPageChange} onRowClick={onOpenHistory} emptyMessage="No stock balances match these filters."
      renderCompact={(balances) => (
        <ul aria-label="Stock balances" className="divide-y divide-slate-200">
          {balances.map((balance) => (
            <li key={balance.id} className="space-y-2 px-3 pb-3 pt-1">
              <div className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-3">
                <div>
                  <StockHistoryButton balance={balance} onOpen={onOpenHistory} />
                  <p className="break-words text-sm text-slate-800">{balance.product_name}</p>
                  <p className="break-words text-xs text-slate-600">{balance.warehouse_code} · {balance.warehouse_name}</p>
                </div>
                <dl className="mt-2 rounded-lg bg-blue-50 px-2.5 py-1 text-right text-blue-900">
                  <dt className="text-xs">Available</dt>
                  <dd className="text-lg font-bold tabular-nums">{balance.qty_available}</dd>
                </dl>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dl className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-600">
                  <div className="flex gap-1"><dt>On hand</dt><dd>{balance.qty_on_hand}</dd></div>
                  <div className="flex gap-1"><dt>Reserved</dt><dd>{balance.qty_reserved}</dd></div>
                  {canSeeFinancials && <div className="flex gap-1"><dt>At current item cost</dt><dd>{formatCurrency(balanceValue(balance))}</dd></div>}
                </dl>
                <StockHealth balance={balance} />
              </div>
            </li>
          ))}
        </ul>
      )} />
  )
}
