import { For, Show } from 'solid-js'
import { formatBytes, formatDownloadEta, formatDownloadSpeed } from '../../platform/format'
import type { ModelBundleController } from './model-bundle-controller'
import type { ModelAssetStatus, ModelBundle, ModelBundlePhase } from './model-bundles'
import { Badge, Notice, ProgressBar, buttonStyles } from '../../platform/ui'
import type { BadgeTone } from '../../platform/ui'

const PHASE_TEXT: Record<ModelBundlePhase, string> = {
    waiting: 'Не загружено',
    downloading: 'Загрузка',
    verifying: 'Проверка SHA-256',
    ready: 'Готово',
    error: 'Ошибка',
}

const PHASE_TONE: Record<ModelBundlePhase, BadgeTone> = {
    waiting: 'neutral',
    downloading: 'accent',
    verifying: 'accent',
    ready: 'success',
    error: 'danger',
}

const ASSET_TEXT: Record<ModelAssetStatus, string> = {
    waiting: 'Нет на диске',
    downloading: 'Загрузка',
    verifying: 'Проверка',
    ready: 'Проверен',
    invalid: 'Повреждён',
}

const ASSET_TONE: Record<ModelAssetStatus, BadgeTone> = {
    waiting: 'neutral',
    downloading: 'accent',
    verifying: 'accent',
    ready: 'success',
    invalid: 'danger',
}

function fileName(target: string): string {
    return target.split('/').at(-1) ?? target
}

export function bundlePhaseText(phase: ModelBundlePhase): string {
    return PHASE_TEXT[phase]
}

export function bundlePhaseTone(phase: ModelBundlePhase): BadgeTone {
    return PHASE_TONE[phase]
}

export function ModelsCard(props: { bundleId: string; models: ModelBundleController }) {
    const snapshot = () => props.models.snapshot()
    const bundle = () => props.models.bundle(props.bundleId)
    const otherActive = () => {
        const activeId = snapshot()?.activeDownloadBundleId ?? null
        return activeId === null || activeId === props.bundleId ? undefined : props.models.bundle(activeId)
    }

    return (
        <Show when={!props.models.loading() && snapshot() !== null} fallback={
            <section class="card models" aria-label="Модели">
                <header class="card__header"><h2 class="card__title">Модели</h2></header>
                <Show when={props.models.error()} fallback={<p class="card__muted" role="status">Проверяю комплект моделей; ничего не скачивается.</p>}>
                    {(message) => (
                        <>
                            <Notice tone="danger" role="alert">{message()}</Notice>
                            <button class={buttonStyles({ tone: 'secondary', size: 'small' })} type="button" onClick={() => props.models.reload()}>Повторить проверку</button>
                        </>
                    )}
                </Show>
            </section>
        }>
            <Show when={bundle()} fallback={
                <section class="card models" aria-label="Модели">
                    <Notice tone="danger" role="alert">В манифесте моделей нет комплекта {props.bundleId}.</Notice>
                </section>
            }>
                {(current) => (
                    <>
                        <Show when={otherActive()}>
                            {(active) => (
                                <div class="models__elsewhere" role="status">
                                    <span>Сейчас загружается «{active().title}» · {active().downloadProgress}%</span>
                                    <button class={buttonStyles({ tone: 'quiet', size: 'small' })} type="button" onClick={() => props.models.cancelDownload(active().id)}>
                                        Остановить
                                    </button>
                                </div>
                            )}
                        </Show>
                        <BundleDetails bundle={current()} models={props.models} />
                    </>
                )}
            </Show>
        </Show>
    )
}

