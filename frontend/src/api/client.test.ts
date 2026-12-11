// Smoke tests for the one place that turns a real backend HTTP response into what a
// screen renders. The case that matters most here is the real FastAPI 409 shape the
// recommendations/exports/platform routers actually send
// (backend/app/api/routers/recommendations.py, exports.py, backend/app/core/release.py):
//   HTTPException(status_code=409, detail={"error": "r1_blocked", "detail": R1_BLOCKED_REASON, "evidence_id": "EVD-002"})
// which FastAPI wraps on the wire as {"detail": {"error": ..., "detail": ..., "evidence_id": ...}}.
// `ApiError` must surface the REAL inner reason text to the screen, never swallow it into
// a generic "Request failed" message -- that generic fallback is reserved for responses
// that genuinely carry no usable detail at all.
import { describe, expect, it, vi, afterEach } from 'vitest'
import { api, ApiError } from './client'

const R1_BLOCKED_REASON =
  "r1_blocked: no retailer has been recruited for this deployment (EVD-002: 'Confirmed: No retailer " +
  "currently participating'). R1 operational purchasing -- recommendations, override, approval and " +
  'export -- requires a recruited retailer with a provisioned store, supplier terms and reconciled ' +
  'stock, none of which exist yet. This deployment can only serve R0: public-data (FreshRetailNet-50K) ' +
  'research forecast review.'

function stubFetchOnce(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    text: async () => (body === undefined ? '' : JSON.stringify(body)),
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('api client against real backend response shapes', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('returns parsed JSON on a real 200', async () => {
    stubFetchOnce(200, { release_mode: 'R0', r1_blocked: true, stores_provisioned: 0 })
    const result = await api('datascientist@freshflow.local').get<{ stores_provisioned: number }>(
      '/platform/release-status',
    )
    expect(result.stores_provisioned).toBe(0)
  })

  it('surfaces the real nested reason text on the real r1_blocked 409 shape, not a generic message', async () => {
    stubFetchOnce(409, {
      detail: { error: 'r1_blocked', detail: R1_BLOCKED_REASON, evidence_id: 'EVD-002' },
    })
    await expect(api('buyer@freshflow.local').post('/recommendations')).rejects.toMatchObject({
      message: R1_BLOCKED_REASON,
      status: 409,
    })
  })

  it('surfaces a plain string detail (e.g. a real 401) verbatim', async () => {
    stubFetchOnce(401, { detail: 'Not authenticated' })
    await expect(api('unknown@example.com').get('/series')).rejects.toMatchObject({
      message: 'Not authenticated',
      status: 401,
    })
  })

  it('falls back to a generic message only when the body truly carries no usable detail', async () => {
    stubFetchOnce(500, { something_else: 'no detail field at all' })
    await expect(api('admin@freshflow.local').get('/health/pipeline')).rejects.toMatchObject({
      message: 'Request failed with status 500',
      status: 500,
    })
  })

  it('still raises a real ApiError with the right status on a body-less error response', async () => {
    stubFetchOnce(404, undefined)
    try {
      await api('admin@freshflow.local').get('/not-a-real-route')
      expect.unreachable('expected the call to throw')
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError)
      expect((err as ApiError).status).toBe(404)
    }
  })

  it('sends the real X-Demo-User header carrying the exact active identity, never a hardcoded role', async () => {
    const fn = stubFetchOnce(200, [])
    await api('receiving@freshflow.local').get('/source-datasets')
    const [, init] = fn.mock.calls[0] as [string, RequestInit]
    expect((init.headers as Record<string, string>)['X-Demo-User']).toBe('receiving@freshflow.local')
  })

  it('a POST carries the exact real JSON payload and content-type', async () => {
    const fn = stubFetchOnce(200, { ok: true })
    await api('buyer@freshflow.local').post('/exports', { recommendation_ids: ['abc'] })
    const [, init] = fn.mock.calls[0] as [string, RequestInit]
    expect(init.method).toBe('POST')
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json')
    expect(init.body).toBe(JSON.stringify({ recommendation_ids: ['abc'] }))
  })

  it('a GET sends no body and no content-type header (unlike POST, which always sends a body)', async () => {
    const fn = stubFetchOnce(200, [])
    await api('buyer@freshflow.local').get('/series')
    const [, init] = fn.mock.calls[0] as [string, RequestInit]
    expect(init.method).toBe('GET')
    expect(init.body).toBeUndefined()
    expect((init.headers as Record<string, string>)['Content-Type']).toBeUndefined()
  })
})
