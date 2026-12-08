import type { ToolInfo } from '../../platform/ui'

export const VIGGLE_TOOL: ToolInfo<'viggle'> = {
    id: 'viggle',
    label: 'Viggle Remake',
    summary: 'Заменяет людей (swap) или меняет всё остальное (edit) в видео. Движение, камера и звук сохраняются.',
    facts: ['swap · edit', '832×480 · 1344×768', 'ComfyUI · Tela'],
}

/** Each engine and resolution maps to its own bundle; Tela 1344×768 uses the same weights. */
export function viggleBundleId(mode: 'swap' | 'edit'): string {
    return `viggle_remake_${mode}`
}
