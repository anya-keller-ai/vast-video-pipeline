import { For, Show, createMemo, createSignal, onCleanup, onMount } from 'solid-js'
import { ContextLoopWorkbench } from './ContextLoopWorkbench'
import { createModelBundleController } from './model-bundle-controller'
import { OpenH3Workbench } from './OpenH3Workbench'
import { PikaTool } from './PikaTool'
import { TOOL_GROUPS, TOOLS, isUpscaleTool, toolById, toolFromHash } from './tools'
import type { ToolId, UpscaleToolId } from './tools'
import { UpscaleTool } from './UpscaleTool'
import { buttonStyles } from './ui'

function App() {
    const models = createModelBundleController()
    const [activeTool, setActiveTool] = createSignal<ToolId>(toolFromHash(window.location.hash))
    const [navOpen, setNavOpen] = createSignal(false)
    // The shared upscale page keeps its inputs while another tool is open.
    const upscaleTool = createMemo<UpscaleToolId>((previous) => {
        const current = activeTool()
        return isUpscaleTool(current) ? current : previous
    }, 'seedvr2')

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

    const readyCount = () => models.snapshot()?.bundles.filter((bundle) => bundle.phase === 'ready').length ?? 0
    const bundleCount = () => models.snapshot()?.bundles.length ?? 0
    const connection = () => {
        const real = models.realConnection()
        if (real === null) return { tone: 'pending', text: 'Подключаюсь к мастерской…' }
        return real
            ? { tone: 'live', text: 'Vast · реальные модели и GPU' }
            : { tone: 'demo', text: 'Демо-режим' }
    }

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
                <div class="topbar__status">
                    <span class={`connection connection--${connection().tone}`}>
                        <span class="connection__dot" aria-hidden="true" />
                        {connection().text}
                    </span>
                    <span class="topbar__count">Моделей готово: {readyCount()} из {bundleCount()}</span>
                    <button class={buttonStyles({ tone: 'quiet', size: 'small' })} type="button" onClick={() => models.reload()}>
                        <span class="topbar__label-long">Обновить статус</span>
                        <span class="topbar__label-short">Обновить</span>
                    </button>
                </div>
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
                                    <For each={TOOLS.filter((tool) => tool.group === group.id)}>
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

                <main id="main" class="workspace" aria-label={toolById(activeTool()).label}>
                    <PikaTool active={activeTool() === 'pika'} models={models} />
                    <UpscaleTool toolId={upscaleTool()} active={isUpscaleTool(activeTool())} models={models} />
                    <ContextLoopWorkbench active={activeTool() === 'context-loop'} models={models} />
                    <OpenH3Workbench active={activeTool() === 'open-h3'} models={models} />
                </main>
            </div>
        </div>
    )
}

export default App
