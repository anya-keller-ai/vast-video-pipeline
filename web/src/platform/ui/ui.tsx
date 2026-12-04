import { For, Show, createEffect, createSignal, createUniqueId, onCleanup, untrack } from 'solid-js'
import type { JSX } from 'solid-js'
import { tv } from 'tailwind-variants'
import { formatBytes, formatElapsed } from '../format'

export const buttonStyles = tv({
    base: 'button',
    variants: {
        tone: {
            primary: 'button--primary',
            secondary: 'button--secondary',
            quiet: 'button--quiet',
            danger: 'button--danger',
        },
        size: {
            regular: '',
            small: 'button--small',
            large: 'button--large',
        },
    },
    defaultVariants: {
        tone: 'secondary',
        size: 'regular',
    },
})

export type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger'

export const badgeStyles = tv({
    base: 'badge',
    variants: {
        tone: {
            neutral: 'badge--neutral',
            accent: 'badge--accent',
            success: 'badge--success',
            warning: 'badge--warning',
            danger: 'badge--danger',
        },
    },
    defaultVariants: {
        tone: 'neutral',
    },
})

export function Badge(props: { tone: BadgeTone; children: JSX.Element }) {
    return (
        <span class={badgeStyles({ tone: props.tone })}>
            <span class="badge__dot" aria-hidden="true" />
            {props.children}
        </span>
    )
}

export function ProgressBar(props: { label: string; value: number; size?: 'regular' | 'thin' }) {
    const value = () => Math.min(Math.max(Math.round(props.value), 0), 100)
    return (
        <div
            class="progress"
            classList={{ 'progress--thin': props.size === 'thin' }}
            role="progressbar"
            aria-label={props.label}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={value()}
        >
            <span class="progress__fill" style={{ width: `${value()}%` }} />
        </div>
    )
}

export function Notice(props: { tone: 'info' | 'warning' | 'danger' | 'success'; role?: 'status' | 'alert'; children: JSX.Element }) {
    return <p class={`notice notice--${props.tone}`} role={props.role}>{props.children}</p>
}

export function FormSection(props: { step: number; title: string; description?: string | undefined; children: JSX.Element }) {
    const titleId = createUniqueId()
    return (
        <section class="form-section" aria-labelledby={titleId}>
            <header class="form-section__header">
                <span class="form-section__step" aria-hidden="true">{props.step}</span>
                <div class="form-section__titles">
                    <h2 id={titleId}>{props.title}</h2>
                    <Show when={props.description}>{(description) => <p>{description()}</p>}</Show>
                </div>
            </header>
            <div class="form-section__body">{props.children}</div>
        </section>
    )
}

export interface FilePickerProps {
    id: string
    label: string
    hint: string
    accept: string
    multiple?: boolean
    disabled: boolean
    error: string | null
    count?: { current: number; max: number }
    optional?: boolean
    onFiles: (files: File[]) => void
}

