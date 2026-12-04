// @vitest-environment happy-dom
// The feature public API also exports Solid components, which need a DOM when imported.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseContextLoopReadiness, runContextLoopJob } from './context-loop-api'

afterEach(() => vi.unstubAllGlobals())

describe('Context Loop request', () => {
    it('validates Context Loop capability snapshots', () => {
        expect(parseContextLoopReadiness({
            ready: false,
            message: 'Missing pinned model',
            missingNodes: [],
            missingModels: ['h3-pruned.safetensors'],
        })).toEqual({
            ready: false,
            message: 'Missing pinned model',
            missingNodes: [],
            missingModels: ['h3-pruned.safetensors'],
        })
        expect(() => parseContextLoopReadiness({ ready: true, message: 'ok' })).toThrow('готовность Context Loop')
    })

    it('checks Context Loop readiness before uploading any media', async () => {
        const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
            ready: false,
            message: 'GPU занят внешней задачей',
            missingNodes: [],
            missingModels: [],
        })))
        vi.stubGlobal('fetch', fetchMock)
        await expect(runContextLoopJob({
            workflow: 'masked_video_inpaint',
            sourceVideo: new File(['source'], 'source.mp4', { type: 'video/mp4' }),
            maskVideo: new File(['mask'], 'mask.mp4', { type: 'video/mp4' }),
            referenceImage: null,
            prompt: 'Remove the object',
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('GPU занят')
        expect(fetchMock).toHaveBeenCalledOnce()
        expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/context-loop/readiness?workflow=masked_video_inpaint')
    })
})
