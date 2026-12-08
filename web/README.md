# Видеомастерская

SolidJS + Tailwind CSS v4 + `tailwind-variants`, светлая тема. Пять инструментов в боковой навигации с ссылками `#<id>`: «Создание» (Pika H3 Flex), «Улучшение видео» (RelayVSR ×2/×4, Повышение FPS) и «Перерисовка H3» (Context Loop, H3 Regenerate). Каждый инструмент: слева форма из нумерованных шагов и панель запуска с причиной блокировки, справа карточки «Модели» и «Результат». Вкладки MiniMax H3, MiniMax H3 Turbo и старый Fun ControlNet удалены вместе с режимом `mode=generation` и Turbo LoRA во фронтенде и backend и с комплектом `h3_turbo`. `ReadinessManager` (`/api/readiness/*`, запуск ComfyUI) и комплект `h3_base` остаются: их используют автозапуск, Context Loop и H3 Regenerate.

## Локальный mock

Из корня проекта:

```sh
pnpm --dir web install
pnpm --dir web dev
```

Адрес: `http://127.0.0.1:4173`. Vite dev-server возвращает `realConnection: false` в `/api/config` и manifest-derived waiting states в `/api/model-bundles`; скачивание/удаление недоступны, модели и GPU не вызываются. Формы доступны сразу; демо-WebM для Pika и улучшения видео создаётся в браузере. В реальном режиме запуск блокируется, пока комплект моделей не готов; входы можно готовить заранее.

## Серверный режим

Backend требует Python 3.12+ и aiohttp 3.12+ (<4). На новом проверенном Vast aiohttp уже установлен; Node.js там не нужен. Адрес ComfyUI задаётся серверной переменной `COMFYUI_BASE_URL`.

```sh
pnpm --dir web build
cp web/.env.example web/.env
python3 -m web.backend
```

`web/.env` считывается только сервером. Для GPU установить `REAL_CONNECTION=true`, согласовать `MODEL_ROOT`, `COMFYUI_INPUT_ROOT` и `COMFYUI_OUTPUT_ROOT` с реальным ComfyUI. Default — mock. Не использовать `VITE_*` для runtime-флага или секретов.

HTTP слушает только loopback. `/api/config` раскрывает только boolean режима. `/api/health` проверяет наличие сборки. `/api/model-bundles` возвращает scoped readiness всех lock-listed bundles. `/api/model-bundles/{id}/download` запускает только выбранный bundle, `/cancel` останавливает только его downloader, `DELETE /api/model-bundles/{id}` удаляет файлы после подтверждения UI и проверки активной GPU-очереди.

## Реальные операции

