import { Alert } from '../components/Alert'
import { MutationActionButton } from '../components/Button'
import { DataState } from '../components/DataState'
import { useApiMutation, useApiQuery } from '../api/useApi'
import { exportsApi, receiving } from '../api/endpoints'

export function Screen08ApprovalExport() {
  const list = useApiQuery(exportsApi.list)
  const create = useApiMutation(exportsApi.create)
  const externalEvents = useApiQuery(receiving.listExternalOrderEvents)

  return (
    <>
      <div className="flex flex-col gap-gutter-xs">
        <h1 className="font-headline text-headline-lg text-on-surface">Approval, order export &amp; manual supplier handoff</h1>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          Approve an exact recommendation version, export an immutable CSV artefact, and record actual supplier submission separately from file
          download.
        </p>
      </div>

      <DataState loading={list.loading} error={list.error} data={list.data}>
        {(data) => (
          <Alert variant="error" title={`Approval and CSV export disabled (${data.evidence_id})`} icon="lock">
            {data.reason} Export is enforced server-side as well as in the UI. Real export records on file:{' '}
            <span className="font-mono">{data.items.length}</span>.
          </Alert>
        )}
      </DataState>

      <section className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg items-stretch">
        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between">
              <h2 className="font-headline text-headline-md text-on-surface">1. Version approval</h2>
              <span className="font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm bg-error-container text-on-error-container">blocked</span>
            </div>
            <p className="font-body text-body-sm text-on-surface-variant">
              Atomically rechecks purchasing delegation, current stock/forecast freshness, cut-off <span className="font-mono">C_supplier</span>,
              and whole-basket feasibility. (No recommendation-approval route exists yet -- approval lives on the recommendations router, see
              Screen 07.)
            </p>
          </div>
        </article>

        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between">
              <h2 className="font-headline text-headline-md text-on-surface">2. Order CSV export</h2>
              <span className="font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm bg-surface-container text-on-surface-variant">not_exported</span>
            </div>
            <p className="font-body text-body-sm text-on-surface-variant">
              Generates one immutable CSV artefact with SHA-256 hash. Stale or superseded versions cannot be exported.
            </p>
          </div>
          <MutationActionButton label="Export order CSV (real call, real 409)" run={() => create.run()} loading={create.loading} error={create.error} />
        </article>

        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between">
              <h2 className="font-headline text-headline-md text-on-surface">3. External handoff</h2>
              <span className="font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm bg-surface-container text-on-surface-variant">not_recorded</span>
            </div>
            <p className="font-body text-body-sm text-on-surface-variant">
              Downloading a CSV never sends an order. Buyer records actual manual submission and supplier acknowledgement separately (ENT-024).
              A real read route exists for this (<span className="font-mono">GET /external-order-events</span>); recording a new submission event
              is still the genuine remaining gap -- no write route exists yet in this deployment.
            </p>
            <div className="flex items-center gap-gutter-xs font-body text-body-sm text-on-surface-variant">
              External order events on file:
              <DataState loading={externalEvents.loading} error={externalEvents.error} data={externalEvents.data}>
                {(events) => <span className="font-mono">{events.length}</span>}
              </DataState>
            </div>
          </div>
        </article>
      </section>
    </>
  )
}
