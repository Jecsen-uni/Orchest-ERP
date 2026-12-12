import { useQuery } from '@tanstack/react-query'
import { apiFetch } from '@/lib/api'
import type { PaginatedResponse, Product, Supplier, Warehouse } from '@/types/erp'

interface CatalogRecords {
  products: Product
  suppliers: Supplier
  warehouses: Warehouse
}

export type CatalogKind = keyof CatalogRecords
export type CatalogRecord<K extends CatalogKind> = CatalogRecords[K]

const PAGE_SIZE = 12

export function catalogRecordKey(kind: CatalogKind, id: string) {
  return [kind, 'record', id] as const
}

export function useCatalogRecord<K extends CatalogKind>(kind: K, id: string) {
  return useQuery({
    queryKey: catalogRecordKey(kind, id),
    enabled: Boolean(id),
    queryFn: ({ signal }) => apiFetch<CatalogRecord<K>>('/' + kind + '/' + id, { signal }),
  })
}

export function useCatalogPage<K extends CatalogKind>(kind: K, {
  activeOnly = false,
  enabled = true,
  search = '',
  page = 1,
}: {
  activeOnly?: boolean
  enabled?: boolean
  search?: string
  page?: number
} = {}) {
  return useQuery({
    queryKey: [kind, 'picker', activeOnly, search, page],
    enabled,
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
      if (activeOnly) params.set('active_only', 'true')
      if (search) params.set('search', search)
      return apiFetch<PaginatedResponse<CatalogRecord<K>>>('/' + kind + '?' + params, { signal })
    },
  })
}

export function catalogLabel(record: CatalogRecords[CatalogKind]): string {
  if ('sku' in record) return record.sku + ' — ' + record.name
  if ('code' in record) return record.code + ' — ' + record.name
  return record.name
}
