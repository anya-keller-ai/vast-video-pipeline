import { For, Show, createEffect, createSignal, onCleanup } from 'solid-js'
import type { JSX } from 'solid-js'
import { validateVideoFile } from './mock-pipeline'
import {
    cancelRealJob,
    getOpenH3Readiness,
    runRealOpenH3,
} from './real-connection'
import type { OpenH3Readiness, OpenH3Route, RealJobProgress } from './real-connection'

interface OpenH3WorkbenchProps {
    active: boolean
    realConnection: boolean
    renderModelBundleSetup: (bundleId: string) => JSX.Element
}

const ROUTE_BUNDLE_IDS: Record<OpenH3Route, string> = {
    nvidia_regenerate_2k: 'nvidia_regenerate_2k',
    open_h3_ic_2k: 'open_h3_ic',
    open_h3_ic_4k: 'open_h3_ic',
    latent_upscale_2k_to_4k: 'open_h3_latent_upscale_2k_to_4k',
}

const ROUTE_OPTIONS: readonly {
    id: OpenH3Route
    title: string
    direction: string
    input: string
    promptRequired: boolean
}[] = [
    {
        id: 'nvidia_regenerate_2k',
        title: 'NVIDIA Regenerate',
        direction: '768p → 2K · 2560×1440',
        input: 'H3 draft MP4 · 1344×768 · 24 FPS',
        promptRequired: true,
    },
    {
        id: 'open_h3_ic_2k',
        title: 'Open-H3 IC',
        direction: '768p → 2K · 2560×1440',
        input: 'H3 draft MP4 · 1344×768 · 24 FPS',
        promptRequired: true,
    },
    {
        id: 'open_h3_ic_4k',
        title: 'Open-H3 IC',
        direction: '768p → 4K · 3840×2176',
        input: 'H3 draft MP4 · 1344×768 · 24 FPS',
        promptRequired: true,
    },
    {
        id: 'latent_upscale_2k_to_4k',
        title: 'Latent upscale',
        direction: '2K → 4K · 2560×1440 → 3840×2176',
        input: 'H3 video MP4 · 2560×1440 · 24 FPS',
        promptRequired: false,
    },
]

function isAbortError(error: unknown): boolean {
    return error instanceof DOMException && error.name === 'AbortError'
}

function createProgress(
    status: RealJobProgress['status'],
    currentMessage: string,
    error: string | null = null,
): RealJobProgress {
    return {
        id: null,
        status,
        currentMessage,
        progressPercent: null,
        progressLabel: null,
        resultUrl: null,
        filename: '',
        error,
        elapsedSeconds: null,
    }
}

function readinessItems(readiness: OpenH3Readiness | null) {
    if (readiness === null) return []
    return [
        ...readiness.missingNodes.map((value) => `Узел: ${value}`),
        ...readiness.missingModels.map((value) => `Модель: ${value}`),
        ...readiness.schemaIssues,
        ...readiness.licenseIssues,
    ]
}

