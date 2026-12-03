import { For, Show, createEffect, createSignal, onCleanup } from 'solid-js'
import type { JSX } from 'solid-js'
import {
    cancelRealJob,
    getContextLoopReadiness,
    getRealJob,
    resumeRealJob,
    runRealContextLoop,
} from './real-connection'
import { downloadVerified } from './parallel-download'
import type {
    ContextLoopReadiness,
    ContextLoopWorkflow,
    RealJobProgress,
} from './real-connection'
import { validateVideoFile } from './mock-pipeline'

interface ContextLoopWorkbenchProps {
    active: boolean
    realConnection: boolean
    renderModelBundleSetup: (bundleId: string) => JSX.Element
}

const WORKFLOW_BUNDLE_IDS: Record<ContextLoopWorkflow, string> = {
    masked_video_inpaint: 'context_loop_masked_video_inpaint',
    ref2v_masked_video_inpaint: 'context_loop_ref2v_masked_video_inpaint',
}

const WORKFLOW_OPTIONS: readonly { value: ContextLoopWorkflow; label: string }[] = [
    { value: 'masked_video_inpaint', label: 'Masked Video Inpaint' },
    { value: 'ref2v_masked_video_inpaint', label: 'Ref2V Masked Video Inpaint' },
]

const JOB_STORAGE_KEY = 'context-loop.job-id'

function storedJobId(): string | null {
    try {
        return window.localStorage.getItem(JOB_STORAGE_KEY)
    } catch {
        return null
    }
}

function rememberJobId(jobId: string | null): void {
    try {
        if (jobId === null) {
            window.localStorage.removeItem(JOB_STORAGE_KEY)
        } else {
            window.localStorage.setItem(JOB_STORAGE_KEY, jobId)
        }
    } catch {
        // localStorage can be unavailable; recovery is then simply skipped.
    }
}

function isAbortError(error: unknown): boolean {
    return error instanceof DOMException && error.name === 'AbortError'
}

