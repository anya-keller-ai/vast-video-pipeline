import { describe, expect, it } from 'vitest'
import { downloadVerified, planParts, MIN_PART_BYTES } from './parallel-download'

async function sha256(bytes: Uint8Array): Promise<string> {
    const digest = await crypto.subtle.digest('SHA-256', new Uint8Array(bytes).buffer as ArrayBuffer)
    return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

function makeFetch(payload: Uint8Array, hash: string, opts: { corruptPart?: boolean } = {}): typeof fetch {
    return (async (_input: RequestInfo | URL, init?: RequestInit) => {
        const range = new Headers(init?.headers).get('Range') ?? ''
        if (range === 'bytes=0-0') {
            return new Response(new Uint8Array(1), {
                status: 206,
                headers: {
                    'Content-Range': `bytes 0-0/${payload.byteLength}`,
                    'X-Content-SHA256': hash,
                },
            })
        }
        const match = /bytes=(\d+)-(\d+)/.exec(range)
        const start = Number(match?.[1])
        const end = Number(match?.[2])
        const slice = payload.slice(start, end + 1)
        if (opts.corruptPart === true) {
            slice[0] = (slice[0] ?? 0) ^ 0xff
        }
        return new Response(slice, { status: 206 })
    }) as typeof fetch
}

describe('planParts', () => {
    it('covers the whole file without gaps', () => {
        const total = MIN_PART_BYTES * 3 + 10
        const parts = planParts(total, 4)
        expect(parts[0]?.start).toBe(0)
        expect(parts.at(-1)?.end).toBe(total - 1)
        for (let i = 1; i < parts.length; i += 1) {
            expect(parts[i]?.start).toBe((parts[i - 1]?.end ?? 0) + 1)
        }
    })
})

describe('downloadVerified', () => {
    it('assembles parts and accepts a matching SHA-256', async () => {
        const payload = new Uint8Array(MIN_PART_BYTES * 2 + 123).map((_, i) => i % 251)
        const hash = await sha256(payload)
        const result = await downloadVerified('/x', { fetchImpl: makeFetch(payload, hash) })
        expect(result.sha256).toBe(hash)
        expect(result.blob.size).toBe(payload.byteLength)
    })

    it('rejects when a part is corrupted', async () => {
        const payload = new Uint8Array(MIN_PART_BYTES * 2).map((_, i) => i % 251)
        const hash = await sha256(payload)
        await expect(
            downloadVerified('/x', { fetchImpl: makeFetch(payload, hash, { corruptPart: true }) }),
        ).rejects.toThrow('SHA-256 не совпадает')
    })

    it('refuses to download without a checksum header', async () => {
        const payload = new Uint8Array(16)
        const noHash = (async (_i: RequestInfo | URL, init?: RequestInit) => {
            const range = new Headers(init?.headers).get('Range') ?? ''
            if (range === 'bytes=0-0') {
                return new Response(new Uint8Array(1), {
                    status: 206,
                    headers: { 'Content-Range': `bytes 0-0/${payload.byteLength}` },
                })
            }
            return new Response(payload, { status: 206 })
        }) as typeof fetch
        await expect(downloadVerified('/x', { fetchImpl: noHash })).rejects.toThrow('SHA-256')
    })
})
