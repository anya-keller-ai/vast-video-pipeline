export const DEFAULT_CONCURRENCY = 4
export const MIN_PART_BYTES = 4 * 1024 * 1024
export const MAX_PART_ATTEMPTS = 3

export interface VerifiedDownloadOptions {
    concurrency?: number
    signal?: AbortSignal
    fetchImpl?: typeof fetch
}

export interface VerifiedDownload {
    blob: Blob
    sha256: string
}

interface RangeInfo {
    totalBytes: number
    expectedSha256: string
}

function parseTotalBytes(contentRange: string | null): number | null {
    const match = /^bytes \d+-\d+\/(\d+)$/.exec(contentRange ?? '')
    if (match === null) {
        return null
    }
    const total = Number(match[1])
    return Number.isSafeInteger(total) && total > 0 ? total : null
}

function isSha256(value: string | null): value is string {
    return value !== null && /^[0-9a-f]{64}$/.test(value)
}

export function planParts(totalBytes: number, concurrency: number): { start: number; end: number }[] {
    const count = Math.max(1, Math.min(concurrency, Math.floor(totalBytes / MIN_PART_BYTES) || 1))
    const size = Math.ceil(totalBytes / count)
    const parts: { start: number; end: number }[] = []
    for (let start = 0; start < totalBytes; start += size) {
        parts.push({ start, end: Math.min(totalBytes, start + size) - 1 })
    }
    return parts
}

async function probeRange(url: string, fetchImpl: typeof fetch, signal?: AbortSignal): Promise<RangeInfo> {
    const response = await fetchImpl(url, { headers: { Range: 'bytes=0-0' }, signal: signal ?? null })
    const totalBytes = parseTotalBytes(response.headers.get('Content-Range'))
    const expectedSha256 = response.headers.get('X-Content-SHA256')
    await response.body?.cancel()
    if (totalBytes === null) {
        throw new Error('Сервер не отдал размер файла: скачивание без проверки запрещено.')
    }
    if (!isSha256(expectedSha256)) {
        throw new Error('Сервер не отдал SHA-256 файла: скачивание без проверки запрещено.')
    }
    return { totalBytes, expectedSha256 }
}

async function fetchPart(
    url: string,
    part: { start: number; end: number },
    fetchImpl: typeof fetch,
    signal?: AbortSignal,
): Promise<Blob> {
    let lastError: unknown = null
    for (let attempt = 1; attempt <= MAX_PART_ATTEMPTS; attempt += 1) {
        try {
            const response = await fetchImpl(url, {
                headers: { Range: `bytes=${part.start}-${part.end}` },
                signal: signal ?? null,
            })
            if (response.status !== 206) {
                throw new Error(`Часть ${part.start}-${part.end} отдана с кодом ${response.status}.`)
            }
            const blob = await response.blob()
            if (blob.size !== part.end - part.start + 1) {
                throw new Error(`Часть ${part.start}-${part.end} имеет неверный размер.`)
            }
            return blob
        } catch (error: unknown) {
            if (signal?.aborted === true) {
                throw error
            }
            lastError = error
        }
    }
    throw lastError instanceof Error ? lastError : new Error('Не удалось загрузить часть файла.')
}

async function sha256Hex(blob: Blob): Promise<string> {
    const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
    return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export async function downloadVerified(
    url: string,
    options: VerifiedDownloadOptions = {},
): Promise<VerifiedDownload> {
    const fetchImpl = options.fetchImpl ?? fetch
    const concurrency = Math.max(1, options.concurrency ?? DEFAULT_CONCURRENCY)
    const info = await probeRange(url, fetchImpl, options.signal)
    const parts = planParts(info.totalBytes, concurrency)
    const blobs = await Promise.all(
        parts.map((part) => fetchPart(url, part, fetchImpl, options.signal)),
    )
    const blob = new Blob(blobs, { type: 'video/mp4' })
    if (blob.size !== info.totalBytes) {
        throw new Error('Размер собранного файла не совпадает с сервером.')
    }
    const sha256 = await sha256Hex(blob)
    if (sha256 !== info.expectedSha256) {
        throw new Error('SHA-256 не совпадает: файл повреждён, сохранение отменено.')
    }
    return { blob, sha256 }
}
