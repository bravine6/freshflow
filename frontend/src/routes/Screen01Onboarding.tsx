import { Link } from 'react-router-dom'
import { Alert } from '../components/Alert'
import { Badge } from '../components/Badge'
import { Card, Field } from '../components/Card'
import { Button } from '../components/Button'
import { DataState } from '../components/DataState'
import { useApiQuery } from '../api/useApi'
import { platform, sources } from '../api/endpoints'
import { formatNumber, shaPrefix } from '../lib/format'
import type { SourceDatasetOut, SourceFileOut } from '../types/api'

export function Screen01Onboarding() {
  const releaseStatus = useApiQuery(platform.releaseStatus)
  const datasets = useApiQuery(sources.listDatasets)
  const files = useApiQuery(sources.listFiles)

  return (
    <>
      <section className="flex flex-col gap-gutter-xs">
        <h1 className="font-headline text-headline-lg text-on-surface">Onboarding &amp; source selection</h1>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          Confirm your active release gate, workspace permissions, and authorised data source before inspecting observations or generating
          forecasts.
        </p>
      </section>

      <DataState loading={releaseStatus.loading} error={releaseStatus.error} data={releaseStatus.data}>
        {(status) => (
          <Alert variant="warning" title={`R1 operational store pilot is not yet enabled (${status.evidence_id})`}>
            {status.r1_blocked_reason} Physical ordering, manager approval, and order export are blocked server-side in {status.release_mode}.
            Stores provisioned: <span className="font-mono">{status.stores_provisioned}</span>.
          </Alert>
        )}
      </DataState>

      <section aria-labelledby="sources-heading" className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg items-stretch">
        <h2 id="sources-heading" className="sr-only">
          Available data sources
        </h2>

        <DataState loading={datasets.loading || files.loading} error={datasets.error ?? files.error} data={datasets.data && files.data ? { datasets: datasets.data, files: files.data } : null}>
          {({ datasets: ds, files: fs }) => <ConnectedSourceCard dataset={ds[0]} files={fs} />}
        </DataState>

        <UnconnectedRetailerCard />
      </section>

      <section aria-labelledby="roles-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
          <h2 id="roles-heading" className="font-headline text-headline-md text-on-surface">
            Authorised role boundaries
          </h2>
          <span className="font-mono text-mono-sm text-on-surface-variant">FR-023 · BR-022</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-gutter-md text-body-sm">
          {[
            ['Buyer / Reviewer', 'Reviews daily replenishment, overrides, and exports (R1 supervised). No access to model training controls.'],
            ['Receiving / Stock Staff', 'Records physical counts, deliveries, and waste events. Cannot alter historical forecasts or approve orders.'],
            ['Data Operator / Scientist', 'Maps source contracts, resolves import rejections, and evaluates model eligibility. Cannot approve purchases.'],
            ['Workspace Administrator', 'Manages role grants and release gates. Admin rights alone do not grant retailer data or purchasing authority.'],
          ].map(([title, body]) => (
            <div key={title} className="p-gutter-md rounded bg-surface-container-low border border-outline-variant">
              <p className="font-label text-label-lg text-on-surface">{title}</p>
              <p className="text-on-surface-variant mt-gutter-xs">{body}</p>
            </div>
          ))}
        </div>
      </section>
    </>
  )
}

function ConnectedSourceCard({ dataset, files }: { dataset: SourceDatasetOut; files: SourceFileOut[] }) {
  const train = files.find((f) => f.filename === 'train.parquet')
  const evalFile = files.find((f) => f.filename === 'eval.parquet')
  return (
    <Card>
      <header className="flex items-start justify-between gap-gutter-sm">
        <div>
          <span className="font-label text-label-sm text-secondary uppercase">Authorised Public Source · R0</span>
          <h3 className="font-headline text-headline-md text-on-surface mt-gutter-xs">{dataset.namespace}</h3>
        </div>
        <Badge variant="success">profiled</Badge>
      </header>

      <dl className="grid grid-cols-2 gap-gutter-sm text-body-sm border-t border-b border-outline-variant py-gutter-md">
        <Field label="Licence & Attribution" value={dataset.license} tone="muted" />
        <Field label="Pinned Revision" value={shaPrefix(dataset.pinned_revision)} />
        {train && <Field label="train.parquet" value={`${formatNumber(train.row_count_published)} rows · ${train.retrieval_status}`} />}
        {evalFile && <Field label="eval.parquet" value={`${formatNumber(evalFile.row_count_published)} rows · ${evalFile.retrieval_status}`} />}
        <Field label="Measurement Scale" value="normalised_sales (multiplier unknown)" tone="muted" />
        <Field label="Registered At" value={new Date(dataset.registered_at).toISOString().slice(0, 10)} />
      </dl>

      <p className="font-body text-body-sm text-on-surface-variant">
        Encoded identifiers remain namespaced to this dataset. They do not represent local store names, food names, or physical units.
      </p>

      <footer className="pt-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm">
        <span className="font-mono text-mono-sm text-on-surface-variant">SHA-256: {train ? shaPrefix(train.sha256, 12) : 'n/a'}…</span>
        <Link to="/import-mapping">
          <Button>Review field mapping</Button>
        </Link>
      </footer>
    </Card>
  )
}

function UnconnectedRetailerCard() {
  return (
    <Card tone="low">
      <header className="flex items-start justify-between gap-gutter-sm">
        <div>
          <span className="font-label text-label-sm text-error uppercase">Operational Store Source · R1</span>
          <h3 className="font-headline text-headline-md text-on-surface mt-gutter-xs">Retailer POS &amp; Stock Exports</h3>
        </div>
        <Badge variant="error">no_authorised_data</Badge>
      </header>

      <div className="p-gutter-md rounded bg-surface-container-lowest border border-outline-variant flex flex-col gap-gutter-sm">
        <p className="font-label text-label-lg text-on-surface">What is missing before R1 can open</p>
        <ul className="list-disc pl-gutter-lg font-body text-body-sm text-on-surface-variant flex flex-col gap-gutter-xs">
          <li>Authorised retailer tenant grant &amp; signed data-use agreement (FR-001, FR-023)</li>
          <li>Actual POS sales export, physical unit conversions, and store timezone (DEC-003, DEC-004)</li>
          <li>Verified stock count, batch expiry/usable-life rules, and supplier terms (DEC-005–008)</li>
        </ul>
      </div>

      <p className="font-body text-body-sm text-on-surface-variant">
        <strong>Who can correct this:</strong> Retailer data owner supplies export authority; Workspace Administrator configures tenant &amp; role
        grants; Data Operator registers schema contract.
      </p>

      <footer className="pt-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm">
        <span className="font-mono text-mono-sm text-on-surface-variant">INT-002 · Unconfirmed</span>
        <Link to="/stock-freshness">
          <Button variant="secondary">Inspect R1 blocked</Button>
        </Link>
      </footer>
    </Card>
  )
}
