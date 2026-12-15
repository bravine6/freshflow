import { useState } from 'react'
import { Alert } from '../components/Alert'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { Card, Field } from '../components/Card'
import { DataState } from '../components/DataState'
import { Table } from '../components/Table'
import { useApiMutation, useApiQuery } from '../api/useApi'
import { forecasts, registry, series as seriesApi } from '../api/endpoints'
import type { ForecastRunOut, ForecastValueOut, ModelEvaluationOut, ModelVersionOut, SeriesOut } from '../types/api'

function RequestForecastPanel({ modelVersions }: { modelVersions: ModelVersionOut[] }) {
  const [selected, setSelected] = useState(modelVersions[0]?.entity_id ?? '')
  const { run, loading, error, lastResult } = useApiMutation((u, candidate_code: string, track: string, model_version_id: string) => forecasts.request(u, { candidate_code, track, model_version_id }))

  const selectedVersion = modelVersions.find((version) => version.entity_id === selected)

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
              <option key={mv.entity_id} value={mv.entity_id}>
                {mv.display_name} · track {mv.track} · version {mv.entity_id.slice(0, 8)}
              </option>
            ))}
          </select>
        </div>
        <Button onClick={() => selectedVersion && run(selectedVersion.candidate_code, selectedVersion.track, selectedVersion.entity_id)} disabled={loading || !selectedVersion}>
          {loading ? 'Requesting…' : 'Request forecast'}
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

const CANDIDATE_ORDER = ['M-01', 'M-02', 'M-03', 'M-04']

function num(v: number | null | undefined, digits = 3): string {
  return v == null ? 'null' : v.toFixed(digits)
}

function latestValidRun(runs: ForecastRunOut[], mv: ModelVersionOut): ForecastRunOut | undefined {
  return runs
    .filter((r) => r.model_version_id === mv.entity_id && r.validity === 'valid')
    .sort((a, b) => b.origin_date.localeCompare(a.origin_date))[0]
}

function EvaluationTable({ versions, evaluations }: { versions: ModelVersionOut[]; evaluations: ModelEvaluationOut[] }) {
  const byId = new Map(versions.map((v) => [v.entity_id, v]))
  const rows = evaluations
    .filter((e) => byId.has(e.model_version_id))
    .sort(
      (a, b) =>
        b.split_name.localeCompare(a.split_name) ||
        b.cohort.localeCompare(a.cohort) ||
        CANDIDATE_ORDER.indexOf(byId.get(a.model_version_id)!.candidate_code) - CANDIDATE_ORDER.indexOf(byId.get(b.model_version_id)!.candidate_code),
    )
  return (
    <section aria-labelledby="eval-heading" className="flex flex-col gap-gutter-sm">
      <h2 id="eval-heading" className="font-headline text-headline-md text-on-surface">
        Measured accuracy (FR-013)
      </h2>
      <p className="font-body text-body-sm text-on-surface-variant max-w-prose">
        Scores from the latest training run, on the normalised sales scale. <strong>in_stock_days</strong> counts only days with no recorded
        stockout hour, the outcomes where observed sales equal demand. The selected candidate was fixed on calibration before final_test
        was scored. Pinball loss and 80% interval coverage exist only for candidates that produce a prediction range.
      </p>
      <Table columns={['Model', 'Split', 'Cohort', 'MAE', 'WAPE', 'Signed bias', 'Pinball', '80% coverage']}>
        {rows.map((e) => {
          const mv = byId.get(e.model_version_id)!
          const selected = mv.config['selected_on_calibration'] === true
          return (
            <tr key={e.entity_id}>
              <td className="px-gutter-md py-gutter-sm font-label text-label-lg">
                {mv.candidate_code} · {mv.track}
                {selected && <span className="ml-gutter-xs"><Badge variant="success">selected</Badge></span>}
              </td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{e.split_name}</td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{e.cohort}</td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{num(e.mae)}</td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{num(e.wape)}</td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{num(e.signed_bias)}</td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{num(e.pinball_loss)}</td>
              <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{e.coverage == null ? 'null' : `${(e.coverage * 100).toFixed(1)}%`}</td>
            </tr>
          )
        })}
      </Table>
    </section>
  )
}

