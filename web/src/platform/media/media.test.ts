import { describe, expect, it } from 'vitest'
import { isSupportedImage, validateAudioBatch, validateImageBatch, validateVideoFile } from './media'

describe('media file validation', () => {
    it('accepts supported video formats and rejects incompatible files', () => {
        expect(validateVideoFile({ name: 'reference.mp4', type: 'video/mp4' })).toBeNull()
        expect(validateVideoFile({ name: 'reference.webm', type: 'video/webm' })).toBeNull()
        expect(validateVideoFile({ name: 'reference.mov', type: 'video/quicktime' })).toBeNull()
        expect(validateVideoFile({ name: 'reference.gif', type: 'image/gif' })).not.toBeNull()
        expect(validateVideoFile({ name: 'reference.mp4', type: 'image/png' })).not.toBeNull()
    })

    it('accepts images up to the limit and explains rejected files', () => {
        const acceptedFile = new File([], 'reference.webp', { type: 'image/webp' })
        const extraFile = new File([], 'extra.png', { type: 'image/png' })
        const invalidFile = new File([], 'animation.gif', { type: 'image/gif' })
        const result = validateImageBatch(8, [acceptedFile, extraFile, invalidFile], 9)

        expect(result.accepted).toEqual([acceptedFile])
        expect(result.rejected).toHaveLength(2)
        expect(result.rejected[0]?.reason).toContain('не больше 9')
        expect(result.rejected[1]?.reason).toContain('JPG, PNG и WebP')
    })

    it('accepts audio up to the limit and explains rejected files', () => {
        const accepted = new File([], 'voice.wav', { type: 'audio/wav' })
        const extra = new File([], 'extra.mp3', { type: 'audio/mpeg' })
        const invalid = new File([], 'clip.mp4', { type: 'video/mp4' })
        const result = validateAudioBatch(2, [accepted, extra, invalid], 3)

        expect(result.accepted).toEqual([accepted])
        expect(result.rejected).toHaveLength(2)
        expect(result.rejected[0]?.reason).toContain('не больше 3')
        expect(result.rejected[1]?.reason).toContain('WAV, MP3')
    })

    it('recognises images by extension and MIME type', () => {
        expect(isSupportedImage({ name: 'a.PNG', type: '' })).toBe(true)
        expect(isSupportedImage({ name: 'a.png', type: 'video/mp4' })).toBe(false)
    })
})
