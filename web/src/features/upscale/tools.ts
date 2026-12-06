import type { ToolInfo } from '../../platform/ui'
import type { ScaleFactor } from './upscale-api'

export type UpscaleToolId = 'relayvsr' | 'interpolation'

export const UPSCALE_TOOLS: readonly ToolInfo<UpscaleToolId>[] = [
    {
        id: 'relayvsr',
        label: 'RelayVSR',
        summary: 'Быстрое увеличение в 2 или 4 раза, подавляет мерцание видео из генераторов. FPS и звук сохраняются.',
        facts: ['×2 / ×4', 'против мерцания'],
    },
    {
        id: 'interpolation',
        label: 'Повышение FPS',
        summary: 'Дорисовывает промежуточные кадры: FPS растёт, длительность и звук остаются прежними.',
        facts: ['RIFE · FILM', '×2 / ×3 кадров'],
    },
]

export type UpscaleEngine =
    | { kind: 'interpolation'; bundleId: string }
    | { kind: 'relayvsr'; bundleIds: Readonly<Record<ScaleFactor, string>> }

export const UPSCALE_ENGINES: Record<UpscaleToolId, UpscaleEngine> = {
    interpolation: { kind: 'interpolation', bundleId: 'frame_interpolation' },
    // The scale comes from the checkpoint pair, so each scale has its own bundle.
    relayvsr: { kind: 'relayvsr', bundleIds: { 2: 'relayvsr_x2', 4: 'relayvsr_x4' } },
}

export function engineBundleId(engine: UpscaleEngine, scale: ScaleFactor): string {
    return engine.kind === 'relayvsr' ? engine.bundleIds[scale] : engine.bundleId
}

export function isUpscaleTool(id: string): id is UpscaleToolId {
    return Object.hasOwn(UPSCALE_ENGINES, id)
}

export function upscaleToolById(id: UpscaleToolId): ToolInfo<UpscaleToolId> {
    const tool = UPSCALE_TOOLS.find((candidate) => candidate.id === id)
    if (tool === undefined) {
        throw new Error(`Unknown upscale tool ${id}`)
    }
    return tool
}
