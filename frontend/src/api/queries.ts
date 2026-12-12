import { QueryClient, queryOptions } from '@tanstack/react-query'
import { api } from './client'

export function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: false } } })
}

export const healthQuery = queryOptions({ queryKey: ['health'], queryFn: ({ signal }) => api.health(signal) })
export const modelQuery = queryOptions({ queryKey: ['model'], queryFn: ({ signal }) => api.model(signal) })
export const analysesKey = ['analyses'] as const
export const recentAnalyses = queryOptions({ queryKey: [...analysesKey, 'recent'], queryFn: ({ signal }) => api.list(5, null, signal) })
export const analysisQuery = (id: string) => queryOptions({
  queryKey: ['analysis', id], queryFn: ({ signal }) => api.analysis(id, signal),
})
