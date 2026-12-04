import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { findLayeringViolations, importSpecifiers } from './layering'
import type { SourceFile } from './layering'

const SRC_ROOT = fileURLToPath(new URL('..', import.meta.url))
const SOURCE_EXTENSIONS = ['.ts', '.tsx', '.css']

/** Builds an import line without leaving a real import pattern in this file's own source. */
function importLine(clause: string, specifier: string): string {
    return [clause, 'from', `'${specifier}'`].join(' ')
}

function readSources(directory: string): SourceFile[] {
    return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
        const fullPath = join(directory, entry.name)
        if (entry.isDirectory()) {
            return readSources(fullPath)
        }
        if (!SOURCE_EXTENSIONS.some((extension) => entry.name.endsWith(extension))) {
            return []
        }
        return [{ path: relative(SRC_ROOT, fullPath).split(sep).join('/'), content: readFileSync(fullPath, 'utf8') }]
    })
}

describe('Strict Layering of web/src', () => {
    it('keeps every import within the same layer or one layer down, through public APIs and without cycles', () => {
        expect(findLayeringViolations(readSources(SRC_ROOT))).toEqual([])
    })

    it('reads static, type-only, side-effect and dynamic imports', () => {
        expect(importSpecifiers([
            importLine('import { a }', './a'),
            importLine('import type { B }', '../b'),
            importLine('export { c }', './c'),
            ['import', "'./styles.css'"].join(' '),
            ['const d = await import(', "'./d'", ')'].join(''),
        ].join('\n'))).toEqual(['./a', '../b', './c', './styles.css', './d'])
    })

    it('rejects skipped layers, upward imports, deep imports, cycles and unowned files', () => {
        const files: SourceFile[] = [
            { path: 'platform/ui/index.ts', content: importLine('import { App }', '../../application/App') },
            { path: 'platform/http/index.ts', content: '' },
            { path: 'features/jobs/index.ts', content: importLine('import { x }', '../models') },
            { path: 'features/models/index.ts', content: importLine('import { y }', '../jobs') },
            { path: 'features/pika/PikaTool.tsx', content: importLine('import { z }', '../models/internal') },
            { path: 'features/models/internal.ts', content: '' },
            { path: 'application/App.tsx', content: importLine('import { requestJson }', '../platform/http') },
            { path: 'stray.ts', content: '' },
        ]
        const violations = findLayeringViolations(files)
        expect(violations).toEqual(expect.arrayContaining([
            expect.stringContaining('platform/ui/index.ts: platform не может импортировать application'),
            expect.stringContaining('application/App.tsx: application не может импортировать platform'),
            expect.stringContaining('features/pika/PikaTool.tsx: импорт внутреннего файла чужого модуля'),
            expect.stringContaining('цикл модулей'),
            expect.stringContaining('stray.ts: файл вне схемы'),
        ]))
    })
})
