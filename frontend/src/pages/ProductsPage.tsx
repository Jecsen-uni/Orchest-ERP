import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { Plus } from 'lucide-react'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { QueryTable } from '@/components/ui/DataTable'
import { Button, ErrorBanner, FieldLabel, Input, Modal } from '@/components/ui/Primitives'
import { ApiError, apiFetch } from '@/lib/api'
import { setSortParams, useServerSort } from '@/lib/listSorting'
import { useAuth } from '@/lib/auth'
import { formatCurrency } from '@/lib/utils'
import type { PaginatedResponse, Product } from '@/types/erp'
import { ProductReorderDefaultsForm } from './ProductReorderDefaultsForm'

export function ProductsPage() {
  const { hasRole, canSeeFinancials } = useAuth()
  const canEdit = canSeeFinancials && hasRole('admin', 'procurement', 'warehouse')
  const canConfigureReorder = hasRole('admin', 'procurement')
  const queryClient = useQueryClient()

  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const serverSort = useServerSort(setPage)
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<Product | null>(null)
  const [reorderProduct, setReorderProduct] = useState<Product | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [sku, setSku] = useState('')
  const [name, setName] = useState('')
  const [category, setCategory] = useState('')
  const [unitCost, setUnitCost] = useState('100.00')
  const [reorderPoint, setReorderPoint] = useState('15')
  const [reorderQty, setReorderQty] = useState('50')
  const [isActive, setIsActive] = useState(true)

  const productsQuery = useQuery({
    queryKey: ['products', search, page, serverSort.value],
    queryFn: () => {
      const params = setSortParams(new URLSearchParams({ page: String(page), page_size: '20' }), serverSort.value)
      if (search.trim()) params.set('search', search.trim())
      return apiFetch<PaginatedResponse<Product>>(`/products?${params}`)
    },
  })

  const saveMutation = useMutation({
    mutationFn: () => {
      const payload = {
        name: name.trim(),
        category: category.trim(),
        unit_cost: unitCost,
        reorder_point: Number.parseInt(reorderPoint, 10),
        reorder_qty: Number.parseInt(reorderQty, 10),
      }
      if (editing) {
        return apiFetch(`/products/${editing.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ ...payload, is_active: isActive }),
        })
      }
      return apiFetch('/products', {
        method: 'POST',
        body: JSON.stringify({ ...payload, sku: sku.trim().toUpperCase() }),
      })
    },
    onSuccess: () => {
      setModalOpen(false)
      setEditing(null)
      setError(null)
      void queryClient.invalidateQueries({ queryKey: ['products'] })
      void queryClient.invalidateQueries({ queryKey: ['warehouse-skus'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] })
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save SKU'),
  })

  function openCreate() {
    setEditing(null)
    setError(null)
    setSku('')
    setName('')
    setCategory('')
    setUnitCost('100.00')
    setReorderPoint('15')
    setReorderQty('50')
    setIsActive(true)
    setModalOpen(true)
  }

  function openEdit(product: Product) {
    if (!canEdit) return
    setEditing(product)
    setError(null)
    setSku(product.sku)
    setName(product.name)
    setCategory(product.category)
    setUnitCost(product.unit_cost ?? '')
    setReorderPoint(String(product.reorder_point))
    setReorderQty(String(product.reorder_qty))
    setIsActive(product.is_active)
    setModalOpen(true)
  }

  const columns: ColumnDef<Product, unknown>[] = [
    {
      accessorKey: 'sku',
      header: 'SKU',
      cell: ({ row }) => (
        <span className="font-mono text-xs font-bold text-blue-700">{row.original.sku}</span>
      ),
    },
    { accessorKey: 'name', header: 'Product Name' },
    { accessorKey: 'category', header: 'Category' },
    {
      id: 'unit_cost',
      accessorKey: 'unit_cost',
      header: 'Unit Cost',
      cell: ({ row }) => formatCurrency(row.original.unit_cost),
    },
    { accessorKey: 'reorder_point', header: 'Reorder Pt' },
    { accessorKey: 'reorder_qty', header: 'Reorder Qty' },
    {
      accessorKey: 'is_active',
      header: 'Status',
      cell: ({ row }) => (
        <StatusBadge
          value={row.original.is_active ? 'HEALTHY' : 'CANCELLED'}
          label={row.original.is_active ? 'Active' : 'Archived'}
        />
      ),
    },
  ]

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    saveMutation.mutate()
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Product Catalog (SKUs)</h1>
          <p className="text-sm text-slate-500">
            Master SKU definitions and automated reorder thresholds.
            {canEdit && ' Click any row to edit.'}
          </p>
        </div>
        {canEdit && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" />
            Add Product SKU
          </Button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-3">
        <Input
          placeholder="Search SKU, name, or category..."
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(1)
          }}
          className="max-w-sm"
        />
      </div>

      <QueryTable
        columns={canSeeFinancials ? columns : columns.filter((column) => column.id !== 'unit_cost')}
        serverSort={serverSort}
        query={productsQuery}
        label="products"
        onPageChange={setPage}
        onRowClick={canEdit ? openEdit : undefined}
      />

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit SKU ${editing.sku}` : 'Create Product SKU'}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <ErrorBanner message={error} />
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <FieldLabel required>SKU Code</FieldLabel>
              <Input
                value={sku}
                onChange={(e) => setSku(e.target.value.toUpperCase())}
                placeholder="SKU-MEM-64G"
                pattern="^[A-Z0-9-]+$"
                disabled={Boolean(editing)}
                required
              />
            </div>
            <div>
              <FieldLabel required>Category</FieldLabel>
              <Input
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="Compute Hardware"
                required
              />
            </div>
          </div>
          <div>
            <FieldLabel required>Product Name</FieldLabel>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="64GB DDR5 ECC RDIMM"
              required
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <FieldLabel required>Unit Cost ($)</FieldLabel>
              <Input
                type="number"
                step="0.01"
                min={0}
                value={unitCost}
                onChange={(e) => setUnitCost(e.target.value)}
                required
              />
            </div>
            <div>
              <FieldLabel required>Reorder Point</FieldLabel>
              <Input
                type="number"
                min={0}
                value={reorderPoint}
                onChange={(e) => setReorderPoint(e.target.value)}
                required
              />
            </div>
            <div>
              <FieldLabel required>Reorder Qty</FieldLabel>
              <Input
                type="number"
                min={0}
                value={reorderQty}
                onChange={(e) => setReorderQty(e.target.value)}
                required
              />
            </div>
          </div>
          {editing && (
            <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                className="rounded border-slate-300 text-blue-600"
              />
              SKU Active in Catalog
            </label>
          )}
          <div className="flex justify-end gap-2 pt-2">
            {editing && canConfigureReorder && (
              <Button type="button" variant="outline" className="mr-auto" disabled={saveMutation.isPending}
                onClick={() => setReorderProduct(editing)}>Reorder defaults</Button>
            )}
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? 'Saving...' : editing ? 'Save Changes' : 'Create SKU'}
            </Button>
          </div>
        </form>
      </Modal>
      <Modal open={Boolean(reorderProduct)} onClose={() => setReorderProduct(null)}
        title={reorderProduct ? 'Reorder defaults for ' + reorderProduct.sku : 'Reorder defaults'}>
        {reorderProduct && <ProductReorderDefaultsForm key={reorderProduct.id}
          productId={reorderProduct.id} onClose={() => setReorderProduct(null)} />}
      </Modal>
    </div>
  )
}
