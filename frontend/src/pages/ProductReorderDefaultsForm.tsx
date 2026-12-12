import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CatalogPicker } from '@/components/ui/CatalogPicker'
import { Button, ErrorBanner, FieldLabel, Input } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { ApiError, apiFetch } from '@/lib/api'
import { reorderDefaultPath, reorderDefaultsKey, useReorderDefault, type ReorderDefault } from '@/lib/reorderDefaults'

interface Terms {
  supplierId: string
  quantity: string
  unitCost: string
}

export function ProductReorderDefaultsForm({
  productId, onClose,
}: {
  productId: string
  onClose: () => void
}) {
  const query = useReorderDefault(productId)
  const queryClient = useQueryClient()
  const [edited, setEdited] = useState<Terms | null>(null)
  const saved = query.data
  const terms = edited ?? {
    supplierId: saved?.supplier_id ?? '',
    quantity: saved ? String(saved.quantity) : '',
    unitCost: saved?.unit_cost ?? '',
  }
  const supplierInactive = saved?.supplier_id === terms.supplierId && !saved.supplier_is_active

  const mutation = useMutation({
    mutationFn: async (values: Terms | null) => {
      if (!values) {
        await apiFetch(reorderDefaultPath(productId), { method: 'DELETE' })
        return null
      }
      return apiFetch<ReorderDefault>(reorderDefaultPath(productId), {
        method: 'PUT',
        body: JSON.stringify({
          supplier_id: values.supplierId, quantity: Number(values.quantity), unit_cost: values.unitCost,
        }),
      })
    },
    onSuccess: (result) => {
      queryClient.setQueryData([...reorderDefaultsKey, productId], result)
      onClose()
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!mutation.isPending && terms.supplierId && !supplierInactive) mutation.mutate(terms)
  }

  return (
    <div className="space-y-4">
      <QueryFailure label="reorder default" query={query} />
      {query.isLoading && <p role="status" className="text-sm text-slate-600">Loading reorder default…</p>}
      {saved !== undefined && (
        <form className="space-y-4" onSubmit={submit}>
          <ErrorBanner message={mutation.error instanceof ApiError ? mutation.error.message
            : mutation.error && 'Could not update the reorder default.'} />
          <fieldset className="space-y-4" disabled={mutation.isPending}>
            <CatalogPicker kind="suppliers" label="Preferred supplier" value={terms.supplierId} required activeOnly
              selectedLabel={saved?.supplier_id === terms.supplierId ? saved.supplier_name : undefined}
              onSelect={(record) => setEdited({ ...terms, supplierId: record.id,
                ...((terms.supplierId && terms.supplierId !== record.id) ? { quantity: '', unitCost: '' } : {}),
              })} />
            {supplierInactive && (
              <p className="text-sm text-amber-800">The saved supplier is inactive. Choose an active supplier.</p>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <FieldLabel htmlFor="default-quantity" required>Suggested quantity</FieldLabel>
                <Input id="default-quantity" required type="number" min={1} max={2147483647}
                  value={terms.quantity} onChange={(event) => setEdited({ ...terms, quantity: event.target.value })} />
              </div>
              <div>
                <FieldLabel htmlFor="default-unit-cost" required>Suggested unit cost (USD)</FieldLabel>
                <Input id="default-unit-cost" required type="number" min={0} max={9999999999.99} step="0.01"
                  value={terms.unitCost} onChange={(event) => setEdited({ ...terms, unitCost: event.target.value })} />
              </div>
            </div>
          </fieldset>
          <div className="flex flex-wrap justify-end gap-2">
            {saved && <Button type="button" variant="ghost" className="mr-auto" disabled={mutation.isPending}
              onClick={() => mutation.mutate(null)}>Remove default</Button>}
            <Button type="button" variant="outline" onClick={onClose} disabled={mutation.isPending}>Cancel</Button>
            <Button type="submit" disabled={mutation.isPending || !terms.supplierId || supplierInactive}>
              Save reorder default
            </Button>
          </div>
        </form>
      )}
    </div>
  )
}
