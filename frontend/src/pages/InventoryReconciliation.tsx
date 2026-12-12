import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { DataTable } from '@/components/ui/DataTable'
import { Button, ErrorBanner } from '@/components/ui/Primitives'
import { apiFetch } from '@/lib/api'
import { setSortParams, useServerSort } from '@/lib/listSorting'
import type { InventoryDiscrepancy, PaginatedResponse } from '@/types/erp'

const checkLabels: Record<InventoryDiscrepancy['check'], string> = {
  on_hand: 'On-hand balance',
  reserved: 'Reserved balance',
  po_receipt: 'Purchase order receipt',
  so_shipment: 'Sales order shipment',
  operation_audit: 'Matching operation audit event',
  adjustment_audit: 'Adjustment audit count',
}

const columns: ColumnDef<InventoryDiscrepancy, unknown>[] = [
  { accessorKey: 'check', header: 'Check', cell: ({ row }) => checkLabels[row.original.check] },
  { accessorKey: 'warehouse_code', header: 'Warehouse' },
  { accessorKey: 'sku', header: 'SKU' },
  { accessorKey: 'reference', header: 'Reference' },
  { accessorKey: 'expected', header: 'Expected' },
  { accessorKey: 'recorded', header: 'Recorded' },
]

export function InventoryReconciliation() {
  const [page, setPage] = useState(1)
  const serverSort = useServerSort(setPage)
  const report = useQuery({
    queryKey: ['inventory-reconciliation', page, serverSort.value],
    queryFn: () => apiFetch<PaginatedResponse<InventoryDiscrepancy>>(
      '/inventory/reconciliation?' + setSortParams(new URLSearchParams({ page: String(page) }), serverSort.value),
    ),
    staleTime: 0,
  })

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {report.data?.total === 0 && !report.isFetching && !report.isError && (
          <p role="status" className="text-sm font-medium text-emerald-700">No discrepancies found.</p>
        )}
        {Boolean(report.data?.total) && (
          <p role="status" className="text-sm font-medium text-slate-900">
            {report.data?.total} {report.data?.total === 1 ? 'discrepancy' : 'discrepancies'}
          </p>
        )}
        <Button type="button" variant="outline" size="sm" disabled={report.isFetching}
          onClick={() => void report.refetch()}>
          {report.isFetching ? 'Checking…' : 'Run check again'}
        </Button>
      </div>
      <ErrorBanner message={report.isError ? (report.data
        ? 'Could not refresh the check. Showing the previous result.'
        : 'Could not check inventory. Try again.') : null} />
      {(report.isLoading || Boolean(report.data?.total)) && (
        <DataTable columns={columns} data={report.data?.items ?? []} isLoading={report.isLoading} page={page}
          pages={report.data?.pages} onPageChange={setPage} serverSort={serverSort} />
      )}
    </div>
  )
}
