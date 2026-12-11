// Mirrors the real Stitch mockups' two-level nav exactly (primary phase stepper +
// secondary per-phase tab bar) -- see
// figma designs/stitch_retail_purchasing_decision_platform/0N_*/code.html's two <nav>
// elements for the source of truth this was transcribed from.
export interface ScreenNavEntry {
  path: string
  label: string
  /** Footer citation line, transcribed verbatim from each mockup's own <footer> (right-hand
   * span): "Screen NN · journey stage(s) · FR references". */
  citation: string
}

export interface Phase {
  key: string
  stepperLabel: string
  anchorPath: string // where the primary stepper link for this phase goes
  screens: ScreenNavEntry[]
}

export const PHASES: Phase[] = [
  {
    key: 'A',
    stepperLabel: 'A · Data & Sources',
    anchorPath: '/onboarding',
    screens: [
      { path: '/onboarding', label: '01 Onboarding & Source Selection', citation: 'Screen 01 · A-01 / R-01 · FR-001, FR-014, FR-023' },
      { path: '/import-mapping', label: '02 Import Mapping & Quality Review', citation: 'Screen 02 · A-02, A-03, A-04 · FR-002 to FR-006' },
    ],
  },
  {
    key: 'R/B',
    stepperLabel: 'R/B · Forecast & History',
    anchorPath: '/series-exploration',
    screens: [
      { path: '/series-exploration', label: '03 Source-Series Exploration', citation: 'Screen 03 · R-01 · FR-009, US-013' },
      { path: '/forecasts', label: '04 Forecast History & Baseline', citation: 'Screen 04 · R-02–R-04 / B-02 · FR-010–FR-013' },
    ],
  },
  {
    key: 'B',
    stepperLabel: 'B · Replenishment Review',
    anchorPath: '/recommendations',
    screens: [
      { path: '/stock-freshness', label: '05 Stock & Freshness', citation: 'Screen 05 · A-05 · FR-007, FR-019, US-010–012' },
      { path: '/supplier-constraints', label: '06 Supplier Constraints', citation: 'Screen 06 · B-01, B-04 · FR-008, US-009, US-022' },
      { path: '/recommendations', label: '07 Recommendation Review', citation: 'Screen 07 · B-03, B-04, B-05 · FR-015–FR-017' },
      { path: '/approval-export', label: '08 Approval & Order Export', citation: 'Screen 08 · B-06, B-07, B-08 · FR-016, FR-018, FR-019' },
    ],
  },
  {
    key: 'C',
    stepperLabel: 'C · Receiving & Waste',
    anchorPath: '/receiving-waste',
    screens: [{ path: '/receiving-waste', label: '09 Receiving & Waste Capture', citation: 'Screen 09 · C-01–C-04 · FR-020, FR-021, US-027–029' }],
  },
  {
    key: 'D',
    stepperLabel: 'D · Outcomes & Governance',
    anchorPath: '/governance',
    screens: [{ path: '/governance', label: '10 Outcome Monitoring & Governance', citation: 'Screen 10 · D-01–D-04 · FR-022–FR-024' }],
  },
]

export function findPhaseForPath(pathname: string): Phase | undefined {
  return PHASES.find((p) => p.screens.some((s) => s.path === pathname))
}

export function findScreenForPath(pathname: string): ScreenNavEntry | undefined {
  for (const phase of PHASES) {
    const found = phase.screens.find((s) => s.path === pathname)
    if (found) return found
  }
  return undefined
}
