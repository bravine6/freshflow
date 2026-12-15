import { Alert } from './Alert'
import { Badge } from './Badge'
import { DataState } from './DataState'
import { useApiQuery } from '../api/useApi'
import { platform } from '../api/endpoints'

/** Shared banner for the three screens (05, 06, 09) whose entities are all real (tables,
 * ORM models and read/write API routes all exist -- app/api/routers/masters.py,
 * receiving.py) but can only ever hold rows once a retailer is recruited (EVD-002). This
 * renders the real, per-precondition readiness breakdown from GET /platform/release-
 * status -- each row backed by an actual COUNT query, not a placeholder -- so "R1 is
 * structurally blocked" is shown as the specific real facts it is made of, naming who
 * would resolve each one, rather than one generic message. `note` is this screen's own
 * remaining caveat (e.g. which fields still have no UI for writing them yet), kept
 * visually distinct from the platform-wide block above it. */
export function R1BlockedNotice({ title, note }: { title: string; note?: string }) {
  const status = useApiQuery(platform.releaseStatus)
  return (
    <DataState loading={status.loading} error={status.error} data={status.data}>
      {(s) => (
        <div className="flex flex-col gap-gutter-sm">
          <Alert variant="error" title={title}>
            {s.r1_blocked_reason.replace(/^r1_blocked:\s*/, '')}
          </Alert>
          <div className="border border-outline-variant rounded-md overflow-hidden">
            {s.readiness.map((check) => (
              <div
                key={check.key}
                className="flex items-center justify-between gap-gutter-md px-gutter-md py-gutter-sm border-b border-outline-variant last:border-b-0 bg-surface-container"
              >
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-md">{check.label}</span>
                  <span className="font-body text-body-sm text-on-surface-variant">{check.note} Owner: {check.owner}.</span>
                </div>
                <div className="flex items-center gap-gutter-sm shrink-0">
                  <span className="font-mono text-body-sm text-on-surface-variant">
                    {check.real_count === null ? 'n/a' : check.real_count}
                  </span>
                  <Badge variant={check.met ? 'success' : 'neutral'} icon={check.met ? undefined : 'radio_button_unchecked'}>
                    {check.met ? 'met' : 'unmet'}
                  </Badge>
                </div>
              </div>
            ))}
          </div>
          {note && (
            <Alert variant="warning" title="This screen, specifically" icon="info">
              {note}
            </Alert>
          )}
        </div>
      )}
    </DataState>
  )
}
