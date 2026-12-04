import { For, Show, createEffect, createSignal, onCleanup } from 'solid-js'
import { isAbortError, isJobBusy, realProgressView } from './job-runner'
import { validateVideoFile } from './mock-pipeline'
import type { ModelBundleController } from './model-bundle-controller'
import { ModelsCard } from './ModelsCard'
import { downloadVerified } from './parallel-download'
import {
    cancelRealJob,
    getContextLoopReadiness,
    getRealJob,
    resumeRealJob,
    runRealContextLoop,
} from './real-connection'
import type { ContextLoopReadiness, ContextLoopWorkflow, RealJobProgress } from './real-connection'
import { ResultPanel } from './ResultPanel'
import { ToolPage } from './ToolPage'
import { toolById } from './tools'
import { FilePicker, FormSection, Notice, RadioCards, RunBar, SelectedMedia, buttonStyles } from './ui'

const PROMPT_LIMIT = 8_000
const VIDEO_ACCEPT = 'video/mp4,video/webm,video/quicktime,.m4v'
const IMAGE_ACCEPT = 'image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp'
const JOB_STORAGE_KEY = 'context-loop.job-id'

const WORKFLOW_BUNDLE_IDS: Record<ContextLoopWorkflow, string> = {
    masked_video_inpaint: 'context_loop_masked_video_inpaint',
    ref2v_masked_video_inpaint: 'context_loop_ref2v_masked_video_inpaint',
}

const WORKFLOW_OPTIONS = [
    { value: 'masked_video_inpaint', title: 'Masked Video Inpaint', description: 'Перерисовка по маске только из промта.' },
    { value: 'ref2v_masked_video_inpaint', title: 'Ref2V Masked Video Inpaint', description: 'То же, плюс изображение-референс внешнего вида.' },
] as const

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