function isSupportedImage(file: File): boolean {
    const extension = file.name.split('.').at(-1)?.toLowerCase()
    return ['image/png', 'image/jpeg', 'image/webp'].includes(file.type)
        || ['png', 'jpg', 'jpeg', 'webp'].includes(extension ?? '')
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

export function ContextLoopWorkbench(props: ContextLoopWorkbenchProps) {
    const [workflow, setWorkflow] = createSignal<ContextLoopWorkflow>('masked_video_inpaint')
    const [sourceVideo, setSourceVideo] = createSignal<File | null>(null)
    const [maskVideo, setMaskVideo] = createSignal<File | null>(null)
    const [referenceImage, setReferenceImage] = createSignal<File | null>(null)
    const [prompt, setPrompt] = createSignal('')
    const [readiness, setReadiness] = createSignal<ContextLoopReadiness | null>(null)
    const [readinessLoading, setReadinessLoading] = createSignal(false)
    const [readinessError, setReadinessError] = createSignal<string | null>(null)
    const [sourceError, setSourceError] = createSignal<string | null>(null)
    const [maskError, setMaskError] = createSignal<string | null>(null)
    const [referenceError, setReferenceError] = createSignal<string | null>(null)
    const [job, setJob] = createSignal<RealJobProgress | null>(null)
    const [cancelPending, setCancelPending] = createSignal(false)
    const [downloadError, setDownloadError] = createSignal<string | null>(null)
    let readinessController: AbortController | null = null
    let jobController: AbortController | null = null

    const busy = () => {
        const status = job()?.status
        return status === 'uploading' || status === 'queued' || status === 'running'
    }
    const needsReference = () => workflow() === 'ref2v_masked_video_inpaint'
    const canRun = () => props.realConnection
        && readiness()?.ready === true
        && sourceVideo() !== null
        && maskVideo() !== null
        && prompt().trim().length > 0
        && sourceError() === null
        && maskError() === null
        && referenceError() === null
        && (!needsReference() || referenceImage() !== null)
        && !busy()

    const refreshReadiness = async (selectedWorkflow: ContextLoopWorkflow) => {
        if (!props.realConnection) return
        readinessController?.abort()
        const controller = new AbortController()
        readinessController = controller
        setReadinessLoading(true)
        setReadinessError(null)
        try {
            setReadiness(await getContextLoopReadiness(selectedWorkflow, controller.signal))
        } catch (error: unknown) {
            if (!isAbortError(error)) {
                setReadiness(null)
                setReadinessError(error instanceof Error ? error.message : 'Не удалось проверить Context Loop.')
            }
        } finally {
            if (readinessController === controller) {
                readinessController = null
                setReadinessLoading(false)
            }
        }
    }

    createEffect(() => {
        if (props.active && props.realConnection) {
            void refreshReadiness(workflow())
        }

        createEffect(() => {
            if (!props.active || !props.realConnection || jobController !== null) return
            const jobId = storedJobId()
            if (jobId === null) return
            const controller = new AbortController()
            jobController = controller
            void getRealJob(jobId, controller.signal)
                .then((progress) => {
                    setJob(progress)
                    if (progress.status === 'queued' || progress.status === 'running') {
                        return resumeRealJob(progress, setJob, controller.signal).then((final) => setJob(final))
                    }
                    return undefined
                })
                .catch((error: unknown) => {
                    if (!isAbortError(error)) {
                        rememberJobId(null)
                        setJob(null)
                    }
                })
                .finally(() => {
                    if (jobController === controller) jobController = null
                })
        })
    })

    onCleanup(() => {
        readinessController?.abort()
        jobController?.abort()
    })

    const chooseVideo = (kind: 'source' | 'mask', files: FileList | null) => {
        const file = files?.item(0)
        if (file === null || file === undefined) return
        const error = validateVideoFile(file)
        if (kind === 'source') {
            setSourceError(error)
            setSourceVideo(error === null ? file : null)
        } else {
            setMaskError(error)
            setMaskVideo(error === null ? file : null)
        }
        setJob(null)
    }

    const saveVerifiedResult = async (url: string | null, filename: string) => {
        if (url === null) return
        setDownloadError(null)
        try {
            const { blob } = await downloadVerified(url)
            const objectUrl = URL.createObjectURL(blob)
            const anchor = document.createElement('a')
            anchor.href = objectUrl
            anchor.download = filename
            anchor.click()
            window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0)
        } catch (error: unknown) {
            setDownloadError(error instanceof Error ? error.message : 'Не удалось скачать результат.')
        }
    }

    const start = () => {
        const source = sourceVideo()
        const mask = maskVideo()
        const reference = referenceImage()
        if (!canRun() || source === null || mask === null) return
        const controller = new AbortController()
        jobController = controller
        setCancelPending(false)
        setJob(createProgress('uploading', 'Подготавливаю передачу файлов.'))
        rememberJobId(null)
        void runRealContextLoop({
            workflow: workflow(),
            sourceVideo: source,
            maskVideo: mask,
            referenceImage: reference,
            prompt: prompt(),
        }, setJob, controller.signal)
            .then((progress) => setJob(progress))
            .catch((error: unknown) => {
                if (isAbortError(error)) {
                    setJob(createProgress('cancelled', 'Передача остановлена.'))
                } else {
                    const message = error instanceof Error ? error.message : 'Не удалось выполнить Context Loop.'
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
                const message = error instanceof Error ? error.message : 'Не удалось отменить job.'
                setJob((state) => state === null ? state : { ...state, error: message })
            })
            .finally(() => setCancelPending(false))
    }

    const statusTone = () => {
        const current = job()?.status
        return current === 'complete' ? 'ready'
            : current === 'error' || current === 'cancelled' ? 'error'
                : current === 'running' || current === 'queued' || current === 'uploading' ? 'active'
                    : 'waiting'
    }

    return (
        <section
            id="context-loop-panel"
            class="context-loop-panel"
            role="tabpanel"
            aria-labelledby="family-tab-context-loop"
            hidden={!props.active}
        >
            <div class="context-loop-heading">
                <div>
                    <p class="section-kicker">Pinned ComfyUI workflow</p>
                    <h2>Context Loop</h2>
                    <p>Видеомаска задаёт, где перерисовывать кадры: белое — заменить, чёрное — сохранить.</p>
                </div>
                <span class="context-loop-version">H3 · 24 FPS</span>
            </div>

            <div class="context-loop-layout">
                <div class="context-loop-form">
                    <label class="context-loop-field" for="context-loop-workflow">
                        <span class="context-loop-label">Режим</span>
                        <select
                            id="context-loop-workflow"
                            value={workflow()}
                            disabled={busy()}
                            onChange={(event) => {
                                const next = event.currentTarget.value as ContextLoopWorkflow
                                setWorkflow(next)
                                if (next === 'masked_video_inpaint') setReferenceImage(null)
                                setReadiness(null)
                                setJob(null)
                            }}
                        >
                            <For each={WORKFLOW_OPTIONS}>
                                {(option) => <option value={option.value}>{option.label}</option>}
                            </For>
                        </select>
                    </label>

                    <div class="context-loop-file-grid">
                        <div class="context-loop-file">
                            <label for="context-loop-source">
                                <span class="context-loop-label">Исходное видео</span>
                                <span class="context-loop-file__name">{sourceVideo()?.name ?? 'Выберите видео с аудиодорожкой'}</span>
                            </label>
                            <input
                                id="context-loop-source"
                                type="file"
                                accept="video/mp4,video/webm,video/quicktime,.m4v"
                                disabled={busy()}
                                onChange={(event) => {
                                    chooseVideo('source', event.currentTarget.files)
                                    event.currentTarget.value = ''
                                }}
                            />
                            <Show when={sourceError()}>{(error) => <span class="field-error">{error()}</span>}</Show>
                            <Show when={sourceVideo() !== null}>
                                <button type="button" class="context-loop-remove" disabled={busy()} onClick={() => {
                                    setSourceVideo(null)
                                    setSourceError(null)
                                    setJob(null)
                                }}>Убрать</button>
                            </Show>
                        </div>
                        <div class="context-loop-file">
                            <label for="context-loop-mask">
                                <span class="context-loop-label">Mask-video</span>
                                <span class="context-loop-file__name">{maskVideo()?.name ?? 'Синхронное чёрно-белое видео'}</span>
                            </label>
                            <input
                                id="context-loop-mask"
                                type="file"
                                accept="video/mp4,video/webm,video/quicktime,.m4v"
                                disabled={busy()}
                                onChange={(event) => {
                                    chooseVideo('mask', event.currentTarget.files)
                                    event.currentTarget.value = ''
                                }}
                            />
                            <Show when={maskError()}>{(error) => <span class="field-error">{error()}</span>}</Show>
                            <Show when={maskVideo() !== null}>
                                <button type="button" class="context-loop-remove" disabled={busy()} onClick={() => {
                                    setMaskVideo(null)
                                    setMaskError(null)
                                    setJob(null)
                                }}>Убрать</button>
                            </Show>
                        </div>
                    </div>

                    <Show when={needsReference()}>
                        <div class="context-loop-file context-loop-file--reference">
                            <label for="context-loop-reference">
                                <span class="context-loop-label">Изображение-референс · Ref2V</span>
                                <span class="context-loop-file__name">{referenceImage()?.name ?? 'PNG, JPEG или WebP'}</span>
                            </label>
                            <input
                                id="context-loop-reference"
                                type="file"
                                accept="image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp"
                                disabled={busy()}
                                onChange={(event) => {
                                    const file = event.currentTarget.files?.item(0) ?? null
                                    const valid = file === null || isSupportedImage(file)
                                    setReferenceError(valid ? null : 'Референс должен быть PNG, JPEG или WebP.')
                                    setReferenceImage(valid ? file : null)
                                    setJob(null)
                                    event.currentTarget.value = ''
                                }}
                            />
                            <Show when={referenceError()}>{(error) => <span class="field-error">{error()}</span>}</Show>
                            <Show when={referenceImage() !== null}>
                                <button type="button" class="context-loop-remove" disabled={busy()} onClick={() => {
                                    setReferenceImage(null)
                                    setReferenceError(null)
                                    setJob(null)
                                }}>Убрать</button>
                            </Show>
                        </div>
                    </Show>

                    <label class="context-loop-field" for="context-loop-prompt">
                        <span class="context-loop-label">Что изменить</span>
                        <textarea
                            id="context-loop-prompt"
                            value={prompt()}
                            maxLength={8000}
                            rows={5}
                            disabled={busy()}
                            placeholder="Опиши желаемое изменение в выделенной белым области…"
                            onInput={(event) => {
                                setPrompt(event.currentTarget.value)
                                setJob(null)
                            }}
                        />
                        <span class="context-loop-counter">{prompt().length} / 8 000</span>
                    </label>

                    <div class="context-loop-actions">
                        <button
                            type="button"
                            class="context-loop-button context-loop-button--primary"
                            disabled={!canRun()}
                            onClick={start}
                        >
                            Запустить Context Loop
                        </button>
                        <Show when={busy()}>
                            <button
                                type="button"
                                class="context-loop-button"
                                disabled={cancelPending()}
                                onClick={cancel}
                            >
                                {cancelPending() ? 'Отменяю…' : 'Отменить job'}
                            </button>
                        </Show>
                    </div>
                </div>

                <aside class="context-loop-status" aria-label="Готовность и результат Context Loop">
                    <div class="context-loop-status__heading">
                        <div>
                            <p class="section-kicker">Проверка перед запуском</p>
                            <h3>Состояние workflow</h3>
                        </div>
                        <button
                            type="button"
                            class="context-loop-refresh"
                            disabled={!props.realConnection || readinessLoading() || busy()}
                            onClick={() => void refreshReadiness(workflow())}
                        >
                            {readinessLoading() ? 'Проверяю…' : 'Проверить'}
                        </button>
                    </div>
                    <Show when={!props.realConnection}>
                        <p class="context-loop-message" role="status">Доступно только при REAL_CONNECTION=true. Mock не запускает inference и не скачивает модели.</p>
                    </Show>
                    <Show when={props.realConnection && readinessLoading()}>
                        <p class="context-loop-message" role="status">Проверяю pinned узлы, точные имена моделей и очередь ComfyUI…</p>
                    </Show>
                    <Show when={readinessError()}>
                        {(error) => <p class="context-loop-message context-loop-message--error" role="alert">{error()}</p>}
                    </Show>
                    <Show when={readiness()}>
                        {(snapshot) => (
                            <>
                                <p class={`context-loop-message context-loop-message--${snapshot().ready ? 'ready' : 'blocked'}`} role="status">{snapshot().message}</p>
                                <Show when={snapshot().missingNodes.length > 0}>
                                    <p class="context-loop-missing"><strong>Узлы:</strong> {snapshot().missingNodes.join(', ')}</p>
                                </Show>
                                <Show when={snapshot().missingModels.length > 0}>
                                    <p class="context-loop-missing"><strong>Модели:</strong> {snapshot().missingModels.join(', ')}</p>
                                </Show>
                            </>
                        )}
                    </Show>
                    <Show when={props.active}>
                        {props.renderModelBundleSetup(WORKFLOW_BUNDLE_IDS[workflow()])}
                    </Show>
                    <p class="context-loop-note">Source и mask-video должны совпадать по размеру, FPS и числу кадров. Source должен содержать аудио. После приведения к 24 FPS длина — сетка H3 17k+5.</p>

                    <Show when={job()}>
                        {(current) => (
                            <div class="context-loop-job" aria-live="polite">
                                <div class="context-loop-job__heading">
                                    <span class={`context-loop-status-chip context-loop-status-chip--${statusTone()}`}>
                                        {current().status === 'complete' ? 'Готово'
                                            : current().status === 'error' ? 'Ошибка'
                                                : current().status === 'cancelled' ? 'Отменено'
                                                    : current().status === 'uploading' ? 'Загрузка'
                                                        : current().status === 'running' ? 'Выполняется' : 'В очереди'}
                                    </span>
                                    <Show when={current().progressPercent !== null}>
                                        <span>{current().progressPercent}%</span>
                                    </Show>
                                </div>
                                <p>{current().currentMessage}</p>
                                <Show when={current().progressPercent !== null}>
                                    <progress max="100" value={current().progressPercent ?? 0} aria-label="Прогресс Context Loop" />
                                </Show>
                                <Show when={current().resultUrl !== null}>
                                    <video class="context-loop-result" controls preload="metadata" src={current().resultUrl ?? undefined} aria-label="Результат Context Loop" />
                                    <button type="button" class="context-loop-download" onClick={() => void saveVerifiedResult(current().resultUrl, current().filename)}>Скачать {current().filename}</button>
                                    <Show when={downloadError()}>
                                        {(message) => <p class="context-loop-message context-loop-message--error" role="alert">{message()}</p>}
                                    </Show>
                                </Show>
                            </div>
                        )}
                    </Show>
                </aside>
            </div>
        </section>
    )
}
