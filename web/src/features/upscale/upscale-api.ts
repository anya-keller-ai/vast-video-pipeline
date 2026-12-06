import { runJob } from '../jobs'
import type { JobProgressListener, JobRequestBody, RealJobProgress } from '../jobs'

export type InterpolationModel = 'film' | 'rife_4_26' | 'rife_4_25'
export type ScaleFactor = 2 | 4
export type FrameMultiplier = 2 | 3

export type UpscaleJobRequest =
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
