# Viggle Remake, draft 832×480, удаление Context Loop

## Контекст

- Viggle Remake (`Viggle/Viggle-Remake`, веса MiniMax H3 Community License, код узлов Apache-2.0) заменяет inpaint по маске. Два режима: `swap` (замена людей) и `edit` (всё остальное). Вход: исходное видео, 1–4 кадра-референса, необязательные pin-кадры, промт в шестисекционном формате H3, seed. Длина 90–345 кадров по сетке 17n+5.
- Готовые int8-файлы по 21 ГБ на режим, LoRA уже встроена: `int8/viggle_remake_{swap,edit}_pruned_int8_convrot.safetensors`.
- Узлы ComfyUI `ComfyUI-Viggle-Remake` (`RemakeConditioning`, `RemakeKeyframeUntil`, `RemakeNoise`, `RemakePrefix`). Параметр `short_edge` ограничен диапазоном 480–736; поддерживаемый размер — 832×480.

## Решения Ани

1. Viggle Remake работает через ComfyUI.
2. Единственное разрешение — 832×480.
3. Черновое разрешение H3 меняется с 608×352 на 832×480.
4. Context Loop удаляется полностью.
5. В промт-поле добавляется кнопка «Вставить шаблон» с каркасом из шести разделов.

## Что изменится

### A. Context Loop — удаление

- Backend: `features/context_loop`, режимы `context_loop` в `features/jobs` и `features/api`, маршруты `/api/context-loop/*`, тесты и слои в `application/test_layering.py`.
- Frontend: `features/context-loop`, вкладка «Context Loop» и e2e.
- Манифест: `context_loop_masked_video_inpaint`, `context_loop_ref2v_masked_video_inpaint` и их неиспользуемые другими маршрутами assets (`h3_base` остаётся: его используют Pika/H3 Regenerate).
- Образ: узлы `ComfyUI-MiniMaxH3-Context-Loop`, `ComfyUI-H3-Motion-Context-MultiRef`; `components.lock`, `custom-nodes.lock`.
- `workflows/context-loop/`, `UPSTREAM.md` и упоминания в README. Узлы `MiniMaxH3ContexLoop*` удаляются только вместе с соответствующими пакетами.

### B. Draft 832×480

- `config/presets.json`: `h3.draft` меняется с 608×352 на 832×480 (кратно 32, как требует H3).
- Все места, где размер берётся из пресета (`features/h3/workflow.py`, `web/src/features/pika/h3-generation.ts` и e2e), используют общее значение из пресета.
- Длительность draft остаётся 39 кадров; проверить, что 832×480 проходит `Pika draft → full`.

### C. Viggle Remake

- Режимы `swap` / `edit`; разрешение 832×480; длина 90–345 кадров (17n+5).
- Вход: исходное видео (MP4/WebM/MOV), 1–4 картинки-референса, pin-кадры (по одному на референс или пусто), промт и seed.
- Промт: поле и кнопка «Вставить шаблон» с шестью разделами H3; текст шаблона берётся из примеров Viggle, а не придумывается.
- Граф повторяет pinned workflow `comfyui/workflows/remake_{swap,edit}_api.json`; int8-веса загружаются из комплектов `viggle_remake_swap` и `viggle_remake_edit`. Узлы `ComfyUI-Viggle-Remake` устанавливаются в образ, закреплённый коммит фиксируется в `components.lock`.
- Вкладка в «Создание»: «Viggle Remake» рядом с Pika H3 Flex.

## Не проверено без GPU

- Качество Viggle на int8-весах и совместимость workflow с текущей версией ComfyUI.

## Критерии приёмки

- [x] Context Loop отсутствует в коде, манифесте, образе и навигации.
- [x] Draft H3 = 832×480; Pika refinement использует размер из пресета.
- [x] Viggle: swap/edit, 832×480, ComfyUI, pin-кадры и кнопка шаблона.
- [x] Backend, frontend, e2e, Ruff, проверки типов и production build проходят; образ собирается.
- [ ] GPU-инференс и качество не проверены.
