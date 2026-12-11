// Thin fetch wrapper over the real FastAPI backend (backend/app/main.py, mounted at
// /api). No mocking layer and no fixture data here -- every call this module makes
// reaches the actual running backend; a screen that has nothing to show renders the
// real response (including a real HTTP error), never an invented placeholder.
import type { ErrorDetail } from '../types/api'

const BASE = '/api'

export class ApiError extends Error {
  status: number
  body: unknown

  constructor(status: number, body: unknown) {
    const detail = extractDetailText(body)
    super(detail ?? `Request failed with status ${status}`)
    this.status = status
    this.body = body
  }
}

function extractDetailText(body: unknown): string | null {
  if (body && typeof body === 'object') {
    const b = body as ErrorDetail
    if (typeof b.detail === 'string') return b.detail
    if (b.detail && typeof b.detail === 'object') {
      const nested = b.detail as ErrorDetail
      if (typeof nested.detail === 'string') return nested.detail
    }
  }
  return null
}

async function request<T>(method: string, path: string, demoUser: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      'X-Demo-User': demoUser,
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  const text = await res.text()
  const parsed = text ? safeJsonParse(text) : null

  if (!res.ok) {
    throw new ApiError(res.status, parsed ?? text)
  }
  return parsed as T
}

function safeJsonParse(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

// A small per-identity client so every screen calls `api(identity).xyz()` rather than
// threading the demo-user header through every call site by hand.
export function api(demoUser: string) {
  return {
    get: <T>(path: string) => request<T>('GET', path, demoUser),
    post: <T>(path: string, body?: unknown) => request<T>('POST', path, demoUser, body ?? {}),
  }
}
