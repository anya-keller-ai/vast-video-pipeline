import { For, Show, createEffect, createSignal, onCleanup } from 'solid-js'
import { isAbortError, isJobBusy, realProgressView } from './job-runner'
import { validateVideoFile } from './mock-pipeline'
import type { ModelBundleController } from './model-bundle-controller'
import { ModelsCard } from './ModelsCard'
import { cancelRealJob, getOpenH3Readiness, runRealOpenH3 } from './real-connection'
import type { OpenH3Readiness, OpenH3Route, RealJobProgress } from './real-connection'
import { ResultPanel } from './ResultPanel'
import { ToolPage } from './ToolPage'
import { toolById } from './tools'
import { FilePicker, FormSection, Notice, RadioCards, RunBar, SelectedMedia, buttonStyles } from './ui'

const ROUTE_BUNDLE_IDS: Record<OpenH3Route, string> = {
    nvidia_regenerate_2k: 'nvidia_regenerate_2k',
    open_h3_ic_2k: 'open_h3_ic',
    open_h3_ic_4k: 'open_h3_ic',
    latent_upscale_2k_to_4k: 'open_h3_latent_upscale_2k_to_4k',
}

interface RouteOption {
    value: OpenH3Route
    title: string
    description: string
    meta: string
    promptRequired: boolean
}

const ROUTE_OPTIONS: readonly RouteOption[] = [
    {
        value: 'nvidia_regenerate_2k',
        title: 'NVIDIA Regenerate',
        description: '768p → 2K · 2560×1440',
        meta: 'Вход: H3 MP4 1344×768, 24 fps',
        promptRequired: true,
    },
    {
        value: 'open_h3_ic_2k',
        title: 'Open-H3 IC',
        description: '768p → 2K · 2560×1440',
        meta: 'Вход: H3 MP4 1344×768, 24 fps',
        promptRequired: true,
    },
    {
        value: 'open_h3_ic_4k',
        title: 'Open-H3 IC',
        description: '768p → 4K · 3840×2176',
        meta: 'Вход: H3 MP4 1344×768, 24 fps',
        promptRequired: true,
    },
    {
        value: 'latent_upscale_2k_to_4k',
        title: 'Latent upscale',
        description: '2K → 4K · 2560×1440 → 3840×2176',
        meta: 'Вход: H3 MP4 2560×1440, 24 fps',
        promptRequired: false,
    },
]

function readinessItems(readiness: OpenH3Readiness | null): string[] {
    if (readiness === null) return []
    return [
        ...readiness.missingNodes.map((value) => `Узел: ${value}`),
        ...readiness.missingModels.map((value) => `Модель: ${value}`),
        ...readiness.schemaIssues,
        ...readiness.licenseIssues,
    ]
}

