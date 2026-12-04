import { describe, expect, it } from 'vitest'
import { parseJob } from './job-api'

describe('job snapshot parsing', () => {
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
})