function ForecastPreview({ trained, runs, series }: { trained: ModelVersionOut[]; runs: ForecastRunOut[]; series: SeriesOut }) {
  const pairs = trained
    .map((mv) => [mv, latestValidRun(runs, mv)] as const)
    .filter((p): p is readonly [ModelVersionOut, ForecastRunOut] => p[1] !== undefined)
  const values = useApiQuery(
    (u) => Promise.all(pairs.map(([mv, run]) => forecasts.values(u, run.entity_id, series.entity_id).then((vals) => ({ mv, run, vals })))),
    [series.entity_id, pairs.map(([, r]) => r.entity_id).join(',')],
  )
  if (pairs.length === 0) return null
  return (
    <section aria-labelledby="preview-heading" className="flex flex-col gap-gutter-sm">
      <h2 id="preview-heading" className="font-headline text-headline-md text-on-surface">
        Next 7 days for {series.encoded_store_ref} / {series.encoded_product_ref} (encoded)
      </h2>
      <p className="font-body text-body-sm text-on-surface-variant max-w-prose">
        Median forecast with its 10th–90th percentile range where the model produces one; normalised scale, not physical units. Origin{' '}
        {pairs[0][1].origin_date}: the first day after the imported data.
      </p>
      <DataState loading={values.loading} error={values.error} data={values.data}>
        {(results) => {
          const dates = Array.from(new Set(results.flatMap((r) => r.vals.map((v) => v.target_date)))).sort()
          const cell = (vals: ForecastValueOut[], d: string) => {
            const at = (q: number) => vals.find((v) => v.target_date === d && Math.abs(v.quantile - q) < 1e-9)?.value_normalised_scale
            const mid = at(0.5)
            if (mid == null) return 'null'
            const lo = at(0.1)
            const hi = at(0.9)
            return lo != null && hi != null ? `${mid.toFixed(2)} (${lo.toFixed(2)}–${hi.toFixed(2)})` : mid.toFixed(2)
          }
          return (
            <Table columns={['Date', ...results.map((r) => r.mv.candidate_code)]}>
              {dates.map((d) => (
                <tr key={d}>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{d}</td>
                  {results.map((r) => (
                    <td key={r.mv.entity_id} className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">
                      {cell(r.vals, d)}
                    </td>
                  ))}
                </tr>
              ))}
            </Table>
          )
        }}
      </DataState>
    </section>
  )
}