export function FilePicker(props: FilePickerProps) {
    let input: HTMLInputElement | undefined
    const [dragging, setDragging] = createSignal(false)
    const describedBy = () => [`${props.id}-hint`, props.error === null ? null : `${props.id}-error`]
        .filter((value) => value !== null)
        .join(' ')

    const drop: JSX.EventHandlerUnion<HTMLDivElement, DragEvent> = (event) => {
        event.preventDefault()
        setDragging(false)
        const files = event.dataTransfer?.files
        if (!props.disabled && files !== undefined) {
            props.onFiles(Array.from(files))
        }
    }

    return (
        <div class="field">
            <div class="field__header">
                <label class="field__label" for={props.id}>
                    {props.label}
                    <Show when={props.optional}><span class="field__optional"> · необязательно</span></Show>
                </label>
                <Show when={props.count}>
                    {(count) => <span class="field__count">{count().current} / {count().max}</span>}
                </Show>
            </div>
            <div
                class="dropzone"
                classList={{ 'dropzone--dragging': dragging(), 'dropzone--disabled': props.disabled, 'dropzone--invalid': props.error !== null }}
                onDragOver={(event) => {
                    event.preventDefault()
                    if (!props.disabled) setDragging(true)
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={drop}
            >
                <span class="dropzone__icon" aria-hidden="true">
                    <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M10 13V3.5M6 7l4-4 4 4M3.5 12.5v2.5a1.5 1.5 0 0 0 1.5 1.5h10a1.5 1.5 0 0 0 1.5-1.5v-2.5" />
                    </svg>
                </span>
                <span class="dropzone__copy">
                    <span class="dropzone__title">Перетащи {props.multiple ? 'файлы' : 'файл'} сюда</span>
                    <span id={`${props.id}-hint`} class="dropzone__hint">{props.hint}</span>
                </span>
                <button
                    class={buttonStyles({ tone: 'secondary', size: 'small' })}
                    type="button"
                    disabled={props.disabled}
                    onClick={() => input?.click()}
                    aria-label={`Выбрать: ${props.label}`}
                >
                    Выбрать
                </button>
                <input
                    ref={(element) => { input = element }}
                    id={props.id}
                    class="sr-only"
                    type="file"
                    accept={props.accept}
                    multiple={props.multiple ?? false}
                    disabled={props.disabled}
                    aria-describedby={describedBy()}
                    onChange={(event) => {
                        props.onFiles(Array.from(event.currentTarget.files ?? []))
                        event.currentTarget.value = ''
                    }}
                />
            </div>
            <Show when={props.error}>
                {(message) => <p id={`${props.id}-error`} class="field__error" role="alert">{message()}</p>}
            </Show>
        </div>
    )
}

function useObjectUrl(file: Blob): string {
    const url = URL.createObjectURL(file)
    onCleanup(() => URL.revokeObjectURL(url))
    return url
}

export function SelectedMedia(props: { file: File; kind: 'video' | 'audio'; caption?: string; disabled: boolean; onRemove: () => void }) {
    const file = untrack(() => props.file)
    const url = useObjectUrl(file)
    return (
        <div class={`media-item media-item--${untrack(() => props.kind)}`}>
            <Show when={props.kind === 'video'} fallback={
                <audio class="media-item__player" src={url} controls preload="metadata" aria-label={`Предпросмотр ${file.name}`} />
            }>
                <video class="media-item__player" src={url} controls preload="metadata" aria-label={`Предпросмотр ${file.name}`} />
            </Show>
            <div class="media-item__meta">
                <p class="media-item__name" title={file.name}>
                    <Show when={props.caption}>{(caption) => <span class="media-item__tag">{caption()}</span>}</Show>
                    {file.name}
                </p>
                <p class="media-item__size">{formatBytes(file.size)}</p>
            </div>
            <button
                class={buttonStyles({ tone: 'quiet', size: 'small' })}
                type="button"
                disabled={props.disabled}
                onClick={() => props.onRemove()}
                aria-label={`Удалить ${props.kind === 'audio' ? 'аудио ' : ''}${file.name}`}
            >
                Убрать
            </button>
        </div>
    )
}

export function ImageThumb(props: { file: File; index: number; disabled: boolean; onRemove: () => void }) {
    const file = untrack(() => props.file)
    const url = useObjectUrl(file)
    return (
        <figure class="thumb">
            <img src={url} alt={`Референс ${props.index}: ${file.name}`} loading="lazy" />
            <figcaption>
                <span class="thumb__tag">{`<Picture ${props.index}>`}</span>
                <button
                    type="button"
                    class="thumb__remove"
                    disabled={props.disabled}
                    onClick={() => props.onRemove()}
                    aria-label={`Удалить изображение ${file.name}`}
                >
                    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8" /></svg>
                </button>
            </figcaption>
        </figure>
    )
}

export interface RadioCardOption<T extends string> {
    value: T
    title: string
    description: string
    meta?: string
}

export function RadioCards<T extends string>(props: {
    name: string
    legend: string
    options: readonly RadioCardOption<T>[]
    value: T
    disabled: boolean
    columns?: 1 | 2
    onChange: (value: T) => void
}) {
    return (
        <fieldset class="radio-cards" classList={{ 'radio-cards--two': props.columns === 2 }} disabled={props.disabled}>
            <legend class="field__label">{props.legend}</legend>
            <div class="radio-cards__grid">
                <For each={props.options}>
                    {(option) => (
                        <label class="radio-card" classList={{ 'radio-card--selected': props.value === option.value }}>
                            <input
                                type="radio"
                                name={props.name}
                                value={option.value}
                                checked={props.value === option.value}
                                onChange={() => props.onChange(option.value)}
                            />
                            <span class="radio-card__body">
                                <span class="radio-card__title">{option.title}</span>
                                <span class="radio-card__description">{option.description}</span>
                                <Show when={option.meta}>{(meta) => <span class="radio-card__meta">{meta()}</span>}</Show>
                            </span>
                        </label>
                    )}
                </For>
            </div>
        </fieldset>
    )
}

export function RunBar(props: {
    id: string
    label: string
    busyLabel: string
    busy: boolean
    blockedReason: string | null
    note: string
    onRun: () => void
}) {
    return (
        <div class="run-bar">
            <p id={`${props.id}-note`} class="run-bar__note" classList={{ 'run-bar__note--blocked': props.blockedReason !== null && !props.busy }}>
                {props.busy ? 'Задача выполняется — ход виден в блоке «Результат».' : props.blockedReason ?? props.note}
            </p>
            <button
                id={props.id}
                class={buttonStyles({ tone: 'primary', size: 'large' })}
                type="button"
                disabled={props.busy || props.blockedReason !== null}
                aria-describedby={`${props.id}-note`}
                onClick={() => props.onRun()}
            >
                {props.busy ? props.busyLabel : props.label}
            </button>
        </div>
    )
}

export function JobTimer(props: { running: boolean; startedAtMs: number | null; finishedAtMs: number | null; serverSeconds: number | null }) {
    const [now, setNow] = createSignal(Date.now())
    createEffect(() => {
        if (props.running) {
            setNow(Date.now())
            const timer = window.setInterval(() => setNow(Date.now()), 500)
            onCleanup(() => window.clearInterval(timer))
        }
    })
    const elapsedMs = () => props.startedAtMs === null ? null : (props.finishedAtMs ?? now()) - props.startedAtMs

    return (
        <Show when={elapsedMs() !== null || props.serverSeconds !== null}>
            <dl class="job-timer" data-testid="job-timer">
                <Show when={elapsedMs()}>
                    {(elapsed) => (
                        <div>
                            <dt>{props.running ? 'Идёт' : 'Заняло'}</dt>
                            <dd>{formatElapsed(elapsed())}</dd>
                        </div>
                    )}
                </Show>
                <Show when={props.serverSeconds}>
                    {(seconds) => (
                        <div>
                            <dt>На GPU</dt>
                            <dd>{formatElapsed(seconds() * 1000)}</dd>
                        </div>
                    )}
                </Show>
            </dl>
        </Show>
    )
}
