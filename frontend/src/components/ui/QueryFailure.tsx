import { Button, ErrorBanner } from '@/components/ui/Primitives'

export interface QueryLoadState<T = unknown> {
  data: T | undefined
  isError: boolean
  isFetching: boolean
  refetch: () => Promise<unknown>
}

export function QueryFailure({ query, label }: { query: QueryLoadState; label: string }) {
  if (!query.isError) return null

  return (
    <div className="space-y-2">
      <ErrorBanner message={query.data === undefined
        ? 'Could not load ' + label + '.'
        : 'Could not refresh ' + label + '. Showing the last successful result.'} />
      <Button type="button" variant="outline" size="sm" disabled={query.isFetching}
        onClick={() => void query.refetch()}>
        Retry {label}
      </Button>
    </div>
  )
}
