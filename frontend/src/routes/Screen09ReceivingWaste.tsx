import { Table, EmptyRow } from '../components/Table'
import { DataState } from '../components/DataState'
import { MutationActionButton } from '../components/Button'
import { R1BlockedNotice } from '../components/R1Blocked'
import { useApiMutation, useApiQuery } from '../api/useApi'
import { receiving } from '../api/endpoints'
import { formatDateTime } from '../lib/format'

export function Screen09ReceivingWaste() {
  const incomingLines = useApiQuery(receiving.listIncomingOrderLines)
  const externalEvents = useApiQuery(receiving.listExternalOrderEvents)
  const receiptLines = useApiQuery(receiving.listReceiptLines)
  const wasteEvents = useApiQuery(receiving.listWasteEvents)
  const createReceipt = useApiMutation(receiving.createReceiptLine)
  const createWaste = useApiMutation(receiving.createWasteEvent)

  return (
    <>
      <div className="flex flex-col gap-gutter-xs">
        <h1 className="font-headline text-headline-lg text-on-surface">Receiving &amp; waste capture</h1>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          Record actual deliveries, quarantined/rejected portions, and observed waste events. Projected expiry never creates a waste event
          automatically.
        </p>
      </div>

      <R1BlockedNotice
        title="Nothing to receive or write off yet"
        note="Receiving and waste are recorded against a confirmed supplier order and a physical batch in a store. None exist until a
          retailer joins the pilot (EVD-002), so there is no entry form, and the record buttons below are refused by the server."
      />

      <section aria-labelledby="incoming-heading" className="flex flex-col gap-gutter-sm">
        <h2 id="incoming-heading" className="font-headline text-headline-md text-on-surface">
          Confirmed incoming commitments &amp; supplier events (ENT-023 / ENT-024)
        </h2>
        <DataState loading={incomingLines.loading} error={incomingLines.error} data={incomingLines.data}>
          {(data) => (
            <Table columns={['Line ID', 'Supplier', 'Confirmed qty', 'Expected arrival', 'Version', 'Closed short?']}>
              {data.length === 0 ? (
                <EmptyRow colSpan={6}>
                  No supplier-confirmed orders on file. An exported order file does not count until the supplier confirms it.
                </EmptyRow>
              ) : (
                data.map((line) => (
                  <tr key={line.entity_id}>
                    <td className="px-gutter-md py-gutter-sm font-mono">{line.entity_id}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono">{line.supplier_id}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                      {line.confirmed_quantity ?? 'null'} {line.unit}
                    </td>
                    <td className="px-gutter-md py-gutter-sm font-mono">{formatDateTime(line.expected_arrival_at)}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">{line.version_no}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono">
                      {line.closed_short_at ? formatDateTime(line.closed_short_at) : 'no'}
                    </td>
                  </tr>
                ))
              )}
            </Table>
          )}
        </DataState>
        <DataState loading={externalEvents.loading} error={externalEvents.error} data={externalEvents.data}>
          {(data) => (
            <Table columns={['Event ID', 'Type', 'Occurred at', 'Notes']}>
              {data.length === 0 ? (
                <EmptyRow colSpan={4}>No supplier submissions or acknowledgements recorded.</EmptyRow>
              ) : (
                data.map((evt) => (
                  <tr key={evt.entity_id}>
                    <td className="px-gutter-md py-gutter-sm font-mono">{evt.entity_id}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono">{evt.event_type}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono">{formatDateTime(evt.occurred_at)}</td>
                    <td className="px-gutter-md py-gutter-sm">{evt.notes ?? 'null'}</td>
                  </tr>
                ))
              )}
            </Table>
          )}
        </DataState>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg items-stretch">
        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-outline-variant pb-gutter-sm">
              <h2 className="font-headline text-headline-md text-on-surface">Book actual receipt (C-01 / C-02)</h2>
              <span className="font-mono text-mono-sm text-on-surface-variant">not_expected</span>
            </header>
            <DataState loading={receiptLines.loading} error={receiptLines.error} data={receiptLines.data}>
              {(data) => (
                <Table columns={['Receipt ID', 'Delivered', 'Accepted', 'Rejected', 'Received at']}>
                  {data.length === 0 ? (
                    <EmptyRow colSpan={5}>No deliveries received.</EmptyRow>
                  ) : (
                    data.map((r) => (
                      <tr key={r.entity_id}>
                        <td className="px-gutter-md py-gutter-sm font-mono">{r.entity_id}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                          {r.delivered_quantity} {r.unit}
                        </td>
                        <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                          {r.accepted_quantity} {r.unit}
                        </td>
                        <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                          {r.rejected_quantity} {r.unit}
                        </td>
                        <td className="px-gutter-md py-gutter-sm font-mono">{formatDateTime(r.received_at)}</td>
                      </tr>
                    ))
                  )}
                </Table>
              )}
            </DataState>
          </div>
          <MutationActionButton
            label="Record a delivery"
            run={() => createReceipt.run()}
            loading={createReceipt.loading}
            error={createReceipt.error}
          />
        </article>

        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-outline-variant pb-gutter-sm">
              <h2 className="font-headline text-headline-md text-on-surface">Capture actual waste (C-03)</h2>
              <span className="font-mono text-mono-sm text-on-surface-variant">ENT-026</span>
            </header>
            <DataState loading={wasteEvents.loading} error={wasteEvents.error} data={wasteEvents.data}>
              {(data) => (
                <Table columns={['Event ID', 'Quantity', 'Reason', 'Cost', 'Occurred at']}>
                  {data.length === 0 ? (
                    <EmptyRow colSpan={5}>No waste recorded.</EmptyRow>
                  ) : (
                    data.map((w) => (
                      <tr key={w.entity_id}>
                        <td className="px-gutter-md py-gutter-sm font-mono">{w.entity_id}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                          {w.quantity} {w.unit}
                        </td>
                        <td className="px-gutter-md py-gutter-sm font-mono">{w.reason_code}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                          {w.cost_amount === null ? 'null (unknown)' : `${w.cost_amount} ${w.currency ?? ''}`}
                        </td>
                        <td className="px-gutter-md py-gutter-sm font-mono">{formatDateTime(w.occurred_at)}</td>
                      </tr>
                    ))
                  )}
                </Table>
              )}
            </DataState>
          </div>
          <MutationActionButton
            label="Record waste"
            run={() => createWaste.run()}
            loading={createWaste.loading}
            error={createWaste.error}
          />
        </article>
      </div>
    </>
  )
}
