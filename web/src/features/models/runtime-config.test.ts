import { afterEach, describe, expect, it, vi } from 'vitest'
import { getRuntimeConfig } from './runtime-config'

afterEach(() => vi.unstubAllGlobals())

describe('runtime config', () => {
    it('loads REAL_CONNECTION only from the backend response', async () => {
        const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ realConnection: true })))
        vi.stubGlobal('fetch', fetchMock)
        await expect(getRuntimeConfig(new AbortController().signal)).resolves.toEqual({ realConnection: true })
        expect(fetchMock).toHaveBeenCalledWith('/api/config', expect.objectContaining({ signal: expect.any(AbortSignal) }))
    })

    it('cannot fall back silently to mock after backend failure', async () => {
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: 'Disconnected' }), { status: 502 })))
        await expect(getRuntimeConfig(new AbortController().signal)).rejects.toThrow('Disconnected')
    })
})
