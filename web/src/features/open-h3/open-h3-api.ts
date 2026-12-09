import { isRecord, isStringArray, requestJson } from '../../platform/http'
import { runJob } from '../jobs'
import type { JobProgressListener, RealJobProgress } from '../jobs'

export type OpenH3Route =
    | 'nvidia_regenerate_2k'
    | 'open_h3_ic_2k'
    | 'open_h3_ic_4k'
    | 'latent_upscale_2k_to_4k'

export interface OpenH3Readiness {
    ready: boolean
    message: string
    missingNodes: string[]
    missingModels: string[]
    schemaIssues: string[]
    licenseIssues: string[]
}

export interface OpenH3JobOptions {
    route: OpenH3Route
    sourceVideo: File
    prompt: string
    licenseAcknowledged: boolean
}

export async function getOpenH3Readiness(route: OpenH3Route, signal: AbortSignal): Promise<OpenH3Readiness> {
    const path = `/api/open-h3/readiness?route=${encodeURIComponent(route)}`
    return parseOpenH3Readiness(await requestJson(path, signal))
}

export async function runOpenH3Job(
    options: OpenH3JobOptions,
    onUpdate: JobProgressListener,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    if (!options.licenseAcknowledged) {
        throw new Error('Подтверди применимость лицензии и территории.')
    }
    if (!options.sourceVideo.name.toLowerCase().endsWith('.mp4')) {
        throw new Error('Для H3-маршрута нужен исходный MP4.')
    }
    if (options.route === 'latent_upscale_2k_to_4k') {
        if (options.prompt.trim()) {
            throw new Error('Для latent upscale промт не используется.')
        }
    } else if (!options.prompt.trim()) {
        throw new Error('Для H3 Regenerate нужен ручной промт.')
    }
    const readiness = await getOpenH3Readiness(options.route, signal)
    if (!readiness.ready) {
        throw new Error(readiness.message)
    }
    return runJob([options.sourceVideo], (inputId) => ({
        mode: 'open_h3',
        route: options.route,
        sourceVideoId: inputId(options.sourceVideo),
        prompt: options.prompt,
        licenseAcknowledged: options.licenseAcknowledged,
    }), onUpdate, signal)
}

export function parseOpenH3Readiness(value: unknown): OpenH3Readiness {
    if (!isRecord(value) || typeof value.ready !== 'boolean'
        || typeof value.message !== 'string' || !isStringArray(value.missingNodes)
        || !isStringArray(value.missingModels) || !isStringArray(value.schemaIssues)
        || !isStringArray(value.licenseIssues)) {
        throw new Error('Backend вернул некорректную готовность H3 Regenerate.')
    }
    return {
        ready: value.ready,
        message: value.message,
        missingNodes: value.missingNodes,
        missingModels: value.missingModels,
        schemaIssues: value.schemaIssues,
        licenseIssues: value.licenseIssues,
    }
}
