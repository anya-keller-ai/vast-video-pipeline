import { runJob } from '../jobs'
import type { JobProgressListener, JobRequestBody, RealJobProgress } from '../jobs'

export type ViggleMode = 'swap' | 'edit'
export type ViggleEngine = 'comfyui' | 'tela'
export type ViggleResolution = '832x480' | '1344x768'

export interface ViggleOptions {
    mode: ViggleMode
    engine: ViggleEngine
    source: File
    references: readonly File[]
    resolution: ViggleResolution
    frames: number
    seed: number
    prompt: string
    pins: readonly number[]
}

/** Uploads the source clip and references, then starts one Viggle Remake job. */
export function runViggleJob(options: ViggleOptions, onUpdate: JobProgressListener, signal: AbortSignal): Promise<RealJobProgress> {
    return runJob(async (upload): Promise<JobRequestBody> => {
        const videoId = await upload(options.source)
        const refIds: string[] = []
        for (const reference of options.references) {
            refIds.push(await upload(reference))
        }
        return {
            mode: 'viggle',
            viggleMode: options.mode,
            engine: options.engine,
            videoId,
            refIds,
            resolution: options.resolution,
            frames: options.frames,
            seed: options.seed,
            prompt: options.prompt,
            pins: [...options.pins],
        }
    }, onUpdate, signal)
}

/** Frame counts Viggle accepts: 90 to 345 on the 17n+5 grid. */
export const VIGGLE_FRAME_OPTIONS: readonly number[] = Array.from({ length: 16 }, (_, index) => 90 + index * 17)
    .filter((frames) => frames <= 345)

/** Parses "12, 96" into frame indices; empty text means no pins. */
export function parsePins(text: string): number[] | null {
    const trimmed = text.trim()
    if (trimmed === '') return []
    const parts = trimmed.split(/[\s,]+/)
    const values = parts.map((part) => Number(part))
    if (values.some((value) => !Number.isInteger(value) || value < 0)) return null
    return values
}
