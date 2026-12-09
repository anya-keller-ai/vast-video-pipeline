# Исправление отсутствующего silence latent в Open-H3 IC

## Контекст
Узел `OpenH3ICComposeLatent` загружает `assets/silence_audio_124f.safetensors` по пути внутри custom node. Файл есть локально (26 KiB, SHA-256 `dc90d8b8505f7160110b4122fb78348b232877e2928f7049c6833dcebde3f18c`), но `.gitignore` и `.dockerignore` исключают все `*.safetensors`; поэтому файл отсутствует в удалённом runtime.

## Цель
Включить только этот необходимый небольшой asset в Git и Docker image, не включая остальные model weights, и обнаруживать его отсутствие на этапе сборки.

## Что изменится
- `.gitignore` — точечное исключение для единственного silence asset.
- `.dockerignore` — точечное исключение для того же пути.
- `Dockerfile` — проверка наличия и SHA-256 файла после `COPY`.
- Этот spec и запись в `CONTEXT.md` после успешной проверки.

## Детали реализации
1. Сохранить общее исключение `*.safetensors`; добавить whitelist только для `comfy_nodes/vendor/ComfyUI-OpenH3Regenerate2KIC/assets/silence_audio_124f.safetensors`.
2. Добавить build-time assertion, сверяющий SHA-256 `dc90d8b8505f7160110b4122fb78348b232877e2928f7049c6833dcebde3f18c` для файла в `/opt/ComfyUI/custom_nodes/ComfyUI-OpenH3Regenerate2KIC/assets/`.
3. Проверить, что Git отслеживает asset, а другие `.safetensors` остаются ignored.
4. Собрать и проверить новый image; до удалённого изменения отдельно проверить fingerprint, health и пустую ComfyUI queue. После разрешения на деплой сверить SHA-256 runtime-файла, health и queue.
5. Не скачивать основные H3-модели, не запускать GPU inference и не перезапускать ComfyUI при занятой очереди.

## Критерии приёмки
- [x] Только фиксированный silence asset разрешён в Git и Docker build context; остальные `.safetensors` остаются ignored.
- [x] Dockerfile сверяет наличие и SHA-256 asset после `COPY`; локальный файл совпадает с закреплённым хэшем.
- [ ] CI собирает image успешно, без включения других model weights.
- [ ] Runtime-файл совпадает с локальным SHA-256.
- [ ] Backend health OK; ComfyUI queue проверена и остаётся пустой.
- [ ] GPU inference и загрузки крупных моделей не выполнялись.
