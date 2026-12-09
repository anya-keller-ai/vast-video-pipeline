# Историческая спецификация: выбор полной или pruned-модели H3 в Pika

> Устарела: текущая политика описана в `specs/pruned-only-h3-vaemt-docker.md`. Теперь используется только pruned checkpoint, выбор модели удалён.

## Контекст

Pika H3 Flex работает поверх полной модели `minimax_h3_ref2va_int8_convrot.safetensors` (34 ГБ). В манифесте
уже есть облегчённая `minimax_h3_ref2va_pruned_int8_convrot.safetensors` (21 ГБ, Comfy-Org/MiniMax-H3 @ `912b6e38`),
её использует Context Loop Ref2V. Совместимость LoRA Pika с pruned-моделью не подтверждена.

## Цель

В форме Pika выбор «Полная» / «Облегчённая (pruned)»; у каждого варианта свой комплект моделей.

## Что изменится

1. `config/models.lock.json` — комплект `pika_h3_flex_ref2va_pruned` (`h3_audio_vae`, `h3_video_vae`,
   `h3_diffusion_ref2va_pruned_int8`, `h3_text_encoder_int8`, `pika_h3_flex_ref2va_lora`).
   `config/custom-nodes.lock.json` — новый комплект в `required_by` рядом с `pika_h3_flex_ref2va`.
2. `features/pika` — `PIKA_MODEL_VARIANTS = ("full", "pruned")`, `pika_bundle_id(variant)`,
   `build_pika_ref2va_prompt(..., model_variant="full")` выбирает файл модели для `UNETLoaderDisTorch2MultiGPU`.
3. `features/jobs` — `start_pika_generation(..., model_variant="full")`, проверка готовности по комплекту варианта.
4. `features/api` — поле `modelVariant` в `mode=pika`: `"full"` (по умолчанию) или `"pruned"`, иначе 400.
5. Фронтенд `features/pika` — выбор модели в шаге «Параметры», карточка «Модели» по варианту, поле в запросе.
6. Тесты: сборщик графа, API, манифест (16 комплектов), e2e.

## Критерии приёмки

- [ ] По умолчанию поведение как сейчас (полная модель, прежний комплект).
- [ ] При выборе pruned граф загружает `minimax_h3_ref2va_pruned_int8_convrot.safetensors`, а готовность проверяется
      по `pika_h3_flex_ref2va_pruned`.
- [ ] Все проверки backend и фронтенда проходят; тест слоёв проходит.
- [ ] Не проверено на GPU: качество LoRA Pika на pruned-модели.
