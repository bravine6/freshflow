import { useState } from 'react'
import { Alert } from '../components/Alert'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { Card, Field } from '../components/Card'
import { DataState } from '../components/DataState'
import { Table } from '../components/Table'
import { useApiMutation, useApiQuery } from '../api/useApi'
import { forecasts, registry, series as seriesApi } from '../api/endpoints'
import type { ModelVersionOut } from '../types/api'

function RequestForecastPanel({ modelVersions }: { modelVersions: ModelVersionOut[] }) {
  const [selected, setSelected] = useState(modelVersions[0] ? `${modelVersions[0].candidate_code}:${modelVersions[0].track}` : '')
  const { run, loading, error, lastResult } = useApiMutation((u, candidate_code: string, track: string) => forecasts.request(u, { candidate_code, track }))

  const [candidateCode, track] = selected.split(':')

  return (
    <Card>
      <div className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <label htmlFor="candidate-select" className="font-label text-label-sm text-on-surface">
            Candidate / track to request a forecast for
          </label>
          <select
            id="candidate-select"
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            className="rounded border border-outline-variant bg-surface text-on-surface font-mono text-mono-sm py-gutter-xs px-gutter-sm"
          >
            {modelVersions.map((mv) => (
              <option key={mv.entity_id} value={`${mv.candidate_code}:${mv.track}`}>
                {mv.display_name} · track {mv.track}
              </option>
            ))}
          </select>
        </div>
        <Button onClick={() => run(candidateCode, track)} disabled={loading || !candidateCode}>
          {loading ? 'Requesting…' : 'Request forecast run (real POST /forecast-runs)'}
        </Button>
      </div>
      {error && (
        <Alert variant="error" title="Request failed">
          {error.message}
        </Alert>
      )}
      {lastResult && (
        <dl className="grid grid-cols-2 md:grid-cols-4 gap-gutter-md text-body-sm border-t border-outline-variant pt-gutter-md">
          <Field label="Run id" value={lastResult.entity_id.slice(0, 8)} />
          <Field label="Origin date" value={lastResult.origin_date} />
          <Field label="Validity" value={lastResult.validity} tone={lastResult.validity === 'blocked' || lastResult.validity === 'failed' ? 'error' : 'normal'} />
          <Field label="Block reason" value={lastResult.block_reason ?? 'n/a'} tone="muted" />
        </dl>
      )}
    </Card>
  )
}

export function Screen04Forecasts() {
  const modelVersions = useApiQuery(registry.list)
  const allSeries = useApiQuery(seriesApi.list)
  const forecastRuns = useApiQuery(forecasts.list)

  const firstSeries = allSeries.data?.[0]

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-headline text-headline-lg text-on-surface">Forecast history &amp; baseline comparison</h1>
          <p className="font-body text-body-md text-on-surface-variant max-w-prose">
            Trace every prediction to its source, information cut-off, model version, and scale. Normalised forecasts are never converted to
            physical units without an authorised unit contract.
          </p>
        </div>
      </div>

      <section aria-labelledby="meta-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex items-center justify-between">
          <h2 id="meta-heading" className="font-headline text-headline-md text-on-surface">
            Forecast context &amp; provenance
          </h2>
          <Badge variant="error">validity: blocked (every candidate currently ineligible)</Badge>
        </div>
        <dl className="grid grid-cols-2 md:grid-cols-4 gap-gutter-md text-body-sm border-t border-outline-variant pt-gutter-md">
          <Field label="Source dataset" value="FreshRetailNet-50K (c374e859)" tone="muted" />
          <Field label="Store / Product ID" value={firstSeries ? `${firstSeries.encoded_store_ref} / ${firstSeries.encoded_product_ref} (encoded)` : 'n/a'} />
          <Field label="Observed range" value={firstSeries ? `${firstSeries.first_observed_date} to ${firstSeries.last_observed_date}` : 'n/a'} />
          <Field label="Measurement scale" value="normalised_sales" tone="muted" />
          <Field label="Horizon" value="7 days (EXP-001)" />
          <Field label="Prediction interval" value="unavailable (null — unvalidated)" tone="muted" />
        </dl>
      </section>

      <Alert variant="error" title="No eligible model — Forecast values are null" icon="model_training">
        EXP-001 has been assessed against the real data on file and every candidate is currently ineligible (see table below for each one's real
        reason). No placeholder, zero, mean, or fabricated prediction interval is displayed.{' '}
        <strong>Who can correct this:</strong> Data Operator supplies more historical extract coverage (77+ contiguous days per series) and
        availability_observation rows; Data Scientist then re-runs assessment and promotes an eligible baseline or candidate.
      </Alert>

      <DataState loading={modelVersions.loading} error={modelVersions.error} data={modelVersions.data}>
        {(versions) => (
          <>
            {versions.length > 0 && <RequestForecastPanel modelVersions={versions} />}

            <section aria-labelledby="baseline-heading" className="flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <h2 id="baseline-heading" className="font-headline text-headline-md text-on-surface">
                  Baseline vs candidate comparison (FR-013, real EXP-001 registry state)
                </h2>
                <span className="font-mono text-mono-sm text-on-surface-variant">All 4 candidates × 2 tracks (S = observed, A = availability-adjusted)</span>
              </div>
              <Table columns={['Model / Baseline', 'Track', 'Eligibility', 'Reason', 'Artefact']}>
                {versions.map((mv) => (
                  <tr key={mv.entity_id}>
                    <td className="px-gutter-md py-gutter-sm font-label text-label-lg">{mv.display_name}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{mv.track}</td>
                    <td className="px-gutter-md py-gutter-sm">
                      <span className={`font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm ${mv.eligibility_status === 'eligible' ? 'bg-secondary-container text-on-secondary-container' : 'bg-surface-container'}`}>
                        {mv.eligibility_status}
                      </span>
                    </td>
                    <td className="px-gutter-md py-gutter-sm text-on-surface-variant max-w-md">{mv.ineligibility_reason ?? '—'}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-on-surface-variant">{mv.artefact_uri ?? 'null (unexecuted)'}</td>
                  </tr>
                ))}
              </Table>
            </section>
          </>
        )}
      </DataState>

      <DataState loading={forecastRuns.loading} error={forecastRuns.error} data={forecastRuns.data}>
        {(runs) =>
          runs.length > 0 ? (
            <section className="flex flex-col gap-gutter-sm">
              <h2 className="font-headline text-headline-md text-on-surface">Forecast run history (real, requested above)</h2>
              <Table columns={['Origin date', 'Horizon', 'Validity', 'Block reason', 'Requested at']}>
                {runs.map((r) => (
                  <tr key={r.entity_id}>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{r.origin_date}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{r.horizon_days}d</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{r.validity}</td>
                    <td className="px-gutter-md py-gutter-sm text-on-surface-variant max-w-md">{r.block_reason ?? '—'}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{r.requested_at.slice(0, 16).replace('T', ' ')}</td>
                  </tr>
                ))}
              </Table>
            </section>
          ) : null
        }
      </DataState>
    </>
  )
}
