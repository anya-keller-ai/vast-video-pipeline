import { runJob } from '../jobs'
import type { JobProgressListener, RealJobProgress } from '../jobs'
import type { H3Resolution } from './h3-generation'

export type RefImageSize = 'match' | 'max'
export type PikaModelVariant = 'full' | 'pruned'
export type PikaEngine = 'comfyui' | 'tela'
/** Strength of the people-realism LoRA; null keeps it off. */
export type RealismStrength = 0.6 | 0.8 | 1

export interface PikaGuide {
    file: File
    frame: number
}

export interface PikaJobOptions {
    prompt: string
    images: readonly File[]
    video: File | null
    audios: readonly File[]
    guides: readonly PikaGuide[]
    durationSeconds: number
    resolution: H3Resolution
    seed: number
    refImageSize: RefImageSize
    modelVariant: PikaModelVariant
    realismStrength: RealismStrength | null
    engine: PikaEngine
    draftToFull: boolean
    draftVideo: File | null
}

export function runPikaJob(options: PikaJobOptions, onUpdate: JobProgressListener, signal: AbortSignal): Promise<RealJobProgress> {
    if (options.images.length === 0 && options.video === null) {
        return Promise.reject(new Error('Pika Ref2VA требует изображение или видео-референс.'))
    }
    if (options.draftToFull && options.draftVideo === null) {
        return Promise.reject(new Error('Для refinement загрузите готовый draft MP4.'))
    }
    if (!options.draftToFull && options.draftVideo !== null) {
        return Promise.reject(new Error('Исходный draft доступен только при включённом refinement.'))
    }
    return runJob(async (upload) => {
        const referenceImageIds: string[] = []
        for (const image of options.images) {
            referenceImageIds.push(await upload(image))
        }
        const referenceAudioIds: string[] = []
        for (const audio of options.audios) {
            referenceAudioIds.push(await upload(audio))
        }
        const referenceVideoId = options.video === null ? null : await upload(options.video)
        const draftVideoId = options.draftVideo === null ? null : await upload(options.draftVideo)
        const guides: { imageId: string; frame: number }[] = []
        for (const guide of options.guides) {
            guides.push({ imageId: await upload(guide.file), frame: guide.frame })
        }
        return {
            mode: 'pika',
            prompt: options.prompt,
            referenceImageIds,
            referenceVideoId,
            durationSeconds: options.durationSeconds,
            resolution: options.resolution,
            seed: options.seed,
            refImageSize: options.refImageSize,
            modelVariant: options.modelVariant,
            realismStrength: options.realismStrength,
            engine: options.engine,
            draftToFull: options.draftToFull,
            draftVideoId,
            referenceAudioIds,
            ...(guides.length === 0 ? {} : { guides }),
        }
    }, onUpdate, signal)
}
