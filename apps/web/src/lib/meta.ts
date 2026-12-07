import { useQuery } from '@tanstack/react-query'
import { apiGet, type Meta } from './api'

export function useMeta() {
  return useQuery({ queryKey: ['meta'], queryFn: ({ signal }) => apiGet<Meta>('/meta', undefined, signal), staleTime: 60_000 })
}
