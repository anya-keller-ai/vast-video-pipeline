import { createSignal, onCleanup } from 'solid-js'
import type { Accessor } from 'solid-js'
import { MOCK_STAGES, runMockPipeline } from './mock-pipeline'
import type { MockProgressEvent, OperationMode } from './mock-pipeline'
import { createDemoWebM } from './mock-video'
import type { DemoVideoOptions } from './mock-video'
import { cancelJob } from './job-api'
import type { JobProgressListener, RealJobProgress } from './job-api'

export type JobPhase = 'idle' | RealJobProgress['status']

export interface ResultStage {
    id: string
    label: string
    state: 'done' | 'active' | 'waiting'
    detail: string
}

export interface ResultOutput {
    url: string
    filename: string
    note: string
    demo: boolean
}

/** Everything the result panel needs, independent of mock or real execution. */
export interface ResultView {
    phase: JobPhase
    message: string | null
    percent: number | null
    percentLabel: string | null
    stages: readonly ResultStage[]
    output: ResultOutput | null
    startedAtMs: number | null
    finishedAtMs: number | null
    serverSeconds: number | null
    error: string | null
    cancelling: boolean
}

interface JobState {
    phase: JobPhase
    mockProgress: MockProgressEvent | null
    realProgress: RealJobProgress | null
    error: string | null
    startedAtMs: number | null
    finishedAtMs: number | null
    cancelling: boolean
}

const IDLE_JOB: JobState = {
    phase: 'idle',
    mockProgress: null,
    realProgress: null,
    error: null,
    startedAtMs: null,
    finishedAtMs: null,
    cancelling: false,
}

export function isJobBusy(phase: JobPhase): boolean {
    return phase === 'uploading' || phase === 'queued' || phase === 'running'
}

export function isAbortError(error: unknown): boolean {
    return (error instanceof Error || error instanceof DOMException) && error.name === 'AbortError'
}

export function idleResultView(): ResultView {
    return {
        phase: 'idle',
        message: null,
        percent: null,
        percentLabel: null,
        stages: [],
        output: null,
        startedAtMs: null,
        finishedAtMs: null,
        serverSeconds: null,
        error: null,
        cancelling: false,
    }
}

/** Maps a backend job snapshot onto the shared result view. */
export function realProgressView(progress: RealJobProgress | null, extra: Partial<ResultView> = {}): ResultView {
    if (progress === null) {
        return { ...idleResultView(), ...extra }
    }
    return {
        ...idleResultView(),
        phase: progress.status,
        message: progress.currentMessage,
        percent: progress.progressPercent,
        percentLabel: progress.progressLabel,
        output: progress.status === 'complete' && progress.resultUrl !== null
            ? { url: progress.resultUrl, filename: progress.filename, note: 'Результат модели на GPU', demo: false }
            : null,
        serverSeconds: progress.elapsedSeconds,
        error: progress.error,
        ...extra,
    }
}

export interface JobRunner {
    busy: Accessor<boolean>
    view: Accessor<ResultView>
    reset: () => void
    startDemo: (options: DemoVideoOptions, filename: string) => void
    startReal: (run: (onUpdate: JobProgressListener, signal: AbortSignal) => Promise<RealJobProgress>) => void
    cancel: () => void
}

