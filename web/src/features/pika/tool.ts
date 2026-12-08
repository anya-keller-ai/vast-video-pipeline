import type { ToolInfo } from '../../platform/ui'

export const PIKA_TOOL: ToolInfo<'pika'> = {
    id: 'pika',
    label: 'Pika H3 Flex',
    summary: 'Видео со звуком по промту и референсам: изображения задают внешность, видео — движение.',
    facts: ['Ref2VA', '6 шагов', 'до 9 изображений', '24 fps'],
}

/** Each engine and H3 transformer variant has its own model bundle; the Pika LoRA is shared. */
export const PIKA_BUNDLE_IDS = {
    comfyui: { full: 'pika_h3_flex_ref2va', pruned: 'pika_h3_flex_ref2va_pruned' },
    tela: { full: 'pika_h3_flex_ref2va_tela', pruned: 'pika_h3_flex_ref2va_pruned_tela' },
} as const
