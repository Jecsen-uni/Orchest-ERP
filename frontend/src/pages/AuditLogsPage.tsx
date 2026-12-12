import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { Link, useSearchParams } from 'react-router-dom'
import { QueryTable } from '@/components/ui/DataTable'
import { Button, ErrorBanner, Select } from '@/components/ui/Primitives'
import { apiFetch } from '@/lib/api'
import { setSortParams, useServerSort } from '@/lib/listSorting'
import { useAuth } from '@/lib/auth'
import { formatDateTime } from '@/lib/utils'
import type { AuditLog, PaginatedResponse } from '@/types/erp'

export function AuditLogsPage() {
  const [search, setSearch] = useSearchParams()
  const operationId = search.get('operation_id')
  const { canReadGlobalAudit, canReadStockAudit } = useAuth()
  const canRead = canReadGlobalAudit || (canReadStockAudit && Boolean(operationId))
  const [resourceType, setResourceType] = useState('')
  const [page, setPage] = useState(1)
  const serverSort = useServerSort(setPage)

  const query = useQuery({
    queryKey: ['audit-logs', operationId, resourceType, page, serverSort.value],
    enabled: canRead,
    queryFn: () => {
      const params = setSortParams(new URLSearchParams({ page: String(page), page_size: '25' }), serverSort.value)
      if (operationId) params.set('operation_id', operationId)
      else if (resourceType) params.set('resource_type', resourceType)
      return apiFetch<PaginatedResponse<AuditLog>>(`/audit-logs?${params}`)
    },
  })

  if (!canRead) return <ErrorBanner message="Audit access is restricted." />

  const columns: ColumnDef<AuditLog, unknown>[] = [
    {
      accessorKey: 'created_at',
      header: 'Timestamp',
      cell: ({ row }) => <span className="text-xs">{formatDateTime(row.original.created_at)}</span>,
    },
    { accessorKey: 'actor_email', header: 'Actor' },
    {
      accessorKey: 'action',
      header: 'Action',
      cell: ({ row }) => (
        <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-800">
          {row.original.action}
        </span>
      ),
    },
    {
      accessorKey: 'resource_type',
      header: 'Entity',
      cell: ({ row }) => (
        <span className="text-xs font-medium capitalize text-slate-600">
          {row.original.resource_type.replaceAll('_', ' ')}
        </span>
      ),
    },
    {
      accessorKey: 'changes',
      enableSorting: false,
      header: 'Details / Diff',
      cell: ({ row }) => (
        <div className="space-y-2">
          {operationId && row.original.resource_type === 'purchase_order' && (
            <Link className="text-xs font-semibold text-blue-700 hover:underline"
              to={'/purchase-orders?order=' + row.original.resource_id}>View purchase order</Link>
          )}
          <code className={'block max-w-md rounded bg-slate-50 px-2 py-1 text-[11px] text-slate-600 '
            + (operationId ? 'whitespace-pre-wrap break-words' : 'truncate')}>
            {row.original.changes ? JSON.stringify(row.original.changes, null, operationId ? 2 : 0) : '—'}
          </code>
        </div>
      ),
    },
  ]

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Compliance Audit Trail</h1>
        </div>
        {!operationId && <Select
          aria-label="Audit entity"
          value={resourceType}
          onChange={(e) => {
            setResourceType(e.target.value)
            setPage(1)
          }}
          className="w-48"
        >
          <option value="">All Entities</option>
          <option value="purchase_order">Purchase Orders</option>
          <option value="sales_order">Sales Orders</option>
          <option value="inventory">Inventory</option>
          <option value="product">Products</option>
          <option value="supplier">Suppliers</option>
          <option value="warehouse">Warehouses</option>
        </Select>}
      </div>
      {operationId && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="break-all text-sm">Stock operation <code>{operationId}</code></p>
          {canReadGlobalAudit && <Button type="button" variant="outline" size="sm" onClick={() => {
            setPage(1)
            setResourceType('')
            setSearch({})
          }}>Show all events</Button>}
        </div>
      )}
      <QueryTable
        columns={columns}
        serverSort={serverSort}
        query={query}
        label="audit events"
        onPageChange={setPage}
      />
    </div>
  )
}
