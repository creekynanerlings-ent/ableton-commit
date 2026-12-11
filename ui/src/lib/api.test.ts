import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setFetch } from './api'

function answer(status: number, body: unknown) {
  return vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
}

afterEach(() => setFetch((...a) => fetch(...a)))

describe('api', () => {
  it('reads with GET and a query, leaving empty values out', async () => {
    const f = answer(200, { ok: true, result: { versions: [{ id: 'a' }] } })
    setFetch(f as any)
    const vs = await api.log('/p/Song Project', { n: 5, all: false })
    expect(vs).toEqual([{ id: 'a' }])
    const [url, init] = f.mock.calls[0]
    expect(url).toBe('/api/log?project=%2Fp%2FSong+Project&n=5')
    expect(init?.method).toBe('GET')
  })

  it('changes with a JSON POST', async () => {
    const f = answer(200, { ok: true, result: { action: 'local', saved: { id: 'x' } } })
    setFetch(f as any)
    await api.commit('/p', 'Drums', 'More', ['a.wav'])
    const [url, init] = f.mock.calls[0]
    expect(url).toBe('/api/commit')
    expect((init?.headers as Record<string, string>)['Content-Type']).toBe('application/json')
    expect(JSON.parse(String(init?.body))).toEqual({ project: '/p', message: 'Drums', details: 'More', paths: ['a.wav'] })
  })

  it('throws the command error with its code, hint and conflicts', async () => {
    setFetch(answer(409, {
      ok: false,
      error: { code: 'merge_conflict', message: '1 conflict', hint: 'choose', conflicts: [{ key: 'Song.als#track:14' }] },
    }) as any)
    const e = await api.merge('/p', 'b').catch(e => e)
    expect(e).toBeInstanceOf(ApiError)
    expect(e.code).toBe('merge_conflict')
    expect(e.status).toBe(409)
    expect(e.hint).toBe('choose')
    expect(e.conflicts[0].key).toBe('Song.als#track:14')
  })

  it('says when the server is not there', async () => {
    setFetch((async () => { throw new TypeError('failed') }) as any)
    const e = await api.status('/p').catch(e => e)
    expect(e.code).toBe('unreachable')
  })

  it('says when the answer is not JSON', async () => {
    setFetch((async () => new Response('<html>', { status: 502 })) as any)
    const e = await api.status('/p').catch(e => e)
    expect(e.code).toBe('error')
    expect(e.status).toBe(502)
  })

  it('sends merge choices as resolve', async () => {
    const f = answer(200, { ok: true, result: { action: 'merged' } })
    setFetch(f as any)
    await api.merge('/p', 'idea', { resolve: { 'Song.als#track:14': 'both' } })
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({
      project: '/p', branch: 'idea', resolve: { 'Song.als#track:14': 'both' },
    })
  })
})
