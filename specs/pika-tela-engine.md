# Движок Tela для Pika

> Историческая спецификация: выбор full/pruned из этого документа отменён. Текущая конфигурация использует только pruned checkpoint; см. `specs/pruned-only-h3-vaemt-docker.md`.

## Контекст

`sfumato-ai/tela` — движок MiniMax H3 на C++/CUDA без ComfyUI (по замерам авторов на RTX 4090 в 1,4–1,6 раза быстрее
ComfyUI). CLI `tela render` принимает Ref2VA, LoRA Pika и другие LoRA (`file:strength:fold` на int8), LCM с узлами
Pika, `--ref` картинок/видео/аудио, `--size`, `--frames` (сетка `17k+5`), `--seed`, `--prompt @файл`. Ищет модели в
`$TELA_MODELS`, затем read-only в `$COMFYUI_MODELS`. Лицензия BUSL-1.1: бесплатно для бизнеса с оборотом до $1 млн
(случай Ани). Проект в бете (v0.5.8 от 2026-12-08).

## Решения Ани

- Переводим только генерацию Pika; Context Loop, H3 Regenerate, RelayVSR и FPS остаются на ComfyUI.
- В Pika переключатель «Движок: ComfyUI / Tela», по умолчанию ComfyUI.
- Веса для Tela — наши int8: полная и pruned (те же, что у Pika).
- Опорные кадры и «Черновик → полный размер» остаются только на ComfyUI.

## Что изменится

1. **Docker-образ:** `tela-linux-x86_64-cu134.tar.gz` релиза `v0.5.8` (SHA-256
   `ab84b6710b3d9aa44eea64bbae48359defa85a2e14bf0a6ed428a0d4b47b66b1`, проверяется при сборке) распаковывается в
   `/opt/tela`; `ARG TELA_VERSION`/`TELA_SHA256`, запись в `config/components.lock.json`. Окружение backend:
   `TELA_BIN=/opt/tela/bin/tela`, `COMFYUI_MODELS` — корень моделей ComfyUI.
2. **Модели:** Tela декодирует видео VAE `minimax_h3_video_vae_int8_convrot.safetensors` (Comfy-Org/MiniMax-H3 @
   `912b6e38`, 2 811 065 184 байт, SHA-256 `52a2c8c7…0c0e`); у нас есть только fp16. Новые комплекты
   `pika_h3_flex_ref2va_tela` и `pika_h3_flex_ref2va_pruned_tela` = соответствующий комплект Pika + этот VAE.
3. **Backend `features/tela`:**
   - `build_tela_render_args(...)` собирает аргументы: `--checkpoint` (полная/pruned), `--quant dit=int8`,
     `--lora <Pika>:1.0:fold`, при «Реализме лиц» `--lora <realism>:<сила>:fold` и триггер в промте, `--sampler lcm`,
     `--knots` узлы Pika, `--ref` картинок (размер `match` → `:<площадь кадра>mp`, `max` → без ограничения), видео и
     аудио, `--size WxH`, `--frames N`, `--seed`, `--audio generate`, `--prompt @файл`, `--preview off`, `-o` в
     каталог результатов задачи внутри output ComfyUI.
   - Запуск: тот же контроль свободного GPU (очередь ComfyUI пуста), затем ComfyUI `POST /free` (выгрузить модели из
     видеопамяти), затем процесс `tela render` в своей группе. Отмена — SIGTERM группе. Прогресс — статус «Рендер в
     Tela» и время; процент — только если вывод Tela даёт номер шага (парсер с тестом на зафиксированный образец,
     иначе без процента). Код возврата ≠ 0 → ошибка с хвостом лога.
4. **API:** поле `engine` в `mode=pika`: `"comfyui"` (по умолчанию) или `"tela"`; `tela` вместе с `guides` или
   `draftToFull` — 400. Готовность для `tela` проверяется по Tela-комплекту варианта и наличию бинарника.
5. **Интерфейс Pika:** выбор «Движок» (ComfyUI / Tela) в «Параметрах»; при Tela карточка «Модели» показывает
   Tela-комплект, режим «Черновик → полный размер» и блок «Опорные кадры» недоступны с подсказкой.
6. **Тесты и README:** сборщик аргументов, API, манифест, e2e; README — раздел «Движок Tela».

## Не проверено без GPU (проверяется на инстансе)

- Грузит ли Tela нашу **полную** int8 (`minimax_h3_ref2va_int8_convrot`, 34 ГБ): в документации только pruned.
  Если нет — Tela доступна только с pruned.
- Формат LoRA: Tela заявляет Diffusers/Kohya; ComfyUI-LoRA Pika и «Реализм лиц» должны подойти (Tela использует
  ComfyUI-LoRA LightX2V), но это проверка на GPU.
- Совпадение по качеству с ComfyUI, реальная скорость, формат вывода прогресса.

## Критерии приёмки

- [ ] По умолчанию Pika работает как раньше (ComfyUI).
- [ ] С движком Tela backend запускает `tela render` с верными аргументами, результат открывается и скачивается.
- [ ] Tela недоступна вместе с опорными кадрами и «Черновик → полный размер».
- [ ] Все проверки backend и фронтенда проходят; чистая сборка из индекса и сборка образа проходят.
