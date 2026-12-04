# Strict Layering для мастерской (web/src и web/backend)

## Контекст

`web/src` — 20 файлов в одной папке, `web/backend` — 20 модулей в одном пакете. Слоёв и публичных границ нет:
`tools.ts` (реестр приложения) импортируют страницы инструментов, `real-connection.ts` знает формат запросов
каждой фичи, а `backend/workflows.py` смешивает общие типы ComfyUI, H3, SeedVR2 и поиск файлов моделей.
Зависимости не проверяются автоматически.

## Цель

Разложить фронтенд и backend по схеме «слой → модуль» со Strict Layering: импорт только в свой слой или ровно
на один ниже, межмодульные импорты только через публичный API, без циклов. Правила проверяются тестами.
Поведение, HTTP API и интерфейс не меняются.

## Слои

- **L1 platform** — технические механизмы без знания функций мастерской.
- **L2 features** — функциональные модули; внутри модуля лежат модели, API-клиент, сборщики графов и UI.
- **L3 application** — сборка продукта и точка входа.

Слоя foundation нет: чистых примитивов, которые нужны только platform, в проекте нет, а фичи не могут
импортировать foundation напрямую.

Матрица: platform → platform; features → features, platform; application → application, features.

## Фронтенд: карта модулей (`web/src`)

| Слой | Модуль | Содержимое | Публичный API |
|---|---|---|---|
| platform | `ui` | примитивы из `ui.tsx`, каркас страницы `ToolPage` (без `ToolDefinition`), `styles.css`, шрифты | `index.ts` |
| platform | `format` | `format.ts` | `index.ts` |
| platform | `http` | `requestJson`, `isRecord`, `isStringArray`, `waitFor`, `uploadFile` (XHR PUT с прогрессом), тип `JsonValue` | `index.ts` |
| platform | `media` | проверки файлов из `mock-pipeline.ts` (`validateVideoFile`, `validateImageBatch`, `validateAudioBatch`) | `index.ts` |
| platform | `download` | `parallel-download.ts` | `index.ts` |
| features | `jobs` | `job-runner.ts`, `ResultPanel.tsx`, демо (`mock-pipeline`, `mock-video`), клиент задач: `RealJobProgress`, `parseJob`, `runJob(onUpdate, signal, buildBody)`, `cancelJob`, `getJob`, `resumeJob` | `index.ts` |
| features | `models` | `model-bundles.ts`, `model-bundle-controller.ts`, `ModelsCard.tsx`, `getRuntimeConfig`, новый `ConnectionStatus` (статус подключения, счётчик комплектов, «Обновить статус») | `index.ts` |
| features | `pika` | `PikaTool.tsx`, `h3-generation.ts`, запрос `mode=pika`, описание инструмента | `index.ts` |
| features | `upscale` | `UpscaleTool.tsx`, запросы `upscale`/`flashvsr`/`upscale_model`/`interpolate`, описания шести инструментов | `index.ts` |
| features | `context-loop` | `ContextLoopWorkbench.tsx`, readiness и запрос `context_loop` | `index.ts` |
| features | `open-h3` | `OpenH3Workbench.tsx`, readiness и запрос `open_h3` | `index.ts` |
| application | `shell` | `App.tsx` (шапка, навигация, роутинг `#id`), реестр групп, `main.tsx`, тест слоёв | — |

`real-connection.ts` и `tools.ts` расформировываются по модулям выше. Каждая фича экспортирует описание
своих инструментов (`id`, `label`, `summary`, `facts`); группы и порядок задаёт application. Заголовок группы
передаётся в страницу инструмента пропом `kicker`. `index.html` ссылается на `/src/application/main.tsx`.

## Backend: карта модулей (`web/backend`)

| Слой | Модуль | Содержимое |
|---|---|---|
| platform | `config` | `config.py` (`Settings`) |
| platform | `comfy` | `comfy.py`, типы `ComfyPrompt`/`JsonValue`/`WorkflowNode` и `node()` (сейчас в `h3_guides.py`/`workflows.py`), `result_integrity.py` |
| platform | `media` | `media.py` |
| platform | `uploads` | `uploads.py` |
| platform | `model_registry` | `models.py` и `model_filename()` из `workflows.py` |
| features | `h3` | `h3_guides.py`, H3-часть `workflows.py` (пресеты, сетка кадров, разрешения, `build_h3_ref2v_prompt`) |
| features | `seedvr2` | `build_seedvr2_prompt` и константы SeedVR2 из `workflows.py` |
| features | `pika` | `pika.py` |
| features | `context_loop` | `context_loop.py` |
| features | `open_h3` | `open_h3.py` |
| features | `flashvsr` | `flashvsr.py`, `flashvsr_progress.py` |
| features | `frame_interpolation` | `frame_interpolation.py` |
| features | `upscale_model` | `upscale_model.py` |
| features | `model_bundles` | `model_bundles.py` |
| features | `readiness` | `readiness.py` (запуск ComfyUI и проверка моделей) |
| features | `jobs` | `jobs.py` (`JobManager`: жизненный цикл задач и запуск режимов) |
| features | `api` | HTTP-обработчики и `create_app` из `server.py` |
| application | `entry` | `web/backend/__main__.py` → `application/__init__.py:main()`, тест слоёв |

Каждый модуль — подпакет `web/backend/<layer>/<module>/` с `__init__.py`, который экспортирует публичный API.
Тесты переезжают в модуль, который проверяют. Граф `jobs → pika/h3/context_loop/…`, `api → jobs/…`
ациклический внутри features.

Точка входа меняется с `python -m web.backend.server` на `python -m web.backend`. Обновляются
`scripts/start.sh` (проверка файла и команда запуска), `Dockerfile` (проверка импорта), `web/README.md`.

## Автоматическая проверка

- `web/src/application/layering.test.ts` (vitest): разбирает `import`/`export … from`/`import type`/`import()`
  всех `.ts`/`.tsx`, относит файл к паре (слой, модуль), проверяет разницу слоёв ∈ {0, 1}, импорт чужого модуля
  только через `index.ts`, отсутствие циклов между модулями и что у каждого файла есть владелец.
- `web/backend/application/test_layering.py` (unittest, `ast`): те же правила для относительных и абсолютных
  импортов `web.backend.*`; чужой модуль — только через пакет модуля, без подмодулей.

## Критерии приёмки

- [x] Каждый исходный файл фронтенда и backend лежит в `<layer>/<module>/`; плоских модулей не осталось.
- [x] Тесты слоёв проходят и падают на намеренно добавленном запрещённом импорте (проверено вручную и откатано).
- [x] Фронтенд: typecheck, ESLint, vitest, build и Playwright e2e проходят без изменения сценариев.
- [x] Backend: все unittest, Ruff check/format проходят; basedpyright без новых ошибок относительно текущих 4.
- [x] `python -m web.backend` запускает сервер; `start.sh` и `Dockerfile` обновлены, ShellCheck и Hadolint проходят.
- [x] HTTP API и поведение интерфейса не изменились.

## Отклонения при реализации

- `features/open_h3/testing.py` — явный тестовый контракт (фикстура `/object_info`). Его импортируют тесты `open_h3` и `jobs`; проверка слоёв разрешает его только тестовым файлам.
- Корень репозитория и пути к `config/` и `workflows/` объявлены один раз в `platform/config` (`PROJECT_ROOT`, `MODEL_MANIFEST_PATH`, `PRESETS_PATH`, `WORKFLOWS_ROOT`).
- Публичные API фич во фронтенде экспортируют и Solid-компоненты, поэтому unit-тесты API фич идут в среде `happy-dom` (новая devDependency).
