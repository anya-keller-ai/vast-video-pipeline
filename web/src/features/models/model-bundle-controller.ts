import { createSignal, onCleanup, onMount, untrack } from 'solid-js'
import type { Accessor } from 'solid-js'
import { formatBytes } from '../../platform/format'
import { isAbortError } from '../jobs'
import {
    calculateModelDownloadTelemetry,
    cancelModelBundleDownload,
    deleteModelBundle,
    getModelBundles,
    MODEL_BUNDLE_POLL_INTERVAL_MS,
    MODEL_DOWNLOAD_RATE_WINDOW_MS,
    needsModelBundlePolling,
    startModelBundleDownload,
} from './model-bundles'
import type {
    ModelBundle,
    ModelBundlesSnapshot,
    ModelDownloadProgressSample,
    ModelDownloadTelemetry,
} from './model-bundles'
import { getRuntimeConfig } from './runtime-config'

export interface ModelBundleController {
    realConnection: Accessor<boolean | null>
    snapshot: Accessor<ModelBundlesSnapshot | null>
    loading: Accessor<boolean>
    error: Accessor<string | null>
    bundle: (bundleId: string) => ModelBundle | undefined
    telemetry: (bundle: ModelBundle) => ModelDownloadTelemetry | null
    reload: () => void
    download: (bundleId: string) => void
    cancelDownload: (bundleId: string) => void
    remove: (bundle: ModelBundle) => void
}

/** Owns runtime config and model bundle state; nothing is downloaded without an explicit call. */
export function createModelBundleController(): ModelBundleController {
    const [realConnection, setRealConnection] = createSignal<boolean | null>(null)
    const [snapshot, setSnapshot] = createSignal<ModelBundlesSnapshot | null>(null)
    const [samples, setSamples] = createSignal<readonly ModelDownloadProgressSample[]>([])
    const [loading, setLoading] = createSignal(true)
    const [error, setError] = createSignal<string | null>(null)
    let startupController: AbortController | null = null
    let actionController: AbortController | null = null

    const recordProgress = (next: ModelBundlesSnapshot): void => {
        const active = next.bundles.find((bundle) => bundle.id === next.activeDownloadBundleId)
        if (active === undefined || active.phase !== 'downloading') {
            setSamples([])
            return
        }
        const timestampMs = window.performance.now()
        const sample: ModelDownloadProgressSample = {
            timestampMs,
            transferredBytes: active.totalBytes - active.pendingBytes,
        }
        setSamples((current) => {
            const latest = current.at(-1)
            if (latest !== undefined && sample.transferredBytes < latest.transferredBytes) {
                return [sample]
            }
            const windowStart = timestampMs - MODEL_DOWNLOAD_RATE_WINDOW_MS
            return [...current.filter((item) => item.timestampMs >= windowStart), sample]
        })
    }

    const refresh = async (signal: AbortSignal): Promise<ModelBundlesSnapshot> => {
        const next = await getModelBundles(signal)
        setSnapshot(next)
        recordProgress(next)
        return next
    }

    const poll = async (signal: AbortSignal): Promise<void> => {
        let current = untrack(snapshot)
        let nextPollAt = window.performance.now()
        while (!signal.aborted && current !== null && needsModelBundlePolling(current)) {
            nextPollAt += MODEL_BUNDLE_POLL_INTERVAL_MS
            const delayMs = Math.max(0, nextPollAt - window.performance.now())
            await new Promise<void>((resolve) => window.setTimeout(resolve, delayMs))
            if (signal.aborted) {
                return
            }
            current = await refresh(signal)
            nextPollAt = Math.max(nextPollAt, window.performance.now())
        }
    }

    const runAction = (action: (signal: AbortSignal) => Promise<unknown>, fallbackMessage: string) => {
        actionController?.abort()
        const controller = new AbortController()
        actionController = controller
        setError(null)
        void action(controller.signal).catch((reason: unknown) => {
            if (!isAbortError(reason)) {
                setError(reason instanceof Error ? reason.message : fallbackMessage)
            }
        })
    }

    const reload = () => {
        startupController?.abort()
        const controller = new AbortController()
        startupController = controller
        setLoading(true)
        setError(null)
        void (async () => {
            const config = await getRuntimeConfig(controller.signal)
            setRealConnection(config.realConnection)
            await refresh(controller.signal)
            setLoading(false)
            await poll(controller.signal)
        })().catch((reason: unknown) => {
            if (isAbortError(reason)) {
                return
            }
            setLoading(false)
            setError(reason instanceof Error ? reason.message : 'Не удалось проверить комплекты моделей.')
        })
    }

    const download = (bundleId: string) => {
        if (untrack(realConnection) !== true) {
            return
        }
        runAction(async (signal) => {
            await startModelBundleDownload(bundleId, signal)
            await refresh(signal)
            await poll(signal)
        }, 'Загрузка комплекта завершилась ошибкой.')
    }

    const cancelDownload = (bundleId: string) => {
        runAction(async (signal) => {
            await cancelModelBundleDownload(bundleId, signal)
            await refresh(signal)
        }, 'Не удалось остановить загрузку.')
    }

    const remove = (bundle: ModelBundle) => {
        if (realConnection() !== true || !bundle.canDelete) {
            return
        }
        const removable = bundle.assets.filter((asset) => !asset.shared
            && (asset.status !== 'waiting' || asset.downloadedBytes > 0))
        if (removable.length === 0) {
            return
        }
        const files = removable.map((asset) => asset.target).join('\n')
        const bytes = removable.reduce((total, asset) => total + asset.storageBytes, 0)
        const preserved = bundle.assets.filter((asset) => asset.shared).length
        const detail = preserved > 0 ? `\nОбщие файлы (${preserved}) останутся на диске.` : ''
        if (!window.confirm(`Удалить файлы комплекта «${bundle.title}»?\n\n${files}\n\nОсвободится до ${formatBytes(bytes)}.${detail}`)) {
            return
        }
        runAction(async (signal) => {
            await deleteModelBundle(bundle.id, signal)
            await refresh(signal)
        }, 'Не удалось удалить комплект.')
    }

    const bundle = (bundleId: string) => snapshot()?.bundles.find((item) => item.id === bundleId)

    const telemetry = (target: ModelBundle): ModelDownloadTelemetry | null => {
        if (target.phase !== 'downloading' || snapshot()?.activeDownloadBundleId !== target.id) {
            return null
        }
        return calculateModelDownloadTelemetry(samples(), target.pendingBytes, window.performance.now())
    }

    onMount(reload)
    onCleanup(() => {
        startupController?.abort()
        actionController?.abort()
    })

    return { realConnection, snapshot, loading, error, bundle, telemetry, reload, download, cancelDownload, remove }
}
