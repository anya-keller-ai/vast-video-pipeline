# Загрузка моделей для Context Loop и H3 Regenerate

## Статус

Утверждено Аней 2026-12-02. Локальная реализация завершена 2026-12-02; frontend unit 38/38, E2E 20/20, backend unittest 178/178, Ruff, ESLint, TypeScript, production build и `git diff --check` прошли. Root CPU tests: 9/9; `tests/test_h3_staged_latent.py` не запущен из-за отсутствующего PyTorch. Веса не скачивались, inference не запускался. H3 license/territory applicability остаётся непроверенной, поэтому readiness продолжает блокировать запуск.

## Контекст

Страницы Context Loop и H3 Regenerate умеют проверять readiness, но при отсутствующих моделях только показывают ошибку. В мастерской уже есть явная загрузка model bundles с прогрессом, отменой, проверкой размера/SHA-256 и контролем свободного места; этот интерфейс не подключён к двум указанным страницам. Текущий `h3_base` не является заменой всем точным моделям их workflows.

## Цель

Добавить на Context Loop и H3 Regenerate загрузку только тех модельных файлов, которые требуются выбранному workflow/маршруту. Открытие страницы, переключение режима и проверка readiness не начинают загрузку; старт возможен только по явному действию пользователя.

## Что изменится

1. `config/models.lock.json` — закреплённые assets и bundles для двух Context Loop workflows и четырёх H3 Regenerate маршрутов.
2. `web/src/App.tsx` — передача выбранного bundle и существующих операций загрузки в страницы Context Loop и H3 Regenerate.
3. `web/src/ContextLoopWorkbench.tsx` и `web/src/OpenH3Workbench.tsx` — показ существующего управления bundle рядом с readiness выбранного workflow/маршрута.
4. `web/backend/test_route_model_bundles.py`, `web/backend/test_config_models.py`, `web/backend/test_server.py` и frontend E2E — соответствие зависимостей workflow, полный список bundle IDs, загрузка только по явному действию и отсутствие загрузки в mock.
5. `README.md`, `web/README.md` и `specs/context-loop-workbench-tab.md` — описание выбранных bundles и явной загрузки без прежнего утверждения, что модели нельзя скачать из этих вкладок.

## Детали реализации

- Переиспользовать существующие `ModelBundleManager`, `/api/model-bundles` и компонент `ModelBundleSetup`: прогресс по файлам, свободное место, SHA-256, отмена и повторная загрузка должны остаться единообразными с остальными страницами.

### Проверенные источники model assets

Метаданные ниже получены из Hugging Face model API; веса не скачивались. Для общих H3 assets используются уже закреплённые в `config/models.lock.json` размер, SHA-256 и revision `912b6e38b2092ec4d2e86d24183e0d59ea059d48`.

