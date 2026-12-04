const RU_LOCALE = 'ru-RU'
const KIBIBYTE = 1024
const MEBIBYTE = KIBIBYTE ** 2
const GIBIBYTE = KIBIBYTE ** 3

export function formatBytes(bytes: number): string {
    if (bytes >= GIBIBYTE) {
        return `${new Intl.NumberFormat(RU_LOCALE, { maximumFractionDigits: 1 }).format(bytes / GIBIBYTE)} ГиБ`
    }
    if (bytes >= MEBIBYTE) {
        return `${new Intl.NumberFormat(RU_LOCALE, { maximumFractionDigits: 0 }).format(bytes / MEBIBYTE)} МиБ`
    }
    return `${new Intl.NumberFormat(RU_LOCALE, { maximumFractionDigits: 0 }).format(bytes / KIBIBYTE)} КиБ`
}

export function formatDownloadSpeed(bytesPerSecond: number | null): string {
    if (bytesPerSecond === null || !Number.isFinite(bytesPerSecond) || bytesPerSecond <= 0) {
        return 'рассчитывается…'
    }
    const kibibytesPerSecond = bytesPerSecond / KIBIBYTE
    const useMebibytes = kibibytesPerSecond >= KIBIBYTE
    const formatter = new Intl.NumberFormat(RU_LOCALE, { maximumFractionDigits: useMebibytes ? 1 : 0 })
    return useMebibytes
        ? `${formatter.format(kibibytesPerSecond / KIBIBYTE)} МиБ/с`
        : `${formatter.format(kibibytesPerSecond)} КиБ/с`
}

export function formatDownloadEta(secondsRemaining: number | null): string {
    if (secondsRemaining === null || !Number.isFinite(secondsRemaining) || secondsRemaining <= 0) {
        return 'рассчитывается…'
    }
    const totalSeconds = Math.ceil(secondsRemaining)
    if (totalSeconds < 60) {
        return `~${totalSeconds} с`
    }
    const totalMinutes = Math.ceil(totalSeconds / 60)
    if (totalMinutes < 60) {
        return `~${totalMinutes} мин`
    }
    const hours = Math.floor(totalMinutes / 60)
    const minutes = totalMinutes % 60
    return minutes === 0 ? `~${hours} ч` : `~${hours} ч ${minutes} мин`
}

export function formatElapsed(totalMilliseconds: number): string {
    const totalSeconds = Math.floor(Math.max(totalMilliseconds, 0) / 1000)
    const hours = Math.floor(totalSeconds / 3600)
    const minutes = Math.floor((totalSeconds % 3600) / 60)
    const seconds = totalSeconds % 60
    const mm = String(minutes).padStart(2, '0')
    const ss = String(seconds).padStart(2, '0')
    return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`
}
