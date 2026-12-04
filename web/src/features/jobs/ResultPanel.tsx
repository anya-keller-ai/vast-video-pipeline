import { For, Show } from 'solid-js'
import { isJobBusy } from './job-runner'
import type { JobPhase, ResultView } from './job-runner'
import { Badge, JobTimer, ProgressBar, buttonStyles } from '../../platform/ui'
import type { BadgeTone } from '../../platform/ui'

interface ResultPanelProps {
    label: string
    emptyHint: string
    view: ResultView
    onCancel?: () => void
    /** Verified download for large results; a plain link is used when absent. */
    onDownload?: (() => void) | undefined
    downloadError?: string | null
}

const PHASE_TEXT: Record<JobPhase, string> = {
    idle: 'Ожидает запуска',
    uploading: 'Передача файлов',
    queued: 'В очереди',
    running: 'Выполняется',
    complete: 'Готово',
    error: 'Ошибка',
    cancelled: 'Отменено',
}

const PHASE_TONE: Record<JobPhase, BadgeTone> = {
    idle: 'neutral',
    uploading: 'accent',
    queued: 'accent',
    running: 'accent',
    complete: 'success',
    error: 'danger',
    cancelled: 'warning',
}

export function ResultPanel(props: ResultPanelProps) {
    const busy = () => isJobBusy(props.view.phase)

    return (
        <section class="card result" aria-label={props.label}>
            <header class="card__header">
                <h2 class="card__title">Результат</h2>
                <Badge tone={PHASE_TONE[props.view.phase]}>{PHASE_TEXT[props.view.phase]}</Badge>
            </header>

            <Show when={props.view.output} keyed fallback={
                <div class="result__placeholder" classList={{ 'result__placeholder--busy': busy() }}>
                    <svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round">
                        <rect x="3" y="5" width="18" height="14" rx="2.5" />
                        <path d="M10 9.5v5l4.2-2.5z" />
                    </svg>
                    <p>{busy() ? 'Видео появится здесь после обработки' : props.emptyHint}</p>
                </div>
            }>
                {(output) => (
                    <div class="result__output">
                        <video
                            class="result__video"
                            src={output.url}
                            controls
                            playsinline
                            preload="metadata"
                            aria-label={output.demo ? 'Локальное demo-видео' : 'Результат ComfyUI'}
                        />
                        <div class="result__file">
                            <div class="min-w-0">
                                <p class="result__filename" title={output.filename}>{output.filename}</p>
                                <p class="result__note">{output.note}</p>
                            </div>
                            <Show when={props.onDownload} fallback={
                                <a class={buttonStyles({ tone: 'primary', size: 'small' })} href={output.url} download={output.filename}>
                                    {output.demo ? 'Скачать демо' : 'Скачать видео'}
                                </a>
                            }>
                                {(download) => (
                                    <button class={buttonStyles({ tone: 'primary', size: 'small' })} type="button" onClick={() => download()()}>
                                        Скачать видео
                                    </button>
                                )}
                            </Show>
                        </div>
                        <Show when={props.downloadError}>
                            {(message) => <p class="field__error" role="alert">{message()}</p>}
                        </Show>
                    </div>
                )}
            </Show>

            <Show when={props.view.phase !== 'idle'}>
                <div class="result__progress">
                    <Show when={props.view.message !== null && props.view.message !== props.view.error}>
                        <p class="result__message" aria-live="polite">{props.view.message}</p>
                    </Show>
                    <Show when={props.view.percent !== null}>
                        <div class="result__percent">
                            <span>{props.view.percentLabel ?? 'Прогресс'}</span>
                            <span class="result__percent-value">{props.view.percent}%</span>
                        </div>
                        <ProgressBar label={props.view.percentLabel ?? 'Прогресс задачи'} value={props.view.percent ?? 0} />
                    </Show>
                    <Show when={props.view.stages.length > 0}>
                        <ol class="stages">
                            <For each={props.view.stages}>
                                {(stage, index) => (
                                    <li class={`stage stage--${stage.state}`}>
                                        <span class="stage__marker" aria-hidden="true">{stage.state === 'done' ? '✓' : index() + 1}</span>
                                        <span class="stage__label">{stage.label}</span>
                                        <span class="stage__detail">{stage.detail}</span>
                                    </li>
                                )}
                            </For>
                        </ol>
                    </Show>
                    <JobTimer
                        running={busy()}
                        startedAtMs={props.view.startedAtMs}
                        finishedAtMs={props.view.finishedAtMs}
                        serverSeconds={props.view.serverSeconds}
                    />
                    <Show when={busy() && props.onCancel !== undefined}>
                        <button
                            class={buttonStyles({ tone: 'secondary', size: 'small' })}
                            type="button"
                            disabled={props.view.cancelling}
                            onClick={() => props.onCancel?.()}
                        >
                            {props.view.cancelling ? 'Отменяю…' : 'Отменить'}
                        </button>
                    </Show>
                    <Show when={props.view.error}>
                        {(message) => <p class="field__error" role="alert">{message()}</p>}
                    </Show>
                    <Show when={props.view.stages.length === 0 && props.view.percent !== null && busy()}>
                        <p class="result__footnote">Процент относится к текущей передаче или узлу ComfyUI, а не ко всей задаче.</p>
                    </Show>
                </div>
            </Show>
        </section>
    )
}
