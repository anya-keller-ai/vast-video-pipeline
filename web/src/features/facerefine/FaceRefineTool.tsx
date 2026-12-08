import { Show, createSignal } from 'solid-js'
import { validateVideoFile } from '../../platform/media'
import { FilePicker, FormSection, RunBar, SelectedMedia, ToolPage } from '../../platform/ui'
import { ResultPanel, createJobRunner } from '../jobs'
import { ModelsCard } from '../models'
import type { ModelBundleController } from '../models'
import { runFaceRefineJob } from './facerefine-api'
import { FACEREFINE_BUNDLE_ID, FACEREFINE_TOOL } from './tool'

const IMAGE_ACCEPT = 'image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp'

export function FaceRefineTool(props: { active: boolean; kicker: string; models: ModelBundleController }) {
    const real = () => props.models.realConnection() === true
    const runner = createJobRunner('generation', real)
    const [source, setSource] = createSignal<File | null>(null)
    const [sourceError, setSourceError] = createSignal<string | null>(null)
    const [character, setCharacter] = createSignal<File | null>(null)
    const [characterError, setCharacterError] = createSignal<string | null>(null)
    const [prompt, setPrompt] = createSignal('')
    const [seed, setSeed] = createSignal(0)
    const busy = runner.busy

    const blockedReason = (): string | null => {
        if (real()) {
            const bundle = props.models.bundle(FACEREFINE_BUNDLE_ID)
            if (bundle === undefined) return 'Проверяю комплект моделей…'
            if (bundle.phase !== 'ready') return 'Сначала загрузи модели — комплект в правой колонке.'
            if (!bundle.executionEnabled) return bundle.executionBlockedReason ?? 'Запуск этого комплекта заблокирован.'
        }
        if (source() === null) return 'Выбери видео.'
        if (character() === null) return 'Выбери кадр персонажа.'
        if (prompt().trim().length === 0) return 'Опиши клип: промт нужен для перегенерации лица.'
        return null
    }

    const run = () => {
        const file = source()
        const person = character()
        if (file === null || person === null || blockedReason() !== null || busy()) return
        if (!real()) {
            runner.startDemo(
                { mode: 'generation', referenceVideo: file, referenceImage: person, prompt: prompt().trim(), durationSeconds: 5 },
                'facerefine-demo.webm',
            )
            return
        }
        const options = { source: file, character: person, prompt: prompt().trim(), seed: seed() }
        runner.startReal((onUpdate, signal) => runFaceRefineJob(options, onUpdate, signal))
    }

    return (
        <ToolPage
            tool={FACEREFINE_TOOL}
            kicker={props.kicker}
            active={props.active}
            panelId="tool-facerefine"
            aside={
                <>
                    <ModelsCard bundleId={FACEREFINE_BUNDLE_ID} models={props.models} />
                    <ResultPanel
                        label="Результат исправления лиц"
                        emptyHint={real() ? 'Здесь появится видео с исправленными лицами и звуком.' : 'Здесь появится демо-видео WebM, собранное в браузере.'}
                        view={runner.view()}
                        onCancel={runner.cancel}
                    />
                </>
            }
        >
            <FormSection step={1} title="Видео" description="Клип, в котором нужно исправить лица. Звук сохраняется.">
                <FilePicker
                    id="facerefine-source"
                    label="Видео с лицами"
                    hint="MP4, WebM или MOV · один файл"
                    accept="video/mp4,video/webm,video/quicktime,.m4v"
                    disabled={busy()}
                    error={sourceError()}
                    onFiles={(files) => {
                        const file = files[0]
                        if (file === undefined) return
                        const error = validateVideoFile(file)
                        setSourceError(error)
                        if (error === null) {
                            setSource(file)
                            runner.reset()
                        }
                    }}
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

            <FormSection step={2} title="Персонаж" description="Кадр с лицом, по которому перегенерируется лицо.">
                <FilePicker
                    id="facerefine-character"
                    label="Кадр персонажа"
                    hint="JPG, PNG или WebP · один файл"
                    accept={IMAGE_ACCEPT}
                    disabled={busy()}
                    error={characterError()}
                    onFiles={(files) => {
                        const file = files[0]
                        if (file === undefined) return
                        setCharacter(file)
                        setCharacterError(null)
                        runner.reset()
                    }}
                />
            </FormSection>

            <FormSection step={3} title="Описание и параметры">
                <div class="field">
                    <label class="field__label" for="facerefine-prompt">Промт клипа</label>
                    <textarea
                        id="facerefine-prompt"
                        class="textarea"
                        rows={4}
                        value={prompt()}
                        disabled={busy()}
                        placeholder="Коротко: кто в кадре и что происходит."
                        onInput={(event) => setPrompt(event.currentTarget.value)}
                    />
                </div>
                <div class="field">
                    <label class="field__label" for="facerefine-seed">Seed</label>
                    <input
                        id="facerefine-seed"
                        class="input"
                        type="number"
                        min="0"
                        value={seed()}
                        disabled={busy()}
                        onInput={(event) => setSeed(Math.max(0, Math.trunc(Number(event.currentTarget.value) || 0)))}
                    />
                </div>
            </FormSection>

            <RunBar
                id="facerefine-run"
                label="Исправить лица"
                busyLabel={real() ? 'Обрабатываю…' : 'Готовлю демо…'}
                busy={busy()}
                blockedReason={blockedReason()}
                note={real() ? 'Лица ищутся покадрово на GPU, модель Pika H3 FL2VA.' : 'Демо-режим: модели и GPU не запускаются.'}
                onRun={run}
            />
        </ToolPage>
    )
}
