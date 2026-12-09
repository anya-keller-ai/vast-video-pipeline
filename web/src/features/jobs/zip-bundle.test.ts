import { describe, expect, it } from 'vitest'

import { buildZipBundle } from './zip-bundle'

async function bytesOf(blob: Blob): Promise<Uint8Array> {
    return new Uint8Array(await blob.arrayBuffer())
}

function readUint32(bytes: Uint8Array, offset: number): number {
    return new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength).getUint32(offset, true)
}

function readUint16(bytes: Uint8Array, offset: number): number {
    return new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength).getUint16(offset, true)
}

describe('buildZipBundle', () => {
    it('writes a stored archive with the CRC32 of each entry', async () => {
        const archive = await buildZipBundle([new File(['123456789'], 'check.txt', { type: 'text/plain' })])
        const bytes = await bytesOf(archive)

        expect(readUint32(bytes, 0)).toBe(0x04034b50)
        expect(readUint16(bytes, 8)).toBe(0)
        expect(readUint32(bytes, 14)).toBe(0xcbf43926)
        expect(readUint32(bytes, 18)).toBe(9)
        const eocd = bytes.byteLength - 22
        expect(readUint32(bytes, eocd)).toBe(0x06054b50)
        expect(readUint16(bytes, eocd + 8)).toBe(1)
        expect(readUint16(bytes, eocd + 10)).toBe(1)
    })

    it('keeps every file name and points central entries at their local headers', async () => {
        const archive = await buildZipBundle([
            new File(['aa'], 'char-1_2.png'),
            new File(['bbb'], 'clip.mp4'),
        ])
        const bytes = await bytesOf(archive)
        const eocd = bytes.byteLength - 22
        const centralOffset = readUint32(bytes, eocd + 16)

        expect(readUint16(bytes, eocd + 8)).toBe(2)
        expect(readUint32(bytes, centralOffset)).toBe(0x02014b50)
        const secondCentral = centralOffset + 46 + 'char-1_2.png'.length
        expect(readUint32(bytes, secondCentral)).toBe(0x02014b50)
        expect(readUint32(bytes, secondCentral + 42)).toBe(30 + 'char-1_2.png'.length + 2)
    })

    it('rejects names that would leave the archive root', async () => {
        await expect(buildZipBundle([new File(['x'], '../evil.png')])).rejects.toThrow()
        await expect(buildZipBundle([new File(['x'], 'sub\\evil.png')])).rejects.toThrow()
    })

    it('rejects duplicate names', async () => {
        await expect(buildZipBundle([new File(['x'], 'a.png'), new File(['y'], 'a.png')])).rejects.toThrow()
    })
})
