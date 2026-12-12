import { useState, type FormEvent } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Button, ErrorBanner, FieldLabel, Input } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ApiError, apiDownload, apiFetch } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { formatCalendarDate, formatCurrency, formatDateTime, newIdempotencyKey } from '@/lib/utils'
import type { AuditLog, PaginatedResponse, PurchaseOrder } from '@/types/erp'
import { PurchaseOrderPdfExport } from './PurchaseOrderPdfExport'

interface PendingReceipt {
  idempotency_key: string
  items: { product_id: string; qty_received: number }[]
}

function readPendingReceipt(storageKey: string): PendingReceipt | null {
  try {
    const saved = sessionStorage.getItem(storageKey)
    return saved ? JSON.parse(saved) as PendingReceipt : null
  } catch {
    return null
  }
}

function movementError(error: Error | null, fallback: string) {
  return error instanceof ApiError ? error.message : error && fallback
}

export function PurchaseOrderDetail({
  order,
  userId,
  canProcure,
  canReceive,
  refreshing,
  onEdit,
  onChange,
}: {
  order: PurchaseOrder
  userId: string
  canProcure: boolean
  canReceive: boolean
  refreshing: boolean
  onEdit: () => void
  onChange: (order?: PurchaseOrder) => Promise<void>
}) {
  const { canSeeFinancials, canReadStockAudit } = useAuth()
  const orderPath = '/purchase-orders/' + order.id
  const storageKey = 'orchest:receipt:' + userId + ':' + order.id
  const [pending, setPending] = useState(() => canReceive ? readPendingReceipt(storageKey) : null)
  const [quantities, setQuantities] = useState<Record<string, string>>(
    () => Object.fromEntries(pending?.items.map((item) => [item.product_id, String(item.qty_received)]) ?? []),
  )
  const [closing, setClosing] = useState(false)
  const [reason, setReason] = useState('')
  const [storageError, setStorageError] = useState<string | null>(null)
  const receiptHistory = useQuery({
    enabled: canReadStockAudit,
    queryKey: ['po-receipt-history', order.id],
    queryFn: () => apiFetch<PaginatedResponse<AuditLog>>(
      '/audit-logs?resource_type=purchase_order&action=PO_ITEMS_RECEIVED&resource_id=' + order.id,
    ),
  })
  const action = useMutation({
    mutationFn: ({ name, body }: { name: string; body?: string }) =>
      apiFetch<PurchaseOrder>(orderPath + '/' + name, { method: 'POST', body }),
    onSuccess: async (updated) => {
      setClosing(false)
      setReason('')
      await onChange(updated)
    },
  })
  const download = useMutation({ mutationFn: () => apiDownload(orderPath + '/pdf', order.po_number + '.pdf') })
  const receive = useMutation({
    mutationFn: (receipt: PendingReceipt) =>
      apiFetch<PurchaseOrder>(orderPath + '/receive', { method: 'POST', body: JSON.stringify(receipt) }),
    onSuccess: async () => {
      sessionStorage.removeItem(storageKey)
      setPending(null)
      setQuantities({})
      await onChange()
    },
    onError: async (error) => {
      if (error instanceof ApiError && [400, 409, 422].includes(error.status)) {
        sessionStorage.removeItem(storageKey)
        setPending(null)
        if (error.status === 409) await onChange()
      }
    },
  })

  const receivingAllowed = canReceive && ['APPROVED', 'PARTIALLY_RECEIVED'].includes(order.status)
  const showReceiptForm = receivingAllowed || pending !== null
  const remainder = order.items.reduce((sum, item) => sum + item.ordered_qty - item.received_qty - item.closed_qty, 0)
  const hasReceiptQuantity = Object.values(quantities).some((quantity) => Number(quantity) > 0)
  const postedQuantity = receive.isSuccess
    ? receive.variables.items.reduce((sum, item) => sum + item.qty_received, 0) : 0
  const busy = refreshing || action.isPending || receive.isPending

  function confirmReceipt(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (receive.isPending) return
    const retry = pending ?? readPendingReceipt(storageKey)
    if (retry) {
      setPending(retry)
      receive.mutate(retry)
      return
    }
    if (!receivingAllowed || refreshing || !hasReceiptQuantity) return

    const receipt = {
      idempotency_key: newIdempotencyKey(),
      items: order.items
        .filter((item) => Number(quantities[item.product_id]) > 0)
        .map((item) => ({ product_id: item.product_id, qty_received: Number(quantities[item.product_id]) })),
    }
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(receipt))
    } catch {
      setStorageError('The browser could not save this receipt for retry. Check that session storage is available.')
      return
    }
    setStorageError(null)
    setPending(receipt)
    receive.mutate(receipt)
  }

  return (
    <div className="space-y-5">
      <ErrorBanner message={movementError(action.error, 'Could not update the order. Try again.')} />
      <ErrorBanner message={movementError(download.error, 'Could not download the PDF. Try again.')} />
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-slate-50 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <StatusBadge value={order.status} />
          {order.expected_date && <span className="text-sm text-slate-600">Due {formatCalendarDate(order.expected_date)}</span>}
          {canSeeFinancials && <span className="text-sm font-semibold">Order total (USD) {formatCurrency(order.total_amount)}</span>}
        </div>
        <div className="flex flex-wrap gap-2">
          {canSeeFinancials && <Button size="sm" variant="outline" disabled={download.isPending} onClick={() => download.mutate()}>
            Download PDF
          </Button>}
          {canProcure && order.status === 'DRAFT' && (
            <>
              <Button size="sm" variant="outline" disabled={busy} onClick={onEdit}>Edit draft</Button>
              <Button size="sm" disabled={busy} onClick={() => action.mutate({ name: 'submit' })}>Submit for approval</Button>
            </>
          )}
          {canProcure && order.status === 'SUBMITTED' && (
            <>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => action.mutate({ name: 'return-to-draft' })}>
                Return to draft
              </Button>
              <Button size="sm" disabled={busy} onClick={() => action.mutate({ name: 'approve' })}>Approve PO</Button>
            </>
          )}
          {canProcure && ['DRAFT', 'SUBMITTED', 'APPROVED'].includes(order.status) && (
            <Button size="sm" variant="danger" disabled={busy} onClick={() => action.mutate({ name: 'cancel' })}>
              Cancel order
            </Button>
          )}
          {canProcure && order.status === 'PARTIALLY_RECEIVED' && !closing && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => setClosing(true)}>
              Close remaining quantity
            </Button>
          )}
        </div>
      </div>

      {canSeeFinancials && <PurchaseOrderPdfExport order={order} userId={userId} />}
      {order.close_reason && <p className="text-sm"><strong>Closure reason</strong> {order.close_reason}</p>}
      {postedQuantity > 0 && (
        <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
          Receipt posted. {postedQuantity} {postedQuantity === 1 ? 'unit received' : 'units received'}.
        </p>
      )}

      <form onSubmit={confirmReceipt} className="space-y-3">
        <ul aria-label="Purchase order lines" className="divide-y rounded-lg border">
          {order.items.map((item) => {
            const remaining = item.ordered_qty - item.received_qty - item.closed_qty
            const quantity = quantities[item.product_id] ?? ''
            const inputId = 'receive-' + item.id
            return (
              <li key={item.id} className="grid gap-3 p-3 sm:flex sm:flex-wrap sm:items-end sm:gap-x-5">
                <div className="min-w-0 flex-1 break-words sm:min-w-36">
                  <p className="break-all font-mono text-sm font-semibold text-blue-700">{item.sku}</p>
                  <p className="text-sm">{item.product_name}</p>
                  {canSeeFinancials && <p className="text-xs text-slate-600">{formatCurrency(item.unit_cost)} per unit</p>}
                </div>
                <dl className="grid grid-cols-2 gap-2 min-[360px]:grid-cols-4 sm:flex sm:flex-wrap sm:gap-x-4">
                  {[
                    ['Ordered', item.ordered_qty],
                    ['Received', item.received_qty],
                    ['Closed', item.closed_qty],
                    ['Remaining', remaining],
                  ].map(([label, value]) => (
                    <div key={label} className="min-w-0">
                      <dt className="text-xs text-slate-600">{label}</dt>
                      <dd className={label === 'Remaining'
                        ? 'break-all font-bold tabular-nums text-blue-800'
                        : 'break-all font-medium tabular-nums'}>{value}</dd>
                    </div>
                  ))}
                </dl>
                {showReceiptForm && (remaining > 0 || quantity) && (
                  <div className="sm:w-28">
                    <FieldLabel htmlFor={inputId}>Receive now</FieldLabel>
                    <Input id={inputId} aria-label={'Receive now for ' + item.sku} type="number" inputMode="numeric"
                      className="min-h-12 text-base sm:min-h-0 sm:text-sm"
                      min={0} max={remaining} value={quantity} disabled={busy || pending !== null}
                      onChange={(event) => setQuantities({ ...quantities, [item.product_id]: event.target.value })} />
                  </div>
                )}
              </li>
            )
          })}
        </ul>
        <div className={showReceiptForm
          ? 'sticky bottom-0 z-10 -mx-4 flex flex-wrap items-center justify-end gap-3 border-t border-slate-200 bg-white px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:static sm:mx-0 sm:border-0 sm:p-0'
          : undefined}>
          <div className="empty:hidden w-full">
            <ErrorBanner message={storageError ?? movementError(receive.error, pending
              ? 'The receipt response could not be read.'
              : 'Could not post the receipt.')} />
          </div>
          {showReceiptForm && <>
            {pending && !receive.isPending && (
              <p role="status" className="mr-auto text-sm text-slate-700">
                Receipt confirmation is pending. Retry to check the original submission.
              </p>
            )}
            <Button type="submit" className="min-h-12 w-full text-base sm:min-h-0 sm:w-auto sm:text-sm"
              disabled={receive.isPending || (!pending && (busy || !hasReceiptQuantity))}>
              {receive.isPending ? 'Posting receipt…' : pending ? 'Retry receipt' : 'Confirm stock receipt'}
            </Button>
          </>}
        </div>
      </form>

      {closing && order.status === 'PARTIALLY_RECEIVED' && (
        <form className="space-y-3 rounded-lg border p-3" onSubmit={(event) => {
          event.preventDefault()
          if (reason.trim()) action.mutate({ name: 'close-remaining', body: JSON.stringify({ reason }) })
        }}>
          <p className="text-sm">Close {remainder} remaining units.</p>
          <FieldLabel htmlFor="po-close-reason" required>Reason for closing</FieldLabel>
          <Input id="po-close-reason" value={reason} onChange={(event) => setReason(event.target.value)} required maxLength={500} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" disabled={action.isPending} onClick={() => setClosing(false)}>Keep open</Button>
            <Button type="submit" disabled={busy || !reason.trim()}>Confirm closure</Button>
          </div>
        </form>
      )}

      {canReadStockAudit && <section aria-label="Receipt history" className="space-y-2">
        <h3 className="text-sm font-semibold text-slate-900">Receipt history</h3>
        {receiptHistory.isLoading && <p className="text-sm text-slate-600">Loading receipts…</p>}
        <QueryFailure label="receipt history" query={receiptHistory} />
        {!receiptHistory.isError && receiptHistory.data?.items.length === 0
          && <p className="text-sm text-slate-600">No receipts recorded.</p>}
        {Boolean(receiptHistory.data?.items.length) && (
          <ul className="space-y-2 rounded-lg border p-3 text-sm">
            {receiptHistory.data?.items.map((event) => (
              <li key={event.id} className="break-words">
                <p><strong>{event.actor_email}</strong> · {formatDateTime(event.created_at)}</p>
                {Array.isArray(event.changes?.received) && (
                  <p className="text-slate-600">
                    {event.changes.received.map((line: { sku: string; qty: number }) => line.sku + ' · ' + line.qty + ' units').join(', ')}
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>}
    </div>
  )
}
