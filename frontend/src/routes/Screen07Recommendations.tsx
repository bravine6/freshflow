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
            Compact review of replenishment decisions, uncertainty ranges, pack rules, and constraint conflicts. Training controls are hidden
            from buyer workflows. The buttons below call the real backend -- every mutating call genuinely returns 409 while R1 is blocked.
          </p>
        </div>
      </div>

      <DataState loading={list.loading} error={list.error} data={list.data}>
        {(data) => (
          <Alert variant="error" title={`Review state: blocked — Suggested quantity is null (not zero) (${data.evidence_id})`}>
            {data.reason} No recommendation can be calculated because R1 retailer stock, batch expiry, supplier terms, and validated uncertainty
            are unconnected. <strong>Who corrects:</strong> Retailer data owner (exports), Buyer (supplier terms), Data Scientist (R1 model &amp;
            uncertainty validation). Real item count from the backend: <span className="font-mono">{data.items.length}</span>.
          </Alert>
        )}
      </DataState>

      <section aria-labelledby="wireframe-fields-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
          <h2 id="wireframe-fields-heading" className="font-headline text-headline-md text-on-surface">
            Recommendation line contract (ENT-032 / ENT-033)
          </h2>
          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm bg-error-container text-on-error-container border border-error font-label text-label-sm">
            blocked · quantity: null
          </span>
        </div>

        <dl className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md text-body-sm">
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Delivery date (a0 / next a1)" value="null (supplier calendar pending)" tone="error" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Order unit & pack rules" value="null (unit conversion pending)" tone="error" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Suggested quantity" value="null" tone="error" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Current sellable stock" value="null (stock unreconciled)" tone="muted" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Relevant incoming receipts" value="null (no confirmed inbound)" tone="muted" />
          </div>
          <div className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
            <Field label="Freshness exclusions" value="null (batch age pending)" tone="muted" />
          </div>
        </dl>
      </section>

      <section aria-labelledby="actions-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
        <h2 id="actions-heading" className="font-headline text-headline-md text-on-surface">
          Try the real, server-enforced actions
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-gutter-md">
          <MutationActionButton label="Create recommendation" run={() => create.run()} loading={create.loading} error={create.error} />
          <MutationActionButton label="Override (sample id)" run={() => override.run()} loading={override.loading} error={override.error} />
          <MutationActionButton label="Approve (sample id)" run={() => approve.run()} loading={approve.loading} error={approve.error} />
          <MutationActionButton label="Reject (sample id)" run={() => reject.run()} loading={reject.loading} error={reject.error} />
        </div>
      </section>
    </>
  )
}
