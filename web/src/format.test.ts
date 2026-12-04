import { describe, expect, it } from 'vitest'
import { formatBytes, formatDownloadEta, formatDownloadSpeed, formatElapsed } from './format'

describe('interface formatting', () => {
    it('formats file sizes for a Russian-language interface', () => {
        expect(formatBytes(1024)).toBe('1 КиБ')
        expect(formatBytes(1024 ** 2)).toBe('1 МиБ')
        expect(formatBytes(1024 ** 3)).toBe('1 ГиБ')
    })

    it('formats download speed and waits for a measurable rate', () => {
        expect(formatDownloadSpeed(null)).toBe('рассчитывается…')
        expect(formatDownloadSpeed(512 * 1024)).toBe('512 КиБ/с')
        expect(formatDownloadSpeed(3.5 * 1024 ** 2)).toBe('3,5 МиБ/с')
    })

    it('formats remaining download time', () => {
        expect(formatDownloadEta(0)).toBe('рассчитывается…')
        expect(formatDownloadEta(42)).toBe('~42 с')
        expect(formatDownloadEta(600)).toBe('~10 мин')
        expect(formatDownloadEta(7_200)).toBe('~2 ч')
        expect(formatDownloadEta(7_500)).toBe('~2 ч 5 мин')
    })

    it('formats elapsed job time', () => {
        expect(formatElapsed(65_000)).toBe('01:05')
        expect(formatElapsed(3_725_000)).toBe('1:02:05')
        expect(formatElapsed(-1)).toBe('00:00')
    })
})
