import type { ModelBundleController } from './model-bundle-controller'
import { buttonStyles } from '../../platform/ui'

/** Connection mode, ready bundle count and a manual refresh for the top bar. */
export function ConnectionStatus(props: { models: ModelBundleController }) {
    const readyCount = () => props.models.snapshot()?.bundles.filter((bundle) => bundle.phase === 'ready').length ?? 0
    const bundleCount = () => props.models.snapshot()?.bundles.length ?? 0
    const connection = () => {
        const real = props.models.realConnection()
        if (real === null) return { tone: 'pending', text: 'Подключаюсь к мастерской…' }
        return real
            ? { tone: 'live', text: 'Vast · реальные модели и GPU' }
            : { tone: 'demo', text: 'Демо-режим' }
    }

    return (
        <div class="topbar__status">
            <span class={`connection connection--${connection().tone}`}>
                <span class="connection__dot" aria-hidden="true" />
                {connection().text}
            </span>
            <span class="topbar__count">Моделей готово: {readyCount()} из {bundleCount()}</span>
            <button class={buttonStyles({ tone: 'quiet', size: 'small' })} type="button" onClick={() => props.models.reload()}>
                <span class="topbar__label-long">Обновить статус</span>
                <span class="topbar__label-short">Обновить</span>
            </button>
        </div>
    )
}
