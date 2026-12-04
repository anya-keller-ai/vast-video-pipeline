import type { ToolInfo } from '../../platform/ui'

export const PIKA_TOOL: ToolInfo<'pika'> = {
    id: 'pika',
    label: 'Pika H3 Flex',
    summary: 'Видео со звуком по промту и референсам: изображения задают внешность, видео — движение.',
    facts: ['Ref2VA', '6 шагов', 'до 9 изображений', '24 fps'],
}

export const PIKA_BUNDLE_ID = 'pika_h3_flex_ref2va'
