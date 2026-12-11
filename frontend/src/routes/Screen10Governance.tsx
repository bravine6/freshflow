import { useState } from 'react'
import { DataState } from '../components/DataState'
import { Field } from '../components/Card'
import { Table, EmptyRow } from '../components/Table'
import { useApiQuery } from '../api/useApi'
import { audit, health, registry } from '../api/endpoints'

type Tab = 'outcomes' | 'ds' | 'admin'

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`px-gutter-md py-gutter-xs rounded-sm font-label text-label-sm ${active ? 'bg-primary text-on-primary' : 'text-on-surface-variant hover:bg-surface-container'}`}
    >
      {children}
    </button>
  )
}

function OutcomesTab() {
  const versions = useApiQuery(registry.list)
  const eligibleCount = versions.data?.filter((v) => v.eligibility_status === 'eligible').length ?? null

  return (
    <section className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg">
      <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
        <span className="font-label text-label-sm text-on-surface-variant">D-01 · Forecast vs actuals</span>
        <span className="font-mono text-headline-md text-on-surface-variant">
          {eligibleCount === null ? 'unexecuted' : eligibleCount > 0 ? `${eligibleCount} eligible` : 'unexecuted (0/8 eligible)'}
        </span>
        <p className="font-body text-body-sm text-on-surface-variant">
          No frozen predictions or holdout scores exist yet. Comparable MAE, WAPE, and bias populate only after EXP-001 runs with an eligible
          candidate.
        </p>
      </article>
      <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
        <span className="font-label text-label-sm text-on-surface-variant">D-02 · Adoption &amp; availability</span>
        <span className="font-mono text-headline-md text-on-surface-variant">pending R1 pilot</span>
        <p className="font-body text-body-sm text-on-surface-variant">
          Tracks approved, exported, externally_submitted, and received events separately. Download never implies use.
        </p>
      </article>
      <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
        <span className="font-label text-label-sm text-on-surface-variant">D-03 · Observed waste &amp; trade-offs</span>
        <span className="font-mono text-headline-md text-on-surface-variant">pending R1 pilot</span>
        <p className="font-body text-body-sm text-on-surface-variant">
          Reports actual waste by reason and unit; unknown costs stay null. Forecast error never converts into claimed savings.
        </p>
      </article>
    </section>
  )
}

function DsToolsTab() {
  const pipeline = useApiQuery(health.pipeline)
  return (
    <section className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
      <div className="flex items-center justify-between border-b border-outline-variant pb-gutter-sm">
        <h2 className="font-headline text-headline-md text-on-surface">Data Scientist workbench (hidden from buyer role)</h2>
        <span className="font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm bg-warning-container text-on-warning-container border border-warning">
          Role-gated: Data Scientist or Admin only
        </span>
      </div>
      <p className="font-body text-body-sm text-on-surface-variant">
        Ordinary buyers never see model training, hyperparameter tuning, or feature-leakage controls. This panel calls{' '}
        <span className="font-mono">GET /health/pipeline</span> directly -- if your active demo identity is not Data Scientist or Admin, the real
        403 from the backend is shown below rather than a client-side guess.
      </p>
      <DataState loading={pipeline.loading} error={pipeline.error} data={pipeline.data}>
        {(p) => (
          <dl className="grid grid-cols-2 md:grid-cols-3 gap-gutter-md text-body-sm border-t border-outline-variant pt-gutter-md">
            <Field label="Organisation" value={p.organisation_id.slice(0, 8)} />
            <Field label="Latest import batch" value={p.latest_import_batch ? `${p.latest_import_batch.status} / ${p.latest_import_batch.quality_status}` : 'none'} />
            <Field label="Trading calendar configured" value={String(p.trading_calendar_configured)} tone={p.trading_calendar_configured ? 'normal' : 'muted'} />
            <Field label="Model eligibility counts" value={JSON.stringify(p.model_eligibility_counts)} />
            <Field label="Latest forecast run" value={p.latest_forecast_run ? `${p.latest_forecast_run.validity} @ ${p.latest_forecast_run.origin_date}` : 'none'} />
            <Field label="Time-to-cutoff" value={p.time_to_cutoff_note} tone="muted" />
          </dl>
        )}
      </DataState>
      <ul className="list-disc pl-gutter-lg font-body text-body-sm text-on-surface flex flex-col gap-gutter-xs">
        <li>Chronological protocol &amp; as-of feature availability verification (US-014, EXP-001)</li>
        <li>Model artefact registration, code/environment hashes, and reproduction checks (US-015)</li>
        <li>Context-specific eligibility promotion or withdrawal (US-016)</li>
      </ul>
    </section>
  )
}

function AdminAuditTab() {
  const records = useApiQuery(audit.list)
  return (
    <section className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
      <div className="flex items-center justify-between border-b border-outline-variant pb-gutter-sm">
        <h2 className="font-headline text-headline-md text-on-surface">Administrator &amp; release gate controls (hidden from buyer role)</h2>
        <span className="font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm bg-warning-container text-on-warning-container border border-warning">
          Role-gated: Administrator only
        </span>
      </div>
      <p className="font-body text-body-sm text-on-surface-variant">
        Administrators manage OIDC role grants, tenant isolation, and release boundaries (R0 / R1 shadow / R1 supervised). Administrator status
        alone confers no retailer data access or purchasing approval authority (US-001, US-008). This panel calls{' '}
        <span className="font-mono">GET /audit-records</span> directly.
      </p>
      <DataState loading={records.loading} error={records.error} data={records.data}>
        {(rows) => (
          <Table columns={['Occurred at', 'Action', 'Target', 'Decision']}>
            {rows.length === 0 ? (
              <EmptyRow colSpan={4}>No audit records yet.</EmptyRow>
            ) : (
              rows.slice(0, 25).map((r) => (
                <tr key={r.entity_id}>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{r.occurred_at.slice(0, 19).replace('T', ' ')}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{r.action_code}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{r.target_entity_type}</td>
                  <td className="px-gutter-md py-gutter-sm">
                    <span className={`font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm ${r.decision === 'allowed' ? 'bg-secondary-container text-on-secondary-container' : 'bg-error-container text-on-error-container'}`}>
                      {r.decision}
                    </span>
                  </td>
                </tr>
              ))
            )}
          </Table>
        )}
      </DataState>
    </section>
  )
}

export function Screen10Governance() {
  const [tab, setTab] = useState<Tab>('outcomes')

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-headline text-headline-lg text-on-surface">Outcome monitoring &amp; role-separated governance</h1>
          <p className="font-body text-body-md text-on-surface-variant max-w-prose">
            Compare frozen forecasts with actual observations, review adoption and waste outcomes, and isolate Data Scientist and Administrator
            controls from ordinary buyers.
          </p>
        </div>
        <div className="flex items-center gap-gutter-xs bg-surface-container-low p-gutter-xs rounded border border-outline-variant" role="tablist" aria-label="Governance role view">
          <TabButton active={tab === 'outcomes'} onClick={() => setTab('outcomes')}>
            Outcome Monitoring (D-01..D-03)
          </TabButton>
          <TabButton active={tab === 'ds'} onClick={() => setTab('ds')}>
            Data Scientist Tools (Restricted)
          </TabButton>
          <TabButton active={tab === 'admin'} onClick={() => setTab('admin')}>
            Admin &amp; Audit (Restricted)
          </TabButton>
        </div>
      </div>

      {tab === 'outcomes' && <OutcomesTab />}
      {tab === 'ds' && <DsToolsTab />}
      {tab === 'admin' && <AdminAuditTab />}
    </>
  )
}