- Manifest содержит lock-listed assets и bundles для H3 Base, Pika H3 Flex (полная и pruned), RelayVSR ×2/×4, интерполяции, двух Context Loop workflows, NVIDIA Regenerate 2K, Open-H3 IC 2K/4K и latent upscale 2K→4K. `h3_base` — служебный комплект без своей вкладки: его требуют jobs Context Loop и H3 Regenerate. Context Loop и H3 Regenerate показывают bundle выбранного workflow/маршрута; общие файлы переиспользуются без копирования.
- Открытие страницы и переключение вкладок не запускают transfer. Только кнопка «Загрузить этот комплект» создаёт downloader; повторный клик не запускает параллельный процесс. Progress и active SHA verification опрашиваются только пока операция действительно активна.
- `ready` означает точный размер и SHA-256 из manifest. Скачивание адресовано pinned repository revision и точным lock-listed paths; неизвестный формат не передаётся в loader.
- Hugging Face Xet включён по умолчанию; `HF_XET_HIGH_PERFORMANCE=1` просит клиент эффективнее использовать доступные CPU/disk/network. Это не гарантирует скорость источника/CDN. `HF_HUB_DISABLE_XET=1` оставлен явным fallback; прогресс UI берётся из текущих байтов/CLI.
- Диск проверяется до старта с конфигурируемым резервом `MIN_FREE_BYTES` (по умолчанию 20 GiB). Cancel сохраняет partial/staged files для ручного повтора. Файлы никогда не удаляются автоматически.
- Удаление доступно только вручную через кнопку с browser confirmation. Показаны конкретные removable targets/occupancy; общие targets сохраняются, активные checks/downloads/jobs блокируют удаление. Backend также требует пустую ComfyUI queue.
- ComfyUI queue проверяется перед и непосредственно перед job submission. ComfyUI system stats должны сообщить положительную free VRAM; если очередь или VRAM неизвестны, workflow блокируется. Точные минимальные пороги VRAM по всем workflow пока не закреплены, поэтому positive-free check не гарантирует отсутствия OOM.
- Отмена завершает только собственную process group. Hugging Face Hub может сохранять partials; управляй ими через ручное удаление bundle после завершения активной операции.
- `POST /api/jobs` с `mode=generation` больше не поддерживается (400 `Unknown job mode.`). H3 Ref2V доступен через `mode=pika`: длительность 5–15 секунд округляется вверх по H3-сетке `17*k+5` при 24 fps (до 362 кадров), reference-видео 2–15 секунд нормализуется до 24 fps с аудио.
- Процент GPU относится только к текущему узлу. Загрузка модели без измерений показывает статус, не выдуманный общий процент.
- Preview и download получают сохранённый ComfyUI MP4 через backend; поддерживаются Range-запросы.
- Потеря связи — ошибка, не успешное завершение. Входы ещё выполняющегося job сохраняются. Закрытие браузера не отменяет ComfyUI job.
- Состояние задач хранится в памяти backend; после его перезапуска результаты остаются в ComfyUI output, но job IDs API не восстанавливаются.

## Мастерская из Docker-образа

Образ `anyakeller/vast-video-pipeline` содержит собранную мастерскую (`/opt/vast/web`). `scripts/start.sh` запускает ComfyUI и сразу мастерскую на `127.0.0.1:8080` (`REAL_CONNECTION=true`, лог `/workspace/workbench.log`). На Mac достаточно туннеля:

```sh
ssh -p <port> root@<host> -L 8080:localhost:8080
```

и открыть `http://localhost:8080`. Модели при старте не скачиваются. `WORKBENCH_AUTOSTART=0` отключает автозапуск. Перед ZIP-деплоем встроенный backend нужно остановить (PID в `/workspace/workbench.pid`), иначе порт 8080 занят.

## Подключение Vast

SSH host и port меняются вместе с Vast-инстансами: не используйте исторические адреса из старых примеров. Перед каждой удалённой операцией подтвердите актуальный endpoint и fingerprint; неизвестный host key не принимайте без сравнения с ранее одобренным отпечатком. Передавайте параметры через `VAST_SSH_HOST`, `VAST_SSH_PORT`, `VAST_SSH_USER`, `VAST_SSH_KEY` и `VIDEO_CREATION_REMOTE_ROOT`.

Браузер: `http://localhost:8080`. Туннель и приложение должны оставаться отслеживаемыми foreground jobs. Новые публичные порты и новый инстанс не нужны; работающий ComfyUI не перезапускается.

Backend и SSH-forward запускаются и перезапускаются только через уже отслеживаемый foreground `job`. Перед его перезапуском проверьте ownership и состояние backend, HTTP и ComfyUI queue; локальный EXIT SSH job не доказывает остановку удалённого процесса. Не запускайте параллельный backend/forward и не останавливайте ComfyUI.

### ZIP-деплой

Клиент собирает frontend (`pnpm --dir web build`), упаковывает явный deploy-набор в один ZIP и передаёт его одним SCP-файлом. Архив содержит `deployment-manifest.json` с SHA-256/размером каждого файла. Исключаются secrets, `.env` (кроме `.env.example`), SSH credentials, модели, media-файлы вне `web/dist`, пользовательские `inputs`/`outputs`, тесты, спецификации, кэши и `.git`. Удалённая часть проверяет архив, traversal, типы записей, размеры и хэши, затем создаёт отдельный immutable release; существующие releases не удаляются.

Перед первым запуском установите параметры из актуально подтверждённой конфигурации (host и port намеренно не хранятся в команде):