export function OpenH3Workbench(props: OpenH3WorkbenchProps) {
    const [route, setRoute] = createSignal<OpenH3Route>('nvidia_regenerate_2k')
    const [sourceVideo, setSourceVideo] = createSignal<File | null>(null)
    const [sourceError, setSourceError] = createSignal<string | null>(null)
    const [prompt, setPrompt] = createSignal('')
    const [licenseAcknowledged, setLicenseAcknowledged] = createSignal(false)
    const [readiness, setReadiness] = createSignal<OpenH3Readiness | null>(null)
    const [readinessLoading, setReadinessLoading] = createSignal(false)
    const [readinessError, setReadinessError] = createSignal<string | null>(null)
    const [job, setJob] = createSignal<RealJobProgress | null>(null)
    const [cancelPending, setCancelPending] = createSignal(false)
    let readinessController: AbortController | null = null
    let jobController: AbortController | null = null

    const selectedRoute = () => ROUTE_OPTIONS.find((option) => option.id === route())
    const promptRequired = () => selectedRoute()?.promptRequired === true
    const busy = () => {
        const status = job()?.status
        return status === 'uploading' || status === 'queued' || status === 'running'
    }
    const canRun = () => props.realConnection
        && readiness()?.ready === true
        && sourceVideo() !== null
        && sourceError() === null
        && licenseAcknowledged()
        && (!promptRequired() || prompt().trim().length > 0)
        && !busy()

    const refreshReadiness = async (selectedRouteId: OpenH3Route) => {
        if (!props.realConnection) return
        readinessController?.abort()
        const controller = new AbortController()
        readinessController = controller
        setReadinessLoading(true)
        setReadinessError(null)
        try {
            setReadiness(await getOpenH3Readiness(selectedRouteId, controller.signal))
        } catch (error: unknown) {
            if (!isAbortError(error)) {
                setReadiness(null)
                setReadinessError(
                    error instanceof Error
                        ? error.message
                        : 'Не удалось проверить H3 workflow.',
                )
            }
        } finally {
            if (readinessController === controller) {
                readinessController = null
                setReadinessLoading(false)
            }
        }
    }

    createEffect(() => {
        const selectedRouteId = route()
        if (props.active && props.realConnection) {
            void refreshReadiness(selectedRouteId)
        } else {
            readinessController?.abort()
            setReadiness(null)
            setReadinessLoading(false)
        }
    })

    onCleanup(() => {
        readinessController?.abort()
        jobController?.abort()
    })

    const chooseVideo = (files: FileList | null) => {
        const file = files?.item(0)
        if (file === null || file === undefined) return
        if (!file.name.toLowerCase().endsWith('.mp4')) {
            setSourceError('Нужен файл MP4.')
            setSourceVideo(null)
            return
        }
        const error = validateVideoFile(file)
        setSourceError(error)
        setSourceVideo(error === null ? file : null)
        setJob(null)
    }

    const start = () => {
        const file = sourceVideo()
        if (!canRun() || file === null) return
        const controller = new AbortController()
        jobController = controller
        setCancelPending(false)
        setJob(createProgress('uploading', 'Передаю исходное видео локальному ComfyUI.'))
        void runRealOpenH3({
            route: route(),
            sourceVideo: file,
            prompt: promptRequired() ? prompt() : '',
            licenseAcknowledged: licenseAcknowledged(),
        }, setJob, controller.signal)
            .then((progress) => setJob(progress))
            .catch((error: unknown) => {
                if (isAbortError(error)) {
                    setJob(createProgress('cancelled', 'Передача остановлена.'))
                } else {
                    const message = error instanceof Error
                        ? error.message
                        : 'Не удалось выполнить H3 workflow.'
                    setJob(createProgress('error', message, message))
                }
            })
            .finally(() => {
                if (jobController === controller) jobController = null
                setCancelPending(false)
            })
    }

    const cancel = () => {
        const current = job()
        if (current === null || !busy()) return
        if (current.id === null) {
            jobController?.abort()
            return
        }
        setCancelPending(true)
        void cancelRealJob(current.id)
            .then((progress) => setJob(progress))
            .catch((error: unknown) => {
                const message = error instanceof Error
                    ? error.message
                    : 'Не удалось отменить job.'
                setJob((state) => state === null ? state : { ...state, error: message })
            })
            .finally(() => setCancelPending(false))
    }

    const refresh = () => void refreshReadiness(route())
    const jobTone = () => {
        const status = job()?.status
        if (status === 'complete') return 'context-loop-status-chip--ready'
        if (status === 'error') return 'context-loop-status-chip--error'
        if (status === 'uploading' || status === 'queued' || status === 'running') {
            return 'context-loop-status-chip--active'
        }
        return ''
    }
    const workflowHref = () => `/api/open-h3/workflows/${encodeURIComponent(route())}`

    return (
        <section
            id="open-h3-panel"
            class="context-loop-panel open-h3-panel"
            role="tabpanel"
            aria-labelledby="family-tab-open-h3"
            hidden={!props.active}
        >
            <div class="context-loop-heading open-h3-heading">
                <div>
                    <p class="section-kicker">Локальные ComfyUI workflows</p>
                    <h2>H3 Regenerate</h2>
                    <p>Выбери один из четырёх маршрутов. Загрузка моделей начинается только по явной кнопке в комплекте маршрута; cloud API не используется.</p>
                </div>
                <a class="context-loop-download" href={workflowHref()} download={`H3-${route()}.json`}>
                    Скачать выбранный workflow JSON
                </a>
            </div>

            <div class="context-loop-layout open-h3-layout">
                <div class="context-loop-form open-h3-form">
                    <fieldset class="open-h3-routes" disabled={busy()}>
                        <legend class="context-loop-label">Маршрут</legend>
                        <div class="open-h3-route-list">
                            <For each={ROUTE_OPTIONS}>
                                {(option) => (
                                    <label
                                        class="open-h3-route"
                                        classList={{ 'open-h3-route--selected': route() === option.id }}
                                    >
                                        <input
                                            type="radio"
                                            name="open-h3-route"
                                            value={option.id}
                                            checked={route() === option.id}
                                            onChange={() => {
                                                setRoute(option.id)
                                                setJob(null)
                                            }}
                                        />
                                        <span>
                                            <strong>{option.title}</strong>
                                            <span>{option.direction}</span>
                                            <small>{option.input}</small>
                                        </span>
                                    </label>
                                )}
                            </For>
                        </div>
                    </fieldset>

                    <div class="context-loop-file open-h3-file">
                        <label for="open-h3-source">
                            <strong>Исходное видео</strong>
                            <span>{selectedRoute()?.input}</span>
                            <span class="context-loop-file__name">
                                {sourceVideo()?.name ?? 'Файл не выбран'}
                            </span>
                            <input
                                id="open-h3-source"
                                type="file"
                                accept="video/mp4,.mp4"
                                disabled={busy()}
                                onChange={(event) => chooseVideo(event.currentTarget.files)}
                            />
                        </label>
                        <Show when={sourceError()}>
                            {(error) => <p class="context-loop-error" role="alert">{error()}</p>}
                        </Show>
                        <Show when={route() === 'open_h3_ic_2k' || route() === 'open_h3_ic_4k'}>
                            <p class="context-loop-note">Open-H3 IC требует число кадров 5 + 17×k: от 124 до 362 кадров при 24 FPS.</p>
                        </Show>
                    </div>

                    <Show when={promptRequired()}>
                        <label class="context-loop-field open-h3-prompt" for="open-h3-prompt">
                            <span class="context-loop-label">Ручной prompt</span>
                            <textarea
                                id="open-h3-prompt"
                                value={prompt()}
                                disabled={busy()}
                                placeholder="Опиши, что должно сохраниться или измениться в кадре."
                                onInput={(event) => setPrompt(event.currentTarget.value)}
                            />
                        </label>
                    </Show>

                    <label class="open-h3-license">
                        <input
                            type="checkbox"
                            checked={licenseAcknowledged()}
                            disabled={!props.realConnection || busy()}
                            onChange={(event) => setLicenseAcknowledged(event.currentTarget.checked)}
                        />
                        <span>Я проверила применимость лицензий MiniMax H3 и производных в своей территории.</span>
                    </label>
                    <p class="context-loop-note">Подтверждение пользователя не снимает блокировку, если отдельная лицензия веса или территория ещё не проверена.</p>

                    <div class="context-loop-actions">
                        <button
                            class="context-loop-button context-loop-button--primary"
                            type="button"
                            disabled={!canRun()}
                            onClick={start}
                        >
                            Запустить H3 workflow
                        </button>
                        <Show when={busy()}>
                            <button
                                class="context-loop-button"
                                type="button"
                                disabled={cancelPending()}
                                onClick={cancel}
                            >
                                {cancelPending() ? 'Отменяю…' : 'Отменить job'}
                            </button>
                        </Show>
                    </div>
                    <Show when={!props.realConnection}>
                        <p class="context-loop-note" role="status">Для проверки runtime нужен реальный локальный backend; mock не обращается к ComfyUI.</p>
                    </Show>
                </div>

                <aside class="context-loop-status open-h3-status" aria-live="polite">
                    <div class="context-loop-status__heading">
                        <div>
                            <p class="section-kicker">Проверка перед запуском</p>
                            <h3>Готовность маршрута</h3>
                        </div>
                        <button
                            class="context-loop-refresh"
                            type="button"
                            disabled={!props.realConnection || readinessLoading() || busy()}
                            onClick={refresh}
                        >
                            {readinessLoading() ? 'Проверяю…' : 'Проверить'}
                        </button>
                    </div>
                    <p class={`context-loop-message ${readiness()?.ready ? 'context-loop-message--ready' : 'context-loop-message--blocked'}`} role="status">
                        {readinessError()
                            ?? readiness()?.message
                            ?? (props.realConnection
                                ? 'Открой вкладку в реальном режиме для проверки локального ComfyUI.'
                                : 'В mock-режиме readiness не запрашивается.')}
                    </p>
                    <Show when={readinessLoading()}>
                        <p class="context-loop-note">Проверяю node classes, точные model choices и dotted DynamicCombo V3 fields.</p>
                    </Show>
                    <Show when={readinessItems(readiness()).length > 0}>
                        <ul class="context-loop-missing">
                            <For each={readinessItems(readiness())}>
                                {(item) => <li>{item}</li>}
                            </For>
                        </ul>
                    </Show>
                    <Show when={props.active}>
                        {props.renderModelBundleSetup(ROUTE_BUNDLE_IDS[route()])}
                    </Show>
                    <p class="context-loop-note">Workflow отправляется только в loopback ComfyUI и только при пустой известной очереди. Неизвестные схемы и неподтверждённые лицензии блокируют job.</p>
                    <Show when={job()}>
                        {(current) => (
                            <div class="context-loop-job">
                                <div class="context-loop-job__heading">
                                    <span>{current().currentMessage}</span>
                                    <span class={`context-loop-status-chip ${jobTone()}`}>{current().status}</span>
                                </div>
                                <Show when={current().progressPercent !== null}>
                                    <progress max="100" value={current().progressPercent ?? 0} />
                                </Show>
                                <Show when={current().error}>
                                    {(error) => <p role="alert">{error()}</p>}
                                </Show>
                                <Show when={current().resultUrl}>
                                    {(url) => <video class="context-loop-result" controls src={url()} />}
                                </Show>
                            </div>
                        )}
                    </Show>
                </aside>
            </div>
        </section>
    )
}
