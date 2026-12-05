import type { ToolInfo } from '../../platform/ui'
import type { FlashVsrVariant, ScaleFactor, UpscaleModelKey } from './upscale-api'

export type UpscaleToolId = 'seedvr2' | 'flashvsr-turbo' | 'flashvsr-base' | 'relayvsr' | 'realesrgan-x2plus' | 'realesrgan-animevideo' | 'interpolation'

export const UPSCALE_TOOLS: readonly ToolInfo<UpscaleToolId>[] = [
    {
        id: 'seedvr2',
        label: 'SeedVR2',
        summary: 'Увеличивает разрешение в 2 или 4 раза. FPS и звук исходника сохраняются.',
        facts: ['3B · 7B · 7B Sharp', '×2 / ×4'],
    },
    {
        id: 'flashvsr-turbo',
        label: 'FlashVSR+ Turbo',
        summary: 'Быстрое увеличение разрешения в 2 или 4 раза. FPS и звук сохраняются.',
        facts: ['быстрый', '×2 / ×4'],
    },
    {
        id: 'flashvsr-base',
        label: 'FlashVSR+ Base',
        summary: 'Увеличение разрешения в 2 или 4 раза: качественнее Turbo, но медленнее.',
        facts: ['качество', '×2 / ×4'],
    },
    {
        id: 'relayvsr',
        label: 'RelayVSR',
        summary: 'Быстрое увеличение в 2 или 4 раза, подавляет мерцание видео из генераторов. FPS и звук сохраняются.',
        facts: ['×2 / ×4', 'против мерцания'],
    },
    {
        id: 'realesrgan-x2plus',
        label: 'RealESRGAN x2plus',
        summary: 'Увеличение в 2 раза для обычного видео. FPS и звук сохраняются.',
        facts: ['общий случай', 'фиксированный ×2'],
    },
    {
        id: 'realesrgan-animevideo',
        label: 'RealESRGAN AnimeVideo-v3',
        summary: 'Увеличение в 4 раза для аниме и рисованной графики.',
        facts: ['аниме', 'фиксированный ×4'],
    },
    {
        id: 'interpolation',
        label: 'Повышение FPS',
        summary: 'Дорисовывает промежуточные кадры: FPS растёт, длительность и звук остаются прежними.',
        facts: ['RIFE · FILM', '×2 / ×3 кадров'],
    },
]

export type UpscaleEngine =
    | { kind: 'seedvr2'; bundleId: string }
    | { kind: 'flashvsr'; variant: FlashVsrVariant; bundleId: string }
    | { kind: 'fixed'; model: UpscaleModelKey; scale: ScaleFactor; bundleId: string }
    | { kind: 'interpolation'; bundleId: string }
    | { kind: 'relayvsr'; bundleIds: Readonly<Record<ScaleFactor, string>> }

export const UPSCALE_ENGINES: Record<UpscaleToolId, UpscaleEngine> = {
    seedvr2: { kind: 'seedvr2', bundleId: 'seedvr2_upscale' },
    'flashvsr-turbo': { kind: 'flashvsr', variant: 'turbo', bundleId: 'flashvsr_plus_turbo' },
    'flashvsr-base': { kind: 'flashvsr', variant: 'base', bundleId: 'flashvsr_plus_base' },
    'realesrgan-x2plus': { kind: 'fixed', model: 'realesrgan_x2plus', scale: 2, bundleId: 'realesrgan_x2plus' },
    'realesrgan-animevideo': { kind: 'fixed', model: 'realesrgan_animevideo_v3', scale: 4, bundleId: 'realesrgan_animevideo_v3' },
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
