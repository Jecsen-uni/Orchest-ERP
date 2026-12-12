import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CatalogPicker } from '@/components/ui/CatalogPicker'
import { Button, ErrorBanner, Input } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { ApiError, apiFetch } from '@/lib/api'
import type { PaginatedResponse, Warehouse } from '@/types/erp'

interface AssignedSku {
  product_id: string
  sku: string
  product_name: string
  is_active: boolean
}

export function WarehouseSkuAssignments({ warehouse }: { warehouse: Warehouse }) {
  const client = useQueryClient()
  const [productId, setProductId] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const path = `/warehouses/${warehouse.id}/skus`
  const warehouseKey = ['warehouse-skus', warehouse.id]
  const assignments = useQuery({
    queryKey: [...warehouseKey, search.trim(), page],
    queryFn: ({ signal }) => apiFetch<PaginatedResponse<AssignedSku>>(
      `${path}?${new URLSearchParams({ search: search.trim(), page: String(page) })}`, { signal },
    ),
  })
  const data = assignments.data
  const change = useMutation({
    mutationFn: ({ id, method }: { id: string; method: 'PUT' | 'DELETE' }) =>
      apiFetch(`${path}/${id}`, { method }),
    onSuccess: async (_, { method }) => {
      if (method === 'PUT') {
        setProductId('')
        setSearch('')
        setPage(1)
      } else if (page > 1 && data?.items.length === 1) {
        setPage(page - 1)
      }
      await Promise.all([
        client.invalidateQueries({ queryKey: warehouseKey }),
        client.invalidateQueries({ queryKey: ['audit-logs'] }),
        client.invalidateQueries({ queryKey: ['dashboard-summary'] }),
      ])
    },
  })

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">Assigned SKUs are monitored for low stock at this warehouse, including at zero available units.</p>
      {warehouse.is_active ? (
        <form onSubmit={(event) => {
          event.preventDefault()
          if (productId && !change.isPending) change.mutate({ id: productId, method: 'PUT' })
        }}>
          <fieldset className="space-y-2" disabled={change.isPending}>
            <CatalogPicker kind="products" label="SKU to assign" value={productId} activeOnly required
              onSelect={(product) => setProductId(product.id)} />
            <Button type="submit" disabled={change.isPending || !productId}>Assign SKU</Button>
          </fieldset>
        </form>
      ) : <p className="text-sm text-slate-600">Activate this warehouse to add assignments.</p>}

      <ErrorBanner message={change.error instanceof ApiError ? change.error.message
        : change.error && 'Could not save the assignment change.'} />
      <Input type="search" aria-label="Search assigned SKUs" placeholder="Search assigned SKUs…"
        maxLength={100} value={search} disabled={change.isPending}
        onChange={(event) => { setSearch(event.target.value); setPage(1) }} />
      <QueryFailure query={assignments} label="assigned SKUs" />
      {assignments.isLoading && <p role="status" className="text-sm text-slate-600">Loading assigned SKUs…</p>}
      {data && !assignments.isError && data.items.length === 0 && (
        <p className="text-sm text-slate-600">{search.trim() ? 'No matching assignments.' : 'No SKUs are assigned.'}</p>
      )}
      {Boolean(data?.items.length) && (
        <ul aria-label="Assigned SKUs" className="divide-y divide-slate-200 rounded-lg border border-slate-200">
          {data?.items.map((item) => (
            <li key={item.product_id} className="flex flex-wrap items-center justify-between gap-2 p-3">
              <div className="min-w-0 break-words">
                <p className="font-mono text-sm font-semibold">{item.sku}</p>
                <p className="text-xs text-slate-600">{item.product_name}{!item.is_active && ' · Archived'}</p>
              </div>
              <Button type="button" variant="outline" size="sm" disabled={change.isPending}
                aria-label={'Remove assignment for ' + item.sku}
                onClick={() => change.mutate({ id: item.product_id, method: 'DELETE' })}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      {data && (page > 1 || data.pages > 1) && (
        <nav aria-label="Assigned SKU pages" className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
          <Button size="sm" variant="outline" disabled={page <= 1 || change.isPending}
            onClick={() => setPage(page - 1)}>Previous</Button>
          <span>Page {page} of {data.pages}</span>
          <Button size="sm" variant="outline" disabled={page >= data.pages || change.isPending}
            onClick={() => setPage(page + 1)}>Next</Button>
        </nav>
      )}
    </div>
  )
}
