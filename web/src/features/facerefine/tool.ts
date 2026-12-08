import type { ToolInfo } from '../../platform/ui'

export const FACEREFINE_TOOL: ToolInfo<'facerefine'> = {
    id: 'facerefine',
    label: 'Исправление лиц',
    summary: 'Находит лицо в каждом кадре, перегенерирует его по кадру персонажа и вставляет обратно. Звук сохраняется.',
    facts: ['покадрово', 'Pika LoRA', '6 шагов lcm'],
}

export const FACEREFINE_BUNDLE_ID = 'facerefine'
