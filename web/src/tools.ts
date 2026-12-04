import type { FlashVsrVariant, UpscaleModelKey } from './real-connection'

export type ToolId =
    | 'pika'
    | 'seedvr2'
    | 'flashvsr-turbo'
    | 'flashvsr-base'
    | 'realesrgan-x2plus'
    | 'realesrgan-animevideo'
    | 'interpolation'
    | 'context-loop'
    | 'open-h3'

export type UpscaleToolId = Extract<ToolId, 'seedvr2' | 'flashvsr-turbo' | 'flashvsr-base' | 'realesrgan-x2plus' | 'realesrgan-animevideo' | 'interpolation'>

export type ToolGroupId = 'create' | 'enhance' | 'rework'

export interface ToolDefinition {
    id: ToolId
    label: string
    group: ToolGroupId
    summary: string
    facts: readonly string[]
}

export const TOOL_GROUPS: readonly { id: ToolGroupId; label: string }[] = [
    { id: 'create', label: 'Создание' },
    { id: 'enhance', label: 'Улучшение видео' },
    { id: 'rework', label: 'Перерисовка H3' },
]

export const TOOLS: readonly ToolDefinition[] = [
    {
        id: 'pika',
        label: 'Pika H3 Flex',
        group: 'create',
        summary: 'Видео со звуком по промту и референсам: изображения задают внешность, видео — движение.',
        facts: ['Ref2VA', '6 шагов', 'до 9 изображений', '24 fps'],
    },
    {
        id: 'seedvr2',
        label: 'SeedVR2',
        group: 'enhance',
        summary: 'Увеличивает разрешение в 2 или 4 раза. FPS и звук исходника сохраняются.',
        facts: ['3B · 7B · 7B Sharp', '×2 / ×4'],
    },
    {
        id: 'flashvsr-turbo',
        label: 'FlashVSR+ Turbo',
        group: 'enhance',
        summary: 'Быстрое увеличение разрешения в 2 или 4 раза. FPS и звук сохраняются.',
        facts: ['быстрый', '×2 / ×4'],
    },
    {
        id: 'flashvsr-base',
        label: 'FlashVSR+ Base',
        group: 'enhance',
        summary: 'Увеличение разрешения в 2 или 4 раза: качественнее Turbo, но медленнее.',
        facts: ['качество', '×2 / ×4'],
    },
    {
        id: 'realesrgan-x2plus',
        label: 'RealESRGAN x2plus',
        group: 'enhance',
        summary: 'Увеличение в 2 раза для обычного видео. FPS и звук сохраняются.',
        facts: ['общий случай', 'фиксированный ×2'],
    },
    {
        id: 'realesrgan-animevideo',
        label: 'RealESRGAN AnimeVideo-v3',
        group: 'enhance',
        summary: 'Увеличение в 4 раза для аниме и рисованной графики.',
        facts: ['аниме', 'фиксированный ×4'],
    },
    {
        id: 'interpolation',
        label: 'Повышение FPS',
        group: 'enhance',
        summary: 'Дорисовывает промежуточные кадры: FPS растёт, длительность и звук остаются прежними.',
        facts: ['RIFE · FILM', '×2 / ×3 кадров'],
    },
    {
        id: 'context-loop',
        label: 'Context Loop',
        group: 'rework',
        summary: 'Перерисовывает область по видеомаске: белое заменяется, чёрное остаётся как в исходнике.',
        facts: ['Masked Video Inpaint', '24 fps', 'сетка 17k+5'],
    },
    {
        id: 'open-h3',
        label: 'H3 Regenerate',
        group: 'rework',
        summary: 'Пересобирает H3-видео в 2K или 4K одним из четырёх локальных маршрутов ComfyUI.',
        facts: ['4 маршрута', 'без облачного API'],
    },
]

export const DEFAULT_TOOL: ToolId = 'pika'

export function isToolId(value: string): value is ToolId {
    return TOOLS.some((tool) => tool.id === value)
}

export function toolById(id: ToolId): ToolDefinition {
    const tool = TOOLS.find((candidate) => candidate.id === id)
    if (tool === undefined) {
        throw new Error(`Unknown tool ${id}`)
    }
    return tool
}

export function toolFromHash(hash: string): ToolId {
    const id = decodeURIComponent(hash.replace(/^#\/?/, ''))
    return isToolId(id) ? id : DEFAULT_TOOL
}

export type UpscaleEngine =
    | { kind: 'seedvr2'; bundleId: string }
    | { kind: 'flashvsr'; variant: FlashVsrVariant; bundleId: string }
    | { kind: 'fixed'; model: UpscaleModelKey; scale: 2 | 4; bundleId: string }
    | { kind: 'interpolation'; bundleId: string }

export const UPSCALE_ENGINES: Record<UpscaleToolId, UpscaleEngine> = {
    seedvr2: { kind: 'seedvr2', bundleId: 'seedvr2_upscale' },
    'flashvsr-turbo': { kind: 'flashvsr', variant: 'turbo', bundleId: 'flashvsr_plus_turbo' },
    'flashvsr-base': { kind: 'flashvsr', variant: 'base', bundleId: 'flashvsr_plus_base' },
    'realesrgan-x2plus': { kind: 'fixed', model: 'realesrgan_x2plus', scale: 2, bundleId: 'realesrgan_x2plus' },
    'realesrgan-animevideo': { kind: 'fixed', model: 'realesrgan_animevideo_v3', scale: 4, bundleId: 'realesrgan_animevideo_v3' },
    interpolation: { kind: 'interpolation', bundleId: 'frame_interpolation' },
}

export function isUpscaleTool(id: ToolId): id is UpscaleToolId {
    return Object.hasOwn(UPSCALE_ENGINES, id)
}

export const PIKA_BUNDLE_ID = 'pika_h3_flex_ref2va'
