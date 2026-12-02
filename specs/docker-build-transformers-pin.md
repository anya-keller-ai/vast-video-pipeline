# Устранение дрейфа Transformers при сборке Docker-образа

## Контекст

После публикации commit `2f6f20ed3d6e88e7f7b913c139879808a45d9ba6` GitHub Actions run `46848659241` прошёл quality job, но Docker build остановился на `pip check`. Pinned FlashVSR requirements разрешает `huggingface_hub<2`, тогда как свежий `transformers 5.25.0` требует `huggingface_hub>=2.4.0`; resolver понизил Hub до `1.33.0`, после чего зависимости стали несовместимы.

Предыдущий успешный Docker build run `46648252708` для исходного commit разрешил `transformers 5.24.1` и `huggingface_hub 1.32.0`; этот набор прошёл `pip check` и установку FlashVSR requirements.

## Цель

Закрепить известную успешную пару `transformers 5.24.1` / `huggingface_hub 1.32.0`, чтобы свежий Docker build оставался воспроизводимым и сохранял обязательный `pip check`.

## Что изменится

1. `Dockerfile` — объявить pin `TRANSFORMERS_VERSION=5.24.1` и применять его при установке требований ComfyUI; сохранить `HUGGINGFACE_HUB_VERSION=1.32.0`, текущие pins Torch-family и полную проверку `pip check`.
2. `CONTEXT.md` — после проверки записать проблему CI и подтверждённое решение в формате `[ДАТА] Проблема: X → Решение: Y`.

## Детали реализации

- Ограничить только версию `transformers`, удовлетворяя требованию ComfyUI `transformers>=4.50.3` и не конфликтуя с pinned FlashVSR Hub range.
- Не ослаблять и не пропускать `pip check`; не удалять FlashVSR requirements.
- Не менять версии Torch/torchvision/torchaudio/Triton, custom nodes, модели или workflow.
- После реализации создать отдельный fix commit и push в `main`; Docker Hub публиковать только после успешного GitHub Actions quality и container build.
- Не переключать Vast template/container, не выполнять live deploy, ComfyUI restart или GPU inference.

## Результат проверки

- GitHub Actions push run `46853940031` для commit `75546933a698e3ca2ef8fda49f81fd0cbca06cff` прошёл quality и container build; в build log подтверждены `transformers 5.24.1`, `huggingface_hub 1.32.0` и `No broken requirements found` после ComfyUI и FlashVSR установок.
- Workflow dispatch run `46855231595` завершился успешно и опубликовал `anyakeller/vast-video-pipeline:latest` и `anyakeller/vast-video-pipeline:sha-7554693`, digest `sha256:73df7d2b6697204f96497b274090e89a46e5d4b0fa084a37bfe608bcdc64d55a`.

## Критерии приёмки

- [x] Сборка разрешает `transformers==5.24.1` и `huggingface_hub==1.32.0`.
- [x] `pip check` проходит после установки ComfyUI и FlashVSR requirements без dependency conflicts.
- [x] GitHub Actions quality и container jobs проходят для fix commit.
- [x] Только после успешного CI workflow dispatch с `publish=true` публикует теги `latest` и `sha-<fix-commit>`; digest проверен.
- [x] Vast-инстанс, модели и GPU не затронуты.