```sh
export VAST_SSH_HOST='<confirmed-host>'
export VAST_SSH_PORT='<confirmed-port>'
export VAST_SSH_USER='root'
export VAST_SSH_KEY='<approved-identity-file>'  # omit when using SSH agent/config
export VIDEO_CREATION_REMOTE_ROOT='<confirmed-remote-project-root>'
export COMFYUI_QUEUE_URL='http://127.0.0.1:8188/queue'
python3 -m scripts.deploy_workbench
```

Обычный запуск только stage-ит релиз и печатает `release_id`; он не меняет `current`, не останавливает backend job/ComfyUI и не очищает очередь. Перед stage проверьте endpoint и текущий release. Для последующей активации той же сборки без повторной передачи:

```sh
python3 -m scripts.deploy_workbench --activate-staged '<release_id>'
```

Активация повторно проверяет очередь под deploy lock и атомарно переключает только `current`. При непустой или неизвестной очереди переключения нет; staged release сохраняется. Затем оператор отдельно проверяет очередь ещё раз и только после этого перезапускает отслеживаемый backend job (не ComfyUI), а health-check выполняет через `http://localhost:8080/api/health`. Если health-check не прошёл и queue подтверждённо пуста, безопасный rollback проверяет очередь и возвращает `current` на предыдущий верифицированный release:

```sh
python3 -m scripts.deploy_workbench --rollback
```

После rollback перезапустите тот же отслеживаемый backend job и повторите health-check. Если queue занята/недоступна, ничего не перезапускайте и не откатывайте — дождитесь пустой очереди и повторной проверки. ZIP-процесс совместим с предыдущим `manifest.sha256`; ни он, ни CLI не удаляют старые releases или пользовательские данные. `shared/workbench.env` и модели остаются вне release. Автоматический restart и health-check намеренно не встроены в скрипт: текущий backend живёт в отслеживаемом SSH-reconnect job.

## H3 Regenerate

Вкладка содержит четыре локальных ComfyUI workflow: NVIDIA Regenerate 768p→2K (`workflows/nvidia-h3/regenerate-2k.json`), Open-H3 IC 768p→2K и 768p→4K (`workflows/open-h3/`), latent upscale 2K→4K. Выбранный JSON можно скачать из вкладки и импортировать в ComfyUI. Узлы входят в образ: Open-H3 IC — `slmonker/ComfyUI-OpenH3Regenerate2KIC` @ `a85bd9664a752637c5ec88bf4b1930b4688fc251` (Apache-2.0), NVIDIA Regenerate — `rdh9616/ComfyUI-Open-H3-Regenerate` @ `46ff77854417ed6d6f99d10ee4430faa7e9e72bf` (Apache-2.0), latent upscaler — `f34cadb19f10fee7e36091b690cac39b4eb40573` (MIT). Эти лицензии не покрывают веса автоматически.

Первые три маршрута принимают MP4 1344×768 с 24 FPS и аудиодорожкой. Open-H3 IC требует `5 + 17×k` кадров (124–362); NVIDIA Regenerate принимает 120–360 кадров. Latent upscale принимает MP4 2560×1440, 24 FPS, 120–360 кадров и аудиодорожку. IC и latent маршруты используют tiled VAE decode. H3 маршрутам нужен ручной prompt, latent upscale prompt не использует. UI показывает комплект для выбранного маршрута; Open-H3 IC 2K/4K использует общий bundle.

Backend направляет workflow только в loopback ComfyUI. Readiness сверяет node classes, точные model choices, DynamicCombo V3 fields и известную очередь; license gaps показываются как предупреждение. Workflow JSON доступен в mock-режиме; mock не проверяет ComfyUI и не запускает inference. Точные model assets доступны для явной загрузки кнопкой выбранного bundle; открытие страницы, смена маршрута и readiness check ничего не скачивают. Установка узлов и зависимостей через мастерскую не поддерживается.

