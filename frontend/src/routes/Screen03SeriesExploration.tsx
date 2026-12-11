import { useState } from 'react'
import { DataState } from '../components/DataState'
import { Table } from '../components/Table'
import { useApiQuery } from '../api/useApi'
import { series as seriesApi } from '../api/endpoints'
import type { SalesObservationOut, SeriesOut } from '../types/api'

const DAY_MS = 24 * 60 * 60 * 1000

function ObservationChart({ observations }: { observations: SalesObservationOut[] }) {
  if (observations.length === 0) return null
  const sorted = [...observations].sort((a, b) => new Date(a.event_date).getTime() - new Date(b.event_date).getTime())
  const maxValue = Math.max(...sorted.map((o) => o.sale_amount_source_scale), 0.01)
  const barWidth = 56
  const gapWidth = 110
  const plotHeight = 130
  const plotTop = 30
  const plotBottom = plotTop + plotHeight

  let x = 70
  const bars: { x: number; obs: SalesObservationOut }[] = []
  const gaps: { x: number; afterDays: number }[] = []
  sorted.forEach((obs, i) => {
    if (i > 0) {
      const prevDate = new Date(sorted[i - 1].event_date).getTime()
      const curDate = new Date(obs.event_date).getTime()
      const dayGap = Math.round((curDate - prevDate) / DAY_MS)
      x += 54
      if (dayGap > 1) {
        gaps.push({ x, afterDays: dayGap - 1 })
        x += gapWidth
      }
    }
    bars.push({ x, obs })
    x += barWidth
  })
  const viewWidth = x + 60

  return (
    <figure className="w-full overflow-x-auto">
      <svg viewBox={`0 0 ${viewWidth} 220`} role="img" aria-label={`Bar chart of ${sorted.length} real observations`} className="w-full h-auto" style={{ maxWidth: `${viewWidth}px` }}>
        <line x1="60" y1={plotTop} x2={viewWidth - 40} y2={plotTop} stroke="#D6CEC4" strokeDasharray="4 4" />
        <line x1="60" y1={plotBottom} x2={viewWidth - 40} y2={plotBottom} stroke="#78696B" strokeWidth={1.5} />
        <text x="52" y={plotTop + 4} textAnchor="end" fontFamily="Source Code Pro, monospace" fontSize="12" fill="#574144">
          {maxValue.toFixed(2)}
        </text>
        <text x="52" y={plotBottom + 4} textAnchor="end" fontFamily="Source Code Pro, monospace" fontSize="12" fill="#574144">
          0.00
        </text>
        {gaps.map((g, i) => (
          <g key={i}>
            <rect x={g.x - 55} y={plotTop + 15} width={gapWidth - 20} height={plotHeight - 30} rx="4" fill="#F5F2EC" stroke="#D6CEC4" strokeDasharray="3 3" />
            <text x={g.x - 55 + (gapWidth - 20) / 2} y={plotTop + 60} textAnchor="middle" fontFamily="Source Sans 3, sans-serif" fontSize="11" fill="#574144">
              {g.afterDays} day{g.afterDays === 1 ? '' : 's'}
            </text>
            <text x={g.x - 55 + (gapWidth - 20) / 2} y={plotTop + 76} textAnchor="middle" fontFamily="Source Sans 3, sans-serif" fontSize="11" fill="#574144">
              not in extract
            </text>
          </g>
        ))}
        {bars.map(({ x: bx, obs }) => {
          const h = Math.max((obs.sale_amount_source_scale / maxValue) * (plotHeight - 10), 2)
          const censored = obs.hour_index !== null
          return (
            <g key={obs.entity_id}>
              <rect x={bx} y={plotBottom - h} width={barWidth} height={h} rx="4" fill={censored ? '#92400E' : '#640023'} />
              <text x={bx + barWidth / 2} y={plotBottom - h - 8} textAnchor="middle" fontFamily="Source Code Pro, monospace" fontSize="12" fill="#24181A">
                {obs.sale_amount_source_scale}
              </text>
              <text x={bx + barWidth / 2} y={plotBottom + 20} textAnchor="middle" fontFamily="Source Code Pro, monospace" fontSize="11" fill="#24181A">
                {obs.event_date}
              </text>
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

function SeriesPanel({ allSeries }: { allSeries: SeriesOut[] }) {
  const [selectedId, setSelectedId] = useState(allSeries[0]?.entity_id ?? '')
  const selected = allSeries.find((s) => s.entity_id === selectedId)
  const obsQuery = useApiQuery((u) => seriesApi.observations(u, selectedId), [selectedId])

  if (allSeries.length === 0) {
    return (
      <div className="bg-surface-container-low border border-outline-variant rounded-md p-gutter-xl flex flex-col items-start gap-gutter-sm">
        <h2 className="font-headline text-headline-md text-on-surface">No observations in selected scope</h2>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          No series are on file yet. Run an import from the Import Mapping screen first. Missing periods are never filled with zero sales.
        </p>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-gutter-lg">
      <form className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-md grid grid-cols-1 md:grid-cols-4 gap-gutter-md items-end">
        <div className="flex flex-col gap-gutter-xs">
          <label htmlFor="series-id" className="font-label text-label-sm text-on-surface">
            Encoded Store / Product ID
          </label>
          <select
            id="series-id"
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="rounded border border-outline-variant bg-surface text-on-surface font-mono text-mono-sm py-gutter-xs px-gutter-sm"
          >
            {allSeries.map((s) => (
              <option key={s.entity_id} value={s.entity_id}>
                store_id: {s.encoded_store_ref} / product_id: {s.encoded_product_ref}
              </option>
            ))}
          </select>
        </div>
        {selected && (
          <>
            <div className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-on-surface-variant">First observed date</span>
              <span className="font-mono text-mono-sm tabular-nums py-gutter-xs">{selected.first_observed_date}</span>
            </div>
            <div className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-on-surface-variant">Last observed date</span>
              <span className="font-mono text-mono-sm tabular-nums py-gutter-xs">{selected.last_observed_date}</span>
            </div>
          </>
        )}
        <div className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-sm text-on-surface-variant">Measurement scale</span>
          <span className="font-mono text-mono-sm text-on-surface py-gutter-xs">normalised_sales (not physical units)</span>
        </div>
      </form>

      <DataState loading={obsQuery.loading} error={obsQuery.error} data={obsQuery.data}>
        {(observations) => (
          <>
            <section aria-labelledby="chart-heading" className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <div>
                  <h2 id="chart-heading" className="font-headline text-headline-md text-on-surface">
                    Documented observation points
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Plotting {observations.length} real extract row{observations.length === 1 ? '' : 's'} (unloaded intermediate days shown as
                    explicit unplotted gap, never interpolated).
                  </p>
                </div>
                <span className="font-mono text-mono-sm text-on-surface-variant">Scale: normalised_sales</span>
              </div>
              <ObservationChart observations={observations} />
            </section>

            <Table columns={['Source row', 'Observation date', 'sale_amount (normalised)', 'Grain / hour', 'Unit label']}>
              {observations.map((o) => (
                <tr key={o.entity_id}>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">{o.source_row_locator}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm tabular-nums">{o.event_date}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-right tabular-nums">{o.sale_amount_source_scale}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm">
                    {o.grain}
                    {o.hour_index !== null ? ` [hour ${o.hour_index}]` : ''}
                  </td>
                  <td className="px-gutter-md py-gutter-sm text-on-surface-variant">{o.unit_label}</td>
                </tr>
              ))}
            </Table>
          </>
        )}
      </DataState>
    </div>
  )
}

export function Screen03SeriesExploration() {
  const allSeries = useApiQuery(seriesApi.list)

  return (
    <>
      <div className="flex flex-col gap-gutter-xs">
        <h1 className="font-headline text-headline-lg text-on-surface">Source-series exploration</h1>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          Inspect documented public observations by encoded identifier and actual source date. Encoded IDs are never renamed to guessed food
          products, and missing periods remain visible gaps.
        </p>
      </div>

      <DataState loading={allSeries.loading} error={allSeries.error} data={allSeries.data}>
        {(data) => <SeriesPanel allSeries={data} />}
      </DataState>
    </>
  )
}
