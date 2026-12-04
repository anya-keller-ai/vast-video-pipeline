/** Strict Layering rules of web/src: see specs/strict-layering.md. */

export const LAYERS = ['platform', 'features', 'application'] as const
export type Layer = (typeof LAYERS)[number]

export interface Owner {
    layer: Layer
    module: string
}

export interface SourceFile {
    /** Path relative to src, with forward slashes. */
    path: string
    content: string
}

const IMPORT_PATTERNS = [
    /\b(?:import|export)\s[^'"]*?\bfrom\s*['"]([^'"]+)['"]/g,
    /\bimport\s*['"]([^'"]+)['"]/g,
    /\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)/g,
]
const RESOLVE_SUFFIXES = ['', '.ts', '.tsx', '/index.ts', '/index.tsx']
const APPLICATION_MODULE = 'shell'

/** Returns the (layer, module) owning a file, or null for files outside the layout. */
export function ownerOf(path: string): Owner | null {
    const parts = path.split('/')
    const layer = LAYERS.find((candidate) => candidate === parts[0])
    if (layer === undefined) {
        return null
    }
    if (layer === 'application') {
        return parts.length === 2 ? { layer, module: APPLICATION_MODULE } : null
    }
    const module = parts[1]
    return parts.length >= 3 && module !== undefined ? { layer, module } : null
}

export function isPublicEntry(path: string): boolean {
    return /^(platform|features)\/[^/]+\/index\.tsx?$/.test(path)
}

export function importSpecifiers(content: string): string[] {
    return IMPORT_PATTERNS.flatMap((pattern) => Array.from(content.matchAll(pattern), (match) => match[1] ?? ''))
}

/** Resolves a relative specifier against the known source files; external targets return null. */
export function resolveImport(fromPath: string, specifier: string, knownPaths: ReadonlySet<string>): string | null {
    if (!specifier.startsWith('.')) {
        return null
    }
    const segments = fromPath.split('/').slice(0, -1)
    for (const part of specifier.split('/')) {
        if (part === '..') {
            segments.pop()
        } else if (part !== '.') {
            segments.push(part)
        }
    }
    const base = segments.join('/')
    return RESOLVE_SUFFIXES.map((suffix) => `${base}${suffix}`).find((candidate) => knownPaths.has(candidate)) ?? null
}

/** Lists every Strict Layering violation; an empty result means the layout is valid. */
export function findLayeringViolations(files: readonly SourceFile[]): string[] {
    const violations: string[] = []
    const knownPaths = new Set(files.map((file) => file.path))
    const moduleEdges = new Map<string, Set<string>>()

    for (const file of files) {
        const source = ownerOf(file.path)
        if (source === null) {
            violations.push(`${file.path}: файл вне схемы <layer>/<module>/`)
            continue
        }
        const sourceKey = `${source.layer}/${source.module}`
        for (const specifier of importSpecifiers(file.content)) {
            const targetPath = resolveImport(file.path, specifier, knownPaths)
            if (targetPath === null) {
                continue
            }
            const target = ownerOf(targetPath)
            if (target === null) {
                continue
            }
            const delta = LAYERS.indexOf(source.layer) - LAYERS.indexOf(target.layer)
            if (delta !== 0 && delta !== 1) {
                violations.push(`${file.path}: ${source.layer} не может импортировать ${target.layer} (${specifier})`)
            }
            const targetKey = `${target.layer}/${target.module}`
            if (targetKey !== sourceKey) {
                if (!isPublicEntry(targetPath)) {
                    violations.push(`${file.path}: импорт внутреннего файла чужого модуля ${targetPath}`)
                }
                const edges = moduleEdges.get(sourceKey) ?? new Set<string>()
                edges.add(targetKey)
                moduleEdges.set(sourceKey, edges)
            }
        }
    }

    violations.push(...findModuleCycles(moduleEdges))
    return violations
}

function findModuleCycles(edges: ReadonlyMap<string, ReadonlySet<string>>): string[] {
    const cycles: string[] = []
    const state = new Map<string, 'visiting' | 'done'>()
    const visit = (node: string, trail: readonly string[]) => {
        const current = state.get(node)
        if (current === 'done') {
            return
        }
        if (current === 'visiting') {
            cycles.push(`цикл модулей: ${[...trail.slice(trail.indexOf(node)), node].join(' → ')}`)
            return
        }
        state.set(node, 'visiting')
        for (const next of edges.get(node) ?? []) {
            visit(next, [...trail, node])
        }
        state.set(node, 'done')
    }
    for (const node of edges.keys()) {
        visit(node, [])
    }
    return cycles
}
