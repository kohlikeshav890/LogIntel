import { describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { accepted, apiFailure, completed, health, id, json } from './fixtures'

describe('API client', () => {
  it('loads verified readiness and preserves nullable analysis fields', async () => {
    const partial = { ...completed, status: 'running', diagnostics: null, processing_seconds: null, completed_at: null, source_bytes: null }
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(json(health)).mockResolvedValueOnce(json(partial))
    await expect(api.health()).resolves.toEqual(health)
    await expect(api.analysis(id)).resolves.toEqual(partial)
    expect(fetchMock.mock.calls[1]?.[0]).toMatch(`/analyses/${id}`)
  })

  it('uses a safe message for a recognized error envelope', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(apiFailure('model_unavailable', 503))
    const result = api.health()
    await expect(result).rejects.toMatchObject({ code: 'model_unavailable', status: 503 })
    await expect(result).rejects.not.toThrow('C:/local/path')
  })

  it('reports invalid success bodies and transport errors separately', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(json({ status: 'ready' })).mockRejectedValueOnce(new TypeError('socket'))
    await expect(api.health()).rejects.toMatchObject({ code: 'unexpected_response', status: 200 })
    await expect(api.health()).rejects.toMatchObject({ code: 'network', status: null })
  })

  it('uses exactly one multipart file field and lets the browser set the boundary', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(json(accepted, 202))
    const file = new File(['data'], 'trace.log')
    await expect(api.upload(file)).resolves.toEqual(accepted)
    const options = fetchMock.mock.calls[0]?.[1]
    expect(options?.method).toBe('POST')
    expect(options?.headers).toEqual({ Accept: 'application/json' })
    expect([...((options?.body as FormData).entries())]).toEqual([['file', file]])
  })
})
