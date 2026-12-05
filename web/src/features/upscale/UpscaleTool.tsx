import { For, Show, createSignal } from 'solid-js'
import { validateVideoFile } from '../../platform/media'
import { FilePicker, FormSection, RadioCards, RunBar, SelectedMedia, ToolPage } from '../../platform/ui'
import { ResultPanel, createJobRunner } from '../jobs'
import { ModelsCard } from '../models'
import type { ModelBundleController } from '../models'
import { UPSCALE_ENGINES, engineBundleId, upscaleToolById } from './tools'
import type { UpscaleEngine, UpscaleToolId } from './tools'
import { runUpscaleJob } from './upscale-api'
import type { FrameMultiplier, InterpolationModel, ScaleFactor, SeedVrModel, UpscaleJobRequest } from './upscale-api'

const SEEDVR_MODELS: readonly { value: SeedVrModel; title: string; description: string }[] = [
    { value: '3b', title: '3B', description: 'Быстрее, меньше памяти' },
    { value: '7b', title: '7B', description: 'Выше качество' },
    { value: '7b_sharp', title: '7B Sharp', description: 'Качество и резкость' },
]
const SEEDVR_BATCH_SIZES = [1, 5, 9, 13] as const
const SEEDVR_OVERLAPS = [0, 1, 2, 3, 4] as const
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
    const [seedVrModel, setSeedVrModel] = createSignal<SeedVrModel>('7b_sharp')
    const [batch, setBatch] = createSignal(1)
    const [overlap, setOverlap] = createSignal(0)
    const [interpolationModel, setInterpolationModel] = createSignal<InterpolationModel>('rife_4_26')
    const [multiplier, setMultiplier] = createSignal<FrameMultiplier>(2)

    const engine = () => UPSCALE_ENGINES[props.toolId]
    const tool = () => upscaleToolById(props.toolId)
    const busy = runner.busy
    const effectiveScale = (): ScaleFactor => {
        const current = engine()
        return current.kind === 'fixed' ? current.scale : scale()
    }
    const bundleId = () => engineBundleId(engine(), effectiveScale())
    const runLabel = () => engine().kind === 'interpolation' ? `Повысить FPS ×${multiplier()}` : `Запустить upscale ×${effectiveScale()}`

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
            case 'fixed':
                return { mode: 'upscale_model', model: current.model }
            case 'flashvsr':
                return { mode: 'flashvsr', scale: scale(), variant: current.variant }
            case 'seedvr2':
                return { mode: 'upscale', scale: scale(), model: seedVrModel(), batchSize: batch(), temporalOverlap: Math.min(overlap(), batch() - 1) }
        }
    }

    const run = () => {
        const file = video()
        if (file === null || blockedReason() !== null || busy()) return
        const current = engine()
        if (!real()) {
            runner.startDemo({ mode: 'upscale', referenceVideo: file, referenceImage: null, prompt: '', durationSeconds: null, scale: effectiveScale() }, `upscale-x${effectiveScale()}-demo.webm`)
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
                <Show when={engine().kind === 'seedvr2'}>
                    <RadioCards
                        name="seedvr-model"
                        legend="Модель"
                        options={SEEDVR_MODELS}
                        value={seedVrModel()}
                        disabled={busy()}
                        onChange={setSeedVrModel}
                    />
                    <div class="field-grid">
                        <div class="field">
                            <label class="field__label" for="seedvr-batch">Кадров за проход</label>
                            <select id="seedvr-batch" class="select" value={batch()} disabled={busy()} onChange={(event) => setBatch(Number(event.currentTarget.value))}>
                                <For each={SEEDVR_BATCH_SIZES}>
                                    {(size) => <option value={size}>{size === 1 ? '1 · минимум памяти' : `${size} · быстрее, больше памяти`}</option>}
                                </For>
                            </select>
                        </div>
                        <div class="field">
                            <label class="field__label" for="seedvr-overlap">Перекрытие пачек</label>
                            <select id="seedvr-overlap" class="select" value={overlap()} disabled={busy() || batch() === 1} onChange={(event) => setOverlap(Number(event.currentTarget.value))}>
                                <For each={SEEDVR_OVERLAPS}>{(value) => <option value={value}>{value}</option>}</For>
                            </select>
                        </div>
                    </div>
                    <p class="field__help">Размер пачки вида 4n+1. При 1 возможно мерцание; при нехватке памяти уменьши размер. Перекрытие сглаживает стыки пачек и должно быть меньше размера пачки.</p>
                </Show>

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

                <Show when={engine().kind === 'seedvr2' || engine().kind === 'flashvsr' || engine().kind === 'relayvsr'}>
                    <ScaleChoice value={scale()} disabled={busy()} onChange={setScale} />
                </Show>

                <Show when={engine().kind === 'relayvsr'}>
                    <p class="field__help">Модель держит весь клип в памяти: на очень длинных или больших видео её может не хватить — тогда обрежь видео и обработай его частями.</p>
                </Show>

                <Show when={engine().kind === 'fixed'}>
                    <p class="field__static">Масштаб этой модели фиксирован: ×{effectiveScale()}.</p>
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
