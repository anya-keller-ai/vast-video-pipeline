import { For, Show, createSignal } from 'solid-js'
import { validateVideoFile } from '../../platform/media'
import { FilePicker, FormSection, RadioCards, RunBar, SelectedMedia, ToolPage } from '../../platform/ui'
import { ResultPanel, createJobRunner } from '../jobs'
import { ModelsCard } from '../models'
import type { ModelBundleController } from '../models'
import { VIGGLE_PROMPT_TEMPLATE } from './prompt-template'
import { VIGGLE_FRAME_OPTIONS, parsePins, runViggleJob } from './viggle-api'
import type { ViggleEngine, ViggleMode, ViggleResolution } from './viggle-api'
import { VIGGLE_TOOL, viggleBundleId } from './tool'

const MAX_REFERENCES = 4
const IMAGE_ACCEPT = 'image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp'
const MODE_OPTIONS = [
    { value: 'swap', title: 'Замена', description: 'Заменить людей или персонажей.' },
    { value: 'edit', title: 'Редактирование', description: 'Убрать или добавить объект, сменить фон, погоду, свет, стиль.' },
] as const
const RESOLUTION_OPTIONS = [
    { value: '832x480', title: '832×480', description: 'Быстрее и легче по памяти.' },
    { value: '1344x768', title: '1344×768', description: 'Только в Tela; в ComfyUI недоступно.' },
] as const
const ENGINE_OPTIONS = [
    { value: 'comfyui', title: 'ComfyUI', description: 'Граф из pinned workflow Viggle.' },
    { value: 'tela', title: 'Tela', description: 'Движок C++/CUDA, те же веса.' },
] as const

