import { Alert } from '../components/Alert'
import { MutationActionButton } from '../components/Button'
import { Field } from '../components/Card'
import { DataState } from '../components/DataState'
import { useApiMutation, useApiQuery } from '../api/useApi'
import { recommendations } from '../api/endpoints'

export function Screen07Recommendations() {
  const list = useApiQuery(recommendations.list)
  const create = useApiMutation(recommendations.create)
  const override = useApiMutation((u) => recommendations.override(u, '00000000-0000-0000-0000-000000000000'))
  const approve = useApiMutation((u) => recommendations.approve(u, '00000000-0000-0000-0000-000000000000'))
  const reject = useApiMutation((u) => recommendations.reject(u, '00000000-0000-0000-0000-000000000000'))

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-headline text-headline-lg text-on-surface">Daily recommendation review</h1>
          <p className="font-body text-body-md text-on-surface-variant max-w-prose">
            Review each day's suggested orders with their uncertainty range, pack rules and constraint conflicts. Model training controls are
            not shown to buyers.
          </p>
        </div>
      </div>

      <DataState loading={list.loading} error={list.error} data={list.data}>
        {(data) => (
          <Alert variant="error" title={`No recommendations yet: no retailer is connected (${data.evidence_id})`}>
            A suggested order needs a retailer's stock counts, batch expiry dates and supplier terms. No retailer has joined the pilot, so
            none of these exist and no quantity is shown (it is left empty, not set to zero). Recommendations on file:{' '}
            <span className="font-mono tabular-nums">{data.items.length}</span>. <strong>To unlock:</strong> the retailer's data owner
            supplies sales and stock exports, the buyer enters supplier terms, and the data scientist validates the model on that
            retailer's data.
          </Alert>
        )}
      </DataState>

      <section aria-labelledby="wireframe-fields-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
          <h2 id="wireframe-fields-heading" className="font-headline text-headline-md text-on-surface">
            What each recommendation line will show
          </h2>
          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm bg-error-container text-on-error-container border border-error font-label text-label-sm">
            waiting for retailer data
          </span>
        </div>

        <dl className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md text-body-sm">
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Delivery date" value="Not available: no supplier calendar" tone="error" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Order unit & pack rules" value="Not available: no unit conversion" tone="error" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Suggested quantity" value="Not available" tone="error" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Current sellable stock" value="Not available: no stock count" tone="muted" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Incoming deliveries" value="Not available: none confirmed" tone="muted" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Freshness exclusions" value="Not available: no batch ages" tone="muted" />
          </div>
        </dl>
      </section>

      <section aria-labelledby="actions-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
        <h2 id="actions-heading" className="font-headline text-headline-md text-on-surface">
          Review actions (locked until a retailer is connected)
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-gutter-md">
          <MutationActionButton label="Create recommendation" run={() => create.run()} loading={create.loading} error={create.error} />
          <MutationActionButton label="Override" run={() => override.run()} loading={override.loading} error={override.error} />
          <MutationActionButton label="Approve" run={() => approve.run()} loading={approve.loading} error={approve.error} />
          <MutationActionButton label="Reject" run={() => reject.run()} loading={reject.loading} error={reject.error} />
        </div>
      </section>
    </>
  )
}
