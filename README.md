# Vast Video Pipeline

Подготовленное окружение ComfyUI и веб-мастерская для одного инстанса Vast.ai с RTX 3090 или RTX 4090 24 GB. Образ требует драйвер NVIDIA 580+ (torch собран под CUDA 13): в фильтре Vast — «Max CUDA ≥ 13.0».

## Состояние

Исходный код проекта хранится в [публичном GitHub-репозитории](https://github.com/anya-keller-ai/vast-video-pipeline). Docker Hub repository: `anyakeller/vast-video-pipeline`.

Опубликованные образы и их digest перечислены в тегах Docker Hub; `latest` — последний опубликованный `main`. Docker на Mac не нужен и не устанавливается.

Мастерская `web/` предоставляет пять вкладок: Pika H3 Flex, RelayVSR, Повышение FPS, Context Loop и H3 Regenerate. Вкладки MiniMax H3, MiniMax H3 Turbo, Fun ControlNet, SeedVR2, FlashVSR+ и RealESRGAN удалены вместе с их backend-режимами и комплектами моделей. Context Loop запускает один job на основе pinned masked workflow; полный multi-scene Plan/Review/Checkpoint/Resume/Assemble остаётся в upstream ComfyUI nodes, workflow и GPL-3.0 attribution — в `workflows/context-loop/`. Для Context Loop и H3 Regenerate доступны явные route-specific загрузки pinned model bundles; открытие вкладки и readiness не запускают transfer. Реальный unpruned H3 Ref2V GPU smoke и playback/Range/download/media проверки — исторические проверки предыдущей конфигурации, не доказательство Context Loop или Pika. Текущий manifest помечает Pika `execution_enabled: true`; это конфигурация запуска, не оценка качества. Никакого GPU smoke для этой реализации не выполняется. Полная спецификация — [specs/context-loop-native-comfyui.md](specs/context-loop-native-comfyui.md); подключение и деплой — [web/README.md](web/README.md) и [specs/real-vast-workbench-connection.md](specs/real-vast-workbench-connection.md). Текущий живой backend/ComfyUI не обновляется этой локальной работой.

## Сборка окружения

GitHub Actions собирает только `linux/amd64`. В Docker-образ входят ComfyUI, custom nodes, FFmpeg, веб-мастерская и зависимости. Веса моделей в образ не входят.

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

Передача всегда относится только к явно выбранному bundle. Доступные ID: `h3_base`, `pika_h3_flex_ref2va`, `pika_h3_flex_ref2va_pruned`, `relayvsr_x2`, `relayvsr_x4`, `frame_interpolation`, `context_loop_masked_video_inpaint`, `context_loop_ref2v_masked_video_inpaint`, `nvidia_regenerate_2k`, `open_h3_ic`, `open_h3_latent_upscale_2k_to_4k`. UI не начинает скачивания при открытии, переключении вкладок или readiness check; Context Loop и H3 Regenerate показывают bundle выбранного workflow/маршрута. Скрипт закрепляет repository revisions, принимает только lock-listed paths, проверяет disk space, размер и SHA-256; invalid files/symlinks не перезаписываются автоматически. Cancel сохраняет partial data; удаление доступно отдельно и только вручную. Hugging Face Hub 1.32 пишет новую передачу в уникальный `.incomplete`, поэтому возобновление после cancel не гарантируется.

Объём диска и свободное место показываются для выбранного bundle, а полный lock находится в `config/models.lock.json`. Нужен дополнительный запас под кэш, входы и результаты. Текущий manifest помечает Pika `execution_enabled: true`; доступность кнопки не подтверждает качество и не заменяет GPU smoke-test.

## Context Loop в web-workbench и ComfyUI

`web/` содержит отдельную вкладку Context Loop для одного ComfyUI job на базе двух pinned masked workflows: `Masked Video Inpaint` и `Ref2V Masked Video Inpaint`. Пользователь загружает source video и синхронный mask-video; белое означает генерацию, чёрное — сохранение. Ref2V дополнительно требует изображение. Backend проверяет размеры/FPS/frame count пары, source audio, точные node classes и model filenames, а также H3 frame grid после приведения к 24 fps. На вкладке доступен bundle именно выбранного workflow; модели скачиваются только по явному нажатию, автоматически readiness и `h3_base` их не подменяют.

Полный upstream Context Loop также доступен через нативный ComfyUI UI и содержит многосценовые Plan/Review, retries, checkpoints, resume и Assemble. Официальные workflow находятся в [`workflows/context-loop/`](workflows/context-loop/); GPL-3.0 pins и attribution — в [`UPSTREAM.md`](workflows/context-loop/UPSTREAM.md). Веб-вкладка использует upstream граф как основу и адаптирует только загрузку mask-video; полный planner остаётся в upstream nodes. Pika H3 Flex остаётся отдельной вкладкой; совместимость его LCM sampler с Context Loop не подтверждена.

Опубликованный Docker image содержит закреплённые upstream nodes, но ComfyUI не перезапускался; перед активацией требуется отдельное согласование и повторная проверка очереди. GPU inference и GPU smoke-test этой функции не выполнялись, поэтому качество и реальная работа на моделях не подтверждены.

## Workflow

- `workflows/context-loop/Masked Video Inpaint - MiniMax H3 0.6.json` и `workflows/context-loop/Ref2V Masked Video Inpaint - MiniMax H3 0.6.json` — официальные masked Context Loop workflows, неизменённые upstream; см. attribution и GPL-3.0 license.
- `workflows/nvidia-h3/` и `workflows/open-h3/` — графы вкладки H3 Regenerate.

## Проверки

В локальной среде без Docker доступны проверки Python-файлов custom nodes:

```bash
python3 -m compileall -q comfy_nodes
ruff check comfy_nodes tests
ruff format --check comfy_nodes tests
pytest
```

Проверки мастерской описаны в [web/README.md](web/README.md).

Shell, Dockerfile и GitHub Actions проверяются удалённо в CI. Отсутствие GPU в CI не считается проверкой GPU-пайплайна.

## Важные ограничения

- Не коммить модели, видео, токены и пароли.
- Не хранить секреты в Dockerfile, workflow, template или логах.
- Local volume Vast привязан к конкретному физическому хосту.
- Не запускать аренду GPU, пока не согласованы стоимость и размер диска.
- Не считать образ готовым до отдельного smoke-test на RTX 3090/4090.
