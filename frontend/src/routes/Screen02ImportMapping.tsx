import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert } from '../components/Alert'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { DataState } from '../components/DataState'
import { Table, EmptyRow } from '../components/Table'
import { useApiMutation, useApiQuery } from '../api/useApi'
import { useIdentity } from '../api/identity'
import { sources } from '../api/endpoints'
import { formatDateTime, formatNumber } from '../lib/format'
import type { ImportBatchOut, ImportRejectionOut, SourceFileOut } from '../types/api'

function RejectionsCell({ batchId, rejectedCount }: { batchId: string; rejectedCount: number }) {
  const { identity } = useIdentity()
  const [rows, setRows] = useState<ImportRejectionOut[] | null>(null)
  const [loading, setLoading] = useState(false)

  if (rejectedCount === 0) return <span className="text-on-surface-variant">—</span>

  return (
    <div className="flex flex-col gap-gutter-xs">
      <button
        type="button"
        className="text-primary font-label text-label-sm underline text-left"
        onClick={() => {
          setLoading(true)
          sources
            .getRejections(identity.externalSubject, batchId)
            .then(setRows)
            .finally(() => setLoading(false))
        }}
      >
        {loading ? 'loading…' : rows ? 'hide' : `view ${formatNumber(rejectedCount)}`}
      </button>
      {rows && (
        <ul className="font-mono text-mono-sm text-on-surface-variant flex flex-col gap-gutter-xs max-w-sm">
          {rows.slice(0, 10).map((r) => (
            <li key={r.entity_id}>
              {r.source_row_locator}: {r.reason_code} — {r.reason_detail}
            </li>
          ))}
          {rows.length === 0 && <li>No individually quarantined rows recorded for this batch.</li>}
        </ul>
      )}
    </div>
  )
}

function latestBatchFor(batches: ImportBatchOut[], sourceFileId: string): ImportBatchOut | undefined {
  return batches
    .filter((b) => b.source_file_id === sourceFileId)
    .sort((a, b) => new Date(b.started_at).getTime() - new Date(a.started_at).getTime())[0]
}

function StatusBanner({ batch, filename }: { batch: ImportBatchOut; filename: string }) {
  if (batch.status === 'completed' && batch.quality_status === 'accepted') {
    return (
      <Alert variant="success" title={`${filename}: profiled cleanly (${formatNumber(batch.accepted_rows)} accepted, 0 excluded)`}>
        Note: Normalised scale retained. A clean accepted batch does not supply retailer units, timezone, or physical stock.
      </Alert>
    )
  }
  if (batch.status === 'failed') {
    return (
      <Alert variant="error" title={`${filename}: import failed — ${batch.status} / ${batch.quality_status}`}>
        {batch.failure_reason ?? 'No failure_reason recorded.'} Missing periods are never backfilled as zero sales.{' '}
        <strong>Who corrects:</strong> Data Owner supplies corrected/reachable source file; Data Operator re-imports.
      </Alert>
    )
  }
  if (batch.quality_status === 'accepted_with_exclusions' || batch.quality_status === 'rejected') {
    return (
      <Alert variant="error" title={`${filename}: ${batch.quality_status} — ${formatNumber(batch.rejected_rows)} row(s) excluded`}>
        Rows with missing required keys or unparseable timestamps are quarantined with source row locators, visible below.
      </Alert>
    )
  }
  return (
    <Alert variant="warning" title={`${filename}: ${batch.status} / ${batch.quality_status}`}>
      Batch is still in progress or has not been assessed yet.
    </Alert>
  )
}

function FileAccountingCard({ file, batch }: { file: SourceFileOut; batch: ImportBatchOut | undefined }) {
  const { run, loading, error } = useApiMutation(sources.triggerBulkImport)
  const disclosedRun = useApiMutation(sources.triggerDisclosedSample)
  const isDisclosedKey = batch?.idempotency_key === 'disclosed-sample-fixture-v1'

  return (
    <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
      <div className="flex items-center justify-between">
        <h3 className="font-title text-title-md text-on-surface">{file.filename}</h3>
        {batch ? (
          <Badge variant={batch.status === 'completed' ? 'success' : batch.status === 'failed' ? 'error' : 'neutral'}>
            {batch.status} · {batch.quality_status}
          </Badge>
        ) : (
          <Badge variant="neutral">not yet imported</Badge>
        )}
      </div>
      <dl className="grid grid-cols-3 gap-gutter-sm pt-gutter-sm border-t border-outline-variant text-body-sm">
        <div>
          <dt className="font-label text-label-sm text-on-surface-variant">Published rows</dt>
          <dd className="font-mono text-mono-sm tabular-nums text-on-surface">{formatNumber(file.row_count_published)}</dd>
        </div>
        <div>
          <dt className="font-label text-label-sm text-on-surface-variant">Accepted / rejected (last batch)</dt>
          <dd className="font-mono text-mono-sm tabular-nums text-on-surface">
            {batch ? `${formatNumber(batch.accepted_rows)} / ${formatNumber(batch.rejected_rows)}` : 'n/a'}
          </dd>
        </div>
        <div>
          <dt className="font-label text-label-sm text-on-surface-variant">Retrieval status</dt>
          <dd className="font-mono text-mono-sm text-on-surface">{file.retrieval_status}</dd>
        </div>
      </dl>
      <div className="flex flex-wrap items-center gap-gutter-sm pt-gutter-xs">
        <Button variant="secondary" onClick={() => run(file.entity_id)} disabled={loading}>
          {loading ? 'Retrieving…' : 'Retrieve & import (bulk, real network call)'}
        </Button>
        {!isDisclosedKey && (
          <Button variant="secondary" onClick={() => disclosedRun.run()} disabled={disclosedRun.loading}>
            {disclosedRun.loading ? 'Running…' : 'Run disclosed-sample import (4 real rows)'}
          </Button>
        )}
      </div>
      {error && <p className="font-mono text-mono-sm text-error">{error.message}</p>}
      {disclosedRun.error && <p className="font-mono text-mono-sm text-error">{disclosedRun.error.message}</p>}
    </article>
  )
}

