import { useApi } from './useApi'

export const IN_FLIGHT = ['queued', 'processing']

/** One claim's full proof, polled every 2.5s until it leaves the queue/processing states. */
export function useClaim(id: string | undefined) {
  return useApi<any>(`/api/claims/${id}`, {
    poll: 2500, until: d => !IN_FLIGHT.includes(d.status),
  })
}