Не подтверждены применимость MiniMax H3 Community License в территории пользователя, самостоятельные условия LMS Sharp/IC LoRA и checkpoint LBH latent upscaler. По решению Ани эти пункты не блокируют запуск: readiness показывает их как предупреждение, а запуск требует галочки подтверждения в форме. Недостающие узлы, модели и несовместимые схемы по-прежнему блокируют. Загрузка узлов на ComfyUI 8c0b9b2e и GPU-качество не проверялись.

## Context Loop — masked video inpaint

- Отдельная вкладка запускает один ComfyUI job на базе pinned upstream workflow `Masked Video Inpaint` или `Ref2V Masked Video Inpaint`. Plan/Review/Checkpoint/Resume/Assemble остаются функциями upstream Context Loop nodes; веб-интерфейс не реализует отдельный планировщик.
- Входы: исходное видео, синхронный mask-video и промт; режим Ref2V дополнительно требует изображение. Белое в маске означает генерацию/замену, чёрное — сохранение исходника. Веб-мастерская не рисует и не перекрашивает маску.
- До отправки ComfyUI prompt backend проверяет одинаковые размеры, FPS и число кадров source/mask, наличие audio track в source, H3 grid после приведения к 24 FPS (`17k+5`) и ограничения окон (175–362 кадров, overlap 39). Черно-белую семантику маски пользователь обеспечивает сам.
- `GET /api/context-loop/readiness?workflow=masked_video_inpaint` показывает readiness; `POST /api/jobs` принимает `mode=context_loop`, `workflow`, `sourceVideoId`, `maskVideoId`, `referenceImageId` (nullable) и `prompt`. Проверяются точные node classes и filenames из `/object_info`; busy/unknown очередь блокирует job. Для каждого workflow доступен отдельный model bundle; загрузка начинается только по явной кнопке, `h3_base` не подменяет pruned-модели.
- `Masked Video Inpaint` требует `minimax_h3_fl2va_pruned_int8_convrot.safetensors`; `Ref2V Masked Video Inpaint` требует `minimax_h3_ref2va_pruned_int8_convrot.safetensors`. Оба также требуют `qwen3vl_32b_minimax_h3_int8_convrot.safetensors`, `minimax_h3_video_vae_fp16.safetensors` и `minimax_h3_audio_vae_fp32.safetensors`. `h3_base` не считается заменой.
- Используются неизменённые pinned GPL-3.0 workflow/nodes с attribution в [`workflows/context-loop/UPSTREAM.md`](../workflows/context-loop/UPSTREAM.md). Пока нет GPU smoke-test: локальные unit и mocked E2E не подтверждают качество или реальную работу моделей.

## Статус workflow

- SeedVR2, FlashVSR+ и RealESRGAN удалены вместе с режимами `upscale`, `flashvsr`, `upscale_model` (400 `Unknown job mode.`); режима H3 Base/Turbo нет.
- Pika H3 Flex (Ref2VA): база H3 плюс LoRA `pika_h3_flex_ref2va_comfy_bf16`, 6 шагов, до 9 изображений и motion-video. Текущий manifest содержит `execution_enabled: true`; это конфигурация запуска, не подтверждение качества. GPU smoke в рамках этой задачи не выполняется.
- LTX 2.5 и Wan 2.1 VACE удалены.

## Проверки

```sh
PYTHONPATH=. uv run --no-project --with pytest --with aiohttp python3 -m unittest discover -s web/backend -t .
uv run --no-project --with ruff ruff check web/backend
uv run --no-project --with ruff ruff format --check web/backend
uv run --no-project --with basedpyright --with aiohttp --with pytest basedpyright web/backend
pnpm --dir web test
pnpm --dir web lint
pnpm --dir web typecheck
pnpm --dir web test:e2e
pnpm --dir web build
git diff --check
```

Если bundled Chromium отсутствует, E2E можно запустить на установленном Chrome без скачивания браузера:

```sh
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' pnpm --dir web test:e2e
```

Unit и mocked E2E не доказывают работу GPU. Реальные H3 Ref2V, RelayVSR, медиа-проверка и download выполняются отдельно на согласованном инстансе.

## Проверено на новом инстансе 2026-10-06

