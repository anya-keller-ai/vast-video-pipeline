# NVIDIA Regenerate 2K и Open-H3 IC/4K в видеомастерской

**Статус:** спецификация и отдельный `rdh9616/ComfyUI-Open-H3-Regenerate` маршрут утверждены Аней. Upstream code revision `46ff77854417ed6d6f99d10ee4430faa7e9e72bf` проверен; локальный runtime/GPU не проверялся.

## Контекст

Нужно добавить в локальную видеомастерскую четыре отдельных маршрута для пользовательских готовых draft/results:

1. NVIDIA Regenerate 768p→2K по ранее выбранной `rdh9616/ComfyUI-Open-H3-Regenerate` реализации с официальной NVIDIA Regenerate LoRA.
2. Open-H3 IC 768p→2K по community workflow от `slmonker`.
3. Open-H3 IC 768p→4K напрямую.
4. 2K→4K latent upscale.

NVIDIA Regenerate 2K — отдельный refiner-LoRA workflow, не встроенный native H3 узел и не Open-H3 IC вариант. Выбранный upstream code commit: `46ff77854417ed6d6f99d10ee4430faa7e9e72bf` (`rdh9616/ComfyUI-Open-H3-Regenerate`, Apache-2.0); его README и LICENSE сверены. README заявляет тест на ComfyUI 0.42.0 и требует `av`, `safetensors` и отдельный LBH latent-upscaler node. Публичный пример использует pruned FL2VA INT8 base, pruned Ref2VA checkpoint для Sharp curve table, NVFP4 Qwen encoder, NVIDIA merged LoRA, Sharp branches, fast VAE и latent upscaler; эти зависимости отсутствуют в текущем local lock и не будут скачиваться/устанавливаться. Не подменять их имеющимся unpruned Ref2VA INT8 base. Если модель, версия ComfyUI или дополнительная зависимость потребует отдельного разрешения, readiness блокирует запуск.

Аня подтвердила INT8 base и официальную `slmonker` IC LoRA для Open-H3 IC; cloud Regenerate запрещён; встроенный `VAEDecodeTiled` допустим для Open-H3 IC; оба 4K-маршрута нужны; draft тестирует Аня сама. Работа только локальная; прежний Vast endpoint `99.9.4.202:52602` больше не актуален.

Из исходного Open-H3 IC workflow нужно убрать `LynnRealH3VAELoader` и заменить устаревший `MiniMaxH3LatentUpscaleWithModel` на проверенный node class `MinimaxH3LatentUpscaler3D`. Локального ComfyUI сейчас нет, поэтому ComfyUI import/runtime schema и GPU-качество проверить невозможно.

## Цель и изменения

Создать в локальной веб-мастерской вкладку H3 Regenerate с четырьмя маршрутами и четырьмя импортируемыми ComfyUI workflow:

1. `workflows/nvidia-h3/regenerate-2k.json` — ранее выбранный NVIDIA Regenerate 768p→2560×1440. До сборки графа повторно сверить upstream README, LICENSE, код, exact commit, модельные файлы и установленную schema; не переносить в него IC LoRA.
2. `workflows/open-h3/regenerate-2k-ic.json` — `slmonker` Open-H3 IC 768p→2560×1440.
3. `workflows/open-h3/regenerate-4k-direct-ic.json` — Open-H3 IC 768p→3840×2176.
4. `workflows/open-h3/upscale-2k-to-4k.json` — готовое 2K→3840×2176.

Изменить `web/backend/open_h3.py`, `web/backend/jobs.py`, `web/backend/server.py`, добавить `web/src/OpenH3Workbench.tsx`, изменить `web/src/real-connection.ts`, `web/src/App.tsx` и связанные стили. Добавить backend/frontend/E2E тесты и описать локальные требования в README.

## Детали реализации

### Интерфейс и операции

