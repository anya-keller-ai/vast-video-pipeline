import { afterEach, describe, expect, it, vi } from 'vitest'
import { createInitialReadiness, getDownloadedBytes } from './model-readiness'
import {
    getRuntimeConfig,
    parseContextLoopReadiness,
    parseOpenH3Readiness,
    parseJob,
    parseReadiness,
    runRealContextLoop,
    runRealJob,
    runRealOpenH3,
    runRealReadiness,
} from './real-connection'

function readySnapshot() {
    const snapshot = createInitialReadiness()
    return {
        ...snapshot, phase: 'ready', comfyUi: 'ready',
        models: snapshot.models.map((model) => ({ ...model, status: 'ready', progress: 100, downloadedBytes: model.bytes })),
    }
}

afterEach(() => vi.unstubAllGlobals())

describe('real connection boundary', () => {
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
        await expect(runRealOpenH3({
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
        await expect(runRealOpenH3({
            route: 'nvidia_regenerate_2k',
            sourceVideo: new File(['draft'], 'draft.mp4', { type: 'video/mp4' }),
            prompt: 'Manual prompt',
            licenseAcknowledged: false,
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('лицензии')
        expect(fetchMock).not.toHaveBeenCalled()
    })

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
        await expect(runRealContextLoop({
            workflow: 'masked_video_inpaint',
            sourceVideo: new File(['source'], 'source.mp4', { type: 'video/mp4' }),
            maskVideo: new File(['mask'], 'mask.mp4', { type: 'video/mp4' }),
            referenceImage: null,
            prompt: 'Remove the object',
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('GPU занят')
        expect(fetchMock).toHaveBeenCalledOnce()
        expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/context-loop/readiness?workflow=masked_video_inpaint')
    })

    it('accepts checked readiness and exact server byte counts', () => {
        const snapshot = parseReadiness(readySnapshot())
        expect(snapshot.phase).toBe('ready')
        expect(getDownloadedBytes(snapshot.models)).toBe(snapshot.models.reduce((sum, model) => sum + model.bytes, 0))
    })

    it('rejects stale or malformed model manifests', () => {
        const snapshot = readySnapshot()
        expect(() => parseReadiness({ ...snapshot, models: [] })).toThrow('Манифест')
        expect(() => parseReadiness({ ...snapshot, phase: 'unknown' })).toThrow('фаза')
        expect(() => parseReadiness({ ...snapshot, models: snapshot.models.map((model) => ({ ...model, downloadedBytes: -1 })) })).toThrow('байтов')
    })

    it('does not invent an overall percentage for a node without measured progress', () => {
        const job = parseJob({
            id: 'job', status: 'running', currentMessage: 'Loading a model', filename: 'video.mp4',
            progressPercent: null, progressLabel: null, resultUrl: null, error: null,
        })
        expect(job.progressPercent).toBeNull()
    })

    it('parses cancelled status and server elapsed time', () => {
        const job = parseJob({
            id: 'job', status: 'cancelled', currentMessage: 'Отменено', filename: 'video.mp4',
            progressPercent: null, progressLabel: null, resultUrl: null, error: null, elapsedSeconds: 12.5,
        })
        expect(job.status).toBe('cancelled')
        expect(job.elapsedSeconds).toBe(12.5)
    })

    it('rejects external output URLs', () => {
        expect(() => parseJob({
            id: 'job', status: 'complete', currentMessage: 'Done', filename: 'video.mp4',
            progressPercent: 100, progressLabel: null, resultUrl: 'https://untrusted.example/video.mp4', error: null,
        })).toThrow('путь')
    })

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

    it('rejects Pika submission without any reference before uploading files', async () => {
        const fetchMock = vi.fn()
        vi.stubGlobal('fetch', fetchMock)
        await expect(runRealJob({
            mode: 'pika', prompt: 'scene', images: [], video: null, durationSeconds: 5, resolution: 'standard', seed: 42, refImageSize: 'match',
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('изображение или видео-референс')
        expect(fetchMock).not.toHaveBeenCalled()
    })

    it('requires a separate draft MP4 when Pika refinement is enabled', async () => {
        const fetchMock = vi.fn()
        vi.stubGlobal('fetch', fetchMock)
        await expect(runRealJob({
            mode: 'pika', prompt: 'scene', images: [], video: new File(['motion'], 'motion.mp4'),
            durationSeconds: 5, resolution: 'standard', seed: 42, refImageSize: 'match', draftToFull: true,
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('готовый draft MP4')
        expect(fetchMock).not.toHaveBeenCalled()
    })

    it('uses checked readiness from a real-mode API without timers or simulated models', async () => {
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(readySnapshot()))))
        const update = vi.fn()
        await runRealReadiness(update, new AbortController().signal)
        expect(update).toHaveBeenCalledOnce()
        expect(update).toHaveBeenCalledWith(expect.objectContaining({ phase: 'ready' }))
    })
})
