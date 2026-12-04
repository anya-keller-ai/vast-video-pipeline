export interface MediaDescriptor {
    name: string
    type: string
}

export interface FileRejection {
    name: string
    reason: string
}

export interface FileBatchValidation {
    accepted: File[]
    rejected: FileRejection[]
}

const VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.webm', '.m4v'])
const IMAGE_EXTENSIONS = new Set(['.jpg', '.jpeg', '.png', '.webp'])
const AUDIO_EXTENSIONS = new Set(['.wav', '.mp3', '.flac', '.m4a', '.ogg', '.aac'])

export function validateVideoFile(file: MediaDescriptor): string | null {
    const hasSupportedMime = isUntypedFile(file) || file.type.startsWith('video/')
    if (VIDEO_EXTENSIONS.has(getExtension(file.name)) && hasSupportedMime) {
        return null
    }
    return 'Поддерживаются видео MP4, WebM и MOV. Выбери видеофайл с одним из этих расширений.'
}

export function isSupportedImage(file: MediaDescriptor): boolean {
    const hasSupportedMime = isUntypedFile(file) || file.type.startsWith('image/')
    return IMAGE_EXTENSIONS.has(getExtension(file.name)) && hasSupportedMime
}

export function validateImageBatch(existingCount: number, candidates: readonly File[], maxImages: number): FileBatchValidation {
    return validateBatch(existingCount, candidates, maxImages, isSupportedImage, {
        unsupported: 'Поддерживаются изображения JPG, PNG и WebP.',
        overLimit: `Можно добавить не больше ${maxImages} изображений.`,
    })
}

export function validateAudioBatch(existingCount: number, candidates: readonly File[], maxAudios: number): FileBatchValidation {
    const isSupportedAudio = (file: MediaDescriptor) => AUDIO_EXTENSIONS.has(getExtension(file.name))
        && (isUntypedFile(file) || file.type.startsWith('audio/'))
    return validateBatch(existingCount, candidates, maxAudios, isSupportedAudio, {
        unsupported: 'Поддерживаются аудио WAV, MP3, FLAC, M4A, OGG и AAC.',
        overLimit: `Можно добавить не больше ${maxAudios} аудио.`,
    })
}

function validateBatch(
    existingCount: number,
    candidates: readonly File[],
    maxCount: number,
    isSupported: (file: MediaDescriptor) => boolean,
    reasons: { unsupported: string; overLimit: string },
): FileBatchValidation {
    const accepted: File[] = []
    const rejected: FileRejection[] = []
    let count = Math.min(Math.max(existingCount, 0), maxCount)
    for (const file of candidates) {
        if (!isSupported(file)) {
            rejected.push({ name: file.name, reason: reasons.unsupported })
        } else if (count >= maxCount) {
            rejected.push({ name: file.name, reason: reasons.overLimit })
        } else {
            accepted.push(file)
            count += 1
        }
    }
    return { accepted, rejected }
}

function isUntypedFile(file: MediaDescriptor): boolean {
    return file.type === '' || file.type === 'application/octet-stream'
}

function getExtension(filename: string): string {
    const lastDot = filename.lastIndexOf('.')
    return lastDot < 0 ? '' : filename.slice(lastDot).toLowerCase()
}
