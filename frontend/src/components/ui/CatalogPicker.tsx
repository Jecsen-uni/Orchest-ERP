import { useEffect, useId, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ChevronDown } from 'lucide-react'
import { Button, FieldLabel, Input } from '@/components/ui/Primitives'
import { QueryFailure } from '@/components/ui/QueryFailure'
import {
  catalogLabel, catalogRecordKey, useCatalogPage, useCatalogRecord,
  type CatalogKind, type CatalogRecord,
} from '@/lib/catalog'

const singular = { products: 'product', suppliers: 'supplier', warehouses: 'warehouse' }

interface CatalogPickerProps<K extends CatalogKind> {
  kind: K
  label: string
  value: string
  onSelect: (record: CatalogRecord<K>) => void
  onClear?: () => void
  placeholder?: string
  selectedLabel?: string
  activeOnly?: boolean
  required?: boolean
}

export function CatalogPicker<K extends CatalogKind>({
  kind, label, value, onSelect, onClear, placeholder, selectedLabel, activeOnly, required,
}: CatalogPickerProps<K>) {
  const id = useId()
  const queryClient = useQueryClient()
  const trigger = useRef<HTMLButtonElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const selected = useCatalogRecord(kind, value)
  const waiting = search.trim() !== query
  const results = useCatalogPage(kind, { activeOnly, enabled: open && !waiting, search: query, page })

  useEffect(() => {
    if (open) searchInput.current?.focus()
  }, [open])

  useEffect(() => {
    const timeout = setTimeout(() => setQuery(search.trim()), 200)
    return () => clearTimeout(timeout)
  }, [search])

  function close() {
    setOpen(false)
    trigger.current?.focus()
  }

  function choose(record: CatalogRecord<K>) {
    queryClient.setQueryData(catalogRecordKey(kind, record.id), record)
    onSelect(record)
    close()
  }

  function showPage(nextPage: number) {
    setPage(nextPage)
    searchInput.current?.focus()
  }

  const emptyLabel = placeholder ?? 'Select ' + singular[kind]
  const currentLabel = value
    ? selected.data ? catalogLabel(selected.data) : selectedLabel ?? (
      selected.isError ? 'Unavailable ' + singular[kind] : 'Loading selected ' + singular[kind] + '…'
    )
    : emptyLabel

  return (
    <div className="min-w-0" onKeyDown={(event) => {
      if (open && event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        close()
      }
    }}>
      <FieldLabel htmlFor={id} required={required}>{label}</FieldLabel>
      <button type="button" id={id} ref={trigger}
        aria-label={label + ': ' + currentLabel}
        aria-expanded={open} aria-controls={open ? id + '-results' : undefined}
        onClick={() => {
          if (open) close()
          else {
            setSearch('')
            setQuery('')
            setPage(1)
            setOpen(true)
          }
        }}
        className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-left text-sm text-slate-900 focus-visible:ring-2 focus-visible:ring-blue-500/40 disabled:bg-slate-100">
        <span className="min-w-0 break-words">{currentLabel}</span>
        <ChevronDown className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
      </button>
      {open && (
        <div id={id + '-results'} className="mt-2 space-y-2 rounded-lg border border-slate-200 bg-white p-2 shadow-sm">
          <Input ref={searchInput} aria-label={'Search ' + kind} placeholder={'Search ' + kind + '…'}
            type="search" value={search} maxLength={100}
            onChange={(event) => { setSearch(event.target.value); setPage(1) }}
            onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault() }} />
          {onClear && value && (
            <Button type="button" variant="ghost" size="sm" onClick={() => { onClear(); close() }}>
              {emptyLabel}
            </Button>
          )}
          {waiting || results.isLoading ? (
            <p role="status" className="p-2 text-sm text-slate-600">Searching {kind}…</p>
          ) : (
            <>
              <QueryFailure query={results} label={kind} />
              {results.data && results.data.items.length > 0 && (
                <ul aria-label={label + ' results'} className="max-h-44 divide-y divide-slate-100 overflow-y-auto">
                  {results.data.items.map((record) => (
                    <li key={record.id}>
                      <button type="button" onClick={() => choose(record)}
                        className="w-full break-words rounded px-2 py-2 text-left text-sm hover:bg-blue-50 focus-visible:bg-blue-50 focus-visible:outline-blue-500">
                        {catalogLabel(record)}
                        {!record.is_active && <span className="ml-1 text-xs text-slate-500">(inactive)</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {!results.isError && results.data?.items.length === 0 && (
                <p role="status" className="p-2 text-sm text-slate-600">No {kind} found.</p>
              )}
              {results.data && results.data.pages > 1 && (
                <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-slate-600">
                  <Button type="button" variant="outline" size="sm" disabled={page <= 1}
                    onClick={() => showPage(page - 1)}>Previous results</Button>
                  <span>Page {page} of {results.data.pages}</span>
                  <Button type="button" variant="outline" size="sm" disabled={page >= results.data.pages}
                    onClick={() => showPage(page + 1)}>Next results</Button>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
}