function localProgress(status: RealJobProgress['status'], currentMessage: string, error: string | null = null): RealJobProgress {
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

export function OpenH3Workbench(props: { active: boolean; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
    const [route, setRoute] = createSignal<OpenH3Route>('nvidia_regenerate_2k')
    const [sourceVideo, setSourceVideo] = createSignal<File | null>(null)
    const [sourceError, setSourceError] = createSignal<string | null>(null)
    const [prompt, setPrompt] = createSignal('')
    const [licenseAcknowledged, setLicenseAcknowledged] = createSignal(false)
    const [readiness, setReadiness] = createSignal<OpenH3Readiness | null>(null)
    const [readinessLoading, setReadinessLoading] = createSignal(false)
    const [readinessError, setReadinessError] = createSignal<string | null>(null)
    const [job, setJob] = createSignal<RealJobProgress | null>(null)
    const [startedAtMs, setStartedAtMs] = createSignal<number | null>(null)
    const [finishedAtMs, setFinishedAtMs] = createSignal<number | null>(null)
    const [cancelPending, setCancelPending] = createSignal(false)
    let readinessController: AbortController | null = null
    let jobController: AbortController | null = null

    const selectedRoute = () => ROUTE_OPTIONS.find((option) => option.value === route())
    const promptRequired = () => selectedRoute()?.promptRequired === true
    const isIcRoute = () => route() === 'open_h3_ic_2k' || route() === 'open_h3_ic_4k'
    const busy = () => isJobBusy(job()?.status ?? 'idle')

    const blockedReason = (): string | null => {
        if (!real()) return 'H3 Regenerate работает только с реальным backend: демо-режим не обращается к ComfyUI.'
        if (readinessLoading()) return 'Проверяю маршрут в локальном ComfyUI…'
        if (readiness()?.ready !== true) return 'Маршрут ещё не готов — смотри проверку в правой колонке.'
        if (sourceVideo() === null) return 'Добавь исходное видео MP4.'
        if (promptRequired() && prompt().trim().length === 0) return 'Напиши промт для этого маршрута.'
        if (!licenseAcknowledged()) return 'Подтверди проверку лицензий.'
        return null
    }

    const refreshReadiness = async (selected: OpenH3Route) => {
        if (!real()) return
        readinessController?.abort()
        const controller = new AbortController()
        readinessController = controller
        setReadinessLoading(true)
        setReadinessError(null)
        try {
            setReadiness(await getOpenH3Readiness(selected, controller.signal))
        } catch (error: unknown) {
            if (!isAbortError(error)) {
                setReadiness(null)
                setReadinessError(error instanceof Error ? error.message : 'Не удалось проверить H3 workflow.')
            }
        } finally {
            if (readinessController === controller) {
                readinessController = null
                setReadinessLoading(false)
            }
        }
    }

    createEffect(() => {
        const selected = route()
        if (props.active && real()) {
            void refreshReadiness(selected)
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

    const resetResult = () => {
        if (busy()) return
        setJob(null)
        setStartedAtMs(null)
        setFinishedAtMs(null)
    }

    const chooseVideo = (files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const error = file.name.toLowerCase().endsWith('.mp4') ? validateVideoFile(file) : 'Нужен файл MP4.'
        setSourceError(error)
        if (error === null) setSourceVideo(file)
        resetResult()
    }

    const start = () => {
        const file = sourceVideo()
        if (blockedReason() !== null || busy() || file === null) return
        const controller = new AbortController()
        jobController = controller
        setCancelPending(false)
        setStartedAtMs(Date.now())
        setFinishedAtMs(null)
        setJob(localProgress('uploading', 'Передаю исходное видео локальному ComfyUI.'))
        void runRealOpenH3({
            route: route(),
            sourceVideo: file,
            prompt: promptRequired() ? prompt() : '',
            licenseAcknowledged: licenseAcknowledged(),
        }, setJob, controller.signal)
            .then((progress) => setJob(progress))
            .catch((error: unknown) => {
                if (isAbortError(error)) {
                    setJob(localProgress('cancelled', 'Передача остановлена.'))
                } else {
                    const message = error instanceof Error ? error.message : 'Не удалось выполнить H3 workflow.'
                    setJob(localProgress('error', message, message))
                }
            })
            .finally(() => {
                if (jobController === controller) jobController = null
                setCancelPending(false)
                setFinishedAtMs(Date.now())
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
                const message = error instanceof Error ? error.message : 'Не удалось отменить задачу.'
                setJob((state) => state === null ? state : { ...state, error: message })
            })
            .finally(() => setCancelPending(false))
    }

    const workflowHref = () => `/api/open-h3/workflows/${encodeURIComponent(route())}`

    return (
        <ToolPage
            tool={toolById('open-h3')}
            active={props.active}
            panelId="tool-open-h3"
            actions={
                <a class={buttonStyles({ tone: 'secondary', size: 'small' })} href={workflowHref()} download={`H3-${route()}.json`}>
                    Скачать выбранный workflow JSON
                </a>
            }
            aside={
                <>
                    <section class="card" aria-label="Проверка маршрута">
                        <header class="card__header">
                            <h2 class="card__title">Проверка маршрута</h2>
                            <button
                                class={buttonStyles({ tone: 'quiet', size: 'small' })}
                                type="button"
                                disabled={!real() || readinessLoading() || busy()}
                                onClick={() => void refreshReadiness(route())}
                            >
                                {readinessLoading() ? 'Проверяю…' : 'Проверить'}
                            </button>
                        </header>
                        <Show when={real()} fallback={
                            <p class="card__muted" role="status">В демо-режиме проверка не запрашивается: нужен реальный локальный backend.</p>
                        }>
                            <Show when={readinessLoading()}>
                                <p class="card__muted" role="status">Проверяю классы узлов, точные имена моделей и поля DynamicCombo V3…</p>
                            </Show>
                            <Show when={readinessError()} fallback={
                                <Show when={readiness()}>
                                    {(snapshot) => <Notice tone={snapshot().ready ? 'success' : 'warning'} role="status">{snapshot().message}</Notice>}
                                </Show>
                            }>
                                {(error) => <Notice tone="danger" role="alert">{error()}</Notice>}
                            </Show>
                            <Show when={readinessItems(readiness()).length > 0}>
                                <ul class="issue-list">
                                    <For each={readinessItems(readiness())}>{(item) => <li>{item}</li>}</For>
                                </ul>
                            </Show>
                        </Show>
                        <p class="card__footnote">Workflow отправляется только в loopback ComfyUI и только при пустой очереди. Неизвестные схемы и неподтверждённые лицензии блокируют запуск.</p>
                    </section>
                    <ModelsCard bundleId={ROUTE_BUNDLE_IDS[route()]} models={props.models} />
                    <ResultPanel
                        label="Результат H3 Regenerate"
                        emptyHint="Здесь появится видео в 2K или 4K."
                        view={realProgressView(job(), { startedAtMs: startedAtMs(), finishedAtMs: finishedAtMs(), cancelling: cancelPending() })}
                        onCancel={cancel}
                    />
                </>
            }
        >
            <RadioCards
                name="open-h3-route"
                legend="Маршрут"
                options={ROUTE_OPTIONS}
                value={route()}
                disabled={busy()}
                columns={2}
                onChange={(next) => {
                    setRoute(next)
                    resetResult()
                }}
            />

            <FormSection step={1} title="Исходное видео" description={selectedRoute()?.meta}>
                <FilePicker
                    id="open-h3-source"
                    label="Видео MP4"
                    hint="MP4 · один файл"
                    accept="video/mp4,.mp4"
                    disabled={busy()}
                    error={sourceError()}
                    onFiles={chooseVideo}
                />
                <Show when={sourceVideo()} keyed>
                    {(file) => <SelectedMedia file={file} kind="video" disabled={busy()} onRemove={() => {
                        setSourceVideo(null)
                        setSourceError(null)
                        resetResult()
                    }} />}
                </Show>
                <Show when={isIcRoute()}>
                    <p class="field__help">Open-H3 IC требует число кадров 5 + 17×k: от 124 до 362 кадров при 24 fps.</p>
                </Show>
            </FormSection>

            <Show when={promptRequired()}>
                <FormSection step={2} title="Промт" description="Опиши, что должно сохраниться или измениться в кадре.">
                    <div class="field">
                        <label class="field__label" for="open-h3-prompt">Промт для маршрута</label>
                        <textarea
                            id="open-h3-prompt"
                            class="textarea"
                            value={prompt()}
                            rows={5}
                            disabled={busy()}
                            placeholder="Например: сохранить лица и свет, добавить детали ткани…"
                            onInput={(event) => setPrompt(event.currentTarget.value)}
                        />
                    </div>
                </FormSection>
            </Show>

            <FormSection step={promptRequired() ? 3 : 2} title="Лицензии">
                <label class="checkbox">
                    <input
                        type="checkbox"
                        checked={licenseAcknowledged()}
                        disabled={!real() || busy()}
                        onChange={(event) => setLicenseAcknowledged(event.currentTarget.checked)}
                    />
                    <span>Я проверила применимость лицензий MiniMax H3 и производных в своей территории.</span>
                </label>
                <p class="field__help">Подтверждение не снимает блокировку, если отдельная лицензия веса или территория ещё не проверены.</p>
            </FormSection>

            <RunBar
                id="open-h3-run"
                label="Запустить H3 workflow"
                busyLabel="Обрабатываю…"
                busy={busy()}
                blockedReason={blockedReason()}
                note="Cloud API не используется: всё выполняется в локальном ComfyUI."
                onRun={start}
            />
        </ToolPage>
    )
}