| Asset | Источник и revision | Байты | SHA-256 | Лицензионная заметка |
|---|---|---:|---|---|
| `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `Comfy-Org/MiniMax-H3` · `diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors` · `912b6e38b2092ec4d2e86d24183e0d59ea059d48` | 20970379616 | `e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a` | MiniMax H3 Community; территория и применимость не подтверждены. |
| `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | `Comfy-Org/MiniMax-H3` · `diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors` · `912b6e38b2092ec4d2e86d24183e0d59ea059d48` | 20970379616 | `9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779` | MiniMax H3 Community; территория и применимость не подтверждены. |
| `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `Comfy-Org/MiniMax-H3` · `text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` · `912b6e38b2092ec4d2e86d24183e0d59ea059d48` | 15687142551 | `35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6` | MiniMax H3 Community; территория и применимость не подтверждены. |
| `open_h3_regenerate_2k_lora.safetensors` | `Efficient-Large-Model/Open-H3-Regenerate-2K` · `lora/open_h3_regenerate_2k_lora.safetensors` · `50c09cf1df5f9262b9279868c1c666bd5fe3476b` | 12452449080 | `8e36a0912ab72f7f3b00f41e3c7c97c7dfdec21e66c88ab22f08b9b0c681bb04` | Карточка указывает MiniMax H3 Community; условия для запуска не подтверждены. |
| `sharp_curve_branches.safetensors` | `Efficient-Large-Model/Open-H3-Regenerate-2K` · `lora/sharp_curve_branches.safetensors` · `50c09cf1df5f9262b9279868c1c666bd5fe3476b` | 1238746768 | `26ff1c4ea50fc5b0cea252912b67ec308a65d534cef026ef56f415ae92102e4e` | Карточка указывает MiniMax H3 Community; условия для запуска не подтверждены. |
| `fast_h3_vae_noncausal_24l.safetensors` | `Efficient-Large-Model/Open-H3-Regenerate-2K` · `vae_fast/fast_h3_vae_noncausal_24l.safetensors` · `50c09cf1df5f9262b9279868c1c666bd5fe3476b` | 6471256328 | `8658f1e85b5997c4ba716406a2f148bfa36cf97d4d5fcd402c7bd341f54e77a1` | Карточка указывает MiniMax H3 Community; условия для запуска не подтверждены. |
| `minimax_h3_latent_upscaler_3d_conv_v1_fp32.pth` | `LBH-123-AI/Minimax_h3_latent_Upscaler` · `minimax_h3_latent_upscaler_3d_conv_v1/minimax_h3_latent_upscaler_3d_conv_v1_fp32.pth` · `85a0187096046badc0a71ab6bd6be182ab06c0f4` | 1381251539 | `d54716fe021a0b653ef07943e3ea4f704a26f3f60a23f905cf45dc87de149f68` | Model card: Apache-2.0; H3 inference всё равно требует отдельной проверки базовых весов и территории. |
| `minimax_h3_hyperflow_8step_v1.0_comfyui_bf16.safetensors` | `drbaph/MiniMax-H3-Turbo-Lora-ComfyUI` · одноимённый файл · `bb2bc497cbaca89dadd0bcf1856eed4f8275be20` | 3926338288 | `9d08ffe79fd252a5feec3b53f074fbc12bfea9bb486c84af21a5db46854d0198` | Карточка конвертации указывает Apache-2.0, upstream `videorebirth/hyperflow` — MiniMax H3 Community; применимые условия весов требуют проверки. |
| `minimax_h3_lms_v1.0_r64.safetensors` | `Efficient-Large-Model/Open-H3-Regenerate-2K-IC` · `lora/minimax_h3_lms_v1.0_r64.safetensors` · `54a7104b204fb46486cf85c2f600942118186d57` | 1239664536 | `16f3195bc6bffa431c0598dc2031e520ba058b4fcbc9f104db9e3fdfdeacf60c` | Model card указывает MiniMax H3 Community; условия для запуска не подтверждены. |
| `minimax_h3_open_regenerate_2k_ic_comfy_bf16.safetensors` | `slmonker/Open-H3-Regenerate-2K-IC-ComfyUI` · одноимённый файл · `7d6e5e288e9ff9d6f6812abb6540e84327fa74bf` | 5868430560 | `a0c93dce50d9034cc084073b6c095d09ff25ad02351ac4d4f10113d67ae64ab3` | Model card указывает MiniMax H3 Community; условия для запуска не подтверждены. |
| `minimax_h3_latent_upscaler_3d_fp16.safetensors` | `LBH-123-AI/Minimax_h3_latent_Upscaler` · `minimax_h3_latent_upscaler_3d_conv_v1/minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors` · `85a0187096046badc0a71ab6bd6be182ab06c0f4` | 690592672 | `043e5a48e161610ef6c3ea974645220354d06fa618abca15f76d084812eb55c2` | Model card: Apache-2.0. Сохранённое workflow-имя byte-identical по SHA-256 официальному `conv_v1` файлу. |

### Нормализация путей workflow — решение Ани 2026-12-02

H3 Regenerate workflows содержали `H3\\` и `MiniMax-H3\\` префиксы, тогда как model targets располагаются непосредственно в стандартных категориях ComfyUI (`diffusion_models/`, `text_encoders/`, `vae/`, `loras/`). Аня разрешила нормализовать только эти directory prefixes в workflow JSON до существующих model targets. Базовые имена файлов, графы, параметры моделей и маршруты остаются неизменными; копии весов и новый symlink-механизм не добавляются.
- Выбирать bundle по активному workflow Context Loop или выбранному маршруту H3 Regenerate. Для двух IC-разрешений с одинаковыми зависимостями разрешено использовать один общий bundle.
- Состав зависимостей сверять с pinned JSON workflows:
  - Context Loop `masked_video_inpaint`: `minimax_h3_fl2va_pruned_int8_convrot.safetensors`, `qwen3vl_32b_minimax_h3_int8_convrot.safetensors`, `minimax_h3_video_vae_fp16.safetensors`, `minimax_h3_audio_vae_fp32.safetensors`.
  - Context Loop `ref2v_masked_video_inpaint`: те же три общие модели и `minimax_h3_ref2va_pruned_int8_convrot.safetensors` вместо FL2VA-файла.
  - NVIDIA Regenerate 2K: `open_h3_regenerate_2k_lora.safetensors`, `sharp_curve_branches.safetensors`, `fast_h3_vae_noncausal_24l.safetensors`, FL2VA и Ref2VA pruned diffusion, `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`, H3 audio/video VAE, `minimax_h3_latent_upscaler_3d_conv_v1_fp32.pth`.
  - Open-H3 IC 2K и 4K: `minimax_h3_hyperflow_8step_v1.0_comfyui_bf16.safetensors`, `minimax_h3_latent_upscaler_3d_fp16.safetensors`, `minimax_h3_lms_v1.0_r64.safetensors`, `minimax_h3_open_regenerate_2k_ic_comfy_bf16.safetensors`, `minimax_h3_ref2va_int8_convrot.safetensors`, H3 video VAE и INT8 text encoder.
  - Latent upscale 2K→4K: `minimax_h3_latent_upscaler_3d_fp16.safetensors` и H3 video VAE.
- Переиспользовать общий asset между bundles только при совпадении зафиксированных источника/revision, размера, SHA-256 и target. Имена и форматы не подменять: существующий `h3_base` diffusion не считать эквивалентом `*_pruned_*` моделей.
- Для каждого нового asset до разрешения загрузки закрепить источник, immutable revision/URL, точный target, размер, SHA-256, формат и loader. Если любое поле не подтверждено, соответствующий bundle остаётся недоступным с объяснением; не добавлять URL или checksum догадкой.
- Загрузка начинается только после нажатия кнопки. Не скачивать при открытии страницы, смене workflow/route или readiness check; mock-режим не вызывает download API. Общие проверки диска, блокировки параллельной загрузки и безопасного удаления остаются в силе.
- Readiness запуска остаётся источником истины: кнопка запуска включается только после того, как ComfyUI видит точные имена моделей и проходит существующие node/schema/queue/license проверки. Никакая загрузка не запускает inference и не снимает лицензионные блокировки.
- Не менять остальные страницы и их bundles.

## Критерии приёмки

- [x] Context Loop показывает bundle, соответствующий выбранному workflow; H3 Regenerate — bundle выбранного маршрута.
- [x] Bundle содержит все и только нужные модели workflow; существующий `h3_base` не маскирует отсутствующие `*_pruned_*` зависимости.
- [x] Каждый загружаемый asset имеет проверенный source/revision, target, размер и SHA-256; неподтверждённые assets не скачиваются.
- [x] Переключение вкладок, workflow и маршрутов, открытие страницы и readiness check не запускают загрузку; только явный click вызывает текущий download API.
- [x] UI показывает размер/свободное место, статусы и прогресс; существующие cancel/retry/checksum safeguards сохраняются.
- [x] Mocked tests проверяют точный bundle routing и отсутствие сети/download при загрузке страницы или переключении; backend tests проверяют manifest и модельные зависимости.
- [x] Frontend unit/E2E, backend tests, typecheck, lint, production build и `git diff --check` проходят.
- [x] При реализации не скачивались веса и не запускались ComfyUI/GPU workflows; live deploy не выполнялся.
