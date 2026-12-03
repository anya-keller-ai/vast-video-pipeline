import type { H3Resolution } from './h3-generation'
import { REQUIRED_MODEL_FILES } from './model-readiness'
import type { ReadinessListener, ReadinessSnapshot } from './model-readiness'

export interface RuntimeConfig {
    realConnection: boolean
}

export type SeedVrModel = '3b' | '7b' | '7b_sharp'
export type ContextLoopWorkflow = 'masked_video_inpaint' | 'ref2v_masked_video_inpaint'
export type OpenH3Route =
    | 'nvidia_regenerate_2k'
    | 'open_h3_ic_2k'
    | 'open_h3_ic_4k'
    | 'latent_upscale_2k_to_4k'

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

export interface RealJobProgress {
    id: string | null
    status: 'uploading' | 'queued' | 'running' | 'complete' | 'error' | 'cancelled'
    currentMessage: string
    progressPercent: number | null
    progressLabel: string | null
    resultUrl: string | null
    filename: string
    error: string | null
    elapsedSeconds: number | null
}


export type FlashVsrVariant = 'turbo' | 'base'
export type InterpolationModel = 'film' | 'rife_4_26' | 'rife_4_25'
export type UpscaleModelKey = 'realesrgan_x2plus' | 'realesrgan_animevideo_v3'

interface RealJobMediaOptions {
    prompt: string
    images: readonly File[]
    video: File | null
    audios?: readonly File[]
}

interface GuideOptions {
    guides?: readonly { file: File; frame: number }[]
}

export type RealJobOptions = (RealJobMediaOptions & GuideOptions & {
    mode: 'generation'
    durationSeconds: number
    resolution: H3Resolution
    turboLora: boolean
}) | (RealJobMediaOptions & {
    mode: 'upscale'
    scale: 2 | 4
    model: SeedVrModel
    batchSize: number
    temporalOverlap: number
}) | (RealJobMediaOptions & {
    mode: 'interpolate'
    model: InterpolationModel
    multiplier: 2 | 3
}) | (RealJobMediaOptions & {
    mode: 'upscale_model'
    model: UpscaleModelKey
}) | (RealJobMediaOptions & {
    mode: 'flashvsr'
    scale: 2 | 4
    variant: FlashVsrVariant
}) | (RealJobMediaOptions & GuideOptions & {
    mode: 'pika'
    durationSeconds: number
    resolution: H3Resolution
    seed: number
    refImageSize: 'match' | 'max'
    draftToFull?: boolean
    draftVideo?: File | null
})

export async function getRuntimeConfig(signal: AbortSignal): Promise<RuntimeConfig> {
    const data = await requestJson('/api/config', signal)
    if (!isRecord(data) || typeof data.realConnection !== 'boolean') {
        throw new Error('Backend не вернул корректный REAL_CONNECTION.')
    }
    return { realConnection: data.realConnection }
}

export async function runRealReadiness(onUpdate: ReadinessListener, signal: AbortSignal): Promise<void> {
    let snapshot = parseReadiness(await requestJson('/api/readiness/start', signal, { method: 'POST' }))
    onUpdate(snapshot)
    while (snapshot.phase !== 'ready') {
        if (snapshot.phase === 'error') {
            throw new Error(snapshot.currentMessage)
        }
        await waitForPoll(signal)
        snapshot = parseReadiness(await requestJson('/api/readiness', signal))
        onUpdate(snapshot)
    }
}

export async function cancelRealReadiness(): Promise<void> {
    await requestJson('/api/readiness/cancel', new AbortController().signal, { method: 'POST' })
}

