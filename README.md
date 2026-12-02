# Vast Video Pipeline

Подготовленное окружение для одного инстанса Vast.ai с RTX 3090 или RTX 4090 24 GB:

```text
MiniMax H3 Ref2V / Ref2V Turbo
  → FlowDenoise
  → reference-based V-BM3D
  → SeedVR2 7B Sharp mixed FP8
  → возврат оригинального аудио
```

## Состояние

Исходный код проекта хранится в [публичном GitHub-репозитории](https://github.com/anya-keller-ai/vast-video-pipeline). Docker Hub repository: `anyakeller/vast-video-pipeline`.

Опубликованный образ `anyakeller/vast-video-pipeline:sha-78b53f8` имеет digest `sha256:808fe9e2bf4e00e80f896c58cfa6c79af65986dd5bba60b2cc123266fbb02cb2`; он содержит pinned Context Loop nodes, но ещё не включает эту локальную веб-интеграцию. GPU-проверка Context Loop остаётся отдельной задачей. Docker на Mac не нужен и не устанавливается.

Мастерская `web/` предоставляет девять вкладок: Pika H3 Flex, SeedVR2, FlashVSR+ Turbo/Base, RealESRGAN x2plus/AnimeVideo-v3, Повышение FPS, Context Loop и H3 Regenerate. Вкладки MiniMax H3, MiniMax H3 Turbo и Fun ControlNet удалены; H3 generation API и model bundles сохранены для совместимости. Context Loop запускает один job на основе pinned masked workflow; полный multi-scene Plan/Review/Checkpoint/Resume/Assemble остаётся в upstream ComfyUI nodes, workflow и GPL-3.0 attribution — в `workflows/context-loop/`. Для Context Loop и H3 Regenerate доступны явные route-specific загрузки pinned model bundles; открытие вкладки и readiness не запускают transfer. Реальный unpruned H3 Ref2V GPU smoke, SeedVR2 ×2/×4 и playback/Range/download/media проверки — исторические проверки предыдущей конфигурации, не доказательство Context Loop или Pika. Текущий manifest помечает Pika `execution_enabled: true`; это конфигурация запуска, не оценка качества. Никакого GPU smoke для этой реализации не выполняется. Полная спецификация — [specs/context-loop-native-comfyui.md](specs/context-loop-native-comfyui.md); подключение и деплой — [web/README.md](web/README.md) и [specs/real-vast-workbench-connection.md](specs/real-vast-workbench-connection.md). Текущий живой backend/ComfyUI не обновляется этой локальной работой.

## Сборка окружения

GitHub Actions собирает только `linux/amd64`. В Docker-образ входят ComfyUI, custom nodes, FFmpeg, VapourSynth, V-BM3D и зависимости. Веса моделей в образ не входят.

На GitHub в репозитории нужно добавить:

- variable `DOCKER_USERNAME` со значением `anyakeller`;
- secret `DOCKER_PASSWORD` со значением Docker Hub access token, имеющим право push в `vast-video-pipeline`.

Workflow собирает образ на pull request и push в `main`. Публикация выполняется только через `workflow_dispatch` с `publish=true`. До запуска проверь квоту GitHub Actions: стандартный private Linux runner имеет ограниченные CPU/RAM/SSD, а платное превышение не включается автоматически.

## После публикации образа

1. Зафиксировать опубликованный digest.
2. В Vast создать приватный template на основе `anyakeller/vast-video-pipeline:<tag>`.
3. Добавить Docker Hub read-only credentials через поле Docker Repository Authentication.
4. Выбрать SSH launch mode, минимум 64 GB RAM, одну RTX 3090/4090 и диск, рассчитанный по `config/models.lock.json` и промежуточным FFV1-файлам.
5. В on-start script вызвать:

```bash
/opt/vast/scripts/start.sh
```

ComfyUI слушает только `127.0.0.1:8188`. Открывать его нужно через SSH-туннель:

```bash
ssh -p <SSH_PORT> root@<HOST> -L 8188:localhost:8188
```

Открыть на Mac: `http://localhost:8188`.

## Подготовка моделей

После запуска инстанса:

```bash
/opt/vast/scripts/doctor.sh
hf auth login
/opt/vast/scripts/prepare-models.sh --bundle h3_base
/opt/vast/scripts/doctor.sh --models --gpu
```

Передача всегда относится только к явно выбранному bundle. Доступные ID: `h3_base`, `h3_turbo`, `pika_h3_flex_ref2va`, `seedvr2_upscale`, `context_loop_masked_video_inpaint`, `context_loop_ref2v_masked_video_inpaint`, `nvidia_regenerate_2k`, `open_h3_ic`, `open_h3_latent_upscale_2k_to_4k`. UI не начинает скачивания при открытии, переключении вкладок или readiness check; Context Loop и H3 Regenerate показывают bundle выбранного workflow/маршрута. Скрипт закрепляет repository revisions, принимает только lock-listed paths, проверяет disk space, размер и SHA-256; invalid files/symlinks не перезаписываются автоматически. Cancel сохраняет partial data; удаление доступно отдельно и только вручную. Hugging Face Hub 1.32 пишет новую передачу в уникальный `.incomplete`, поэтому возобновление после cancel не гарантируется.

Объём диска и свободное место показываются для выбранного bundle, а полный lock находится в `config/models.lock.json`. Нужен дополнительный запас под кэш, входы, промежуточные PNG/FFV1 и результаты. Текущий manifest помечает Pika `execution_enabled: true`; доступность кнопки не подтверждает качество и не заменяет GPU smoke-test.

## Context Loop в web-workbench и ComfyUI

`web/` содержит отдельную вкладку Context Loop для одного ComfyUI job на базе двух pinned masked workflows: `Masked Video Inpaint` и `Ref2V Masked Video Inpaint`. Пользователь загружает source video и синхронный mask-video; белое означает генерацию, чёрное — сохранение. Ref2V дополнительно требует изображение. Backend проверяет размеры/FPS/frame count пары, source audio, точные node classes и model filenames, а также H3 frame grid после приведения к 24 fps. На вкладке доступен bundle именно выбранного workflow; модели скачиваются только по явному нажатию, автоматически readiness и `h3_base` их не подменяют.

Полный upstream Context Loop также доступен через нативный ComfyUI UI и содержит многосценовые Plan/Review, retries, checkpoints, resume и Assemble. Официальные workflow находятся в [`workflows/context-loop/`](workflows/context-loop/); GPL-3.0 pins и attribution — в [`UPSTREAM.md`](workflows/context-loop/UPSTREAM.md). Веб-вкладка использует upstream граф как основу и адаптирует только загрузку mask-video; полный planner остаётся в upstream nodes. Pika H3 Flex остаётся отдельной вкладкой; совместимость его LCM sampler с Context Loop не подтверждена.

Опубликованный Docker image содержит закреплённые upstream nodes, но ComfyUI не перезапускался; перед активацией требуется отдельное согласование и повторная проверка очереди. GPU inference и GPU smoke-test этой функции не выполнялись, поэтому качество и реальная работа на моделях не подтверждены.

## Workflow

- `workflows/context-loop/Masked Video Inpaint - MiniMax H3 0.6.json` и `workflows/context-loop/Ref2V Masked Video Inpaint - MiniMax H3 0.6.json` — официальные masked Context Loop workflows, неизменённые upstream; см. attribution и GPL-3.0 license.
- `workflows/01-text-to-video-24gb.json` — H3 Ref2V unpruned INT8, Ref2V 4-step Turbo LoRA, sampler `res_multistep` и DisTorch CPU-offload.
- `workflows/02-text-to-video-1344-q4-tiled.json` — staged Ref2V unpruned INT8 4-step sampling на 1344x768 с сохранением video/audio latent.
- `workflows/02-text-to-video-1344-q4-8step-staged.json` — тот же Ref2V unpruned 4-step набор весов; имя файла историческое. Q4/v4 LoRA/8-step больше не используются этими графами.
- `workflows/03-h3-staged-video-audio-decode.json` — второй staged-run: tiled video VAE, audio VAE и mux в MP4 с lossless H.264 CRF 0.
- `postprocess/h3_staged_latent.py` — custom nodes `SaveH3StagedLatent`/`LoadH3StagedLatent`; stock `SaveLatent` не подходит NestedTensor H3.
- `workflows/flowdenoise-raft-example.json` — пример FlowDenoise.
- `workflows/seedvr2-sharp-video-example.json` — пример SeedVR2.
- `postprocess/vbm3d_pipeline.py` — безопасный reference-based V-BM3D: сначала сверяет resolution/FPS/frame count, затем запускает lossless FFV1.

Параметры хранятся в `config/presets.json`. Для первого теста используй один 5-секундный шот и сравни:

1. Original → SeedVR2;
2. FlowDenoise → SeedVR2;
3. Original + FlowDenoise reference → V-BM3D → SeedVR2.

Production-вариант выбирай только после side-by-side проверки.

## Проверки

В локальной среде без Docker доступны проверки Python-файлов:

```bash
python3 -m compileall -q postprocess
ruff check postprocess tests
ruff format --check postprocess tests
pytest
```

Shell, Dockerfile и GitHub Actions проверяются удалённо в CI. Отсутствие GPU в CI не считается проверкой GPU-пайплайна.

## Важные ограничения

- Не коммить модели, видео, токены и пароли.
- Не хранить секреты в Dockerfile, workflow, template или логах.
- Local volume Vast привязан к конкретному физическому хосту.
- Не запускать аренду GPU, пока не согласованы стоимость и размер диска.
- Не считать образ готовым до отдельного smoke-test на RTX 3090/4090.
