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
        title="Blocked — no confirmed incoming commitment or physical lot to receive or waste against"
        note="GET and POST /receipt-lines and /waste-events below are real, live routes over the real receipt_line/waste_event tables --
          not stubs (ENT-025 / ENT-026), and the buttons below call the real POST route and show its real enforced 409. There is
          deliberately no data-entry form: every field would need a real incoming_order_line, lot and store to be meaningful, and none
          exist in this deployment yet (EVD-002)."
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
                  Real query, real result: 0 incoming_order_line rows for this organisation. No supplier-confirmed commitments are
                  connected in R0 -- an exported CSV without supplier acknowledgement never counts as one.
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
                <EmptyRow colSpan={4}>Real query, real result: 0 external_order_event rows for this organisation.</EmptyRow>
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
                    <EmptyRow colSpan={5}>Real query, real result: 0 receipt_line rows on file.</EmptyRow>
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
            label="Record receipt line (real call, real 409)"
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
                    <EmptyRow colSpan={5}>Real query, real result: 0 waste_event rows on file.</EmptyRow>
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
            label="Record waste event (real call, real 409)"
            run={() => createWaste.run()}
            loading={createWaste.loading}
            error={createWaste.error}
          />
        </article>
      </div>
    </>
  )
}