export async function runRealJob(
    options: RealJobOptions,
    onUpdate: (progress: RealJobProgress) => void,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    const uploadedIds: string[] = []
    let submitted = false
    try {
        if (options.mode === 'pika' && options.images.length === 0 && options.video === null) {
            throw new Error('Pika Ref2VA требует изображение или видео-референс.')
        }
        if (options.mode === 'pika' && options.draftToFull && options.draftVideo == null) {
            throw new Error('Для refinement загрузите готовый draft MP4.')
        }
        if (options.mode === 'pika' && !options.draftToFull && options.draftVideo != null) {
            throw new Error('Исходный draft доступен только при включённом refinement.')
        }
        const imageIds: string[] = []
        for (const image of options.images) {
            const id = await uploadFile(image, onUpdate, signal)
            imageIds.push(id)
            uploadedIds.push(id)
        }
        const audioIds: string[] = []
        for (const audio of options.audios ?? []) {
            const id = await uploadFile(audio, onUpdate, signal)
            audioIds.push(id)
            uploadedIds.push(id)
        }
        const videoId = options.video === null ? null : await uploadFile(options.video, onUpdate, signal)
        if (videoId !== null) {
            uploadedIds.push(videoId)
        }
        const draftVideoId = options.mode === 'pika' && options.draftVideo != null
            ? await uploadFile(options.draftVideo, onUpdate, signal)
            : null
        if (draftVideoId !== null) {
            uploadedIds.push(draftVideoId)
        }
        const guides: { imageId: string; frame: number }[] = []
        if (options.mode === 'generation' || options.mode === 'pika') {
            for (const guide of options.guides ?? []) {
                const id = await uploadFile(guide.file, onUpdate, signal)
                guides.push({ imageId: id, frame: guide.frame })
                uploadedIds.push(id)
            }
        }
        const guidesBody = guides.length === 0 ? {} : { guides }
        const body = options.mode === 'generation'
            ? {
                mode: options.mode,
                prompt: options.prompt,
                referenceImageIds: imageIds,
                referenceVideoId: videoId,
                durationSeconds: options.durationSeconds,
                resolution: options.resolution,
                turboLora: options.turboLora,
                referenceAudioIds: audioIds,
                ...guidesBody,
            }
            : options.mode === 'pika'
                ? {
                    mode: options.mode,
                    prompt: options.prompt,
                    referenceImageIds: imageIds,
                    referenceVideoId: videoId,
                    durationSeconds: options.durationSeconds,
                    resolution: options.resolution,
                    seed: options.seed,
                    refImageSize: options.refImageSize,
                    draftToFull: options.draftToFull ?? false,
                    draftVideoId,
                    referenceAudioIds: audioIds,
                    ...guidesBody,
                }
                : options.mode === 'interpolate'
                    ? { mode: options.mode, videoId, model: options.model, multiplier: options.multiplier }
                    : options.mode === 'upscale_model'
                        ? { mode: options.mode, videoId, model: options.model }
                        : options.mode === 'flashvsr'
                            ? { mode: options.mode, videoId, scale: options.scale, variant: options.variant }
                            : { mode: options.mode, videoId, scale: options.scale, model: options.model, batchSize: options.batchSize, temporalOverlap: options.temporalOverlap }
        const initialJob = parseJob(await requestJson('/api/jobs', signal, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        }))
        submitted = true
        return await monitorRealJob(initialJob, onUpdate, signal)
    } finally {
        if (!submitted) {
            await Promise.all(uploadedIds.map(async (id) => {
                await fetch(`/api/uploads/${encodeURIComponent(id)}`, { method: 'DELETE' }).catch(() => undefined)
            }))
        }
    }
}

export async function getContextLoopReadiness(
    workflow: ContextLoopWorkflow,
    signal: AbortSignal,
): Promise<ContextLoopReadiness> {
    const path = `/api/context-loop/readiness?workflow=${encodeURIComponent(workflow)}`
    return parseContextLoopReadiness(await requestJson(path, signal))
}

export async function runRealContextLoop(
    options: ContextLoopJobOptions,
    onUpdate: (progress: RealJobProgress) => void,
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

    const uploadedIds: string[] = []
    let submitted = false
    try {
        const sourceVideoId = await uploadFile(options.sourceVideo, onUpdate, signal)
        uploadedIds.push(sourceVideoId)
        const maskVideoId = await uploadFile(options.maskVideo, onUpdate, signal)
        uploadedIds.push(maskVideoId)
        const referenceImageId = options.referenceImage === null
            ? null
            : await uploadFile(options.referenceImage, onUpdate, signal)
        if (referenceImageId !== null) {
            uploadedIds.push(referenceImageId)
        }
        const initialJob = parseJob(await requestJson('/api/jobs', signal, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                mode: 'context_loop',
                workflow: options.workflow,
                sourceVideoId,
                maskVideoId,
                referenceImageId,
                prompt: options.prompt,
            }),
        }))
        submitted = true
        return await monitorRealJob(initialJob, onUpdate, signal)
    } finally {
        if (!submitted) {
            await Promise.all(uploadedIds.map(async (id) => {
                await fetch(`/api/uploads/${encodeURIComponent(id)}`, {
                    method: 'DELETE',
                }).catch(() => undefined)
            }))
        }
    }
}

