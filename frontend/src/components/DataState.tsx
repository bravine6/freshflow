import type { ReactNode } from 'react'
import type { ApiError } from '../api/client'
import { Alert } from './Alert'

/** Renders the real loading/error state of a useApiQuery result, or the real data via
 * `children` once it has arrived. An ApiError's message is the backend's own `detail`
 * text (see api/client.ts) -- this never substitutes a generic "something went wrong"
 * for a real 401/403/404/409 reason the backend already explained. */
export function DataState<T>({
  loading,
  error,
  data,
  children,
}: {
  loading: boolean
  error: Error | ApiError | null
  data: T | null
  children: (data: T) => ReactNode
}) {
  if (loading && data === null) {
    return (
      <div className="flex items-center gap-gutter-sm text-on-surface-variant font-body text-body-sm p-gutter-md" role="status">
        <span className="animate-spin inline-block w-4 h-4 border-2 border-outline-variant border-t-primary rounded-full" aria-hidden="true" />
        Loading real data from the backend…
      </div>
    )
  }
  if (error) {
    const status = (error as ApiError).status
    return (
      <Alert variant="error" title={status ? `Request failed (HTTP ${status})` : 'Request failed'}>
        {error.message}
      </Alert>
    )
  }
  if (data === null) return null
  return <>{children(data)}</>
}