- Выбор: NVIDIA Regenerate 768p→2K; Open-H3 IC 768p→2K; Open-H3 IC 768p→4K; upscale 2K→4K.
- Первые три маршрута принимают предоставленный пользователем 768p H3 draft; четвёртый — готовый 2K MP4. Draft в мастерской не генерируется.
- Для трёх Regenerate маршрутов нужен исходный prompt; для 2K→4K prompt не нужен.
- Перед любым H3 job интерфейс требует явного подтверждения: «Подтверждаю, что использование MiniMax H3 и его производных разрешено для меня и соответствует лицензии». Без подтверждения job не отправляется.
- Сохранять аудио источника в результате каждого маршрута. Публичный NVIDIA workflow mux-ит soundtrack draft в выходе; проверить static graph wiring и включить тот же путь.
- В NVIDIA workflow не включать `OpenH3VideoToPrompt`: этот узел отправляет видео на OpenAI-compatible server. Prompt задаётся вручную пользователем и передаётся локальному H3 encoder; никаких внешних API-запросов.
- Не включать `OpenH3SaveRefinedLatent`: он создаёт дополнительный файл в `output/open_h3_latents/`, что не требуется задаче. Не включать optional `BlockSparseAttention`; использовать dense path, чтобы не добавлять Sol-Attn dependency.
- В NVIDIA workflow использовать `Prepare Draft` 768p, 24 FPS и лимит 360 кадров из проверенного README; ручной prompt, три шага Euler, CFG 1, start sigma 0.8; финальный MP4 получает исходную аудиодорожку draft.
- Mock-режим не запускает jobs. Backend принимает только loopback ComfyUI URL; cloud API/node запрещены.

### Open-H3 IC и 4K

- Размеры: 2560×1440 для IC 2K, 3840×2176 для прямого IC 4K по Open-H3 README.
- Код узлов Open-H3 IC закреплён на `slmonker/ComfyUI-OpenH3Regenerate2KIC` commit `a85bd9664a752637c5ec88bf4b1930b4688fc251` (Apache-2.0). Код 3D latent upscaler закреплён на `LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler` commit `f34cadb19f10fee7e36091b690cac39b4eb40573` (MIT). Эти лицензии кода не распространяются автоматически на веса.
- Зафиксированная `OpenH3ICDraft` требует валидную длину видео `5 + 17*k` кадров (124, 141, …, 362). Backend проверяет точное число кадров до отправки graph и не меняет длительность автоматически. NVIDIA и latent-upscale маршруты отдельно ограничены 120–360 кадрами.
- IC sampling: порядок HyperFlow → LMS Sharp → IC LoRA, strengths 1.0; `up3`, CFG 1, sigmas `[0.834942, 0.696852, 0.468753, 0]`.
- Использовать `MinimaxH3LatentUpscaler3D` с актуальными полями schema и встроенный `VAEDecodeTiled` со стандартным H3 VAE.
- Для DynamicCombo V3 API передавать плоские dotted-поля (`mode`, `mode.width`, `mode.height`), не вложенный объект `mode`; перед запуском сверять их с локальным `/object_info`. Схема `SaveVideo` тоже проверяется по `/object_info`; неизвестная/несовместимая schema блокирует job.
- Readiness проверяет точные node classes и filenames через локальный `/object_info`; ничего не скачивается автоматически.

### NVIDIA Regenerate 2K

- Закреплённый code source — `rdh9616/ComfyUI-Open-H3-Regenerate` commit `46ff77854417ed6d6f99d10ee4430faa7e9e72bf` (Apache-2.0). Его пример `Open-H3 Regenerate 2K - Draft Video` даёт 2560×1440; в workflow использовать `OpenH3RegenPrepareDraft`, `OpenH3RegenLora`, `OpenH3RegenUpscale`, `OpenH3RegenRefineLatent`, `OpenH3RegenSigmas`, decode и finish nodes с точными API fields по pinned source.
- Веса по проверенному README/example: `minimax_h3_fl2va_pruned_int8_convrot.safetensors` (FL2VA base), `minimax_h3_ref2va_pruned_int8_convrot.safetensors` (curve table), `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`, H3 video/audio VAE, `open_h3_regenerate_2k_lora.safetensors`, `sharp_curve_branches.safetensors`, fast H3 VAE и LBH 3D latent upscaler. У текущего проекта нет соответствующего lock; точные filenames проверяются readiness, без автоскачивания.
- Reference graph uses 3-step Euler, CFG 1, `start_sigma=0.8`; exact node schema and wiring derive from the pinned example, not the older historical summary. Do not copy IC LoRA/HyperFlow into this route.
- Do not use 1038lab `AILab_OpenH3_Regenerate_2K` or any node with automatic model download. Exclude `OpenH3VideoToPrompt`; use a manually entered prompt only.
- Upstream `requirements.txt` lists `av` and `safetensors`; installing dependencies is out of scope. Missing classes/requirements block readiness. No ComfyUI version upgrade.
- Keep the fast VAE decoder as in the NVIDIA route unless a separate user-approved change; the tiled VAE approval is for the Open-H3 IC route. The route preserves draft audio through `OpenH3RegenFinish`/`CreateVideo`.

