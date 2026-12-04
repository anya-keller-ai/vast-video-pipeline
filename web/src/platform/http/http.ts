/** JSON-compatible value accepted in request bodies. */
export type JsonValue = string | number | boolean | null | readonly JsonValue[] | { readonly [key: string]: JsonValue }

const POLL_ABORT_MESSAGE = 'Опрос остановлен'
const UPLOAD_ABORT_MESSAGE = 'Передача остановлена'

export function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function isStringArray(value: unknown): value is string[] {
    return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

/** Fetches JSON and turns a non-2xx response into an Error with the backend message. */
export async function requestJson(path: string, signal: AbortSignal, options: RequestInit = {}): Promise<unknown> {
    const response = await fetch(path, { ...options, signal })
    const data: unknown = await response.json()
    if (!response.ok) {
        const message = isRecord(data) && typeof data.error === 'string' ? data.error : `HTTP ${response.status}`
        throw new Error(message)
    }
    return data
}

export function postJson(path: string, body: JsonValue, signal: AbortSignal): Promise<unknown> {
    return requestJson(path, signal, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    })
}

/** Resolves after the delay or rejects with AbortError when the signal fires first. */
export function waitFor(durationMs: number, signal: AbortSignal): Promise<void> {
    return new Promise((resolve, reject) => {
        if (signal.aborted) {
            reject(new DOMException(POLL_ABORT_MESSAGE, 'AbortError'))
            return
        }
        const abort = () => {
            clearTimeout(timer)
            reject(new DOMException(POLL_ABORT_MESSAGE, 'AbortError'))
        }
        const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort)
            resolve()
        }, durationMs)
        signal.addEventListener('abort', abort, { once: true })
    })
}

export interface UploadRequest {
    url: string
    file: File
    headers: Readonly<Record<string, string>>
    signal: AbortSignal
    /** Percent of the current transfer, or null when the size is unknown. */
    onProgress: (percent: number | null) => void
}

/** PUTs a file with progress events and returns the parsed JSON response. */
export function uploadFile(request: UploadRequest): Promise<unknown> {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest()
        const abort = () => xhr.abort()
        const cleanup = () => request.signal.removeEventListener('abort', abort)
        xhr.open('PUT', request.url)
        for (const [name, value] of Object.entries(request.headers)) {
            xhr.setRequestHeader(name, value)
        }
        xhr.upload.onprogress = (event) => request.onProgress(event.lengthComputable ? Math.round(event.loaded / event.total * 100) : null)
        xhr.onerror = () => {
            cleanup()
            reject(new Error(`Не удалось передать ${request.file.name}.`))
        }
        xhr.onabort = () => {
            cleanup()
            reject(new DOMException(UPLOAD_ABORT_MESSAGE, 'AbortError'))
        }
        xhr.onload = () => {
            cleanup()
            try {
                const data: unknown = JSON.parse(xhr.responseText)
                if (xhr.status >= 400) {
                    const message = isRecord(data) && typeof data.error === 'string' ? data.error : `HTTP ${xhr.status}`
                    throw new Error(message)
                }
                resolve(data)
            } catch (error: unknown) {
                reject(error)
            }
        }
        if (request.signal.aborted) {
            reject(new DOMException(UPLOAD_ABORT_MESSAGE, 'AbortError'))
            return
        }
        request.signal.addEventListener('abort', abort, { once: true })
        request.onProgress(0)
        xhr.send(request.file)
    })
}
