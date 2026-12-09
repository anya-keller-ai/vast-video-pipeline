# Разделение H3 Video VAE по маршрутам ComfyUI

## Цель
Использовать официальный Comfy-Org FP16 Video VAE для обычной Pika H3 Ref2VA-генерации, сохранив H3-VAE-MT для edit/Regenerate и существующих workflow, которые уже на него рассчитаны.

## Проверенный asset
Официальный файл Comfy-Org:
- repository: `Comfy-Org/MiniMax-H3`
- revision: `4b53a35191437de05370da548e59aeabe2a5a09a`
- source: `vae/minimax_h3_video_vae_fp16.safetensors`
- bytes: `5207808496`
- SHA-256: `7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522`

Сохранить его отдельным runtime asset с уникальными id/target, чтобы не перезаписывать текущий H3-VAE-MT файл `vae/minimax_h3_video_vae_fp16.safetensors`. В Docker image веса не включать.

## Маршрутизация
- Обычная Pika H3 Ref2VA ComfyUI-генерация загружает новый Comfy-Org FP16 asset; соответствующий Pika bundle включает его вместо H3-VAE-MT.
- Open-H3 edit/Regenerate workflow продолжают загружать текущий H3-VAE-MT без изменений.
- Tela не менять: оставить её текущий INT8 decoder с BF16 attention. В Tela 0.5.8 разрешены decoder quant modes `int8`, `int8:bf16`, `int4`; `fp16` и `fp32` не поддерживаются CLI/schema. При запрете пересборки и форка перевести Tela decoder в FP32 нельзя.

## Реализация
- Добавить immutable asset в `config/models.lock.json` с отдельным target-файлом.
- Передавать asset выбора VAE в H3 workflow builder явно; для обычного Pika Ref2VA использовать новый asset.
- Обновить Pika bundle и тесты графа/route bundle. Существующий H3-VAE-MT asset и edit/Regenerate bundle mapping сохранить.
- Не менять checkpoint, LoRA, quantization DiT, sampler, prompt или другие параметры генерации.

## Проверки и критерии успеха
- Тест Pika-графа подтверждает новый файл в VAE loader; тест Open-H3 подтверждает прежний H3-VAE-MT target.
- Route-bundle/readiness-тесты подтверждают правильные assets по маршрутам.
- Manifest валиден; asset metadata, hash и target не конфликтуют; модель загружается runtime, не встраивается в Docker.
- Тесты, Ruff, проверки JSON и `git diff --check` проходят.
- GPU A/B, если выполняется после отдельного согласования, использует одинаковые входы, prompt и seed; этот шаг не заменяет тест LoRA `:branch`.
