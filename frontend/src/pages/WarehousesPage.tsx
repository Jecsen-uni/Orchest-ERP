import { useCallback, useMemo, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { Plus } from 'lucide-react'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { QueryTable } from '@/components/ui/DataTable'
import { Button, ErrorBanner, FieldLabel, Input, Modal } from '@/components/ui/Primitives'
import { ApiError, apiFetch } from '@/lib/api'
import { setSortParams, useServerSort } from '@/lib/listSorting'
import { useAuth } from '@/lib/auth'
import { formatDateTime } from '@/lib/utils'
import type { PaginatedResponse, Warehouse } from '@/types/erp'
import { WarehouseSkuAssignments } from './WarehouseSkuAssignments'

export function WarehousesPage() {
  const { hasRole } = useAuth()
  const canEdit = hasRole('admin', 'warehouse')
  const queryClient = useQueryClient()

  const [page, setPage] = useState(1)
  const serverSort = useServerSort(setPage)
  const [modalOpen, setModalOpen] = useState(false)
  const [assignmentsOpen, setAssignmentsOpen] = useState(false)
  const [editing, setEditing] = useState<Warehouse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [location, setLocation] = useState('')
  const [isActive, setIsActive] = useState(true)

  const query = useQuery({
    queryKey: ['warehouses', page, serverSort.value],
    queryFn: () => {
      const params = setSortParams(new URLSearchParams({ page: String(page), page_size: '20' }), serverSort.value)
      return apiFetch<PaginatedResponse<Warehouse>>('/warehouses?' + params)
    },
  })

  const saveMutation = useMutation({
    mutationFn: () => {
      if (editing) {
        return apiFetch(`/warehouses/${editing.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            name: name.trim(),
            location: location.trim(),
            is_active: isActive,
          }),
        })
      }
      return apiFetch('/warehouses', {
        method: 'POST',
        body: JSON.stringify({
          code: code.trim().toUpperCase(),
          name: name.trim(),
          location: location.trim(),
        }),
      })
    },
    onSuccess: () => {
      setModalOpen(false)
      setEditing(null)
      setError(null)
      void queryClient.invalidateQueries({ queryKey: ['warehouses'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] })
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save warehouse'),
  })

  function openCreate() {
    setEditing(null)
    setError(null)
    setCode('')
    setName('')
    setLocation('')
    setIsActive(true)
    setModalOpen(true)
  }

  const openEdit = useCallback((wh: Warehouse) => {
    if (!canEdit) return
    setEditing(wh)
    setError(null)
    setCode(wh.code)
    setName(wh.name)
    setLocation(wh.location)
    setIsActive(wh.is_active)
    setModalOpen(true)
  }, [canEdit])

  const columns = useMemo<ColumnDef<Warehouse, unknown>[]>(() => [
    {
      accessorKey: 'code',
      header: 'Code',
      cell: ({ row }) => canEdit ? (
        <button type="button" aria-label={'Edit warehouse ' + row.original.code}
          className="font-mono text-xs font-bold text-blue-700 hover:underline"
          onClick={(event) => { event.stopPropagation(); openEdit(row.original) }}>
          {row.original.code}
        </button>
      ) : (
        <span className="font-mono text-xs font-bold text-blue-700">{row.original.code}</span>
      ),
    },
    { accessorKey: 'name', header: 'Facility Name' },
    { accessorKey: 'location', header: 'Location' },
    {
      accessorKey: 'is_active',
      header: 'Status',
      cell: ({ row }) => (
        <StatusBadge
          value={row.original.is_active ? 'HEALTHY' : 'CANCELLED'}
          label={row.original.is_active ? 'Active' : 'Inactive'}
        />
      ),
    },
    {
      accessorKey: 'created_at',
      header: 'Created',
      cell: ({ row }) => <span className="text-xs">{formatDateTime(row.original.created_at)}</span>,
    },
  ], [canEdit, openEdit])

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    saveMutation.mutate()
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Warehouses</h1>
          <p className="text-sm text-slate-500">
            Distribution centers and fulfillment hubs.
            {canEdit && ' Click any row to edit.'}
          </p>
        </div>
        {canEdit && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" />
            Add Warehouse
          </Button>
        )}
      </div>

      <QueryTable
        columns={columns}
        serverSort={serverSort}
        query={query}
        label="warehouses"
        onPageChange={setPage}
        onRowClick={canEdit ? openEdit : undefined}
      />

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit Facility ${editing.code}` : 'Create Warehouse Facility'}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <ErrorBanner message={error} />
          <div>
            <FieldLabel required>Facility Code</FieldLabel>
            <Input
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="WH-DFW"
              pattern="^[A-Z0-9-]+$"
              disabled={Boolean(editing)}
              required
            />
          </div>
          <div>
            <FieldLabel required>Name</FieldLabel>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Dallas Central Hub"
              required
            />
          </div>
          <div>
            <FieldLabel required>Location</FieldLabel>
            <Input
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="Dallas, TX"
              required
            />
          </div>
          {editing && (
            <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                className="rounded border-slate-300 text-blue-600"
              />
              Facility Active
            </label>
          )}
          {editing && <Button type="button" variant="outline" onClick={() => setAssignmentsOpen(true)}>
            Manage SKU assignments
          </Button>}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending
                ? 'Saving...'
                : editing
                  ? 'Save Changes'
                  : 'Create Warehouse'}
            </Button>
          </div>
        </form>
      </Modal>
      <Modal open={Boolean(editing) && assignmentsOpen} onClose={() => setAssignmentsOpen(false)}
        title={editing ? 'SKU assignments for ' + editing.code : 'SKU assignments'}>
        {editing && assignmentsOpen && <WarehouseSkuAssignments warehouse={editing} />}
      </Modal>
    </div>
  )
}