export function createJobRunner(mode: OperationMode, isRealConnection: Accessor<boolean>): JobRunner {
    const [job, setJob] = createSignal<JobState>(IDLE_JOB)
    const [demoUrl, setDemoUrl] = createSignal<{ url: string; filename: string } | null>(null)
    let controller: AbortController | null = null

    const releaseDemo = () => {
        const current = demoUrl()
        if (current !== null) {
            URL.revokeObjectURL(current.url)
            setDemoUrl(null)
        }
    }

    const finish = (patch: Partial<JobState>) => {
        controller = null
        setJob((current) => ({ ...current, cancelling: false, finishedAtMs: current.finishedAtMs ?? Date.now(), ...patch }))
    }

    const begin = (): AbortController => {
        controller?.abort()
        releaseDemo()
        const next = new AbortController()
        controller = next
        setJob({ ...IDLE_JOB, phase: 'running', startedAtMs: Date.now() })
        return next
    }

    const startDemo = (options: DemoVideoOptions, filename: string) => {
        const current = begin()
        void runMockPipeline(
            options.mode,
            (mockProgress) => setJob((state) => ({ ...state, mockProgress })),
            (reportProgress) => createDemoWebM(options, reportProgress),
            current.signal,
        )
            .then((blob) => {
                setDemoUrl({ url: URL.createObjectURL(blob), filename })
                finish({ phase: 'complete' })
            })
            .catch((error: unknown) => {
                if (!isAbortError(error)) {
                    finish({ phase: 'error', error: error instanceof Error ? error.message : 'Демо-задача завершилась с ошибкой.' })
                }
            })
    }

    const startReal = (run: (onUpdate: JobProgressListener, signal: AbortSignal) => Promise<RealJobProgress>) => {
        const current = begin()
        void run((realProgress) => setJob((state) => ({ ...state, phase: realProgress.status, realProgress })), current.signal)
            .then((realProgress) => finish({ phase: realProgress.status === 'cancelled' ? 'cancelled' : 'complete', realProgress }))
            .catch((error: unknown) => {
                if (!isAbortError(error)) {
                    finish({ phase: 'error', error: error instanceof Error ? error.message : 'Задача ComfyUI завершилась с ошибкой.' })
                }
            })
    }

    const cancel = () => {
        const current = job()
        if (!isJobBusy(current.phase) || current.cancelling) {
            return
        }
        const jobId = current.realProgress?.id ?? null
        setJob((state) => ({ ...state, cancelling: true }))
        if (!isRealConnection() || jobId === null) {
            controller?.abort()
            finish({ phase: 'cancelled', error: null })
            return
        }
        const running = controller
        void cancelJob(jobId)
            .then((realProgress) => {
                finish({ phase: 'cancelled', realProgress, error: null })
                running?.abort()
            })
            .catch((error: unknown) => {
                setJob((state) => ({
                    ...state,
                    cancelling: false,
                    error: error instanceof Error ? error.message : 'Не удалось отменить задачу.',
                }))
            })
    }

    const reset = () => {
        if (isJobBusy(job().phase)) {
            return
        }
        releaseDemo()
        setJob(IDLE_JOB)
    }

    onCleanup(() => {
        controller?.abort()
        releaseDemo()
    })

    const view = (): ResultView => {
        const state = job()
        const base = {
            startedAtMs: state.startedAtMs,
            finishedAtMs: state.finishedAtMs,
            cancelling: state.cancelling,
        }
        if (state.realProgress !== null || (isRealConnection() && state.phase !== 'idle')) {
            const view = realProgressView(state.realProgress, base)
            return {
                ...view,
                phase: state.phase,
                message: view.message ?? 'Проверяю входы и передаю workflow в ComfyUI…',
                error: state.error ?? view.error,
            }
        }
        const event = state.mockProgress
        const demo = demoUrl()
        return {
            ...idleResultView(),
            ...base,
            phase: state.phase,
            message: state.phase === 'complete'
                ? 'Демо-файл готов к просмотру и скачиванию.'
                : event?.stageLabel ?? (state.phase === 'running' ? 'Запускаю демо-процесс' : null),
            percent: state.phase === 'idle' ? null : event?.overallProgress ?? 0,
            percentLabel: state.phase === 'idle' ? null : 'Общий прогресс',
            stages: state.phase === 'idle' ? [] : MOCK_STAGES[mode].map((stage) => {
                const done = event?.completedStageIds.includes(stage.id) ?? false
                const active = state.phase === 'running' && event?.stageId === stage.id
                return {
                    id: stage.id,
                    label: stage.label,
                    state: done ? 'done' : active ? 'active' : 'waiting',
                    detail: done ? 'готово' : active ? `${event?.stageProgress ?? 0}%` : 'ожидает',
                }
            }),
            output: state.phase === 'complete' && demo !== null
                ? { url: demo.url, filename: demo.filename, note: 'Демо, а не результат модели', demo: true }
                : null,
            error: state.error,
        }
    }

    return {
        busy: () => isJobBusy(job().phase),
        view,
        reset,
        startDemo,
        startReal,
        cancel,
    }
}