function BundleDetails(props: { bundle: ModelBundle; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
    const isActiveDownload = () => props.models.snapshot()?.activeDownloadBundleId === props.bundle.id
    const telemetry = () => props.models.telemetry(props.bundle)
    const ready = () => props.bundle.phase === 'ready'
    const hasRemovableAssets = () => props.bundle.assets.some((asset) => !asset.shared
        && (asset.status !== 'waiting' || asset.downloadedBytes > 0))
    const hasProblem = () => props.bundle.assets.some((asset) => asset.status === 'invalid' || asset.error !== null)
    const idleMessage = () => {
        if (!real()) return 'В демо-режиме файлы моделей не проверяются и не скачиваются.'
        if (ready()) return 'Все файлы на диске, SHA-256 совпадают.'
        if (props.bundle.phase === 'downloading' || props.bundle.phase === 'verifying') return 'Файлы скачиваются и проверяются по SHA-256.'
        return 'Загрузка начнётся только после нажатия кнопки.'
    }
    const message = () => props.models.error() ?? props.bundle.error ?? props.bundle.currentMessage ?? idleMessage()

    return (
        <section class="card models" aria-label={`Комплект ${props.bundle.title}`}>
            <header class="card__header">
                <h2 class="card__title">Модели</h2>
                <Badge tone={PHASE_TONE[props.bundle.phase]}>
                    {PHASE_TEXT[props.bundle.phase]}{props.bundle.phase === 'downloading' ? ` · ${props.bundle.downloadProgress}%` : ''}
                </Badge>
            </header>
            <p class="models__title">{props.bundle.title}</p>
            <p class="models__meta">{formatBytes(props.bundle.totalBytes)} · {props.bundle.assets.length} файл. · {props.bundle.runtime}</p>

            <Show when={!ready()}>
                <ProgressBar label={`Загрузка ${props.bundle.title}`} value={props.bundle.downloadProgress} />
                <Show when={isActiveDownload() && props.bundle.phase === 'downloading'}>
                    <p class="models__telemetry" aria-live="off" data-testid="model-download-telemetry">
                        Скорость: {formatDownloadSpeed(telemetry()?.bytesPerSecond ?? null)}
                        <span aria-hidden="true"> · </span>
                        Осталось: {formatDownloadEta(telemetry()?.secondsRemaining ?? null)}
                    </p>
                </Show>
                <Show when={real()}>
                    <p class="models__meta">На диске свободно {formatBytes(props.bundle.freeDiskBytes)}, нужно ещё {formatBytes(props.bundle.diskRequiredBytes)} с запасом.</p>
                </Show>
            </Show>

            <p class="models__message" aria-live="polite">{message()}</p>

            <Show when={real() && !props.bundle.diskSufficient && !ready()}>
                <Notice tone="danger" role="alert">Не хватает места на диске для этого комплекта и обязательного запаса.</Notice>
            </Show>
            <Show when={props.bundle.blockedReason}>
                {(reason) => <Notice tone="warning" role="alert">{reason()}</Notice>}
            </Show>
            <Show when={props.bundle.executionEnabled ? null : props.bundle.executionBlockedReason ?? 'Запуск этого комплекта заблокирован.'}>
                {(reason) => <Notice tone="warning">{reason()}</Notice>}
            </Show>

            <div class="models__actions">
                <Show when={isActiveDownload()} fallback={
                    <Show when={!ready()}>
                        <button
                            class={buttonStyles({ tone: 'primary', size: 'small' })}
                            type="button"
                            disabled={!real() || !props.bundle.canDownload}
                            onClick={() => props.models.download(props.bundle.id)}
                        >
                            {real() ? props.bundle.phase === 'error' ? 'Повторить загрузку' : 'Загрузить этот комплект' : 'Загрузка доступна только в реальном режиме'}
                        </button>
                    </Show>
                }>
                    <button class={buttonStyles({ tone: 'secondary', size: 'small' })} type="button" onClick={() => props.models.cancelDownload(props.bundle.id)}>
                        Остановить загрузку
                    </button>
                </Show>
                <Show when={real() && hasRemovableAssets()}>
                    <button
                        class={buttonStyles({ tone: 'quiet', size: 'small' })}
                        type="button"
                        disabled={!props.bundle.canDelete}
                        title={props.bundle.deleteBlockedReason ?? undefined}
                        onClick={() => props.models.remove(props.bundle)}
                    >
                        Удалить файлы…
                    </button>
                </Show>
            </div>

            <details class="models__files" open={hasProblem()}>
                <summary>Файлы комплекта ({props.bundle.assets.length})</summary>
                <ul aria-label="Файлы выбранного комплекта">
                    <For each={props.bundle.assets}>
                        {(asset) => (
                            <li class="asset">
                                <div class="asset__row">
                                    <span class="asset__name" title={asset.target}>{fileName(asset.target)}</span>
                                    <Badge tone={ASSET_TONE[asset.status]}>{ASSET_TEXT[asset.status]}</Badge>
                                </div>
                                <p class="asset__meta">
                                    {formatBytes(asset.bytes)} · {asset.format}
                                    <Show when={asset.shared}> · общий с другими комплектами</Show>
                                </p>
                                <p class="asset__source">{asset.repository}{asset.revision === null ? '' : ` @ ${asset.revision.slice(0, 12)}`}</p>
                                <Show when={asset.status === 'downloading' || asset.status === 'verifying'}>
                                    <ProgressBar label={`Файл ${asset.target}`} value={asset.progress} size="thin" />
                                </Show>
                                <Show when={asset.error}>
                                    {(error) => <p class="field__error">{error()}</p>}
                                </Show>
                            </li>
                        )}
                    </For>
                </ul>
            </details>
        </section>
    )
}
