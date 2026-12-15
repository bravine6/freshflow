import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { Icon } from './Icon'
import { DEMO_IDENTITIES, STAGING_AUTH, useIdentity } from '../api/identity'
import { PHASES, findPhaseForPath, findScreenForPath } from './navConfig'
import { platform } from '../api/endpoints'
import type { ReleaseStatusOut } from '../types/api'

function IdentitySwitcher() {
  const { identity, setIdentity } = useIdentity()
  if (STAGING_AUTH) return <span>Signed in as: {identity.displayName} ({identity.roleHint})</span>
  return (
    <div className="flex items-center gap-gutter-xs">
      <span className="font-label text-label-sm text-on-surface-variant">Acting as:</span>
      <select
        aria-label="Demo identity (local-dev stand-in for OIDC; see backend/app/core/security.py)"
        value={identity.externalSubject}
        onChange={(e) => setIdentity(e.target.value)}
        className="rounded border border-outline-variant bg-surface-container-lowest text-primary font-label text-label-sm py-gutter-xs px-gutter-sm"
      >
        {DEMO_IDENTITIES.map((d) => (
          <option key={d.externalSubject} value={d.externalSubject}>
            {d.displayName} ({d.roleHint})
          </option>
        ))}
      </select>
    </div>
  )
}

function ReleaseBadge() {
  const { identity } = useIdentity()
  const [status, setStatus] = useState<ReleaseStatusOut | null>(null)
  useEffect(() => {
    let cancelled = false
    platform
      .releaseStatus(identity.externalSubject)
      .then((s) => {
        if (!cancelled) setStatus(s)
      })
      .catch(() => undefined) // the header must never crash the whole shell over this
    return () => {
      cancelled = true
    }
  }, [identity.externalSubject])

  return (
    <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm bg-secondary-container text-on-secondary-container border border-secondary">
      <Icon name="verified" className="text-label-sm" />
      <span className="font-label text-label-sm">{status ? `${status.release_mode}: Public-Data Research` : 'R0: Public-Data Research'}</span>
    </span>
  )
}

export function AppShell() {
  const location = useLocation()
  const activePhase = findPhaseForPath(location.pathname)
  const activeScreen = findScreenForPath(location.pathname)

  return (
    <div className="bg-surface text-on-surface font-body min-h-screen flex flex-col">
      <header className="bg-surface-container-lowest border-b border-outline-variant sticky top-0 z-20">
        <div className="max-w-[1280px] mx-auto px-page-margin py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
          <div className="flex items-center gap-gutter-md">
            <div className="flex items-center gap-gutter-sm">
              <Icon name="inventory_2" className="text-primary text-headline-md" />
              <span className="font-headline text-headline-md text-on-surface">Fresh-Food Replenishment</span>
            </div>
            <ReleaseBadge />
          </div>
          <div className="flex flex-wrap items-center gap-gutter-md text-body-sm text-on-surface-variant">
            <div className="flex items-center gap-gutter-xs">
              <span className="font-label text-label-sm">Source:</span>
              <span className="font-mono text-mono-sm text-on-surface">FreshRetailNet-50K (c374e859)</span>
            </div>
            <IdentitySwitcher />
          </div>
        </div>

        <nav aria-label="Primary journey phases" className="border-t border-outline-variant bg-surface-container-low">
          <div className="max-w-[1280px] mx-auto px-page-margin flex items-center gap-gutter-xs overflow-x-auto py-gutter-xs">
            {PHASES.map((phase) => (
              <NavLink
                key={phase.key}
                to={phase.anchorPath}
                className={() =>
                  `px-gutter-md py-gutter-sm rounded font-label text-label-sm whitespace-nowrap ${
                    activePhase?.key === phase.key ? 'bg-primary text-on-primary' : 'text-on-surface-variant hover:bg-surface-container'
                  }`
                }
              >
                {phase.stepperLabel}
              </NavLink>
            ))}
          </div>
        </nav>

        {activePhase && (
          <nav aria-label={`Phase ${activePhase.key} views`} className="border-t border-outline-variant bg-surface-container-lowest">
            <div className="max-w-[1280px] mx-auto px-page-margin flex items-center gap-gutter-md overflow-x-auto">
              {activePhase.screens.map((screen) => (
                <NavLink
                  key={screen.path}
                  to={screen.path}
                  className={() =>
                    `py-gutter-sm border-b-2 font-label text-label-lg whitespace-nowrap ${
                      screen.path === location.pathname ? 'border-primary text-primary' : 'border-transparent text-on-surface-variant hover:text-on-surface'
                    }`
                  }
                >
                  {screen.label}
                </NavLink>
              ))}
            </div>
          </nav>
        )}
      </header>

      <main className="flex-1 max-w-[1280px] w-full mx-auto px-page-margin py-gutter-xl flex flex-col gap-gutter-lg">
        <Outlet />
      </main>

      <footer className="border-t border-outline-variant bg-surface-container-low py-gutter-md">
        <div className="max-w-[1280px] mx-auto px-page-margin flex flex-wrap items-center justify-between gap-gutter-sm text-body-sm text-on-surface-variant">
          <span>CC BY 4.0 Dingdong-Inc/FreshRetailNet-50K · No invented business records</span>
          {activeScreen && <span className="font-mono text-mono-sm">{activeScreen.citation}</span>}
        </div>
      </footer>
    </div>
  )
}