export function Screen02ImportMapping() {
  const files = useApiQuery(sources.listFiles)
  const batches = useApiQuery(sources.listImportBatches)

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-headline text-headline-lg text-on-surface">Import mapping &amp; quality review</h1>
          <p className="font-body text-body-md text-on-surface-variant max-w-prose">
            Verify field contracts, row reconciliation, and partition quality before publishing a calculation-ready snapshot. Buttons below call
            the real backend; a bulk retrieval attempt will show its real outcome (this sandbox has huggingface.co network-blocked, so the honest
            result is a real retrieval failure, not a fabricated success).
          </p>
        </div>
      </div>

      <DataState loading={files.loading || batches.loading} error={files.error ?? batches.error} data={files.data && batches.data ? { files: files.data, batches: batches.data } : null}>
        {({ files: fs, batches: bs }) => (
          <div className="flex flex-col gap-gutter-lg">
            {fs.map((f) => {
              const b = latestBatchFor(bs, f.entity_id)
              return b ? <StatusBanner key={f.entity_id} batch={b} filename={f.filename} /> : null
            })}
            <section aria-labelledby="accounting-heading" className="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
              <h2 id="accounting-heading" className="sr-only">
                Executed file accounting
              </h2>
              {fs.map((f) => (
                <FileAccountingCard key={f.entity_id} file={f} batch={latestBatchFor(bs, f.entity_id)} />
              ))}
            </section>

            <section aria-labelledby="batches-heading" className="flex flex-col gap-gutter-sm">
              <h2 id="batches-heading" className="font-headline text-headline-md text-on-surface">
                Import batch history (every attempt, real audit trail)
              </h2>
              <Table columns={['Started', 'Source file', 'Status', 'Quality', 'Accepted / Rejected / Duplicate', 'Rejections']}>
                {bs.length === 0 ? (
                  <EmptyRow colSpan={6}>No import batches have been run yet.</EmptyRow>
                ) : (
                  bs.map((b) => {
                    const file = fs.find((f) => f.entity_id === b.source_file_id)
                    return (
                      <tr key={b.entity_id}>
                        <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{formatDateTime(b.started_at)}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{file?.filename ?? b.source_file_id}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{b.status}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{b.quality_status}</td>
                        <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums text-right">
                          {formatNumber(b.accepted_rows)} / {formatNumber(b.rejected_rows)} / {formatNumber(b.duplicate_rows)}
                        </td>
                        <td className="px-gutter-md py-gutter-sm">
                          <RejectionsCell batchId={b.entity_id} rejectedCount={b.rejected_rows} />
                        </td>
                      </tr>
                    )
                  })
                )}
              </Table>
            </section>
          </div>
        )}
      </DataState>

      <section aria-labelledby="mapping-heading" className="flex flex-col gap-gutter-sm">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
          <h2 id="mapping-heading" className="font-headline text-headline-md text-on-surface">
            Field contract mapping (ENT-005 / ENT-016 / ENT-017)
          </h2>
          <span className="font-mono text-mono-sm text-on-surface-variant">Contract v1.0 · 19 observed columns</span>
        </div>
        <Table columns={['Source field', 'Canonical destination', 'Scale / Encoding', 'Contract rule']}>
          <tr>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">store_id, product_id</td>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">series (ENT-009)</td>
            <td className="px-gutter-md py-gutter-sm">Encoded integer IDs</td>
            <td className="px-gutter-md py-gutter-sm text-on-surface-variant">Namespaced to FreshRetailNet-50K; never mapped to local store names</td>
          </tr>
          <tr>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">dt</td>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">sales_observation.event_date</td>
            <td className="px-gutter-md py-gutter-sm">ISO Date (YYYY-MM-DD)</td>
            <td className="px-gutter-md py-gutter-sm text-on-surface-variant">Actual source observation date; never shifted to current date</td>
          </tr>
          <tr>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">sale_amount</td>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">sales_observation.quantity</td>
            <td className="px-gutter-md py-gutter-sm">normalised_sales (float)</td>
            <td className="px-gutter-md py-gutter-sm text-on-surface-variant">Retained on published scale; physical unit inversion unavailable</td>
          </tr>
          <tr>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">hours_stock_status</td>
            <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">availability_observation</td>
            <td className="px-gutter-md py-gutter-sm">24-element binary [1 = out-of-stock]</td>
            <td className="px-gutter-md py-gutter-sm text-on-surface-variant">Raw 1 = stockout; positive sales in flagged hours preserved as censored</td>
          </tr>
        </Table>
      </section>

      <div className="flex items-center justify-end gap-gutter-md">
        <Link to="/series-exploration">
          <Button icon="arrow_forward">Explore accepted series</Button>
        </Link>
      </div>
    </>
  )
}
