import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ApiError, apiFetch } from '@/lib/api'
import { newIdempotencyKey } from '@/lib/utils'

type StockRequest<T> = T & { idempotency_key: string }

function readPending<T>(storageKey: string): StockRequest<T> | null {
  try {
    const saved = sessionStorage.getItem(storageKey)
    return saved ? JSON.parse(saved) as StockRequest<T> : null
  } catch {
    return null
  }
}

export function useInventoryOperation<T extends object>(
  kind: 'adjustments' | 'transfers',
  userId: string,
  onSuccess: () => void,
) {
  const storageKey = 'orchest:' + kind + ':' + userId
  const [pending, setPending] = useState(() => readPending<T>(storageKey))
  const [storageError, setStorageError] = useState<string | null>(null)

  function clearPending() {
    sessionStorage.removeItem(storageKey)
    setPending(null)
  }

  const mutation = useMutation({
    mutationFn: (request: StockRequest<T>) =>
      apiFetch('/inventory/' + kind, { method: 'POST', body: JSON.stringify(request) }),
    onSuccess: () => {
      clearPending()
      onSuccess()
    },
    onError: (error) => {
      if (error instanceof ApiError && [400, 409, 422].includes(error.status)) clearPending()
    },
  })

  function submit(input: T) {
    if (mutation.isPending) return
    const request = pending ?? readPending<T>(storageKey) ?? {
      ...input, idempotency_key: newIdempotencyKey(),
    }
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(request))
    } catch {
      setStorageError('The browser could not save this request for retry. Check that session storage is available.')
      return
    }
    setStorageError(null)
    setPending(request)
    mutation.mutate(request)
  }

  const error = mutation.error
  return {
    pending,
    busy: mutation.isPending,
    error: storageError ?? (error instanceof ApiError ? error.message : error && 'Could not confirm this stock change.'),
    submit,
  }
}
