// This build's authentication is deliberately a local-dev stand-in: Step 5 leaves the
// OIDC identity provider unselected (ADR open), so the backend resolves requests from an
// X-Demo-User header against real user_account/role_grant rows seeded by
// scripts/seed_dev_identity.py (see backend/app/core/security.py's module docstring).
// This context holds which of the five REAL seeded demo identities the browser is acting
// as, and is the one and only source of that header -- never hardcode a role elsewhere.
import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'

export interface DemoIdentity {
  externalSubject: string
  displayName: string
  roleHint: string // not authoritative -- the backend's role_grant row is; this is only for labelling the switcher
}

// Mirrors scripts/seed_dev_identity.py's DEV_USERS exactly (5 real seeded rows).
export const DEMO_IDENTITIES: DemoIdentity[] = [
  { externalSubject: 'buyer@freshflow.local', displayName: 'Demo Buyer', roleHint: 'Buyer / Reviewer' },
  { externalSubject: 'manager@freshflow.local', displayName: 'Demo Manager', roleHint: 'Manager' },
  { externalSubject: 'datascientist@freshflow.local', displayName: 'Demo Data Scientist', roleHint: 'Data Operator / Scientist' },
  { externalSubject: 'admin@freshflow.local', displayName: 'Demo Admin', roleHint: 'Workspace Administrator' },
  { externalSubject: 'receiving@freshflow.local', displayName: 'Demo Receiving Clerk', roleHint: 'Receiving / Stock Staff' },
]

const STORAGE_KEY = 'freshflow.demo-identity'

interface IdentityContextValue {
  identity: DemoIdentity
  setIdentity: (subject: string) => void
}

const IdentityContext = createContext<IdentityContextValue | null>(null)

function loadInitial(): DemoIdentity {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    const found = DEMO_IDENTITIES.find((d) => d.externalSubject === saved)
    if (found) return found
  } catch {
    // localStorage can throw (private browsing, blocked storage) -- fall through to default
  }
  return DEMO_IDENTITIES[2] // Data Scientist: most routes are readable from this role
}

export function IdentityProvider({ children }: { children: ReactNode }) {
  const [identity, setIdentityState] = useState<DemoIdentity>(loadInitial)

  const setIdentity = (subject: string) => {
    const found = DEMO_IDENTITIES.find((d) => d.externalSubject === subject)
    if (!found) return
    setIdentityState(found)
    try {
      window.localStorage.setItem(STORAGE_KEY, subject)
    } catch {
      // per-viewer convenience only; losing it just means the switcher resets on reload
    }
  }

  const value = useMemo(() => ({ identity, setIdentity }), [identity])
  return <IdentityContext.Provider value={value}>{children}</IdentityContext.Provider>
}

export function useIdentity(): IdentityContextValue {
  const ctx = useContext(IdentityContext)
  if (!ctx) throw new Error('useIdentity must be used within an IdentityProvider')
  return ctx
}
