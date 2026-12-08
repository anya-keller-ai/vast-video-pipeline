import { For, Show, createSignal, onCleanup, untrack } from 'solid-js'
import {
    areGuideFramesValid,
    formatH3Duration,
    formatH3Resolution,
    guideFrameError,
    H3_DURATION_OPTIONS,
    H3_FRAMES_PER_SECOND,
    H3_OUTPUT_HEIGHT,
    H3_OUTPUT_WIDTH,
    H3_RESOLUTION_OPTIONS,
    h3FrameCountForDuration,
    h3GeneratedDurationSeconds,
} from './h3-generation'
import type { GuideFrame, H3DurationOption, H3Resolution } from './h3-generation'
import { validateAudioBatch, validateImageBatch, validateVideoFile } from '../../platform/media'
import { FilePicker, FormSection, ImageThumb, RadioCards, RunBar, SelectedMedia, ToolPage, buttonStyles } from '../../platform/ui'
import { ResultPanel, createJobRunner } from '../jobs'
import { ModelsCard } from '../models'
import type { ModelBundleController } from '../models'
import { runPikaJob } from './pika-api'
import type { PikaEngine, PikaModelVariant, RealismStrength, RefImageSize } from './pika-api'
import { PIKA_BUNDLE_IDS, PIKA_TOOL } from './tool'

// Limits of MiniMaxH3ReferenceToVideo inputs used by Pika Ref2VA.
const MAX_IMAGES = 9
const MAX_AUDIOS = 3
const PROMPT_LIMIT = 8_000
const IMAGE_ACCEPT = 'image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp'
const VIDEO_ACCEPT = 'video/mp4,video/webm,video/quicktime,.m4v'
const AUDIO_ACCEPT = 'audio/wav,audio/mpeg,audio/flac,audio/mp4,audio/ogg,audio/aac,.wav,.mp3,.flac,.m4a,.ogg,.aac'

type PikaMode = 'new' | 'refine'

const MODEL_VARIANT_OPTIONS = [
    { value: 'full', title: 'Полная', description: 'Исходная модель H3, на которой обучали Pika.', meta: 'int8 · 34 ГБ' },
    { value: 'pruned', title: 'Облегчённая (pruned)', description: 'Меньше и легче по памяти; качество с LoRA Pika не проверено.', meta: 'int8 · 21 ГБ' },
] as const

const ENGINE_OPTIONS = [
    { value: 'comfyui', title: 'ComfyUI', description: 'Все возможности Pika, включая опорные кадры и уточнение черновика.' },
    { value: 'tela', title: 'Tela', description: 'Движок C++/CUDA, по замерам авторов быстрее. Без опорных кадров и уточнения черновика.', meta: 'бета' },
] as const

type RealismChoice = 'off' | '0.6' | '0.8' | '1.0'

const REALISM_OPTIONS = [
    { value: 'off', title: 'Выкл', description: 'Только LoRA Pika.' },
    { value: '0.6', title: 'Мягко', description: 'Лёгкая коррекция кожи и мимики.', meta: '0.6' },
    { value: '0.8', title: 'Средне', description: 'Заметнее, но мягче полной силы.', meta: '0.8' },
    { value: '1.0', title: 'Полностью', description: 'Сила, задуманная автором LoRA.', meta: '1.0' },
] as const

const REALISM_STRENGTHS: Record<RealismChoice, RealismStrength | null> = { off: null, '0.6': 0.6, '0.8': 0.8, '1.0': 1 }

const MODE_OPTIONS = [
    { value: 'new', title: 'Новое видео', description: 'Генерация с нуля по промту и референсам.' },
    { value: 'refine', title: 'Черновик → полный размер', description: 'Готовый MP4 поднимается до 1344×768 и уточняется Pika. Длительность и звук берутся из файла.' },
] as const

function rejectionText(rejected: readonly { name: string; reason: string }[]): string | null {
    return rejected.length === 0 ? null : rejected.map((item) => `${item.name}: ${item.reason}`).join(' ')
}

