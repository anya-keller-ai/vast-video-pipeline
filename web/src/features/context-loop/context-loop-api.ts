import { isRecord, isStringArray, requestJson } from '../../platform/http'
import { runJob } from '../jobs'
import type { JobProgressListener, RealJobProgress } from '../jobs'

export type ContextLoopWorkflow = 'masked_video_inpaint' | 'ref2v_masked_video_inpaint'

export interface ContextLoopReadiness {
    ready: boolean
    message: string
    missingNodes: string[]
    missingModels: string[]
}

export interface ContextLoopJobOptions {
    workflow: ContextLoopWorkflow
    sourceVideo: File
    maskVideo: File
    referenceImage: File | null
    prompt: string
}

export async function getContextLoopReadiness(workflow: ContextLoopWorkflow, signal: AbortSignal): Promise<ContextLoopReadiness> {
    const path = `/api/context-loop/readiness?workflow=${encodeURIComponent(workflow)}`
    return parseContextLoopReadiness(await requestJson(path, signal))
}

export async function runContextLoopJob(
    options: ContextLoopJobOptions,
    onUpdate: JobProgressListener,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    if (!options.prompt.trim()) {
        throw new Error('Для Context Loop нужен непустой промт.')
    }
    if (options.sourceVideo === options.maskVideo) {
        throw new Error('Исходное видео и mask-video должны быть разными файлами.')
    }
    if (options.workflow === 'ref2v_masked_video_inpaint' && options.referenceImage === null) {
        throw new Error('Для Ref2V загрузите изображение-референс.')
    }
    if (options.workflow === 'masked_video_inpaint' && options.referenceImage !== null) {
        throw new Error('Изображение-референс доступно только в режиме Ref2V.')
    }
    const readiness = await getContextLoopReadiness(options.workflow, signal)
    if (!readiness.ready) {
        throw new Error(readiness.message)
    }
    const referenceImage = options.referenceImage
    return runJob(async (upload) => {
        const sourceVideoId = await upload(options.sourceVideo)
        const maskVideoId = await upload(options.maskVideo)
        const referenceImageId = referenceImage === null ? null : await upload(referenceImage)
        return {
            mode: 'context_loop',
            workflow: options.workflow,
            sourceVideoId,
            maskVideoId,
            referenceImageId,
            prompt: options.prompt,
        }
    }, onUpdate, signal)
}

export function parseContextLoopReadiness(value: unknown): ContextLoopReadiness {
    if (!isRecord(value) || typeof value.ready !== 'boolean'
        || typeof value.message !== 'string' || !isStringArray(value.missingNodes)
        || !isStringArray(value.missingModels)) {
        throw new Error('Backend вернул некорректную готовность Context Loop.')
    }
    return {
        ready: value.ready,
        message: value.message,
        missingNodes: value.missingNodes,
        missingModels: value.missingModels,
    }
}