- Все 7 файлов текущего unpruned Ref2V/SeedVR2 manifest прошли проверку размера и SHA-256. Unpruned diffusion `minimax_h3_ref2va_int8_convrot.safetensors`: 34 038 894 550 байт, SHA-256 `9eef934046a0671bc8a5daf87100705e1478419c574cfde70c50fbe6885f76a9`.
- Исторический H3 smoke использовал ошибочный pruned checkpoint и не считается proof unpruned. После успешного unpruned smoke удалён только точный старый `minimax_h3_ref2va_pruned_int8_convrot.safetensors`; пользовательские результаты не удалялись.
- Реальный unpruned H3 job `d3238c19392e46a6a91c0ce808784787`: ComfyUI history подтверждает loader `UNETLoaderDisTorch2MultiGPU`, нужное unpruned имя, `cuda:0,13gb;cpu,*`, 9 reference images + video, 1344×768, 124 frames, 24 fps, 4 steps `res_multistep`. RTX 5090 достигала 100% GPU utilization и 31 804/32 607 MiB.
- MP4: 2 316 592 байта, H.264 1344×768/24fps/124 frames + stereo AAC 32 kHz, 5.167 s. Проверены браузерное воспроизведение, Range 206 (1 024 байта), реальное скачивание, совпадение локального/удалённого SHA-256 `fb86ac1092d3e50c9f55bacb4181dffdb22936b8b3d4646079c3d67dd5cdc768` и полный video/audio decode.
- SeedVR2 Sharp 7B на fixture 320×192: ×2 → 640×384, ×4 → 1280×768; по 51 кадру/24fps, исходные mono AAC 48 kHz сохранены. Для обоих outputs проверены playback, Range/download SHA и полный decode.
- Исправлен readiness progress: Hugging Face Hub 1.32 создаёт process-unique `.incomplete`; устаревший более крупный partial не должен маскировать свежий активный. Regression фиксирует большой stale и меньший active partial. Скриншот и JSON сверки UI/API лежат в `outputs/workbench-checks/2026-10-06/ui-progress-counter.png` и `.json`.
- ComfyUI не перезапускался, публичные порты и новые инстансы не создавались. После согласованного уточнения настройки 5–15 секунд, fixed 1344×768 и Turbo LoRA реализованы локально; 52 backend tests, 18 frontend tests, 5 E2E, Ruff, basedpyright, ESLint, typecheck и build проходят. Текущий удалённый `current` всё ещё указывает на предыдущий release `20261006T181433Z-269e2987`: новая сборка не была staged/deployed, потому что SSH `root@83.233.229.248:28698` и старый local forward получили `Connection refused`. Отдельный real no-LoRA/20-step GPU output ещё не проверен. Readiness, прежние GPU/media results и локальная regression сводка лежат в ignored `outputs/workbench-checks/2026-10-06/`; smoke helper для возобновления — `h3-no-lora-smoke.mjs`. Приёмка Аней остаётся открытой; коммитов нет.

## Pika: движок Tela

- В шаге «Параметры» Pika выбор «Движок: ComfyUI / Tela», по умолчанию ComfyUI. API — поле `engine` режима `pika`: `comfyui` или `tela`; `tela` вместе с `guides` или `draftToFull` даёт 400.
- Tela — `sfumato-ai/tela` `v0.5.8` (BUSL-1.1; бесплатно для бизнеса с оборотом до $1 млн), бинарник `/opt/tela/bin/tela` в образе, архив проверяется по SHA-256 из `config/components.lock.json`.
- Backend запускает `tela render` на те же int8-веса, что и Pika: `--checkpoint` полной или pruned модели, `--text-encoder` int8, LoRA Pika `:1.0:fold` и «Реализм лиц» `:<сила>:fold`, `--sampler lcm` с узлами Pika, `--ref` картинок (`match` → площадь кадра в Мп), видео и аудио, `--size`, `--frames`, `--seed`, `--audio generate`, промт из файла. Модели ищутся по абсолютным путям и через `COMFYUI_MODELS`; `TELA_MODELS` — свой каталог Tela.
- Перед запуском — пустая очередь ComfyUI, затем `POST /free` ComfyUI, чтобы освободить видеопамять; пока идёт рендер Tela, новые задачи ComfyUI не запускаются. Отмена завершает группу процессов Tela. Статус показывает последнюю строку вывода Tela; процента нет.
- Комплекты `pika_h3_flex_ref2va_tela` и `pika_h3_flex_ref2va_pruned_tela` = комплект Pika + видео-VAE `minimax_h3_video_vae_int8_convrot.safetensors` (2,8 ГБ), которым Tela декодирует видео.
- Не проверено на GPU: загрузка полной (не pruned) int8 в Tela, формат наших LoRA, качество и скорость относительно ComfyUI.

