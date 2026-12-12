import { useState, type ReactNode } from 'react'
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight } from 'lucide-react'
import { Button, Select } from '@/components/ui/Primitives'
import { QueryFailure, type QueryLoadState } from '@/components/ui/QueryFailure'
import type { ServerSort } from '@/lib/listSorting'
import type { PaginatedResponse } from '@/types/erp'

interface DataTableProps<TData> {
  columns: ColumnDef<TData, unknown>[]
  data: TData[]
  isLoading?: boolean
  emptyMessage?: string
  page?: number
  pages?: number
  total?: number
  onPageChange?: (nextPage: number) => void
  onRowClick?: (row: TData) => void
  serverSort?: ServerSort
  enableSorting?: boolean
  renderCompact?: (rows: TData[]) => ReactNode
}

interface QueryTableProps<T> extends Pick<
  DataTableProps<T>, 'columns' | 'emptyMessage' | 'onPageChange' | 'onRowClick' | 'serverSort' | 'renderCompact'
> {
  query: QueryLoadState<PaginatedResponse<T> | T[]> & { isLoading: boolean }
  label: string
}

export function QueryTable<T>({ query, label, onPageChange, ...props }: QueryTableProps<T>) {
  const result = query.data
  const page = Array.isArray(result) ? undefined : result
  const rows = Array.isArray(result) ? result : page?.items ?? []

  return (
    <div className="space-y-3">
      <QueryFailure label={label} query={query} />
      {query.isLoading && <p role="status" className="sr-only">Loading {label}…</p>}
      {(query.isLoading || (result !== undefined && (!query.isError || rows.length > 0))) && (
        <DataTable {...props} data={rows} isLoading={query.isLoading}
          page={page?.page} pages={page?.pages} total={page?.total}
          enableSorting={Boolean(props.serverSort) || Array.isArray(result)}
          onPageChange={page ? onPageChange : undefined} />
      )}
    </div>
  )
}

export function DataTable<TData>({
  columns,
  data,
  isLoading,
  emptyMessage = 'No records found.',
  page = 1,
  pages = 1,
  total,
  onPageChange,
  onRowClick,
  serverSort,
  enableSorting = true,
  renderCompact,
}: DataTableProps<TData>) {
  const [localSort, setLocalSort] = useState<SortingState>([])
  const sorting = serverSort ? (serverSort.value ? [serverSort.value] : []) : localSort

  const table = useReactTable({
    data,
    columns,
    state: { sorting },
    onSortingChange: (update) => {
      const next = typeof update === 'function' ? update(sorting) : update
      if (serverSort) serverSort.onChange(next[0])
      else setLocalSort(next)
    },
    enableSorting,
    enableMultiSort: false,
    sortDescFirst: false,
    manualSorting: Boolean(serverSort),
    getRowId: (row, index) => (
      row && typeof row === 'object' && 'id' in row && typeof row.id === 'string' ? row.id : String(index)
    ),
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  })
  const rows = table.getRowModel().rows
  const sortableColumns = renderCompact ? table.getAllLeafColumns().flatMap((column) => {
    const label = column.columnDef.header
    return column.getCanSort() && typeof label === 'string' ? [{ id: column.id, label }] : []
  }) : []

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      {renderCompact && (
        <div className="md:hidden">
          {sortableColumns.length > 0 && (
            <div className="border-b border-slate-200 bg-slate-50 p-3">
              <Select aria-label="Sort results" className="min-h-11 text-base"
                value={sorting[0] ? `${sorting[0].id}:${sorting[0].desc ? 'desc' : 'asc'}` : ''}
                onChange={(event) => {
                  const [id, direction] = event.target.value.split(':')
                  table.setSorting(id ? [{ id, desc: direction === 'desc' }] : [])
                }}>
                <option value="">Sort by default order</option>
                {sortableColumns.map(({ id, label }) => (
                  <optgroup key={id} label={label}>
                    <option value={id + ':asc'}>{label} (ascending)</option>
                    <option value={id + ':desc'}>{label} (descending)</option>
                  </optgroup>
                ))}
              </Select>
            </div>
          )}
          {isLoading ? <p className="p-4 text-sm text-slate-500">Loading…</p>
            : rows.length ? renderCompact(rows.map((row) => row.original))
              : <p className="p-4 text-sm text-slate-500">{emptyMessage}</p>}
        </div>
      )}
      <div className={renderCompact ? 'hidden overflow-x-auto md:block' : 'overflow-x-auto'}>
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50/80 text-xs font-semibold uppercase tracking-wider text-slate-500">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((header) => {
                  const canSort = header.column.getCanSort()
                  const sorted = header.column.getIsSorted()
                  const SortIcon = sorted === 'asc' ? ArrowUp : sorted === 'desc' ? ArrowDown : ArrowUpDown
                  return (
                    <th key={header.id} className="whitespace-nowrap px-4 py-3"
                      aria-sort={sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : undefined}>
                      {header.isPlaceholder ? null : canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="inline-flex items-center gap-1 hover:text-slate-800"
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          <SortIcon aria-hidden="true" className="h-3.5 w-3.5 text-slate-400" />
                        </button>
                      ) : (
                        flexRender(header.column.columnDef.header, header.getContext())
                      )}
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {isLoading ? (
              Array.from({ length: 5 }).map((_, idx) => (
                <tr key={idx}>
                  <td colSpan={columns.length} className="px-4 py-3.5">
                    <div className="h-4 w-full animate-pulse rounded bg-slate-100" />
                  </td>
                </tr>
              ))
            ) : rows.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-4 py-12 text-center text-slate-500">
                  {emptyMessage}
                </td>
              </tr>
            ) : (
              rows.map((row) => (
                <tr
                  key={row.id}
                  onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                  className={
                    onRowClick
                      ? 'cursor-pointer transition-colors hover:bg-blue-50/40'
                      : 'hover:bg-slate-50/70'
                  }
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="whitespace-nowrap px-4 py-3 text-slate-700">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {onPageChange && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50/50 px-4 py-2.5 text-xs text-slate-600">
          <span>
            Page <strong>{page}</strong> of <strong>{pages}</strong>
            {typeof total === 'number' && ` · ${total} total records`}
          </span>
          <div className="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="sm"
              className={renderCompact ? 'min-h-11 md:min-h-0' : undefined}
              disabled={page <= 1}
              onClick={() => onPageChange(page - 1)}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </Button>
            <Button
              variant="outline"
              size="sm"
              className={renderCompact ? 'min-h-11 md:min-h-0' : undefined}
              disabled={page >= pages}
              onClick={() => onPageChange(page + 1)}
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