function isSupportedImage(file: File): boolean {
    const extension = file.name.split('.').at(-1)?.toLowerCase()
    return ['image/png', 'image/jpeg', 'image/webp'].includes(file.type)
        || ['png', 'jpg', 'jpeg', 'webp'].includes(extension ?? '')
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

export function ContextLoopWorkbench(props: { active: boolean; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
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
    const [startedAtMs, setStartedAtMs] = createSignal<number | null>(null)
    const [finishedAtMs, setFinishedAtMs] = createSignal<number | null>(null)
    const [cancelPending, setCancelPending] = createSignal(false)
    const [downloadError, setDownloadError] = createSignal<string | null>(null)
    let readinessController: AbortController | null = null
    let jobController: AbortController | null = null
    let recoveryAttempted = false

    const busy = () => isJobBusy(job()?.status ?? 'idle')
    const needsReference = () => workflow() === 'ref2v_masked_video_inpaint'

    const trackJob = (progress: RealJobProgress) => {
        setJob(progress)
        if (progress.id !== null) {
            rememberJobId(progress.id)
        }
    }

    const blockedReason = (): string | null => {
        if (!real()) return 'Context Loop работает только с реальным backend: демо-режим не запускает inference.'
        if (readinessLoading()) return 'Проверяю узлы, модели и очередь ComfyUI…'
        if (readiness()?.ready !== true) return 'Workflow ещё не готов — смотри проверку в правой колонке.'
        if (sourceVideo() === null) return 'Добавь исходное видео.'
        if (maskVideo() === null) return 'Добавь видеомаску.'
        if (needsReference() && referenceImage() === null) return 'Добавь изображение-референс.'
        if (prompt().trim().length === 0) return 'Опиши, что нарисовать в белой области.'
        return null
    }

    const refreshReadiness = async (selected: ContextLoopWorkflow) => {
        if (!real()) return
        readinessController?.abort()
        const controller = new AbortController()
        readinessController = controller
        setReadinessLoading(true)
        setReadinessError(null)
        try {
            setReadiness(await getContextLoopReadiness(selected, controller.signal))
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
        if (props.active && real()) {
            void refreshReadiness(workflow())
        }
    })

    // Restores the last job after a page reload so a finished result is not lost.
    createEffect(() => {
        if (!props.active || !real() || recoveryAttempted || jobController !== null) return
        recoveryAttempted = true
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

    onCleanup(() => {
        readinessController?.abort()
        jobController?.abort()
    })

    const resetResult = () => {
        if (busy()) return
        setJob(null)
        setStartedAtMs(null)
        setFinishedAtMs(null)
        setDownloadError(null)
    }

    const chooseVideo = (kind: 'source' | 'mask', files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const error = validateVideoFile(file)
        if (kind === 'source') {
            setSourceError(error)
            if (error === null) setSourceVideo(file)
        } else {
            setMaskError(error)
            if (error === null) setMaskVideo(file)
        }
        resetResult()
    }

    const chooseReference = (files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const valid = isSupportedImage(file)
        setReferenceError(valid ? null : 'Референс должен быть PNG, JPEG или WebP.')
        if (valid) setReferenceImage(file)
        resetResult()
    }

    const saveVerifiedResult = async (url: string, filename: string) => {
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
        if (blockedReason() !== null || busy() || source === null || mask === null) return
        const controller = new AbortController()
        jobController = controller
        setCancelPending(false)
        setDownloadError(null)
        setStartedAtMs(Date.now())
        setFinishedAtMs(null)
        rememberJobId(null)
        setJob(localProgress('uploading', 'Подготавливаю передачу файлов.'))
        void runRealContextLoop({
            workflow: workflow(),
            sourceVideo: source,
            maskVideo: mask,
            referenceImage: needsReference() ? referenceImage() : null,
            prompt: prompt(),
        }, trackJob, controller.signal)
            .then(trackJob)
            .catch((error: unknown) => {
                if (isAbortError(error)) {
                    setJob(localProgress('cancelled', 'Передача остановлена.'))
                } else {
                    const message = error instanceof Error ? error.message : 'Не удалось выполнить Context Loop.'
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

    const resultUrl = () => job()?.resultUrl ?? null

    return (
        <ToolPage
            tool={toolById('context-loop')}
            active={props.active}
            panelId="tool-context-loop"
            aside={
                <>
                    <section class="card" aria-label="Проверка workflow">
                        <header class="card__header">
                            <h2 class="card__title">Проверка workflow</h2>
                            <button
                                type="button"
                                class={buttonStyles({ tone: 'quiet', size: 'small' })}
                                disabled={!real() || readinessLoading() || busy()}
                                onClick={() => void refreshReadiness(workflow())}
                            >
                                {readinessLoading() ? 'Проверяю…' : 'Проверить'}
                            </button>
                        </header>
                        <Show when={real()} fallback={
                            <p class="card__muted" role="status">В демо-режиме проверка не запрашивается: Context Loop запускается только на реальном backend.</p>
                        }>
                            <Show when={readinessLoading()}>
                                <p class="card__muted" role="status">Проверяю закреплённые узлы, точные имена моделей и очередь ComfyUI…</p>
                            </Show>
                            <Show when={readinessError()}>
                                {(error) => <Notice tone="danger" role="alert">{error()}</Notice>}
                            </Show>
                            <Show when={readiness()}>
                                {(snapshot) => (
                                    <>
                                        <Notice tone={snapshot().ready ? 'success' : 'warning'} role="status">{snapshot().message}</Notice>
                                        <Show when={snapshot().missingNodes.length + snapshot().missingModels.length > 0}>
                                            <ul class="issue-list">
                                                <For each={snapshot().missingNodes}>{(node) => <li>Узел: {node}</li>}</For>
                                                <For each={snapshot().missingModels}>{(model) => <li>Модель: {model}</li>}</For>
                                            </ul>
                                        </Show>
                                    </>
                                )}
                            </Show>
                        </Show>
                    </section>
                    <ModelsCard bundleId={WORKFLOW_BUNDLE_IDS[workflow()]} models={props.models} />
                    <ResultPanel
                        label="Результат Context Loop"
                        emptyHint="Здесь появится перерисованное видео."
                        view={realProgressView(job(), { startedAtMs: startedAtMs(), finishedAtMs: finishedAtMs(), cancelling: cancelPending() })}
                        onCancel={cancel}
                        onDownload={resultUrl() === null ? undefined : () => {
                            const url = resultUrl()
                            if (url !== null) void saveVerifiedResult(url, job()?.filename ?? 'context-loop.mp4')
                        }}
                        downloadError={downloadError()}
                    />
                </>
            }
        >
            <RadioCards
                name="context-loop-workflow"
                legend="Режим"
                options={WORKFLOW_OPTIONS}
                value={workflow()}
                disabled={busy()}
                columns={2}
                onChange={(next) => {
                    setWorkflow(next)
                    if (next === 'masked_video_inpaint') {
                        setReferenceImage(null)
                        setReferenceError(null)
                    }
                    setReadiness(null)
                    resetResult()
                }}
            />

            <FormSection
                step={1}
                title="Видео и маска"
                description="Исходник и маска совпадают по размеру, FPS и числу кадров. В исходнике должна быть звуковая дорожка."
            >
                <div class="field-grid">
                    <div class="field-stack">
                        <FilePicker
                            id="context-loop-source"
                            label="Исходное видео"
                            hint="MP4, WebM или MOV, со звуком"
                            accept={VIDEO_ACCEPT}
                            disabled={busy()}
                            error={sourceError()}
                            onFiles={(files) => chooseVideo('source', files)}
                        />
                        <Show when={sourceVideo()} keyed>
                            {(file) => <SelectedMedia file={file} kind="video" disabled={busy()} onRemove={() => {
                                setSourceVideo(null)
                                setSourceError(null)
                                resetResult()
                            }} />}
                        </Show>
                    </div>
                    <div class="field-stack">
                        <FilePicker
                            id="context-loop-mask"
                            label="Видеомаска"
                            hint="Чёрно-белое: белое перерисовать"
                            accept={VIDEO_ACCEPT}
                            disabled={busy()}
                            error={maskError()}
                            onFiles={(files) => chooseVideo('mask', files)}
                        />
                        <Show when={maskVideo()} keyed>
                            {(file) => <SelectedMedia file={file} kind="video" disabled={busy()} onRemove={() => {
                                setMaskVideo(null)
                                setMaskError(null)
                                resetResult()
                            }} />}
                        </Show>
                    </div>
                </div>
                <Show when={needsReference()}>
                    <FilePicker
                        id="context-loop-reference"
                        label="Изображение-референс"
                        hint="PNG, JPEG или WebP · один файл"
                        accept={IMAGE_ACCEPT}
                        disabled={busy()}
                        error={referenceError()}
                        onFiles={chooseReference}
                    />
                    <Show when={referenceImage()}>
                        {(file) => (
                            <div class="media-item media-item--file">
                                <p class="media-item__name" title={file().name}>{file().name}</p>
                                <button class={buttonStyles({ tone: 'quiet', size: 'small' })} type="button" disabled={busy()} aria-label={`Удалить ${file().name}`} onClick={() => {
                                    setReferenceImage(null)
                                    setReferenceError(null)
                                    resetResult()
                                }}>Убрать</button>
                            </div>
                        )}
                    </Show>
                </Show>
            </FormSection>

            <FormSection step={2} title="Что изменить">
                <div class="field">
                    <div class="field__header">
                        <label class="field__label" for="context-loop-prompt">Промт</label>
                        <span class="field__count">{prompt().length} / {PROMPT_LIMIT.toLocaleString('ru-RU')}</span>
                    </div>
                    <textarea
                        id="context-loop-prompt"
                        class="textarea"
                        value={prompt()}
                        maxLength={PROMPT_LIMIT}
                        rows={5}
                        disabled={busy()}
                        placeholder="Опиши, что должно появиться в белой области маски…"
                        onInput={(event) => {
                            setPrompt(event.currentTarget.value)
                            resetResult()
                        }}
                    />
                    <p class="field__help">После приведения к 24 fps длина клипа подгоняется под сетку H3: 17×k+5 кадров.</p>
                </div>
            </FormSection>

            <RunBar
                id="context-loop-run"
                label="Запустить Context Loop"
                busyLabel="Обрабатываю…"
                busy={busy()}
                blockedReason={blockedReason()}
                note="Файлы уходят только в локальный ComfyUI."
                onRun={start}
            />
        </ToolPage>
    )
}