export async function cancelRealJob(jobId: string): Promise<RealJobProgress> {
    const data = await requestJson(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, new AbortController().signal, { method: 'POST' })
    return parseJob(data)
}

export function parseReadiness(value: unknown): ReadinessSnapshot {
    if (!isRecord(value) || !Array.isArray(value.models) || typeof value.currentMessage !== 'string') {
        throw new Error('Некорректный ответ готовности Vast.')
    }
    const phase = value.phase
    const comfyUi = value.comfyUi
    if (phase !== 'starting' && phase !== 'downloading' && phase !== 'verifying'
        && phase !== 'starting-comfyui' && phase !== 'ready' && phase !== 'error') {
        throw new Error('Неизвестная фаза готовности Vast.')
    }
    if (comfyUi !== 'waiting' && comfyUi !== 'starting' && comfyUi !== 'ready') {
        throw new Error('Неизвестный статус ComfyUI.')
    }
    const models: unknown[] = value.models
    if (models.length !== REQUIRED_MODEL_FILES.length) {
        throw new Error('Манифест браузера не совпадает с backend; обнови страницу.')
    }
    return {
        phase, comfyUi, currentMessage: value.currentMessage,
        models: REQUIRED_MODEL_FILES.map((model) => {
            const raw = models.find((candidate) => isRecord(candidate) && candidate.id === model.id)
            if (!isRecord(raw) || raw.bytes !== model.bytes || raw.sha256 !== model.sha256
                || raw.target !== model.target || !isPercent(raw.progress)) {
                throw new Error('Манифест браузера не совпадает с backend; обнови страницу.')
            }
            const status = raw.status
            if (status !== 'waiting' && status !== 'downloading' && status !== 'verifying' && status !== 'ready') {
                throw new Error('Неизвестный статус model-файла.')
            }
            const downloadedBytes = raw.downloadedBytes
            if (typeof downloadedBytes !== 'number' || !Number.isFinite(downloadedBytes)
                || downloadedBytes < 0 || downloadedBytes > model.bytes) {
                throw new Error('Backend вернул некорректное число загруженных байтов.')
            }
            return { ...model, status, progress: raw.progress, downloadedBytes }
        }),
    }
}

export async function getOpenH3Readiness(
    route: OpenH3Route,
    signal: AbortSignal,
): Promise<OpenH3Readiness> {
    const path = `/api/open-h3/readiness?route=${encodeURIComponent(route)}`
    return parseOpenH3Readiness(await requestJson(path, signal))
}

export async function runRealOpenH3(
    options: OpenH3JobOptions,
    onUpdate: (progress: RealJobProgress) => void,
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

    const uploadedIds: string[] = []
    let submitted = false
    try {
        const sourceVideoId = await uploadFile(options.sourceVideo, onUpdate, signal)
        uploadedIds.push(sourceVideoId)
        const initialJob = parseJob(await requestJson('/api/jobs', signal, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                mode: 'open_h3',
                route: options.route,
                sourceVideoId,
                prompt: options.prompt,
                licenseAcknowledged: options.licenseAcknowledged,
            }),
        }))
        submitted = true
        return await monitorRealJob(initialJob, onUpdate, signal)
    } finally {
        if (!submitted) {
            await Promise.all(uploadedIds.map(async (id) => {
                await fetch(`/api/uploads/${encodeURIComponent(id)}`, {
                    method: 'DELETE',
                }).catch(() => undefined)
            }))
        }
    }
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

export function parseJob(value: unknown): RealJobProgress {
    if (!isRecord(value) || typeof value.id !== 'string' || typeof value.currentMessage !== 'string'
        || typeof value.filename !== 'string') {
        throw new Error('Backend вернул некорректную ComfyUI job.')
    }
    const status = value.status
    if (status !== 'queued' && status !== 'running' && status !== 'complete' && status !== 'error' && status !== 'cancelled') {
        throw new Error('Неизвестный статус ComfyUI job.')
    }
    if (value.progressPercent !== null && !isPercent(value.progressPercent)) {
        throw new Error('Backend вернул некорректный прогресс узла.')
    }
    const resultUrl = value.resultUrl
    if (resultUrl !== null && (typeof resultUrl !== 'string' || !resultUrl.startsWith('/api/jobs/'))) {
        throw new Error('Некорректный путь результата ComfyUI.')
    }
    const progressLabel = typeof value.progressLabel === 'string' ? value.progressLabel : null
    const error = typeof value.error === 'string' ? value.error : null
    const elapsedSeconds = typeof value.elapsedSeconds === 'number' && Number.isFinite(value.elapsedSeconds) ? value.elapsedSeconds : null
    return {
        id: value.id, status, currentMessage: value.currentMessage,
        progressPercent: value.progressPercent, progressLabel, resultUrl, filename: value.filename, error, elapsedSeconds,
    }
}

