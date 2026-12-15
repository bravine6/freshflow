import { Table, EmptyRow } from '../components/Table'
import { DataState } from '../components/DataState'
import { R1BlockedNotice } from '../components/R1Blocked'
import { useApiQuery } from '../api/useApi'
import { masters } from '../api/endpoints'
import { formatDateTime } from '../lib/format'

export function Screen05StockFreshness() {
  const lots = useApiQuery(masters.listStockLots)
  const reconciliations = useApiQuery(masters.listStockReconciliations)

  // Real aggregates over real (currently empty) rows -- never a placeholder string
  // standing in for an actual computed value. A real empty list sums to a real 0, and
  // that 0 is shown as data, not hidden behind a "null (blocked)" literal.
  const totalOnHand = lots.data?.reduce((sum, lot) => sum + lot.quantity_on_hand, 0) ?? null
  const latestReconciliation = reconciliations.data && reconciliations.data.length > 0 ? reconciliations.data[0] : null

  return (
    <>
      <div className="flex flex-col gap-gutter-xs">
        <h1 className="font-headline text-headline-lg text-on-surface">Stock &amp; freshness review</h1>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          Reconcile physical counts, batch expiry exclusions, and confirmed incoming stock before calculating replenishment.
        </p>
      </div>

      <R1BlockedNotice
        title="No stock counts or batch freshness data yet"
        note="Stock counts and batches come from a retailer's store. No retailer has joined the pilot (EVD-002), so there is nothing to
          count yet and no entry form is offered. The tables below fill in once a store is connected."
      />

      <section aria-labelledby="position-heading" className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md">
        <h2 id="position-heading" className="sr-only">
          Stock position fields
        </h2>
        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-xs">
          <span className="font-label text-label-sm text-on-surface-variant">Total physical stock (ENT-018)</span>
          <DataState loading={lots.loading} error={lots.error} data={totalOnHand}>
            {(total) => <span className="font-mono text-headline-md text-on-surface tabular-nums">{total}</span>}
          </DataState>
          <span className="font-body text-body-sm text-on-surface-variant">
            Real sum of quantity_on_hand across {lots.data?.length ?? 0} stock_lot row(s) on file for this organisation.
          </span>
        </article>
        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-xs">
          <span className="font-label text-label-sm text-on-surface-variant">Freshness &amp; allocation exclusions (ENT-019)</span>
          <span className="font-mono text-headline-md text-on-surface-variant tabular-nums">null</span>
          <span className="font-body text-body-sm text-on-surface-variant">
            stock_allocation has no list route yet (no segment-level exclusion data to show even once a lot exists) -- expired, damaged,
            quarantined, or reserved (deducted once).
          </span>
        </article>
        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-xs">
          <span className="font-label text-label-sm text-on-surface-variant">Current sellable stock (FEFO eligible)</span>
          <span className="font-mono text-headline-md text-error tabular-nums">null (blocked)</span>
          <DataState loading={reconciliations.loading} error={reconciliations.error} data={reconciliations.data}>
            {() => (
              <span className="font-body text-body-sm text-on-surface-variant">
                Reconciliation status:{' '}
                <span className="font-mono">{latestReconciliation ? latestReconciliation.status : 'unreconciled'}</span>
                {latestReconciliation === null && ' (no stock count on file)'}
              </span>
            )}
          </DataState>
        </article>
      </section>

      <section aria-labelledby="batch-heading" className="flex flex-col gap-gutter-sm">
        <div className="flex items-center justify-between">
          <h2 id="batch-heading" className="font-headline text-headline-md text-on-surface">
            Batch lots &amp; confirmed incoming commitments (ENT-018 / ENT-023)
          </h2>
          <span className="font-mono text-mono-sm text-on-surface-variant">Observed package date kept distinct from policy estimate</span>
        </div>
        <DataState loading={lots.loading} error={lots.error} data={lots.data}>
          {(data) => (
            <Table columns={['Lot ID', 'Package date', 'Meaning', 'Quantity on hand', 'Policy-estimated expiry']}>
              {data.length === 0 ? (
                <EmptyRow colSpan={5}>
                  No batches on file. An exported order file does not count as incoming stock until the supplier confirms it.
                </EmptyRow>
              ) : (
                data.map((lot) => (
                  <tr key={lot.entity_id}>
                    <td className="px-gutter-md py-gutter-sm font-mono">{lot.entity_id}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono">{lot.package_date ?? 'null'}</td>
                    <td className="px-gutter-md py-gutter-sm">{lot.package_date_meaning ?? 'null'}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                      {lot.quantity_on_hand} {lot.unit}
                    </td>
                    <td className="px-gutter-md py-gutter-sm font-mono">
                      {lot.policy_estimated_expiry_at ? formatDateTime(lot.policy_estimated_expiry_at) : 'null'}
                    </td>
                  </tr>
                ))
              )}
            </Table>
          )}
        </DataState>
      </section>
    </>
  )
}
