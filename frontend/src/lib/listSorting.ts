import { useState } from 'react'

export interface ListSort {
  id: string
  desc: boolean
}

export interface ServerSort {
  value?: ListSort
  onChange: (sort: ListSort | undefined) => void
}

export function useServerSort(setPage: (page: number) => void): ServerSort {
  const [value, setValue] = useState<ListSort>()
  return {
    value,
    onChange(sort) {
      setValue(sort)
      setPage(1)
    },
  }
}

export function setSortParams(params: URLSearchParams, sort?: ListSort): URLSearchParams {
  if (sort) {
    params.set('sort', sort.id)
    params.set('direction', sort.desc ? 'desc' : 'asc')
  } else {
    params.delete('sort')
    params.delete('direction')
  }
  return params
}
