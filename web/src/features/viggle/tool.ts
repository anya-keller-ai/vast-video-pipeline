import type { ToolInfo } from '../../platform/ui'

export const VIGGLE_TOOL: ToolInfo<'viggle'> = {
    id: 'viggle',
    label: 'Viggle Remake',
    summary: 'Заменяет людей (swap) или меняет всё остальное (edit) в видео. Движение, камера и звук сохраняются.',
    facts: ['swap · edit', '832×480', 'ComfyUI'],
}

/** Each mode maps to its own ComfyUI model bundle. */
export function viggleBundleId(mode: 'swap' | 'edit'): string {
    return `viggle_remake_${mode}`
}
