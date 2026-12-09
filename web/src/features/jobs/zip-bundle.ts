/**
 * Builds a flat, uncompressed ZIP archive in the browser.
 * Inputs are already compressed (images, video, audio), so entries are stored as-is.
 * The archive references the original File blobs and never copies them into memory.
 */

const LOCAL_HEADER_SIGNATURE = 0x04034b50
const CENTRAL_HEADER_SIGNATURE = 0x02014b50
const END_OF_CENTRAL_DIRECTORY_SIGNATURE = 0x06054b50
const UTF8_FLAG = 0x0800
const VERSION_NEEDED = 20
const REGULAR_FILE_MODE = 0o100644
const FIXED_DOS_DATE = 0x0021
const FIXED_DOS_TIME = 0

const CRC_TABLE = buildCrcTable()

interface ZipEntry {
    readonly name: Uint8Array
    readonly file: File
    readonly crc: number
    readonly offset: number
}

/** Packs files into one ZIP blob. File names must be unique and must not contain path separators. */
export async function buildZipBundle(files: readonly File[]): Promise<Blob> {
    const encoder = new TextEncoder()
    const parts: BlobPart[] = []
    const entries: ZipEntry[] = []
    const seen = new Set<string>()
    let offset = 0

    for (const file of files) {
        if (file.name === '' || file.name.includes('/') || file.name.includes('\\') || file.name === '.' || file.name === '..') {
            throw new Error(`Имя файла нельзя положить в архив: ${file.name}`)
        }
        if (seen.has(file.name)) {
            throw new Error(`В архиве не может быть двух файлов с именем ${file.name}.`)
        }
        seen.add(file.name)
        const name = encoder.encode(file.name)
        const crc = await crc32Of(file)
        const header = localHeader(name, file.size, crc)
        parts.push(header, file)
        entries.push({ name, file, crc, offset })
        offset += header.byteLength + file.size
    }

    const centralStart = offset
    const centralParts = entries.map((entry) => {
        const header = centralHeader(entry)
        offset += header.byteLength
        return header
    })
    parts.push(...centralParts)
    parts.push(endOfCentralDirectory(entries.length, offset - centralStart, centralStart))
    return new Blob(parts, { type: 'application/zip' })
}

function localHeader(name: Uint8Array, size: number, crc: number): Uint8Array<ArrayBuffer> {
    const buffer = new ArrayBuffer(30 + name.byteLength)
    const view = new DataView(buffer)
    view.setUint32(0, LOCAL_HEADER_SIGNATURE, true)
    view.setUint16(4, VERSION_NEEDED, true)
    view.setUint16(6, UTF8_FLAG, true)
    view.setUint16(8, 0, true)
    view.setUint16(10, FIXED_DOS_TIME, true)
    view.setUint16(12, FIXED_DOS_DATE, true)
    view.setUint32(14, crc, true)
    view.setUint32(18, size, true)
    view.setUint32(22, size, true)
    view.setUint16(26, name.byteLength, true)
    view.setUint16(28, 0, true)
    new Uint8Array(buffer).set(name, 30)
    return new Uint8Array(buffer)
}

function centralHeader(entry: ZipEntry): Uint8Array<ArrayBuffer> {
    const buffer = new ArrayBuffer(46 + entry.name.byteLength)
    const view = new DataView(buffer)
    view.setUint32(0, CENTRAL_HEADER_SIGNATURE, true)
    view.setUint16(4, VERSION_NEEDED, true)
    view.setUint16(6, VERSION_NEEDED, true)
    view.setUint16(8, UTF8_FLAG, true)
    view.setUint16(10, 0, true)
    view.setUint16(12, FIXED_DOS_TIME, true)
    view.setUint16(14, FIXED_DOS_DATE, true)
    view.setUint32(16, entry.crc, true)
    view.setUint32(20, entry.file.size, true)
    view.setUint32(24, entry.file.size, true)
    view.setUint16(28, entry.name.byteLength, true)
    view.setUint16(30, 0, true)
    view.setUint16(32, 0, true)
    view.setUint16(34, 0, true)
    view.setUint16(36, 0, true)
    view.setUint32(38, (REGULAR_FILE_MODE << 16) >>> 0, true)
    view.setUint32(42, entry.offset, true)
    new Uint8Array(buffer).set(entry.name, 46)
    return new Uint8Array(buffer)
}

function endOfCentralDirectory(count: number, size: number, start: number): Uint8Array<ArrayBuffer> {
    const buffer = new ArrayBuffer(22)
    const view = new DataView(buffer)
    view.setUint32(0, END_OF_CENTRAL_DIRECTORY_SIGNATURE, true)
    view.setUint16(4, 0, true)
    view.setUint16(6, 0, true)
    view.setUint16(8, count, true)
    view.setUint16(10, count, true)
    view.setUint32(12, size, true)
    view.setUint32(16, start, true)
    view.setUint16(20, 0, true)
    return new Uint8Array(buffer)
}

async function crc32Of(file: File): Promise<number> {
    const reader = file.stream().getReader()
    let crc = 0xffffffff
    for (;;) {
        const { done, value } = await reader.read()
        if (done) {
            break
        }
        for (const byte of value) {
            crc = (CRC_TABLE[(crc ^ byte) & 0xff] ?? 0) ^ (crc >>> 8)
        }
    }
    return (crc ^ 0xffffffff) >>> 0
}

function buildCrcTable(): readonly number[] {
    const table: number[] = []
    for (let index = 0; index < 256; index += 1) {
        let value = index
        for (let bit = 0; bit < 8; bit += 1) {
            value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1
        }
        table.push(value >>> 0)
    }
    return table
}
