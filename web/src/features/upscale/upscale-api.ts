import { runJob } from '../jobs'
import type { JobProgressListener, JobRequestBody, RealJobProgress } from '../jobs'

export type SeedVrModel = '3b' | '7b' | '7b_sharp'
export type FlashVsrVariant = 'turbo' | 'base'
export type InterpolationModel = 'film' | 'rife_4_26' | 'rife_4_25'
export type UpscaleModelKey = 'realesrgan_x2plus' | 'realesrgan_animevideo_v3'
export type ScaleFactor = 2 | 4
export type FrameMultiplier = 2 | 3

export type UpscaleJobRequest =
    | { mode: 'upscale'; scale: ScaleFactor; model: SeedVrModel; batchSize: number; temporalOverlap: number }
    | { mode: 'flashvsr'; scale: ScaleFactor; variant: FlashVsrVariant }
    | { mode: 'upscale_model'; model: UpscaleModelKey }
    | { mode: 'interpolate'; model: InterpolationModel; multiplier: FrameMultiplier }
    | { mode: 'relayvsr'; scale: ScaleFactor }

/** Uploads the source video and runs one upscale or frame interpolation job. */
export function runUpscaleJob(
    video: File,
    request: UpscaleJobRequest,
    onUpdate: JobProgressListener,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    return runJob(async (upload): Promise<JobRequestBody> => ({ ...request, videoId: await upload(video) }), onUpdate, signal)
}
