import { Button } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { useCatalogRecord } from '@/lib/catalog'
import { useReorderDefault, type ReorderDefault } from '@/lib/reorderDefaults'
import { formatCurrency } from '@/lib/utils'

export function ReorderSuggestion({
  productId, warehouseId, disabled, onApply, onApplyQuantity,
}: {
  productId: string
  warehouseId: string
  disabled?: boolean
  onApply: (terms: ReorderDefault) => void
  onApplyQuantity: (quantity: number) => void
}) {
  const defaultQuery = useReorderDefault(productId)
  const product = useCatalogRecord('products', productId)
  const warehouse = useCatalogRecord('warehouses', warehouseId)
  const terms = defaultQuery.data
  const checking = defaultQuery.isFetching || product.isFetching || warehouse.isFetching
  const loadError = defaultQuery.isError || product.isError || warehouse.isError
  const eligible = !checking && !loadError && product.data?.is_active && warehouse.data?.is_active

  return (
    <section aria-label="Reorder suggestion" className="space-y-3 rounded-xl border border-blue-200 bg-blue-50/50 p-4">
      <h3 className="text-sm font-semibold text-slate-900">Reorder suggestion</h3>
      <QueryFailure query={defaultQuery} label="reorder default" />
      <QueryFailure query={product} label="reorder SKU" />
      <QueryFailure query={warehouse} label="destination warehouse" />
      {checking && <p role="status" className="text-sm text-slate-600">Checking reorder terms…</p>}
      {!checking && !loadError && product.data?.is_active === false && (
        <p className="text-sm text-slate-600">This SKU is archived. Choose an active product.</p>
      )}
      {!checking && !loadError && product.data?.is_active && !warehouse.data?.is_active && (
        <p className="text-sm text-slate-600">Choose an active destination warehouse to use reorder terms.</p>
      )}
      {eligible && (
        terms?.supplier_is_active ? (
          <>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              <div><dt className="text-xs text-slate-600">Supplier</dt><dd>{terms.supplier_name}</dd></div>
              <div><dt className="text-xs text-slate-600">Quantity</dt><dd>{terms.quantity}</dd></div>
              <div><dt className="text-xs text-slate-600">Unit cost (USD)</dt><dd>{formatCurrency(terms.unit_cost)}</dd></div>
              <div><dt className="text-xs text-slate-600">Line total (USD)</dt><dd>{formatCurrency(terms.line_total)}</dd></div>
            </dl>
            <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={() => onApply(terms)}>
              Use suggested terms
            </Button>
          </>
        ) : (
          <>
            <p className="text-sm text-slate-600">
              {terms ? 'The preferred supplier is inactive.' : 'This SKU has no preferred supplier.'}{' '}
              Choose an active supplier and enter its unit cost.
            </p>
            {product.data && product.data.reorder_qty > 0 && (
              <Button type="button" variant="outline" size="sm" disabled={disabled}
                onClick={() => onApplyQuantity(product.data.reorder_qty)}>
                Use catalog quantity ({product.data.reorder_qty})
              </Button>
            )}
          </>
        )
      )}
    </section>
  )
}
