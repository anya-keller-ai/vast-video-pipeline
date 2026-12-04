// @vitest-environment happy-dom
// The feature public API also exports Solid components, which need a DOM when imported.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseOpenH3Readiness, runOpenH3Job } from './open-h3-api'

afterEach(() => vi.unstubAllGlobals())

describe('H3 Regenerate request', () => {
    it('validates H3 Regenerate readiness including licenses and schema', () => {
        expect(parseOpenH3Readiness({
            ready: false,
            message: 'License review required',
            missingNodes: [],
            missingModels: [],
            schemaIssues: ['SaveVideo schema differs'],
            licenseIssues: ['Territory not verified'],
        })).toEqual({
            ready: false,
            message: 'License review required',
            missingNodes: [],
            missingModels: [],
            schemaIssues: ['SaveVideo schema differs'],
            licenseIssues: ['Territory not verified'],
        })
        expect(() => parseOpenH3Readiness({ ready: true, message: 'ok' }))
            .toThrow('готовность H3 Regenerate')
    })

    it('checks H3 Regenerate readiness before uploading the input video', async () => {
        const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
            ready: false,
            message: 'Лицензии или территория не подтверждены',
            missingNodes: [],
            missingModels: [],
            schemaIssues: [],
            licenseIssues: ['Review required'],
        })))
        vi.stubGlobal('fetch', fetchMock)
        await expect(runOpenH3Job({
            route: 'open_h3_ic_2k',
            sourceVideo: new File(['draft'], 'draft.mp4', { type: 'video/mp4' }),
            prompt: 'Manual prompt',
            licenseAcknowledged: true,
        }, vi.fn(), new AbortController().signal))
            .rejects.toThrow('Лицензии или территория')
        expect(fetchMock).toHaveBeenCalledOnce()
        expect(fetchMock.mock.calls[0]?.[0])
            .toBe('/api/open-h3/readiness?route=open_h3_ic_2k')
    })

    it('requires explicit H3 license acknowledgement before API calls', async () => {
        const fetchMock = vi.fn()
        vi.stubGlobal('fetch', fetchMock)
        await expect(runOpenH3Job({
            route: 'nvidia_regenerate_2k',
            sourceVideo: new File(['draft'], 'draft.mp4', { type: 'video/mp4' }),
            prompt: 'Manual prompt',
            licenseAcknowledged: false,
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('лицензии')
        expect(fetchMock).not.toHaveBeenCalled()
    })
})