async function requestJson(path: string, signal: AbortSignal, options: RequestInit = {}): Promise<unknown> {
    const response = await fetch(path, { ...options, signal })
    const data: unknown = await response.json()
    if (!response.ok) {
        const message = isRecord(data) && typeof data.error === 'string' ? data.error : `HTTP ${response.status}`
        throw new Error(message)
    }
    return data
}

async function monitorRealJob(
    initialJob: RealJobProgress,
    onUpdate: (progress: RealJobProgress) => void,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    let job = initialJob
    onUpdate(job)
    while (job.status !== 'complete') {
        if (job.status === 'cancelled') {
            return job
        }
        if (job.status === 'error') {
            throw new Error(job.error ?? job.currentMessage)
        }
        if (job.id === null) {
            throw new Error('Backend не вернул идентификатор ComfyUI job.')
        }
        await waitForPoll(signal)
        job = parseJob(await requestJson(`/api/jobs/${encodeURIComponent(job.id)}`, signal))
        onUpdate(job)
    }
    if (job.resultUrl === null) {
        throw new Error('ComfyUI job завершился без видеофайла.')
    }
    return job
}

export async function getRealJob(jobId: string, signal: AbortSignal): Promise<RealJobProgress> {
    return parseJob(await requestJson(`/api/jobs/${encodeURIComponent(jobId)}`, signal))
}

export function resumeRealJob(
    job: RealJobProgress,
    onUpdate: (progress: RealJobProgress) => void,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    return monitorRealJob(job, onUpdate, signal)
}

function isStringArray(value: unknown): value is string[] {
    return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

function uploadFile(file: File, onUpdate: (progress: RealJobProgress) => void, signal: AbortSignal): Promise<string> {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest()
        const uploadId = crypto.randomUUID()
        const report = (percent: number | null) => onUpdate({
            id: null, status: 'uploading', currentMessage: `Передаю на Vast: ${file.name}`,
            progressPercent: percent, progressLabel: 'Передача текущего файла',
            resultUrl: null, filename: '', error: null, elapsedSeconds: null,
        })
        const abort = () => xhr.abort()
        const cleanup = () => signal.removeEventListener('abort', abort)
        xhr.open('PUT', `/api/uploads/${uploadId}`)
        xhr.setRequestHeader('X-Filename', encodeURIComponent(file.name))
        xhr.setRequestHeader('Content-Type', 'application/octet-stream')
        xhr.upload.onprogress = (event) => report(event.lengthComputable ? Math.round(event.loaded / event.total * 100) : null)
        xhr.onerror = () => {
            cleanup()
            reject(new Error(`Не удалось передать ${file.name} на Vast.`))
        }
        xhr.onabort = () => {
            cleanup()
            reject(new DOMException('Передача остановлена', 'AbortError'))
        }
        xhr.onload = () => {
            cleanup()
            try {
                const data: unknown = JSON.parse(xhr.responseText)
                if (!isRecord(data) || xhr.status >= 400 || typeof data.id !== 'string') {
                    const message = isRecord(data) && typeof data.error === 'string' ? data.error : 'Некорректный ответ загрузки файла.'
                    throw new Error(message)
                }
                resolve(data.id)
            } catch (error: unknown) {
                reject(error)
            }
        }
        if (signal.aborted) {
            reject(new DOMException('Передача остановлена', 'AbortError'))
            return
        }
        signal.addEventListener('abort', abort, { once: true })
        report(0)
        xhr.send(file)
    })
}

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isPercent(value: unknown): value is number {
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
}

function waitForPoll(signal: AbortSignal): Promise<void> {
    return new Promise((resolve, reject) => {
        if (signal.aborted) {
            reject(new DOMException('Опрос остановлен', 'AbortError'))
            return
        }
        const abort = () => {
            clearTimeout(timer)
            reject(new DOMException('Опрос остановлен', 'AbortError'))
        }
        const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort)
            resolve()
        }, 1_000)
        signal.addEventListener('abort', abort, { once: true })
    })
}