## Pika: «Реализм лиц»

- Необязательная LoRA `fal/MiniMax-H3-Realism-People-LoRA` @ `039cc857` (`h3-realism-people-t2v-i2v-r2v.safetensors`, 131 МБ, rank 32, MiniMax H3 Community License) входит в оба комплекта Pika.
- В шаге «Параметры» выбор «Выкл» / «Мягко 0.6» / «Средне 0.8» / «Полностью 1.0»; API — поле `realismStrength` режима `pika` (`null`, 0.6, 0.8, 1.0, иначе 400).
- При включении граф добавляет `LoraLoaderModelOnly` (узел 17) после LoRA Pika, сэмплер и guider «Черновик → полный размер» берут модель из него; промт автоматически начинается с триггера `r34l1sm`, если он уже не написан.
- Не проверено на GPU: совместное действие с LoRA Pika и работа на int8/pruned модели (LoRA обучена на полной H3).

## RelayVSR ×2 и ×4

- Один инструмент с выбором ×2/×4 на встроенных узлах ComfyUI `RelayVSRConditioning` и `VSRDecode` (с ComfyUI `2f8943324e`; образ закрепляет `8c0b9b2e`). Граф в `web/backend/features/relayvsr/` повторяет официальный шаблон `utility_relayvsr_video_x2_upscale.json`: `LoadVideo` → `GetVideoComponents` → `UNETLoader` + `VAELoader` → `RelayVSRConditioning` → `KSampler` (1 шаг, cfg 1, euler/simple) → `VSRDecode` → `CreateVideo` (FPS и звук исходника) → `SaveVideo`. API: `POST /api/jobs` с `mode=relayvsr`, `videoId`, `scale` 2 или 4.
- Веса `Comfy-Org/RelayVSR` @ `202c35eb` (Apache-2.0, перепаковка `kopper/RelayVSR` и `lightx2v/RelayVSR_X2`): комплекты `relayvsr_x2` и `relayvsr_x4` — INT8 Wan 5,2 ГБ + Flash-декодер 128 МБ каждый. Масштаб задаётся парой файлов; смешивать ×2 и ×4 нельзя.
- Весь клип декодируется в память: для H3-клипа ×2 это ~18 ГБ RAM. Не проверено на GPU: скорость, память и качество на RTX 4090, а также работа остальных режимов после обновления ComfyUI.

## Аудио-референсы (Pika UI и legacy H3 API)

- В форме Pika есть блок «Аудио-референсы»: до 3 файлов WAV, MP3, FLAC, M4A, OGG или AAC с предпрослушиванием. В API это поле `referenceAudioIds` режима `pika`. В промте файлы помечаются `<Audio 1>`…`<Audio 3>` (как `<Picture N>` и `<Video N>`).
- Файлы загружаются тем же `PUT /api/uploads/{id}` (тип `audio`), в запросе `POST /api/jobs` передаются как `referenceAudioIds`; граф добавляет `LoadAudio` (узлы 50–52) и подключает их к `MiniMaxH3ReferenceToVideo` через `ref_audios.ref_audio_N`. Звук референс-видео по-прежнему идёт отдельно (`ref_video_audios`).
- Не проверено на GPU: влияние аудио-референса на результат и ограничения модели на длительность аудио (узел их не декларирует).

## Опорные кадры (Add Guide для Pika UI и legacy H3 API)

