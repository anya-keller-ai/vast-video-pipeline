import { isRecord, postJson, requestJson, uploadFile, waitFor } from '../../platform/http'
import type { JsonValue } from '../../platform/http'

const POLL_INTERVAL_MS = 1_000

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

export type JobProgressListener = (progress: RealJobProgress) => void

/** Body of `POST /api/jobs`; every mode names itself and adds its own fields. */
export type JobRequestBody = { readonly mode: string } & { readonly [field: string]: JsonValue }

/** Uploads one file to the backend and returns its upload id. */
export type UploadToBackend = (file: File) => Promise<string>

export function localJobProgress(status: RealJobProgress['status'], currentMessage: string, error: string | null = null): RealJobProgress {
    return {
        id: null,
        status,
        currentMessage,
        progressPercent: null,
        progressLabel: null,
        resultUrl: null,
        filename: '',
        error,
        elapsedSeconds: null,
    }
}

/**
 * Uploads the job inputs, submits the job and follows it to the end.
 * Inputs uploaded before a failed submission are deleted from the backend.
 */
export async function runJob(
    buildBody: (upload: UploadToBackend) => Promise<JobRequestBody>,
    onUpdate: JobProgressListener,
    signal: AbortSignal,
): Promise<RealJobProgress> {
    const uploadedIds: string[] = []
    let submitted = false
    try {
        const body = await buildBody(async (file) => {
            const id = await uploadJobInput(file, onUpdate, signal)
            uploadedIds.push(id)
            return id
        })
        const initialJob = parseJob(await postJson('/api/jobs', body, signal))
        submitted = true
        return await monitorJob(initialJob, onUpdate, signal)
    } finally {
        if (!submitted) {
            await Promise.all(uploadedIds.map(async (id) => {
                await fetch(`/api/uploads/${encodeURIComponent(id)}`, { method: 'DELETE' }).catch(() => undefined)
            }))
        }
    }
}

export async function cancelJob(jobId: string): Promise<RealJobProgress> {
    const data = await requestJson(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, new AbortController().signal, { method: 'POST' })
    return parseJob(data)
}

export async function getJob(jobId: string, signal: AbortSignal): Promise<RealJobProgress> {
    return parseJob(await requestJson(`/api/jobs/${encodeURIComponent(jobId)}`, signal))
}

export function resumeJob(job: RealJobProgress, onUpdate: JobProgressListener, signal: AbortSignal): Promise<RealJobProgress> {
    return monitorJob(job, onUpdate, signal)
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

async function monitorJob(initialJob: RealJobProgress, onUpdate: JobProgressListener, signal: AbortSignal): Promise<RealJobProgress> {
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
        await waitFor(POLL_INTERVAL_MS, signal)
        job = await getJob(job.id, signal)
        onUpdate(job)
    }
    if (job.resultUrl === null) {
        throw new Error('ComfyUI job завершился без видеофайла.')
    }
    return job
}

async function uploadJobInput(file: File, onUpdate: JobProgressListener, signal: AbortSignal): Promise<string> {
    const report = (percent: number | null) => onUpdate({
        ...localJobProgress('uploading', `Передаю на Vast: ${file.name}`),
        progressPercent: percent,
        progressLabel: 'Передача текущего файла',
    })
    const data = await uploadFile({
        url: `/api/uploads/${crypto.randomUUID()}`,
        file,
        headers: { 'X-Filename': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' },
        signal,
        onProgress: report,
    })
    if (!isRecord(data) || typeof data.id !== 'string') {
        throw new Error('Некорректный ответ загрузки файла.')
    }
    return data.id
}

function isPercent(value: unknown): value is number {
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
}
