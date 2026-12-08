# Viggle Remake, Tela для Viggle, draft 832×480, удаление Context Loop

## Контекст

- Viggle Remake (`Viggle/Viggle-Remake`, веса MiniMax H3 Community License, код узлов Apache-2.0) заменяет inpaint по маске.
  Два режима: `swap` (замена людей) и `edit` (всё остальное). Вход: исходное видео, 1–4 прорисованных кадра-референса,
  необязательные pin-кадры, промт в шестисекционном формате H3, seed. Длина 90–345 кадров по сетке 17n+5.
- Готовые int8-файлы на 21 ГБ на режим, LoRA уже вшита: `int8/viggle_remake_{swap,edit}_pruned_int8_convrot.safetensors`.
- Узлы ComfyUI `ComfyUI-Viggle-Remake` (`RemakeConditioning`, `RemakeKeyframeUntil`, `RemakeNoise`, `RemakePrefix`).
  Параметр `short_edge` ограничен диапазоном 480–736: 1344×768 (короткая сторона 768) этими узлами не получить.
- Tela поддерживает Viggle через `--preset viggle-remake` / `--remake on` и int8-чекпоинт (документация v0.5.8).

## Решения Ани

1. Viggle Remake идёт и через ComfyUI, и через Tela (как Pika: выбор движка).
2. Разрешения Viggle: 832×480 и 1344×768.
3. Черновое разрешение (draft) H3 меняется с 608×352 на 832×480.
4. Context Loop удаляем полностью.
5. В промт-поле добавляется кнопка «Вставить шаблон» с каркасом из шести разделов.

## Что изменится

### A. Context Loop — удаление

- Backend: `features/context_loop`, режимы `context_loop` в `features/jobs` и `features/api`, маршруты
  `/api/context-loop/*`, тесты, слои в `application/test_layering.py`.
- Frontend: `features/context-loop`, вкладка «Context Loop», e2e.
- Манифест: `context_loop_masked_video_inpaint`, `context_loop_ref2v_masked_video_inpaint` и их ассеты, которые
  больше никем не используются (`h3_base` остаётся: его используют Pika/H3 Regenerate).
- Образ: узлы `ComfyUI-MiniMaxH3-Context-Loop`, `ComfyUI-H3-Motion-Context-MultiRef`; `components.lock`, `custom-nodes.lock`.
- `workflows/context-loop/`, UPSTREAM.md, их упоминания в README.
- Узлы `MiniMaxH3ContexLoop*` из образа уходят только вместе с этими двумя пакетами.

### B. Draft 832×480

- `config/presets.json`: `h3.draft` с 608×352 на 832×480 (кратно 32, как и требует H3).
- Все места, где draft-размер берётся из пресета (`features/h3/workflow.py`, `web/src/features/pika/h3-generation.ts`,
  e2e «Черновик · 608×352») — меняются через пресет, а не копируются.
- Длительность draft-кадров (39 кадров в пресете) остаётся; проверяется, что 832×480 проходит `Pika draft → full`.

### C. Viggle Remake — новая вкладка

- Режимы `swap` / `edit` (выбор radio). Разрешение 832×480 / 1344×768. Длина 90–345 кадров (17n+5).
- Вход: исходное видео (MP4/WebM/MOV), 1–4 картинки-референса, pin-кадры (по одному на референс или пусто),
  промт, seed.
- Промт: поле + кнопка «Вставить шаблон» (каркас `<Video 1>`, `<Picture N>`, шесть разделов H3; текст шаблона берётся
  из `examples/prompts/` Viggle, а не придумывается).
- Движок: ComfyUI (по умолчанию) / Tela (как у Pika).
  - ComfyUI: граф повторяет `comfyui/workflows/remake_{swap,edit}_api.json`. Веса int8 в `models/diffusion_models`.
    Узлы пакета `ComfyUI-Viggle-Remake` ставятся в образ, закреплённый коммит фиксируется в `components.lock`.
  - Tela: `tela render --preset viggle-remake --checkpoint <int8> --remake on` с теми же параметрами.
- 1344×768 через узлы ComfyUI невозможен (`short_edge` ≤ 736). Варианты: разрешить 1344×768 только на Tela
  (ComfyUI покажет ошибку «недоступно в ComfyUI») или пропатчить узел. По умолчанию — первое.
- Комплекты: `viggle_remake_swap_int8` и `viggle_remake_edit_int8` (по 21 ГБ каждый, SHA-256 из HF API);
  Tela-вариант использует тот же файл, поэтому отдельных комплектов не нужно.
- Вкладка в «Создание»: «Viggle Remake» (рядом с Pika H3 Flex).

## Не проверено без GPU

- Шаблон промта и поведение Tela Viggle на int8 из нашего образа.
- Качество 1344×768 (Viggle авторы замеряли 832×480 и 1280×736).
- Совместимость Viggle-LoRA с `--remake on` в Tela на наших весах.

## Критерии приёмки

- [ ] Context Loop полностью отсутствует в коде, манифесте, образе и навигации; `grep -ri "context.loop\|contextloop\|MiniMaxH3Chain\|MotionContext"` вне `specs/` и `CONTEXT.md` ничего не находит.
- [ ] Draft H3 = 832×480; Pika «черновик → полный размер» проходит проверку размеров пресета.
- [ ] Viggle: swap/edit, 832×480 и 1344×768, ComfyUI и Tela, pin-кадры, кнопка шаблона.
- [ ] Backend, frontend, e2e, ruff, pyright (без новых ошибок), чистая сборка из индекса проходят; образ собирается на GitHub.
- [ ] Не проверено на GPU (см. выше).