export function ViggleTool(props: { active: boolean; kicker: string; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
    const runner = createJobRunner('generation', real)
    const [mode, setMode] = createSignal<ViggleMode>('swap')
    const [engine, setEngine] = createSignal<ViggleEngine>('comfyui')
    const [resolution, setResolution] = createSignal<ViggleResolution>('832x480')
    const [source, setSource] = createSignal<File | null>(null)
    const [sourceError, setSourceError] = createSignal<string | null>(null)
    const [references, setReferences] = createSignal<File[]>([])
    const [frames, setFrames] = createSignal<number>(VIGGLE_FRAME_OPTIONS[0] ?? 90)
    const [seed, setSeed] = createSignal(0)
    const [prompt, setPrompt] = createSignal('')
    const [pinsText, setPinsText] = createSignal('')
    const busy = runner.busy
    const bundleId = () => viggleBundleId(mode())
    const pins = () => parsePins(pinsText())
    const comfyBlocked = () => engine() === 'comfyui' && resolution() === '1344x768'

    const blockedReason = (): string | null => {
        if (real()) {
            const bundle = props.models.bundle(bundleId())
            if (bundle === undefined) return 'Проверяю комплект моделей…'
            if (bundle.phase !== 'ready') return 'Сначала загрузи модели — комплект в правой колонке.'
            if (!bundle.executionEnabled) return bundle.executionBlockedReason ?? 'Запуск этого комплекта заблокирован.'
        }
        if (source() === null) return 'Выбери исходное видео.'
        if (references().length === 0) return 'Добавь хотя бы один референс-кадр.'
        if (prompt().trim().length === 0) return 'Напиши промт в шестисекционном формате.'
        const pinList = pins()
        if (pinList === null) return 'Pin-кадры — целые номера через запятую.'
        if (pinList.length > 0 && pinList.length !== references().length) return 'Один pin на каждый референс или пусто.'
        if (pinList.some((pin) => pin >= frames())) return `Pin должен быть меньше числа кадров (${frames()}).`
        if (comfyBlocked()) return '1344×768 доступно только в Tela.'
        return null
    }

    const run = () => {
        const file = source()
        const pinList = pins()
        if (file === null || pinList === null || blockedReason() !== null || busy()) return
        if (!real()) {
            runner.startDemo(
                { mode: 'generation', referenceVideo: file, referenceImage: references()[0] ?? null, prompt: prompt().trim(), durationSeconds: frames() / 24 },
                'viggle-demo.webm',
            )
            return
        }
        const options = {
            mode: mode(),
            engine: engine(),
            source: file,
            references: references(),
            resolution: resolution(),
            frames: frames(),
            seed: seed(),
            prompt: prompt().trim(),
            pins: pinList,
        }
        runner.startReal((onUpdate, signal) => runViggleJob(options, onUpdate, signal))
    }

    const chooseSource = (files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const error = validateVideoFile(file)
        setSourceError(error)
        if (error === null) {
            setSource(file)
            runner.reset()
        }
    }

    const addReferences = (files: File[]) => {
        setReferences([...references(), ...files].slice(0, MAX_REFERENCES))
        runner.reset()
    }

    return (
        <ToolPage
            tool={VIGGLE_TOOL}
            kicker={props.kicker}
            active={props.active}
            panelId="tool-viggle"
            aside={
                <>
                    <ModelsCard bundleId={bundleId()} models={props.models} />
                    <ResultPanel
                        label="Результат Viggle Remake"
                        emptyHint={real() ? 'Здесь появится видео с исходным звуком.' : 'Здесь появится демо-видео WebM, собранное в браузере.'}
                        view={runner.view()}
                        onCancel={runner.cancel}
                    />
                </>
            }
        >
            <RadioCards
                name="viggle-mode"
                legend="Что делаем"
                options={MODE_OPTIONS}
                value={mode()}
                disabled={busy()}
                columns={2}
                onChange={(value) => {
                    setMode(value)
                    runner.reset()
                }}
            />

            <FormSection step={1} title="Исходное видео" description="Звук берётся из этого файла. Кадры приводятся к 24 fps.">
                <FilePicker
                    id="viggle-source"
                    label="Видео для переделки"
                    hint="MP4, WebM или MOV · один файл"
                    accept="video/mp4,video/webm,video/quicktime,.m4v"
                    disabled={busy()}
                    error={sourceError()}
                    onFiles={chooseSource}
                />
                <Show when={source()} keyed>
                    {(file) => (
                        <SelectedMedia
                            file={file}
                            kind="video"
                            disabled={busy()}
                            onRemove={() => {
                                setSource(null)
                                setSourceError(null)
                                runner.reset()
                            }}
                        />
                    )}
                </Show>
            </FormSection>

            <FormSection step={2} title="Референсы" description={`До ${MAX_REFERENCES} кадров-рисунков: в промте это <Picture 1>…<Picture ${MAX_REFERENCES}>.`}>
                <FilePicker
                    id="viggle-references"
                    label="Кадры-референсы"
                    hint="JPG, PNG или WebP"
                    accept={IMAGE_ACCEPT}
                    multiple
                    optional
                    error={null}
                    disabled={busy() || references().length >= MAX_REFERENCES}
                    count={{ current: references().length, max: MAX_REFERENCES }}
                    onFiles={addReferences}
                />
                <Show when={references().length > 0}>
                    <ul class="issue-list" aria-label="Референсы">
                        <For each={references()}>
                            {(file, index) => (
                                <li>
                                    {`<Picture ${index() + 1}>: ${file.name} `}
                                    <button
                                        type="button"
                                        class="link-button"
                                        disabled={busy()}
                                        onClick={() => {
                                            setReferences(references().filter((_, item) => item !== index()))
                                            runner.reset()
                                        }}
                                    >
                                        Убрать
                                    </button>
                                </li>
                            )}
                        </For>
                    </ul>
                </Show>
            </FormSection>

            <FormSection step={3} title="Параметры">
                <RadioCards
                    name="viggle-engine"
                    legend="Движок"
                    options={ENGINE_OPTIONS}
                    value={engine()}
                    disabled={busy()}
                    columns={2}
                    onChange={(value) => {
                        setEngine(value)
                        runner.reset()
                    }}
                />
                <RadioCards
                    name="viggle-resolution"
                    legend="Разрешение"
                    options={RESOLUTION_OPTIONS}
                    value={resolution()}
                    disabled={busy()}
                    columns={2}
                    onChange={(value) => {
                        setResolution(value)
                        runner.reset()
                    }}
                />
                <div class="field-grid">
                    <div class="field">
                        <label class="field__label" for="viggle-frames">Кадров</label>
                        <select
                            id="viggle-frames"
                            class="select"
                            value={frames()}
                            disabled={busy()}
                            onChange={(event) => {
                                setFrames(Number(event.currentTarget.value))
                                runner.reset()
                            }}
                        >
                            <For each={VIGGLE_FRAME_OPTIONS}>
                                {(value) => <option value={value}>{`${value} · ${(value / 24).toFixed(2)} с`}</option>}
                            </For>
                        </select>
                    </div>
                    <div class="field">
                        <label class="field__label" for="viggle-seed">Seed</label>
                        <input
                            id="viggle-seed"
                            class="input"
                            type="number"
                            min="0"
                            value={seed()}
                            disabled={busy()}
                            onInput={(event) => setSeed(Math.max(0, Math.trunc(Number(event.currentTarget.value) || 0)))}
                        />
                    </div>
                </div>
                <div class="field">
                    <label class="field__label" for="viggle-pins">Pin-кадры (необязательно)</label>
                    <input
                        id="viggle-pins"
                        class="input"
                        type="text"
                        placeholder="например: 12, 96"
                        value={pinsText()}
                        disabled={busy()}
                        onInput={(event) => setPinsText(event.currentTarget.value)}
                    />
                    <p class="field__help">По одному номеру кадра на каждый референс, по порядку. Пусто — референсы без закрепления.</p>
                </div>
            </FormSection>

            <FormSection step={4} title="Промт" description="Шесть разделов, как в примерах Viggle Remake.">
                <div class="field">
                    <label class="field__label" for="viggle-prompt">Промт</label>
                    <textarea
                        id="viggle-prompt"
                        class="textarea"
                        rows={12}
                        value={prompt()}
                        disabled={busy()}
                        onInput={(event) => setPrompt(event.currentTarget.value)}
                    />
                    <button type="button" class="link-button" disabled={busy()} onClick={() => setPrompt(VIGGLE_PROMPT_TEMPLATE)}>
                        Вставить шаблон
                    </button>
                </div>
            </FormSection>

            <RunBar
                id="viggle-run"
                label="Запустить Viggle Remake"
                busyLabel={real() ? 'Обрабатываю…' : 'Готовлю демо…'}
                busy={busy()}
                blockedReason={blockedReason()}
                note={real() ? 'Модель выполнится на GPU выбранным движком.' : 'Демо-режим: модели и GPU не запускаются.'}
                onRun={run}
            />
        </ToolPage>
    )
}
