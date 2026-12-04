import { describe, expect, it } from 'vitest'
import { MOCK_STAGES, runMockPipeline } from './mock-pipeline'
import type { PipelineDelay } from './mock-pipeline'

describe('mock pipeline progress', () => {
    it('reports ordered stages and returns the demo renderer output', async () => {
        const events: Array<{ stageId: string; overallProgress: number; completedStageIds: string[] }> = []
        const output = new Blob(['local demo'], { type: 'video/webm' })
        const controller = new AbortController()
        const wait: PipelineDelay = async () => undefined

        const result = await runMockPipeline(
            'generation',
            (event) => events.push(event),
            async (reportProgress) => {
                reportProgress(0.5)
                reportProgress(1)
                return output
            },
            controller.signal,
            wait,
        )

        const completed = events[events.length - 1]
        expect(result).toBe(output)
        expect(MOCK_STAGES.generation.map((stage) => stage.id)).toEqual(['validate', 'prepare', 'generate', 'render'])
        expect(completed?.overallProgress).toBe(100)
        expect(completed?.completedStageIds).toEqual(MOCK_STAGES.generation.map((stage) => stage.id))
        expect(events.every((event, index) => index === 0 || event.overallProgress >= (events[index - 1]?.overallProgress ?? 0))).toBe(true)
    })

    it('does not run the mock pipeline after cancellation', async () => {
        const controller = new AbortController()
        controller.abort()

        await expect(runMockPipeline(
            'upscale',
            () => undefined,
            async () => new Blob(['not reached']),
            controller.signal,
        )).rejects.toMatchObject({ name: 'AbortError' })
    })
})
