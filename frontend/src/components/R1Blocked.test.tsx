// R1BlockedNotice is the component shared by screens 05/06/08/09 that must keep two real,
// separate facts visibly distinct rather than blurring them into one message: (1) R1 is
// structurally blocked platform-wide (EVD-002, from the real /platform/release-status
// response), shown with its real, individually-recomputed per-precondition readiness
// breakdown (not a single opaque "blocked" flag), and (2) this particular screen's own
// remaining caveat (the optional `note` prop), kept visually distinct from the
// platform-wide block above it rather than merged into one message.
import { describe, expect, it, vi, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { R1BlockedNotice } from './R1Blocked'
import { IdentityProvider } from '../api/identity'
import type { ReadinessCheckOut, ReleaseStatusOut } from '../types/api'

// Mirrors the real shape returned by backend/app/core/release.py::compute_r1_readiness
// for the deployment's actual current state: no retailer recruited, and all three
// table-backed preconditions genuinely at zero rows (not fabricated non-zero numbers).
const REAL_READINESS: ReadinessCheckOut[] = [
  {
    key: 'retailer_recruited',
    label: 'Retailer recruited',
    met: false,
    real_count: null,
    owner: 'Business development / retailer onboarding (outside this deployment\'s scope)',
    note: "EVD-002: 'Confirmed: No retailer currently participating'. Nothing below this line can become real until this is true.",
  },
  {
    key: 'store_provisioned',
    label: 'Store provisioned',
    met: false,
    real_count: 0,
    owner: 'Retailer data owner',
    note: 'real COUNT(*) FROM store for this organisation: 0.',
  },
  {
    key: 'supplier_terms_agreed',
    label: 'Supplier terms agreed',
    met: false,
    real_count: 0,
    owner: 'Buyer / supplier relationship owner',
    note: 'real COUNT(*) FROM supplier_product_term for this organisation: 0.',
  },
  {
    key: 'stock_reconciled',
    label: 'Stock reconciled at least once',
    met: false,
    real_count: 0,
    owner: 'Receiving / stock staff',
    note: "real COUNT(*) FROM stock_reconciliation WHERE status='reconciled' for this organisation: 0.",
  },
]

const REAL_RELEASE_STATUS: ReleaseStatusOut = {
  release_mode: 'R0',
  r1_blocked: true,
  r1_blocked_reason:
    "r1_blocked: no retailer has been recruited for this deployment (EVD-002: 'Confirmed: No retailer " +
    "currently participating').",
  evidence_id: 'EVD-002',
  stores_provisioned: 0,
  readiness: REAL_READINESS,
}

function stubReleaseStatus(body: ReleaseStatusOut) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () => JSON.stringify(body),
    }),
  )
}

describe('R1BlockedNotice: the platform-wide block, its real readiness breakdown, and a screen note stay distinct', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders the real R1-blocked reason and evidence id, plus a readiness row for every real precondition', async () => {
    stubReleaseStatus(REAL_RELEASE_STATUS)
    render(
      <IdentityProvider>
        <R1BlockedNotice title="Blocked — No authorised stock count or batch freshness data connected" />
      </IdentityProvider>,
    )

    const r1Alert = await screen.findByText(/no retailer has been recruited/i)
    expect(r1Alert.closest('[role="alert"]')).toHaveTextContent('EVD-002')

    // One row per real precondition, each showing its own label -- not one merged banner.
    expect(screen.getByText('Retailer recruited')).toBeInTheDocument()
    expect(screen.getByText('Store provisioned')).toBeInTheDocument()
    expect(screen.getByText('Supplier terms agreed')).toBeInTheDocument()
    expect(screen.getByText('Stock reconciled at least once')).toBeInTheDocument()

    // No `note` prop was passed, so there is nothing to render as a second alert.
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('renders this screen\'s own note as a second, visually distinct alert when provided', async () => {
    stubReleaseStatus(REAL_RELEASE_STATUS)
    render(
      <IdentityProvider>
        <R1BlockedNotice
          title="Blocked — No authorised stock count or batch freshness data connected"
          note="GET /stock-lots below is a real, live route over the real stock_lot table -- not a stub. There is simply no row to return yet."
        />
      </IdentityProvider>,
    )

    const r1Alert = await screen.findByText(/no retailer has been recruited/i)
    const noteAlert = screen.getByText(/real, live route over the real stock_lot table/i)

    expect(r1Alert.closest('[role="alert"]')).not.toBe(noteAlert.closest('[role="alert"]'))
    expect(noteAlert.closest('[role="alert"]')).toHaveTextContent('This screen, specifically')
    expect(screen.getAllByRole('alert')).toHaveLength(2)
  })

  it("shows each check's real_count, including the null-vs-zero distinction, and flips met/unmet from real data rather than a hardcoded verdict", async () => {
    // A hypothetical later state where a store has genuinely been provisioned (real_count
    // 1, met true) while the other table-backed checks are still a genuine zero, and the
    // business-development fact (no table to count) still reports real_count=null.
    stubReleaseStatus({
      ...REAL_RELEASE_STATUS,
      readiness: REAL_READINESS.map((check) => (check.key === 'store_provisioned' ? { ...check, met: true, real_count: 1 } : check)),
    })
    render(
      <IdentityProvider>
        <R1BlockedNotice title="Blocked" />
      </IdentityProvider>,
    )

    await screen.findByText('Store provisioned')
    expect(screen.getByText('n/a')).toBeInTheDocument() // retailer_recruited: no backing table, never shown as a 0
    expect(screen.getByText('met')).toBeInTheDocument() // the one real, now-positive count
    expect(screen.getAllByText('unmet')).toHaveLength(3) // the three still-genuinely-zero preconditions
  })

  it('surfaces a real backend failure for the release-status call itself, rather than silently showing nothing', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, status: 500, text: async () => JSON.stringify({ detail: 'boom' }) }),
    )
    render(
      <IdentityProvider>
        <R1BlockedNotice title="Blocked" note="some note" />
      </IdentityProvider>,
    )
    expect(await screen.findByText('boom')).toBeInTheDocument()
  })
})
