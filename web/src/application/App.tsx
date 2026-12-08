import { For, Show, createMemo, createSignal, onCleanup, onMount } from 'solid-js'
import { ConnectionStatus, createModelBundleController } from '../features/models'
import { OpenH3Workbench } from '../features/open-h3'
import { ViggleTool } from '../features/viggle'
import { FaceRefineTool } from '../features/facerefine'
import { PikaTool } from '../features/pika'
import { UpscaleTool, isUpscaleTool } from '../features/upscale'
import type { UpscaleToolId } from '../features/upscale'
import { TOOL_GROUPS, groupLabel, toolFromHash, toolLabel } from './tools'
import type { ToolId } from './tools'

function App() {
    const models = createModelBundleController()
    const [activeTool, setActiveTool] = createSignal<ToolId>(toolFromHash(window.location.hash))
    const [navOpen, setNavOpen] = createSignal(false)
    // The shared upscale page keeps its inputs while another tool is open.
    const upscaleTool = createMemo<UpscaleToolId>((previous) => {
        const current = activeTool()
        return isUpscaleTool(current) ? current : previous
    }, 'relayvsr')

    const syncWithHash = () => {
        const next = toolFromHash(window.location.hash)
        if (next !== activeTool()) {
            setActiveTool(next)
            window.scrollTo({ top: 0 })
        }
        setNavOpen(false)
    }

    onMount(() => window.addEventListener('hashchange', syncWithHash))
    onCleanup(() => window.removeEventListener('hashchange', syncWithHash))

    return (
        <div class="app">
            <a class="skip-link" href="#main">Перейти к инструменту</a>
            <header class="topbar">
                <div class="topbar__brand">
                    <button
                        class="topbar__menu"
                        type="button"
                        aria-expanded={navOpen()}
                        aria-controls="tool-nav"
                        onClick={() => setNavOpen((open) => !open)}
                    >
                        <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M3.5 6h13M3.5 10h13M3.5 14h13" /></svg>
                        <span class="sr-only">Инструменты</span>
                    </button>
                    <span class="brand">
                        <span class="brand__mark" aria-hidden="true">
                            <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M8 5.5v13l10.5-6.5z" /></svg>
                        </span>
                        <span class="brand__name">Видеомастерская</span>
                    </span>
                </div>
                <ConnectionStatus models={models} />
            </header>

            <Show when={models.realConnection() === false}>
                <p class="demo-banner" role="note">
                    <strong>Демо-режим.</strong> Модели, GPU и сеть не используются: формы можно заполнять, а результат — заглушка, собранная в браузере.
                </p>
            </Show>

            <div class="shell">
                <nav id="tool-nav" class="sidebar" classList={{ 'sidebar--open': navOpen() }} aria-label="Инструменты">
                    <For each={TOOL_GROUPS}>
                        {(group) => (
                            <div class="sidebar__group">
                                <p class="sidebar__heading">{group.label}</p>
                                <ul>
                                    <For each={group.tools}>
                                        {(tool) => (
                                            <li>
                                                <a
                                                    class="sidebar__link"
                                                    href={`#${tool.id}`}
                                                    aria-current={activeTool() === tool.id ? 'page' : undefined}
                                                >
                                                    {tool.label}
                                                </a>
                                            </li>
                                        )}
                                    </For>
                                </ul>
                            </div>
                        )}
                    </For>
                </nav>

                <main id="main" class="workspace" aria-label={toolLabel(activeTool())}>
                    <PikaTool active={activeTool() === 'pika'} kicker={groupLabel('pika')} models={models} />
                    <UpscaleTool toolId={upscaleTool()} active={isUpscaleTool(activeTool())} kicker={groupLabel(upscaleTool())} models={models} />
                    <OpenH3Workbench active={activeTool() === 'open-h3'} kicker={groupLabel('open-h3')} models={models} />
                    <ViggleTool active={activeTool() === 'viggle'} kicker={groupLabel('viggle')} models={models} />
                    <FaceRefineTool active={activeTool() === 'facerefine'} kicker={groupLabel('facerefine')} models={models} />
                </main>
            </div>
        </div>
    )
}

export default App
