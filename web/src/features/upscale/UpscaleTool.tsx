import { For, Show, createSignal } from 'solid-js'
import { validateVideoFile } from '../../platform/media'
import { FilePicker, FormSection, RunBar, SelectedMedia, ToolPage } from '../../platform/ui'
import { ResultPanel, createJobRunner } from '../jobs'
import { ModelsCard } from '../models'
import type { ModelBundleController } from '../models'
import { UPSCALE_ENGINES, engineBundleId, upscaleToolById } from './tools'
import type { UpscaleEngine, UpscaleToolId } from './tools'
import { runUpscaleJob } from './upscale-api'
import type { FrameMultiplier, InterpolationModel, ScaleFactor, UpscaleJobRequest } from './upscale-api'

const INTERPOLATION_MODELS: readonly { id: InterpolationModel; label: string }[] = [
    { id: 'rife_4_26', label: 'RIFE 4.26' },
    { id: 'rife_4_25', label: 'RIFE 4.25' },
    { id: 'film', label: 'FILM' },
]
const FRAME_MULTIPLIERS: readonly FrameMultiplier[] = [2, 3]

function ScaleChoice(props: { value: ScaleFactor; disabled: boolean; onChange: (value: ScaleFactor) => void }) {
    return (
        <fieldset class="segmented" disabled={props.disabled}>
            <legend class="field__label">Во сколько раз увеличить</legend>
            <div class="segmented__options">
                <For each={[2, 4] as const}>
                    {(factor) => (
                        <label class="segmented__option" classList={{ 'segmented__option--selected': props.value === factor }}>
                            <input type="radio" name="upscale-factor" value={factor} checked={props.value === factor} onChange={() => props.onChange(factor)} />
                            <span class="segmented__value">×{factor}</span>
                            <span class="segmented__caption">{factor} раза</span>
                        </label>
                    )}
                </For>
            </div>
        </fieldset>
    )
}

export function UpscaleTool(props: { toolId: UpscaleToolId; active: boolean; kicker: string; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
    const runner = createJobRunner('upscale', real)
    const [video, setVideo] = createSignal<File | null>(null)
    const [videoError, setVideoError] = createSignal<string | null>(null)
    const [scale, setScale] = createSignal<ScaleFactor>(2)
    const [interpolationModel, setInterpolationModel] = createSignal<InterpolationModel>('rife_4_26')
    const [multiplier, setMultiplier] = createSignal<FrameMultiplier>(2)

    const engine = () => UPSCALE_ENGINES[props.toolId]
    const tool = () => upscaleToolById(props.toolId)
    const busy = runner.busy
    const bundleId = () => engineBundleId(engine(), scale())
    const runLabel = () => engine().kind === 'interpolation' ? `Повысить FPS ×${multiplier()}` : `Запустить upscale ×${scale()}`

    const blockedReason = (): string | null => {
        if (real()) {
            const bundle = props.models.bundle(bundleId())
            if (bundle === undefined) return 'Проверяю комплект моделей…'
            if (bundle.phase !== 'ready') return 'Сначала загрузи модели — комплект в правой колонке.'
            if (!bundle.executionEnabled) return bundle.executionBlockedReason ?? 'Запуск этого комплекта заблокирован.'
        }
        if (video() === null) return 'Выбери исходное видео.'
        return null
    }

    const jobRequest = (current: UpscaleEngine): UpscaleJobRequest => {
        switch (current.kind) {
            case 'interpolation':
                return { mode: 'interpolate', model: interpolationModel(), multiplier: multiplier() }
            case 'relayvsr':
                return { mode: 'relayvsr', scale: scale() }
        }
    }

    const run = () => {
        const file = video()
        if (file === null || blockedReason() !== null || busy()) return
        const current = engine()
        if (!real()) {
            runner.startDemo({ mode: 'upscale', referenceVideo: file, referenceImage: null, prompt: '', durationSeconds: null, scale: scale() }, `upscale-x${scale()}-demo.webm`)
            return
        }
        const request = jobRequest(current)
        runner.startReal((onUpdate, signal) => runUpscaleJob(file, request, onUpdate, signal))
    }

    const chooseVideo = (files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const error = validateVideoFile(file)
        setVideoError(error)
        if (error === null) {
            setVideo(file)
            runner.reset()
        }
    }

    return (
        <ToolPage
            tool={tool()}
            kicker={props.kicker}
            active={props.active}
            panelId="tool-upscale"
            aside={
                <>
                    <ModelsCard bundleId={bundleId()} models={props.models} />
                    <ResultPanel
                        label="Результат обработки"
                        emptyHint={real() ? 'Здесь появится обработанное видео.' : 'Здесь появится демо-видео WebM, собранное в браузере.'}
                        view={runner.view()}
                        onCancel={runner.cancel}
                    />
                </>
            }
        >
            <FormSection step={1} title="Исходное видео" description="FPS и звук исходника сохраняются.">
                <FilePicker
                    id="upscale-video"
                    label={engine().kind === 'interpolation' ? 'Видео для повышения FPS' : 'Видео для увеличения'}
                    hint="MP4, WebM или MOV · один файл"
                    accept="video/mp4,video/webm,video/quicktime,.m4v"
                    disabled={busy()}
                    error={videoError()}
                    onFiles={chooseVideo}
                />
                <Show when={video()} keyed>
                    {(file) => <SelectedMedia file={file} kind="video" disabled={busy()} onRemove={() => {
                        setVideo(null)
                        setVideoError(null)
                        runner.reset()
                    }} />}
                </Show>
            </FormSection>

            <FormSection step={2} title="Параметры">
                <Show when={engine().kind === 'interpolation'}>
                    <div class="field-grid">
                        <div class="field">
                            <label class="field__label" for="interpolation-model">Модель</label>
                            <select id="interpolation-model" class="select" value={interpolationModel()} disabled={busy()} onChange={(event) => setInterpolationModel(event.currentTarget.value as InterpolationModel)}>
                                <For each={INTERPOLATION_MODELS}>{(option) => <option value={option.id}>{option.label}</option>}</For>
                            </select>
                        </div>
                        <div class="field">
                            <label class="field__label" for="interpolation-multiplier">Во сколько раз больше кадров</label>
                            <select id="interpolation-multiplier" class="select" value={String(multiplier())} disabled={busy()} onChange={(event) => setMultiplier(event.currentTarget.value === '3' ? 3 : 2)}>
                                <For each={FRAME_MULTIPLIERS}>{(value) => <option value={String(value)}>{`×${value} — FPS × ${value}`}</option>}</For>
                            </select>
                        </div>
                    </div>
                    <p class="field__help">Длительность и звук сохраняются, FPS растёт: например, 24 → {24 * multiplier()}. Все кадры держатся в памяти — на очень длинных или больших видео её может не хватить.</p>
                </Show>

                <Show when={engine().kind === 'relayvsr'}>
                    <ScaleChoice value={scale()} disabled={busy()} onChange={setScale} />
                    <p class="field__help">Модель держит весь клип в памяти: на очень длинных или больших видео её может не хватить — тогда обрежь видео и обработай его частями.</p>
                </Show>
            </FormSection>

            <RunBar
                id="upscale-run"
                label={runLabel()}
                busyLabel={real() ? 'Обрабатываю…' : 'Готовлю демо…'}
                busy={busy()}
                blockedReason={blockedReason()}
                note={real() ? `${tool().label} обработает видео на GPU.` : 'Демо-режим: модели и GPU не запускаются.'}
                onRun={run}
            />
        </ToolPage>
    )
}
