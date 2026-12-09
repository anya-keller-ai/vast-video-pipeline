import { runJob } from '../jobs'
import type { JobProgressListener, JobRequestBody, RealJobProgress } from '../jobs'

export interface FaceRefineOptions {
    source: File
    character: File
    prompt: string
    seed: number
}

/** Uploads the clip and the character frame, then starts one FaceRefine job (Pika settings). */
export function runFaceRefineJob(options: FaceRefineOptions, onUpdate: JobProgressListener, signal: AbortSignal): Promise<RealJobProgress> {
    return runJob([options.source, options.character], (inputId): JobRequestBody => {
        const videoId = inputId(options.source)
        const characterId = inputId(options.character)
        return {
            mode: 'facerefine',
            videoId,
            characterId,
            prompt: options.prompt,
            seed: options.seed,
        }
    }, onUpdate, signal)
}
