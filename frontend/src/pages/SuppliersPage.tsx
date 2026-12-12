import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { Plus } from 'lucide-react'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { QueryTable } from '@/components/ui/DataTable'
import { Button, ErrorBanner, FieldLabel, Input, Modal } from '@/components/ui/Primitives'
import { ApiError, apiFetch } from '@/lib/api'
import { reorderDefaultsKey } from '@/lib/reorderDefaults'
import { setSortParams, useServerSort } from '@/lib/listSorting'
import { useAuth } from '@/lib/auth'
import type { PaginatedResponse, Supplier } from '@/types/erp'

export function SuppliersPage() {
  const { hasRole } = useAuth()
  const canEdit = hasRole('admin', 'procurement')
  const queryClient = useQueryClient()

  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const serverSort = useServerSort(setPage)
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<Supplier | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [name, setName] = useState('')
  const [contactName, setContactName] = useState('')
  const [contactEmail, setContactEmail] = useState('')
  const [leadTime, setLeadTime] = useState('7')
  const [terms, setTerms] = useState('NET 30')
  const [isActive, setIsActive] = useState(true)

  const query = useQuery({
    queryKey: ['suppliers', search, page, serverSort.value],
    queryFn: () => {
      const params = setSortParams(new URLSearchParams({ page: String(page), page_size: '20' }), serverSort.value)
      if (search.trim()) params.set('search', search.trim())
      return apiFetch<PaginatedResponse<Supplier>>(`/suppliers?${params}`)
    },
  })

  const saveMutation = useMutation({
    mutationFn: () => {
      const payload = {
        name: name.trim(),
        contact_name: contactName.trim(),
        contact_email: contactEmail.trim(),
        lead_time_days: Number.parseInt(leadTime, 10),
        payment_terms: terms.trim(),
      }
      if (editing) {
        return apiFetch(`/suppliers/${editing.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ ...payload, is_active: isActive }),
        })
      }
      return apiFetch('/suppliers', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onSuccess: () => {
      setModalOpen(false)
      setEditing(null)
      setError(null)
      void queryClient.invalidateQueries({ queryKey: ['suppliers'] })
      void queryClient.invalidateQueries({ queryKey: reorderDefaultsKey })
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save supplier'),
  })

  function openCreate() {
    setEditing(null)
    setError(null)
    setName('')
    setContactName('')
    setContactEmail('')
    setLeadTime('7')
    setTerms('NET 30')
    setIsActive(true)
    setModalOpen(true)
  }

  function openEdit(supplier: Supplier) {
    if (!canEdit) return
    setEditing(supplier)
    setError(null)
    setName(supplier.name)
    setContactName(supplier.contact_name)
    setContactEmail(supplier.contact_email)
    setLeadTime(String(supplier.lead_time_days))
    setTerms(supplier.payment_terms)
    setIsActive(supplier.is_active)
    setModalOpen(true)
  }

  const columns: ColumnDef<Supplier, unknown>[] = [
    {
      accessorKey: 'name',
      header: 'Supplier',
      cell: ({ row }) => <span className="font-semibold text-slate-900">{row.original.name}</span>,
    },
    { accessorKey: 'contact_name', header: 'Contact' },
    { accessorKey: 'contact_email', header: 'Email' },
    {
      accessorKey: 'lead_time_days',
      header: 'Lead Time',
      cell: ({ row }) => `${row.original.lead_time_days} days`,
    },
    { accessorKey: 'payment_terms', header: 'Terms' },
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
  ]

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    saveMutation.mutate()
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Suppliers</h1>
          <p className="text-sm text-slate-500">
            Vendor directory, lead times, and payment terms.
            {canEdit && ' Click any row to edit.'}
          </p>
        </div>
        {canEdit && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" />
            Add Supplier
          </Button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-3">
        <Input
          placeholder="Search supplier name or contact..."
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(1)
          }}
          className="max-w-sm"
        />
      </div>

      <QueryTable
        columns={columns}
        serverSort={serverSort}
        query={query}
        label="suppliers"
        onPageChange={setPage}
        onRowClick={canEdit ? openEdit : undefined}
      />

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit ${editing.name}` : 'Add Vendor Supplier'}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <ErrorBanner message={error} />
          <div>
            <FieldLabel required>Company Name</FieldLabel>
            <Input value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <FieldLabel required>Contact Name</FieldLabel>
              <Input value={contactName} onChange={(e) => setContactName(e.target.value)} required />
            </div>
            <div>
              <FieldLabel required>Contact Email</FieldLabel>
              <Input
                type="email"
                value={contactEmail}
                onChange={(e) => setContactEmail(e.target.value)}
                required
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <FieldLabel required>Lead Time (Days)</FieldLabel>
              <Input
                type="number"
                min={0}
                value={leadTime}
                onChange={(e) => setLeadTime(e.target.value)}
                required
              />
            </div>
            <div>
              <FieldLabel required>Payment Terms</FieldLabel>
              <Input value={terms} onChange={(e) => setTerms(e.target.value)} required />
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
              Supplier Active
            </label>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? 'Saving...' : editing ? 'Save Changes' : 'Create Supplier'}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
