import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { CatalogPicker } from '@/components/ui/CatalogPicker'
import { Button, ErrorBanner, FieldLabel, Input } from '@/components/ui/Primitives'
import { ApiError, apiFetch } from '@/lib/api'
import type { ReorderDefault } from '@/lib/reorderDefaults'
import { formatCurrency } from '@/lib/utils'
import type { PurchaseOrder } from '@/types/erp'
import { ReorderSuggestion } from './ReorderSuggestion'

export interface ReorderDetails {
  productId: string
  warehouseId: string
}

interface DraftLine {
  key: number
  productId: string
  quantity: string
  unitCost: string
  supplierQuantity?: boolean
}

function blankLine(key: number): DraftLine {
  return { key, productId: '', quantity: '', unitCost: '' }
}

export function PurchaseOrderDraft({
  order,
  reorder,
  onSave,
  onClose,
}: {
  order?: PurchaseOrder
  reorder?: ReorderDetails
  onSave: (order: PurchaseOrder) => void
  onClose: () => void
}) {
  const [supplier, setSupplier] = useState(order?.supplier_id ?? '')
  const [warehouse, setWarehouse] = useState(order?.warehouse_id ?? reorder?.warehouseId ?? '')
  const [expectedDate, setExpectedDate] = useState(order?.expected_date ?? '')
  const [notes, setNotes] = useState(order?.notes ?? '')
  const [lines, setLines] = useState<DraftLine[]>(() => {
    if (order) {
      return order.items.map((item, key) => ({
        key, productId: item.product_id, quantity: String(item.ordered_qty), unitCost: item.unit_cost ?? '',
      }))
    }
    if (reorder) {
      return [{ ...blankLine(0), productId: reorder.productId }]
    }
    return [blankLine(0)]
  })
  const saved = useMutation({
    mutationFn: () => apiFetch<PurchaseOrder>(order ? '/purchase-orders/' + order.id : '/purchase-orders', {
      method: order ? 'PUT' : 'POST',
      body: JSON.stringify({
        supplier_id: supplier,
        warehouse_id: warehouse,
        expected_date: expectedDate || null,
        notes: notes || null,
        items: lines.map((line) => ({
          product_id: line.productId,
          ordered_qty: Number(line.quantity),
          unit_cost: line.unitCost,
        })),
      }),
    }),
    onSuccess: onSave,
  })
  const total = lines.every((line) => line.quantity && line.unitCost)
    ? lines.reduce((sum, line) => sum + Number(line.quantity) * Number(line.unitCost), 0)
    : null
  const canSave = Boolean(supplier && warehouse && lines.every((line) => line.productId))
  const reorderLine = reorder && lines.find((line) => line.productId === reorder.productId)

  function updateLine(key: number, change: Partial<DraftLine>) {
    setLines((current) => current.map((line) => line.key === key ? { ...line, ...change } : line))
  }

  function chooseSupplier(
    nextSupplier: string,
    suggested?: { line: number; terms: ReorderDefault },
  ) {
    const supplierChanged = reorder && supplier && supplier !== nextSupplier
    setSupplier(nextSupplier)
    if (!supplierChanged && !suggested) return

    setLines((current) => current.map((line) => {
      if (suggested && line.key === suggested.line) {
        return {
          ...line,
          quantity: String(suggested.terms.quantity),
          unitCost: suggested.terms.unit_cost,
          supplierQuantity: true,
        }
      }
      if (supplierChanged) {
        return {
          ...line,
          unitCost: '',
          quantity: line.supplierQuantity ? '' : line.quantity,
          supplierQuantity: false,
        }
      }
      return line
    }))
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (canSave && !saved.isPending) saved.mutate()
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <ErrorBanner
        message={saved.error instanceof ApiError ? saved.error.message : saved.error && 'Could not save the draft. Try again.'}
      />
      {reorderLine && (
        <ReorderSuggestion productId={reorderLine.productId} warehouseId={warehouse} disabled={saved.isPending}
          onApply={(terms) => chooseSupplier(terms.supplier_id, { line: reorderLine.key, terms })}
          onApplyQuantity={(quantity) => updateLine(reorderLine.key, {
            quantity: String(quantity), supplierQuantity: false,
          })} />
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <CatalogPicker kind="suppliers" label="Supplier" value={supplier} required activeOnly
          selectedLabel={supplier === order?.supplier_id ? order.supplier_name : undefined}
          onSelect={(record) => chooseSupplier(record.id)} />
        <CatalogPicker kind="warehouses" label="Destination warehouse" value={warehouse} required activeOnly
          selectedLabel={warehouse === order?.warehouse_id ? order.warehouse_code : undefined}
          onSelect={(record) => setWarehouse(record.id)} />
        <div>
          <FieldLabel htmlFor="po-delivery">Expected delivery</FieldLabel>
          <Input id="po-delivery" type="date" value={expectedDate} onChange={(event) => setExpectedDate(event.target.value)} />
        </div>
      </div>

      <div className="space-y-3">
        {lines.map((line, index) => {
          const savedItem = order?.items.find((item) => item.product_id === line.productId)
          return (
            <fieldset key={line.key} className="grid items-start gap-2 rounded-lg border p-3 sm:grid-cols-[2fr_1fr_1fr_auto]">
              <legend className="px-1 text-sm font-medium text-slate-700">Line {index + 1}</legend>
              <CatalogPicker kind="products" label="Product" value={line.productId} required activeOnly
                selectedLabel={savedItem?.sku}
                onSelect={(record) => {
                  if (record.id !== line.productId) updateLine(line.key, {
                    productId: record.id, unitCost: '',
                    quantity: line.supplierQuantity ? '' : line.quantity, supplierQuantity: false,
                  })
                }} />
              <div>
                <FieldLabel htmlFor={'po-quantity-' + line.key} required>Quantity</FieldLabel>
                <Input id={'po-quantity-' + line.key} type="number" min={1} max={2147483647} required
                  value={line.quantity} onChange={(event) => updateLine(line.key, {
                    quantity: event.target.value, supplierQuantity: false,
                  })} />
              </div>
              <div>
                <FieldLabel htmlFor={'po-cost-' + line.key} required>Unit cost (USD)</FieldLabel>
                <Input id={'po-cost-' + line.key} type="number" step="0.01" min={0} max={9999999999.99} required
                  value={line.unitCost} onChange={(event) => updateLine(line.key, { unitCost: event.target.value })} />
              </div>
              {lines.length > 1 && (
                <Button type="button" variant="ghost" className="sm:mt-5" aria-label={'Remove line ' + (index + 1)}
                  onClick={() => setLines((current) => current.filter((item) => item.key !== line.key))}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </fieldset>
          )
        })}
        <div className="flex items-center justify-between">
          <Button type="button" size="sm" variant="outline"
            onClick={() => setLines((current) => [...current, blankLine(Math.max(...current.map((line) => line.key)) + 1)])}>
            <Plus className="h-4 w-4" /> Add line
          </Button>
          <output className="text-sm font-semibold">Order total {formatCurrency(total)}</output>
        </div>
      </div>

      <div>
        <FieldLabel htmlFor="po-notes">Notes</FieldLabel>
        <Input id="po-notes" value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={1000} />
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onClose} disabled={saved.isPending}>Cancel</Button>
        <Button type="submit" disabled={!canSave || saved.isPending}>
          {saved.isPending ? 'Saving…' : order ? 'Save draft' : 'Create draft PO'}
        </Button>
      </div>
    </form>
  )
}
