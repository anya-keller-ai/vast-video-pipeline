import { OPEN_H3_TOOL } from '../features/open-h3'
import { VIGGLE_TOOL } from '../features/viggle'
import { FACEREFINE_TOOL } from '../features/facerefine'
import { PIKA_TOOL } from '../features/pika'
import { UPSCALE_TOOLS } from '../features/upscale'
import type { UpscaleToolId } from '../features/upscale'

export type ToolId = typeof PIKA_TOOL.id | UpscaleToolId | typeof OPEN_H3_TOOL.id | typeof VIGGLE_TOOL.id | typeof FACEREFINE_TOOL.id

interface NavigationTool {
    id: ToolId
    label: string
}

export interface ToolGroup {
    id: 'create' | 'enhance' | 'rework'
    label: string
    tools: readonly NavigationTool[]
}

/** Order and grouping of the workbench navigation. */
export const TOOL_GROUPS: readonly ToolGroup[] = [
    { id: 'create', label: 'Создание', tools: [PIKA_TOOL] },
    { id: 'enhance', label: 'Улучшение видео', tools: UPSCALE_TOOLS },
    { id: 'rework', label: 'Перерисовка', tools: [OPEN_H3_TOOL, VIGGLE_TOOL, FACEREFINE_TOOL] },
]

const DEFAULT_TOOL: ToolId = PIKA_TOOL.id

export function toolLabel(id: ToolId): string {
    return groupOf(id).tools.find((tool) => tool.id === id)?.label ?? id
}

export function groupLabel(id: ToolId): string {
    return groupOf(id).label
}

export function toolFromHash(hash: string): ToolId {
    const id = decodeURIComponent(hash.replace(/^#\/?/, ''))
    return TOOL_GROUPS.flatMap((group) => group.tools).find((tool) => tool.id === id)?.id ?? DEFAULT_TOOL
}

function groupOf(id: ToolId): ToolGroup {
    const group = TOOL_GROUPS.find((candidate) => candidate.tools.some((tool) => tool.id === id))
    if (group === undefined) {
        throw new Error(`Tool ${id} is not in the navigation`)
    }
    return group
}
