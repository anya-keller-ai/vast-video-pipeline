import { For } from 'solid-js'
import type { JSX } from 'solid-js'
import { TOOL_GROUPS } from './tools'
import type { ToolDefinition } from './tools'

interface ToolPageProps {
    tool: ToolDefinition
    active: boolean
    panelId: string
    actions?: JSX.Element
    aside: JSX.Element
    children: JSX.Element
}

/** Shared frame of every tool: header, form column and status column. */
export function ToolPage(props: ToolPageProps) {
    const groupLabel = () => TOOL_GROUPS.find((group) => group.id === props.tool.group)?.label ?? ''

    return (
        <section id={props.panelId} class="tool" aria-labelledby={`${props.panelId}-title`} hidden={!props.active}>
            <header class="tool__header">
                <div class="tool__heading">
                    <p class="tool__kicker">{groupLabel()}</p>
                    <h1 id={`${props.panelId}-title`}>{props.tool.label}</h1>
                    <p class="tool__summary">{props.tool.summary}</p>
                    <ul class="tool__facts" aria-label="Коротко о модели">
                        <For each={props.tool.facts}>{(fact) => <li>{fact}</li>}</For>
                    </ul>
                </div>
                <div class="tool__actions">{props.actions}</div>
            </header>
            <div class="tool__layout">
                <div class="tool__main">{props.children}</div>
                <aside class="tool__aside" aria-label={`Модели и результат: ${props.tool.label}`}>{props.aside}</aside>
            </div>
        </section>
    )
}