export function PikaTool(props: { active: boolean; kicker: string; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
    const runner = createJobRunner('generation', real)
    const [mode, setMode] = createSignal<PikaMode>('new')
    const [prompt, setPrompt] = createSignal('')
    const [images, setImages] = createSignal<File[]>([])
    const [motionVideo, setMotionVideo] = createSignal<File | null>(null)
    const [draftVideo, setDraftVideo] = createSignal<File | null>(null)
    const [audios, setAudios] = createSignal<File[]>([])
    const [guides, setGuides] = createSignal<GuideFrame[]>([])
    const [duration, setDuration] = createSignal<number>(H3_DURATION_OPTIONS[0]?.seconds ?? 0)
    const [resolution, setResolution] = createSignal<H3Resolution>('standard')
    const [refImageSize, setRefImageSize] = createSignal<RefImageSize>('match')
    const [modelVariant, setModelVariant] = createSignal<PikaModelVariant>('full')
    const [engine, setEngine] = createSignal<PikaEngine>('comfyui')
    const [realism, setRealism] = createSignal<RealismChoice>('off')
    const [imageError, setImageError] = createSignal<string | null>(null)
    const [motionError, setMotionError] = createSignal<string | null>(null)
    const [draftError, setDraftError] = createSignal<string | null>(null)
    const [audioError, setAudioError] = createSignal<string | null>(null)
    const [guideError, setGuideError] = createSignal<string | null>(null)
    let nextGuideId = 0

    const refine = () => mode() === 'refine'
    // The draft section is shown first in refine mode and shifts the numbering.
    const step = (base: number) => base + (refine() ? 1 : 0)
    const busy = runner.busy
    const frameCount = () => h3FrameCountForDuration(duration())
    const guideLimit = () => frameCount() ?? 0
    const tela = () => engine() === 'tela'
    const bundleId = () => PIKA_BUNDLE_IDS[engine()][modelVariant()]
    // Tela has no frame guides and no draft refinement: those keep ComfyUI.
    const engineLockReason = (): string | null => {
        if (refine()) return '«Черновик → полный размер» работает только в ComfyUI.'
        if (guides().length > 0) return 'Опорные кадры работают только в ComfyUI — убери их, чтобы выбрать Tela.'
        return null
    }
    const bundle = () => props.models.bundle(bundleId())
    const edited = () => runner.reset()

    const selectedResolution = () => H3_RESOLUTION_OPTIONS.find((option) => option.id === resolution())
        ?? { id: 'standard' as const, label: 'Стандарт', width: H3_OUTPUT_WIDTH, height: H3_OUTPUT_HEIGHT }

    const durationHelp = () => {
        const seconds = h3GeneratedDurationSeconds(duration())
        if (seconds === null) return 'Выбери длительность из списка.'
        if (refine() && draftVideo() !== null) {
            return `Длительность и число кадров берутся из черновика (${seconds.toFixed(3)} с). Опорные кадры используют эту сетку.`
        }
        if (!real()) return `Демо-видео будет длиться ${seconds.toFixed(3)} с; H3 и разрешение не проверяются.`
        return `H3 создаст ровно ${seconds.toFixed(3)} с: ${frameCount()} кадров по сетке 17×k+5 при ${H3_FRAMES_PER_SECOND} fps, без обрезки. Кадр ${selectedResolution().width}×${selectedResolution().height}.`
    }

    const blockedReason = (): string | null => {
        if (real()) {
            const current = bundle()
            if (current === undefined) return 'Проверяю комплект моделей…'
            if (current.phase !== 'ready') return 'Сначала загрузи модели — комплект в правой колонке.'
            if (!current.executionEnabled) return current.executionBlockedReason ?? 'Запуск этого комплекта заблокирован.'
            if (refine() && draftVideo() === null) return 'Добавь готовый черновик MP4.'
            if (images().length === 0 && motionVideo() === null) return 'Добавь хотя бы одно изображение или видео-референс.'
        }
        if (prompt().trim().length === 0) return 'Напиши промт, чтобы запустить генерацию.'
        if (frameCount() === null) return 'Выбери длительность.'
        if (real() && !areGuideFramesValid(guides(), frameCount())) return 'Исправь номера опорных кадров.'
        return null
    }

    const run = () => {
        const seconds = h3GeneratedDurationSeconds(duration())
        if (blockedReason() !== null || busy() || seconds === null) return
        if (real()) {
            const options = {
                prompt: prompt().trim(),
                images: images(),
                video: motionVideo(),
                draftVideo: refine() ? draftVideo() : null,
                audios: audios(),
                durationSeconds: duration(),
                resolution: refine() ? 'standard' : resolution(),
                seed: Math.floor(Math.random() * Number.MAX_SAFE_INTEGER),
                refImageSize: refImageSize(),
                modelVariant: modelVariant(),
                realismStrength: REALISM_STRENGTHS[realism()],
                engine: engine(),
                draftToFull: refine(),
                guides: guides(),
            }
            runner.startReal((onUpdate, signal) => runPikaJob(options, onUpdate, signal))
            return
        }
        runner.startDemo({
            mode: 'generation',
            referenceVideo: motionVideo(),
            referenceImage: images()[0] ?? null,
            prompt: prompt().trim(),
            durationSeconds: seconds,
        }, 'generation-demo.webm')
    }

    const addImages = (files: File[]) => {
        const validation = validateImageBatch(images().length, files, MAX_IMAGES)
        if (validation.accepted.length > 0) {
            setImages((current) => [...current, ...validation.accepted])
            edited()
        }
        setImageError(rejectionText(validation.rejected))
    }

    const addAudios = (files: File[]) => {
        const validation = validateAudioBatch(audios().length, files, MAX_AUDIOS)
        if (validation.accepted.length > 0) {
            setAudios((current) => [...current, ...validation.accepted])
            edited()
        }
        setAudioError(rejectionText(validation.rejected))
    }

    const addGuides = (files: File[]) => {
        const validation = validateImageBatch(guides().length, files, guideLimit())
        if (validation.accepted.length > 0) {
            setGuides((current) => {
                const next = [...current]
                for (const file of validation.accepted) {
                    // The lowest free frame keeps every new guide valid and unique.
                    let frame = 0
                    while (next.some((guide) => guide.frame === frame)) frame += 1
                    nextGuideId += 1
                    next.push({ id: nextGuideId, file, frame })
                }
                return next
            })
            edited()
        }
        setGuideError(rejectionText(validation.rejected))
    }

    const chooseMotionVideo = (files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const error = validateVideoFile(file)
        setMotionError(error)
        if (error === null) {
            setMotionVideo(file)
            edited()
        }
    }

    const chooseDraft = (files: File[]) => {
        const file = files[0]
        if (file === undefined) return
        const error = file.name.toLowerCase().endsWith('.mp4') ? validateVideoFile(file) : 'Черновик должен быть файлом MP4.'
        setDraftError(error)
        if (error !== null) return
        setDraftVideo(file)
        edited()
        matchDurationToDraft(file)
    }

    const matchDurationToDraft = (file: File) => {
        const preview = document.createElement('video')
        const previewUrl = URL.createObjectURL(file)
        preview.preload = 'metadata'
        preview.onloadedmetadata = () => {
            const option = H3_DURATION_OPTIONS.reduce<H3DurationOption | null>((closest, candidate) => (
                closest === null || Math.abs(candidate.seconds - preview.duration) < Math.abs(closest.seconds - preview.duration)
                    ? candidate
                    : closest
            ), null)
            if (option !== null && Math.abs(option.seconds - preview.duration) <= 0.1) {
                setDuration(option.seconds)
            }
            URL.revokeObjectURL(previewUrl)
        }
        preview.onerror = () => URL.revokeObjectURL(previewUrl)
        preview.src = previewUrl
    }

    return (
        <ToolPage
            tool={PIKA_TOOL}
            kicker={props.kicker}
            active={props.active}
            panelId="tool-pika"
            aside={
                <>
                    <ModelsCard bundleId={bundleId()} models={props.models} />
                    <ResultPanel
                        label="Результат генерации"
                        emptyHint={real() ? 'Здесь появится MP4 с видео и звуком.' : 'Здесь появится демо-видео WebM, собранное в браузере.'}
                        view={runner.view()}
                        onCancel={runner.cancel}
                    />
                </>
            }
        >
            <RadioCards
                name="pika-mode"
                legend="Что делаем"
                options={MODE_OPTIONS}
                value={mode()}
                disabled={busy() || tela()}
                columns={2}
                onChange={(value) => {
                    setMode(value)
                    edited()
                }}
            />

            <Show when={refine()}>
                <FormSection step={1} title="Готовый черновик" description="Один MP4 из H3: 24 fps, со звуком.">
                    <FilePicker
                        id="pika-draft-video"
                        label="Черновик MP4"
                        hint="MP4 · один файл"
                        accept="video/mp4,.mp4"
                        disabled={busy()}
                        error={draftError()}
                        onFiles={chooseDraft}
                    />
                    <Show when={draftVideo()} keyed>
                        {(file) => <SelectedMedia file={file} kind="video" disabled={busy()} onRemove={() => {
                            setDraftVideo(null)
                            setDraftError(null)
                            edited()
                        }} />}
                    </Show>
                </FormSection>
            </Show>

            <FormSection
                step={step(1)}
                title="Референсы"
                description="Изображения задают внешность, видео — только движение. В промте ссылайся на них как <Picture 1>, <Video 1>, <Audio 1>."
            >
                <FilePicker
                    id="generation-images"
                    label="Изображения"
                    hint="JPG, PNG или WebP"
                    accept={IMAGE_ACCEPT}
                    multiple
                    disabled={busy() || images().length >= MAX_IMAGES}
                    error={imageError()}
                    count={{ current: images().length, max: MAX_IMAGES }}
                    onFiles={addImages}
                />
                <Show when={images().length > 0}>
                    <div class="thumbs" aria-label="Загруженные изображения">
                        <For each={images()}>
                            {(file, index) => (
                                <ImageThumb file={file} index={index() + 1} disabled={busy()} onRemove={() => {
                                    setImages((current) => current.filter((candidate) => candidate !== file))
                                    setImageError(null)
                                    edited()
                                }} />
                            )}
                        </For>
                    </div>
                </Show>

                <FilePicker
                    id="generation-video"
                    label="Видео движения"
                    hint="MP4, WebM или MOV · один файл"
                    accept={VIDEO_ACCEPT}
                    optional
                    disabled={busy()}
                    error={motionError()}
                    onFiles={chooseMotionVideo}
                />
                <Show when={motionVideo()} keyed>
                    {(file) => <SelectedMedia file={file} kind="video" caption="<Video 1>" disabled={busy()} onRemove={() => {
                        setMotionVideo(null)
                        setMotionError(null)
                        edited()
                    }} />}
                </Show>

                <FilePicker
                    id="generation-audios"
                    label="Аудио"
                    hint="WAV, MP3, FLAC, M4A, OGG или AAC"
                    accept={AUDIO_ACCEPT}
                    multiple
                    optional
                    disabled={busy() || audios().length >= MAX_AUDIOS}
                    error={audioError()}
                    count={{ current: audios().length, max: MAX_AUDIOS }}
                    onFiles={addAudios}
                />
                <Show when={audios().length > 0}>
                    <div class="media-list" aria-label="Загруженные аудио">
                        <For each={audios()}>
                            {(file, index) => (
                                <SelectedMedia file={file} kind="audio" caption={`<Audio ${index() + 1}>`} disabled={busy()} onRemove={() => {
                                    setAudios((current) => current.filter((candidate) => candidate !== file))
                                    setAudioError(null)
                                    edited()
                                }} />
                            )}
                        </For>
                    </div>
                </Show>
            </FormSection>

            <FormSection step={step(2)} title="Описание сцены" description="Назначай роли явно: «<Picture 1> — внешность персонажа, <Video 1> — только движение».">
                <div class="field">
                    <div class="field__header">
                        <label class="field__label" for="generation-prompt">Промт</label>
                        <span class="field__count">{prompt().length} / {PROMPT_LIMIT.toLocaleString('ru-RU')}</span>
                    </div>
                    <textarea
                        id="generation-prompt"
                        class="textarea"
                        value={prompt()}
                        maxLength={PROMPT_LIMIT}
                        rows={6}
                        disabled={busy()}
                        placeholder="Опиши сцену, движение камеры и звук…"
                        aria-describedby="generation-prompt-help"
                        onInput={(event) => {
                            setPrompt(event.currentTarget.value)
                            edited()
                        }}
                    />
                    <p id="generation-prompt-help" class="field__help">
                        {real() ? 'Обязательно. Все добавленные референсы передаются в workflow.' : 'Обязательно. В демо-режиме текст только попадёт в кадр.'}
                    </p>
                </div>
            </FormSection>

            <FormSection step={step(3)} title="Параметры">
                <RadioCards
                    name="pika-engine"
                    legend="Движок"
                    options={ENGINE_OPTIONS}
                    value={engine()}
                    disabled={busy() || engineLockReason() !== null}
                    columns={2}
                    onChange={(value) => {
                        setEngine(value)
                        edited()
                    }}
                />
                <Show when={engineLockReason()}>
                    {(reason) => <p class="field__help">{reason()}</p>}
                </Show>
                <Show when={tela()}>
                    <p class="field__help">Tela рендерит Pika на тех же int8-весах и LoRA; нужен свой комплект с видео-VAE int8. Опорные кадры и «Черновик → полный размер» доступны только в ComfyUI.</p>
                </Show>
                <RadioCards
                    name="pika-model-variant"
                    legend="Модель H3"
                    options={MODEL_VARIANT_OPTIONS}
                    value={modelVariant()}
                    disabled={busy()}
                    columns={2}
                    onChange={(value) => {
                        setModelVariant(value)
                        edited()
                    }}
                />
                <RadioCards
                    name="pika-realism"
                    legend="Реализм лиц"
                    options={REALISM_OPTIONS}
                    value={realism()}
                    disabled={busy()}
                    onChange={(value) => {
                        setRealism(value)
                        edited()
                    }}
                />
                <Show when={realism() !== 'off'}>
                    <p class="field__help">LoRA fal «Realism People» добавляется после LoRA Pika, а в начало промта автоматически встаёт триггер r34l1sm. Совместная работа с LoRA Pika не проверена.</p>
                </Show>
                <div class="field-grid">
                    <div class="field">
                        <label class="field__label" for="generation-duration">Длительность, секунд</label>
                        <select
                            id="generation-duration"
                            class="select"
                            value={String(frameCount() ?? '')}
                            disabled={busy() || refine()}
                            aria-describedby="generation-duration-help"
                            onChange={(event) => {
                                setDuration(Number(event.currentTarget.value) / H3_FRAMES_PER_SECOND)
                                edited()
                            }}
                        >
                            <For each={H3_DURATION_OPTIONS}>
                                {(option) => <option value={String(option.frames)}>{formatH3Duration(option)}</option>}
                            </For>
                        </select>
                        <p id="generation-duration-help" class="field__help">{durationHelp()}</p>
                    </div>
                    <div class="field">
                        <label class="field__label" for="generation-resolution">Разрешение</label>
                        <select
                            id="generation-resolution"
                            class="select"
                            value={refine() ? 'standard' : resolution()}
                            disabled={busy() || refine()}
                            aria-describedby="generation-resolution-help"
                            onChange={(event) => {
                                setResolution(event.currentTarget.value === 'draft' ? 'draft' : 'standard')
                                edited()
                            }}
                        >
                            <For each={H3_RESOLUTION_OPTIONS}>
                                {(option) => <option value={option.id}>{formatH3Resolution(option)}</option>}
                            </For>
                        </select>
                        <p id="generation-resolution-help" class="field__help">
                            {refine() ? 'Итоговый размер уточнения — 1344×768.' : 'Черновик в 4,8 раза меньше по пикселям: быстрее и легче по памяти, удобен для проверки промта. Шаги и LoRA не меняются.'}
                        </p>
                    </div>
                    <div class="field">
                        <label class="field__label" for="ref-image-size">Размер референс-изображений</label>
                        <select
                            id="ref-image-size"
                            class="select"
                            value={refImageSize()}
                            disabled={busy()}
                            onChange={(event) => setRefImageSize(event.currentTarget.value === 'max' ? 'max' : 'match')}
                        >
                            <option value="match">По площади кадра</option>
                            <option value="max">2048 px</option>
                        </select>
                        <p class="field__help">{refImageSize() === 'max' ? 'Точнее передаёт внешность, но может работать в разы медленнее.' : 'Быстрее: изображения приводятся к площади кадра.'}</p>
                    </div>
                </div>
            </FormSection>

            <Show when={real() && !tela()}>
                <FormSection
                    step={step(4)}
                    title="Опорные кадры"
                    description={`Картинка закрепляется на выбранном кадре — видео пройдёт через неё. Кадры от 0 до ${Math.max(guideLimit() - 1, 0)}.`}
                >
                    <FilePicker
                        id="guide-images"
                        label="Изображения опорных кадров"
                        hint="JPG, PNG или WebP"
                        accept={IMAGE_ACCEPT}
                        multiple
                        optional
                        disabled={busy() || guides().length >= guideLimit()}
                        error={guideError()}
                        count={{ current: guides().length, max: guideLimit() }}
                        onFiles={addGuides}
                    />
                    <Show when={guides().length > 0}>
                        <ul class="guides" aria-label="Опорные кадры">
                            <For each={guides()}>
                                {(guide, index) => (
                                    <GuideRow
                                        guide={guide}
                                        index={index() + 1}
                                        error={guideFrameError(guides(), index(), frameCount())}
                                        disabled={busy()}
                                        onFrame={(frame) => {
                                            setGuides((current) => current.map((item) => item.id === guide.id ? { ...item, frame } : item))
                                            edited()
                                        }}
                                        onRemove={() => {
                                            setGuides((current) => current.filter((item) => item.id !== guide.id))
                                            setGuideError(null)
                                            edited()
                                        }}
                                    />
                                )}
                            </For>
                        </ul>
                    </Show>
                </FormSection>
            </Show>

            <RunBar
                id="pika-run"
                label={refine() ? 'Поднять разрешение' : 'Сгенерировать видео'}
                busyLabel={real() ? 'Обрабатываю…' : 'Готовлю демо…'}
                busy={busy()}
                blockedReason={blockedReason()}
                note={real() ? 'Результат — MP4 с видео и звуком.' : 'Демо-режим: H3 и GPU не запускаются.'}
                onRun={run}
            />
        </ToolPage>
    )
}

function GuideRow(props: {
    guide: GuideFrame
    index: number
    error: string | null
    disabled: boolean
    onFrame: (frame: number) => void
    onRemove: () => void
}) {
    const file = untrack(() => props.guide.file)
    const url = URL.createObjectURL(file)
    onCleanup(() => URL.revokeObjectURL(url))
    const inputId = `guide-frame-${untrack(() => props.guide.id)}`
    const errorId = `${inputId}-error`

    return (
        <li class="guide" classList={{ 'guide--invalid': props.error !== null }}>
            <img src={url} alt={`Опорный кадр ${props.index}: ${file.name}`} loading="lazy" />
            <div class="guide__fields">
                <p class="guide__name" title={file.name}>{file.name}</p>
                <label class="guide__frame">
                    <span>Кадр</span>
                    <input
                        id={inputId}
                        class="input input--compact"
                        type="number"
                        min="0"
                        step="1"
                        value={props.guide.frame}
                        disabled={props.disabled}
                        aria-invalid={props.error !== null}
                        aria-describedby={props.error === null ? undefined : errorId}
                        onInput={(event) => props.onFrame(event.currentTarget.valueAsNumber)}
                    />
                </label>
                <Show when={props.error}>
                    {(message) => <p id={errorId} class="field__error" role="alert">{message()}</p>}
                </Show>
            </div>
            <button
                class={buttonStyles({ tone: 'quiet', size: 'small' })}
                type="button"
                disabled={props.disabled}
                onClick={() => props.onRemove()}
                aria-label={`Удалить опорный кадр ${file.name}`}
            >
                Убрать
            </button>
        </li>
    )
}
