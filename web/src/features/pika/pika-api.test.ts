// @vitest-environment happy-dom
// The feature public API also exports Solid components, which need a DOM when imported.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { runPikaJob } from './pika-api'
import type { PikaJobOptions } from './pika-api'

const BASE_OPTIONS: PikaJobOptions = {
    prompt: 'scene', images: [], video: null, audios: [], guides: [], durationSeconds: 5, resolution: 'standard',
    seed: 42, refImageSize: 'match', modelVariant: 'pruned', realismStrength: null, engine: 'comfyui', draftToFull: false, draftVideo: null,
}

afterEach(() => vi.unstubAllGlobals())

describe('Pika job request', () => {
    it('rejects submission without any reference before uploading files', async () => {
        const fetchMock = vi.fn()
        vi.stubGlobal('fetch', fetchMock)
        await expect(runPikaJob(BASE_OPTIONS, vi.fn(), new AbortController().signal)).rejects.toThrow('изображение или видео-референс')
        expect(fetchMock).not.toHaveBeenCalled()
    })

    it('requires a separate draft MP4 when refinement is enabled', async () => {
        const fetchMock = vi.fn()
        vi.stubGlobal('fetch', fetchMock)
        await expect(runPikaJob({
            ...BASE_OPTIONS, video: new File(['motion'], 'motion.mp4'), draftToFull: true,
        }, vi.fn(), new AbortController().signal)).rejects.toThrow('готовый draft MP4')
        expect(fetchMock).not.toHaveBeenCalled()
    })
})
