import { useQuery } from '@tanstack/react-query'
import { apiFetch } from '@/lib/api'

export interface ReorderDefault {
  product_id: string
  supplier_id: string
  supplier_name: string
  supplier_is_active: boolean
  quantity: number
  unit_cost: string
  line_total: string
}

export const reorderDefaultsKey = ['products', 'reorder-default'] as const
export const reorderDefaultPath = (productId: string) => '/products/' + productId + '/reorder-default'

export function useReorderDefault(productId: string) {
  return useQuery({
    queryKey: [...reorderDefaultsKey, productId],
    queryFn: ({ signal }) => apiFetch<ReorderDefault | null>(reorderDefaultPath(productId), { signal }),
    staleTime: 0,
  })
}
