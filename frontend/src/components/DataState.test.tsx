// DataState is where every screen's "is this a real zero, or is nothing connected"
// decision actually lives (see its own comment in DataState.tsx). These tests exist
// because that distinction is exactly what Task #13/#18 ask this suite to prove: a
// screen must never render an absent/blocked value as a fabricated zero, and must never
// render a real, legitimate zero as if it were absent.
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { DataState } from './DataState'
import { ApiError } from '../api/client'

describe('DataState: loading / error / absent / real-data states stay visibly distinct', () => {
  it('shows the real loading state while a request is in flight and nothing has arrived yet', () => {
    render(
      <DataState loading={true} error={null} data={null}>
        {() => <div>should not render yet</div>}
      </DataState>,
    )
    expect(screen.getByRole('status')).toHaveTextContent(/loading real data from the backend/i)
    expect(screen.queryByText('should not render yet')).not.toBeInTheDocument()
  })

  it('surfaces the real backend error message and status, never a swallowed generic one', () => {
    const err = new ApiError(409, {
      detail: { error: 'r1_blocked', detail: 'r1_blocked: no retailer has been recruited', evidence_id: 'EVD-002' },
    })
    render(
      <DataState loading={false} error={err} data={null}>
        {() => <div>should not render</div>}
      </DataState>,
    )
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('r1_blocked: no retailer has been recruited')
    expect(alert).toHaveTextContent('HTTP 409')
    expect(screen.queryByText('should not render')).not.toBeInTheDocument()
  })

  it('renders nothing for a genuinely absent value -- never a fabricated placeholder', () => {
    const { container } = render(
      <DataState loading={false} error={null} data={null}>
        {() => <div>should not render</div>}
      </DataState>,
    )
    expect(container).toBeEmptyDOMElement()
  })

  it('renders a real zero count through to the screen -- 0 is real data, not an absent value', () => {
    render(
      <DataState loading={false} error={null} data={0}>
        {(count) => <div>stores provisioned: {count}</div>}
      </DataState>,
    )
    expect(screen.getByText('stores provisioned: 0')).toBeInTheDocument()
  })

  it('renders a real empty list through to the screen -- [] is real data, not an absent value', () => {
    render(
      <DataState loading={false} error={null} data={[] as number[]}>
        {(items) => <div>item count: {items.length}</div>}
      </DataState>,
    )
    expect(screen.getByText('item count: 0')).toBeInTheDocument()
  })

  it('keeps showing stale real data while a background reload is in flight, rather than flashing back to loading', () => {
    render(
      <DataState loading={true} error={null} data={42}>
        {(n) => <div>value: {n}</div>}
      </DataState>,
    )
    expect(screen.getByText('value: 42')).toBeInTheDocument()
    expect(screen.queryByText(/loading real data from the backend/i)).not.toBeInTheDocument()
  })
})