- В web UI блок «Опорные кадры» доступен в Pika. Лимит динамический: максимум равен числу кадров выбранной длительности (124–362 при 24 fps). Для каждой картинки задаётся уникальный кадр; форматы JPG, PNG, WebP. Аудио-якоря нет (озвучка задаётся целиком).
- API: поле `guides` в `POST /api/jobs` (режим `pika`): `[{"imageId": "…", "frame": 0}]`. Логика в `web/backend/h3_guides.py`: для каждого якоря узел `MiniMaxH3AddGuide` (встроенный узел ComfyUI, с `5ba116a`; нужны `vae` и `latent` из `MiniMaxH3ReferenceToVideo`) цепочкой после кондиционирования референсов, выход последнего идёт в `BasicGuider`. Без якорей граф не меняется.
- Граф строит цепочку из одного `MiniMaxH3AddGuide` на каждый загруженный стоп-кадр; фиксированного лимита на 4 узла нет.
- Не проверено на GPU и на живом ComfyUI (`/object_info`): работа узла с INT8-моделью, Pika LoRA и референсами; сколько якорей модель держит без артефактов.

## Context Loop upstream assets

- Старый Fun ControlNet режим удалён из web-workbench и `POST /api/jobs`. Context Loop теперь запускается отдельной вкладкой через Workbench API; полный Plan/Review, retry, checkpoint, resume и Assemble остаются в upstream nodes.
- Используются pins `ethanfel/ComfyUI-MiniMaxH3-Context-Loop` (`43afeffcc570beb5f7382593e79e4b211c7e02f6`) и обязательная GPL-3.0 зависимость MultiRef (`seitanism/ComfyUI-H3-Motion-Context-MultiRef`, `361624fb406b63eb6694442eac6c895fc1533a70`). Лицензия и attribution: [`workflows/context-loop/UPSTREAM.md`](../workflows/context-loop/UPSTREAM.md).
- Pinned workflow: [Masked Video Inpaint](../workflows/context-loop/Masked%20Video%20Inpaint%20-%20MiniMax%20H3%200.6.json) и [Ref2V Masked Video Inpaint](../workflows/context-loop/Ref2V%20Masked%20Video%20Inpaint%20-%20MiniMax%20H3%200.6.json). H3 mask semantics: белое генерируется, чёрное сохраняет source.
- Для этих workflows требуются точные pruned UNET-модели, указанные в разделе Context Loop выше; `h3_base` не является автоматической заменой. Pika H3 Flex/LCM остаётся отдельным workflow, совместимость не заявляется.
- Узлы закреплены в Dockerfile/lock, но текущий процесс ComfyUI не перезапускался и GPU smoke-test не проводился. Live activation требует отдельного согласования Ани, проверки очереди и безопасного restart.

## Загрузка весов

`scripts/prepare-models.sh` скачивает файлы Hugging Face клиентом `hf download` (с проверкой размера и SHA-256), а файлы с полем `url` в манифесте — прямым `curl` (сейчас таких нет). Недокачанные файлы лежат в `<model_root>/.staging/<комплект>/`.

## Повышение FPS (интерполяция кадров)

- Отдельная вкладка на встроенных узлах ComfyUI `FrameInterpolationModelLoader` и `FrameInterpolate` (кастомные узлы не нужны); граф в `web/backend/frame_interpolation.py`. Модели: RIFE 4.26 (по умолчанию), RIFE 4.25 и FILM; множитель ×2 или ×3 (24 → 48 или 72 fps). Длительность и звук сохраняются, FPS выхода = исходный × множитель (исходный берётся из ffprobe).
- Веса `Comfy-Org/frame_interpolation` @ `aa7009be4d` (FILM 69 МБ, RIFE по 23 МБ, SHA-256 в `config/models.lock.json`), один комплект `frame_interpolation` около 114 МБ. Лицензии: FILM Apache-2.0, RIFE MIT.
- Режим API `interpolate`: `{videoId, model: film|rife_4_26|rife_4_25, multiplier: 2|3}`.
- Из 24 fps ровно 60 не получить (множитель целый). Узел держит все кадры в памяти: для очень длинных или больших видео возможна нехватка памяти. Не проверено на GPU: скорость и качество FILM против RIFE.