export function Screen04Forecasts() {
  const modelVersions = useApiQuery(registry.list)
  const evaluations = useApiQuery(registry.evaluations)
  const allSeries = useApiQuery(seriesApi.list)
  const forecastRuns = useApiQuery(forecasts.list)

  const versions = modelVersions.data ?? []
  const trained = versions
    .filter((v) => v.eligibility_status === 'eligible')
    .sort((a, b) => CANDIDATE_ORDER.indexOf(a.candidate_code) - CANDIDATE_ORDER.indexOf(b.candidate_code))
  const hasRange = trained.some((v) => v.candidate_code === 'M-03' || v.candidate_code === 'M-04')
  const runs = forecastRuns.data ?? []
  // Trained series all end the day before the forecast origin; preview the first of them.
  const origin = trained.map((mv) => latestValidRun(runs, mv)).find((r) => r !== undefined)?.origin_date
  const dayBefore = origin ? new Date(Date.parse(`${origin}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10) : undefined
  const previewSeries = dayBefore ? allSeries.data?.find((s) => s.last_observed_date === dayBefore) : undefined
  const rangeSeries = previewSeries ?? allSeries.data?.[0]
  const untrainedA = versions.find((v) => v.track === 'A' && v.eligibility_status !== 'eligible')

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
          {!modelVersions.loading &&
            (trained.length > 0 ? (
              <Badge variant="success">{`validity: valid (${trained.length} of ${versions.length} versions trained)`}</Badge>
            ) : (
              <Badge variant="error">validity: blocked (no trained model)</Badge>
            ))}
        </div>
        <dl className="grid grid-cols-2 md:grid-cols-4 gap-gutter-md text-body-sm border-t border-outline-variant pt-gutter-md">
          <Field label="Source dataset" value="FreshRetailNet-50K (c374e859)" tone="muted" />
          <Field label="Series on file" value={allSeries.data ? allSeries.data.length.toLocaleString() : 'n/a'} />
          <Field label="Observed range" value={rangeSeries ? `${rangeSeries.first_observed_date} to ${rangeSeries.last_observed_date}` : 'n/a'} />
          <Field label="Measurement scale" value="normalised_sales" tone="muted" />
          <Field label="Horizon" value="7 days (EXP-001)" />
          <Field
            label="Prediction interval"
            value={hasRange ? '10th–90th percentile (coverage measured below)' : 'unavailable (no trained range model)'}
            tone={hasRange ? 'normal' : 'muted'}
          />
        </dl>
      </section>

      {!modelVersions.loading &&
        (trained.length > 0 ? (
          <Alert variant="success" title={`${trained.length} model version${trained.length === 1 ? '' : 's'} trained on the imported data`} icon="model_training">
            Each one passed the reload check: its saved artefact was reloaded and reproduced its final-test predictions exactly before it
            was marked eligible.
            {untrainedA && (
              <>
                {' '}
                Track A is not trained: {untrainedA.ineligibility_reason}
              </>
            )}
          </Alert>
        ) : (
          <Alert variant="error" title="No trained model — forecast values are null" icon="model_training">
            Every candidate is currently untrained (see each one's real reason in the table below). No placeholder, zero, mean, or fabricated
            prediction interval is displayed. <strong>Who can correct this:</strong> Data Operator imports enough history (77+ contiguous days
            per series, <code>scripts/run_import.py bulk</code>); Data Scientist then runs <code>scripts/run_training.py</code>.
          </Alert>
        ))}

      <DataState loading={modelVersions.loading} error={modelVersions.error} data={modelVersions.data}>
        {(versionList) => (
          <>
            {versionList.length > 0 && <RequestForecastPanel modelVersions={versionList} />}

            <section aria-labelledby="baseline-heading" className="flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <h2 id="baseline-heading" className="font-headline text-headline-md text-on-surface">
                  Models and their status (FR-013)
                </h2>
                <span className="font-mono text-mono-sm text-on-surface-variant">All 4 candidates × 2 tracks (S = observed, A = availability-adjusted)</span>
              </div>
              <Table columns={['Model / Baseline', 'Track', 'Eligibility', 'Reason', 'Artefact']}>
                {versionList.map((mv) => (
                  <tr key={mv.entity_id}>
                    <td className="px-gutter-md py-gutter-sm font-label text-label-lg">{mv.display_name}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{mv.track}</td>
                    <td className="px-gutter-md py-gutter-sm">
                      <span className={`font-mono text-mono-sm px-gutter-xs py-gutter-xs rounded-sm ${mv.eligibility_status === 'eligible' ? 'bg-secondary-container text-on-secondary-container' : 'bg-surface-container'}`}>
                        {mv.eligibility_status}
                      </span>
                    </td>
                    <td className="px-gutter-md py-gutter-sm text-on-surface-variant max-w-md">{mv.ineligibility_reason ?? '—'}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-on-surface-variant break-all">{mv.artefact_uri ?? 'null (unexecuted)'}</td>
                  </tr>
                ))}
              </Table>
            </section>
          </>
        )}
      </DataState>

      {trained.length > 0 && (
        <DataState loading={evaluations.loading} error={evaluations.error} data={evaluations.data}>
          {(evals) => (evals.length > 0 ? <EvaluationTable versions={versions} evaluations={evals} /> : null)}
        </DataState>
      )}

      {previewSeries && <ForecastPreview trained={trained} runs={runs} series={previewSeries} />}

      <DataState loading={forecastRuns.loading} error={forecastRuns.error} data={forecastRuns.data}>
        {(runList) =>
          runList.length > 0 ? (
            <section className="flex flex-col gap-gutter-sm">
              <h2 className="font-headline text-headline-md text-on-surface">Forecast run history</h2>
              <Table columns={['Origin date', 'Horizon', 'Validity', 'Block reason', 'Requested at']}>
                {runList.map((r) => (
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