### Последовательный 2K→4K

- Выполнить VAE encode готового 2K MP4, latent upscale до 3840×2176 через `MinimaxH3LatentUpscaler3D`, tiled decode стандартным H3 VAE, сохранить видео с исходным аудио.
- Не выполнять повторный H3 denoise и не менять prompt.
- Сохранить результат с отдельным filename, не перезаписывая исходное видео.

### Лицензия и недостающие зависимости

- Пользователь сообщила, что с территориальными условиями проблем нет, но страну не назвала; интерфейс требует её явного подтверждения и не заявляет самостоятельную геопроверку.
- MiniMax H3 base and NVIDIA merged Regenerate LoRA model card declare MiniMax H3 Community License; territorial/use terms remain applicable. The rdh code is Apache-2.0.
- NVIDIA LoRA model repo revision `50c09cf1df5f9262b9279868c1c666bd5fe3476b` lists `license:other` with `license_name:minimax-h3-community`; its card says the merged LoRA and fast VAE follow that license, while LightX2V Turbo, LMS Sharp and the latent upscaler retain their own licenses. LMS Sharp repository is tagged `other`; no separate file-level terms were confirmed. Resolve these terms before inference; no model redistribution.
- HyperFlow is governed by MiniMax H3 Community License. LMS Sharp in the IC workflow has no confirmed standalone terms; verify before inference and do not infer permission from missing metadata.
- Код узла upscaler имеет MIT license, но отдельные условия на его checkpoint не подтверждены; не переносить MIT с кода на веса. Аналогично, условия для LMS Sharp и некоторых NVIDIA dependencies остаются отдельными unresolved license gaps. Не запускать маршрут, пока нужные именно для него условия не подтверждены; readiness должна явно показывать и блокировать такой маршрут.
- Узлы и модели остаются внешними prerequisites и отображаются как readiness gaps; скачивание/установка не выполняются.

### Ограничения разработки

- Изменять только локальный `/Users/a/Space/Projects/AI/video-creation`; не обращаться к Vast, Docker Hub или GitHub Actions.
- Не скачивать веса/узлы, не менять Torch, не устанавливать пакеты, не перезапускать ComfyUI и не запускать inference.
- Локальные ComfyUI/backend listeners отсутствуют. Все API и UI проверки проводить тестами с моками; реальные GPU-результаты Аня проверит сама. Если `COMFYUI_BASE_URL` не указывает на loopback, H3 readiness и job обязаны быть заблокированы.
- Существующие незакоммиченные файлы сохранить; не коммитить.

## Критерии приёмки

- [ ] В локальной мастерской есть H3 Regenerate вкладка с четырьмя отдельными маршрутами.
- [ ] Добавлены четыре JSON workflow; статический валидатор проверяет JSON, уникальные node/link IDs, замкнутые связи, target resolutions, точные node/model references, audio path и отсутствие cloud nodes.
- [ ] NVIDIA Regenerate основан на перепроверенном `rdh9616` commit, без IC stack и без автоматического скачивания; если source/лицензия/schema не подтверждены — этот workflow не реализовывать и сообщить blocker.
- [ ] Open-H3 IC uses current `MinimaxH3LatentUpscaler3D`, official IC LoRA and tiled VAE; ни один IC workflow не содержит `LynnRealH3VAELoader`, старый `MiniMaxH3LatentUpscaleWithModel` или cloud Regenerate.
- [ ] Readiness блокирует job при неизвестном ComfyUI/очереди, отсутствующей модели/node class или неподтверждённой NVIDIA зависимости; автоскачиваний нет.
- [ ] Неподтверждённая лицензия блокирует H3 job; 2K→4K не требует H3 prompt.
- [ ] Backend tests, frontend tests, lint, typecheck, build и targeted E2E проходят с mocks без GPU/сети.
- [ ] README сообщает о prerequisites и отсутствии runtime/GPU верификации; remote deploy, скачивание, установка, restart, commit и publish не выполнялись.
