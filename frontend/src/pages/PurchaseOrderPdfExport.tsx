import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, ErrorBanner } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import { ApiError, apiDownload, apiFetch } from '@/lib/api'
import { formatDateTime, newIdempotencyKey } from '@/lib/utils'
import type { PurchaseOrder } from '@/types/erp'

interface PdfJob {
  id: string
  request_key: string
  status: 'QUEUED' | 'RUNNING' | 'RETRYING' | 'READY' | 'FAILED'
  attempts: number
  updated_at: string
}

function jobInProgress(job: PdfJob | null | undefined): boolean {
  return Boolean(job && ['QUEUED', 'RUNNING', 'RETRYING'].includes(job.status))
}

function jobMessage(job: PdfJob) {
  switch (job.status) {
    case 'QUEUED': return 'PDF queued. Waiting for a worker.'
    case 'RUNNING': return `Preparing PDF (attempt ${job.attempts}).`
    case 'RETRYING': return 'The last attempt failed. A retry is scheduled.'
    case 'READY': return 'PDF ready. Prepared ' + formatDateTime(job.updated_at) + '.'
    case 'FAILED': return `PDF preparation failed after ${job.attempts} attempts.`
  }
}

function savedKey(storageKey: string) {
  try { return sessionStorage.getItem(storageKey) } catch { return null }
}

function storeKey(storageKey: string, key: string | null) {
  try {
    if (key === null) sessionStorage.removeItem(storageKey)
    else sessionStorage.setItem(storageKey, key)
  } catch {
    // The active form can retry with its in-memory key when storage is unavailable.
  }
}

export function PurchaseOrderPdfExport({ order, userId }: { order: PurchaseOrder; userId: string }) {
  const client = useQueryClient()
  const route = `/purchase-orders/${order.id}/pdf-jobs`
  const queryKey = ['po-pdf-jobs', order.id, userId]
  const storageKey = `orchest:pdf-job:${order.id}:${userId}`
  const [pendingKey, setPendingKey] = useState(() => savedKey(storageKey))
  const latest = useQuery({
    queryKey,
    queryFn: ({ signal }) => apiFetch<PdfJob | null>(route, { signal }),
    staleTime: 0,
    refetchInterval: (query) => jobInProgress(query.state.data) ? 2000 : false,
  })
  const job = latest.data
  const retryKey = pendingKey && job?.request_key !== pendingKey ? pendingKey : null
  const request = useMutation({
    mutationFn: (key: string) => apiFetch<PdfJob>(route, { method: 'POST', body: JSON.stringify({ request_key: key }) }),
    onSuccess: async (created) => {
      storeKey(storageKey, null)
      setPendingKey(null)
      await client.cancelQueries({ queryKey })
      client.setQueryData(queryKey, created)
    },
    onError: () => { void client.invalidateQueries({ queryKey }) },
  })
  const download = useMutation({
    mutationFn: (id: string) => apiDownload(`${route}/${id}/file`, order.po_number + '.pdf'),
  })

  function prepare() {
    const key = retryKey ?? newIdempotencyKey()
    setPendingKey(key)
    storeKey(storageKey, key)
    request.mutate(key)
  }

  return (
    <section aria-label="Background PDF export" className="space-y-2 rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2">
        {!jobInProgress(job) && <Button size="sm" variant="outline" onClick={prepare}
          disabled={request.isPending || latest.isLoading || (latest.isError && !retryKey)}>
          {request.isPending ? 'Requesting PDF…' : retryKey ? 'Retry PDF request' : job ? 'Prepare new PDF' : 'Prepare PDF in background'}
        </Button>}
        {job?.status === 'READY' && <Button size="sm" variant="outline" disabled={download.isPending}
          onClick={() => download.mutate(job.id)}>Download prepared PDF</Button>}
      </div>
      {job && <p role="status" className="text-sm text-slate-600">{jobMessage(job)}</p>}
      <QueryFailure query={latest} label="background PDF status" />
      <ErrorBanner message={request.error && retryKey && (request.error instanceof ApiError
        ? request.error.message : 'Could not confirm the PDF request. Retry to check the original request.')} />
      <ErrorBanner message={download.error instanceof ApiError
        ? download.error.message : download.error && 'Could not download the prepared PDF.'} />
    </section>
  )
}
