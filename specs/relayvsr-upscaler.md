# RelayVSR ×2/×4 и обновление ComfyUI

## Контекст

RelayVSR — быстрый апскейлер видео: большая Wan-модель рисует опорные кадры (каждый 15-й), лёгкий Flash-декодер
переносит детали на все кадры. Есть ×2 (LightX2V, дообучен под видео MiniMax-H3) и ×4 (оригинал авторов).
Нативная поддержка (`RelayVSRConditioning`, `VSRDecode`) появилась в ComfyUI коммитом `2f8943324e` (2026-11-05).
Закреплённая в образе версия ComfyUI `5ba116a` старше и этих узлов не знает. Аня выбрала путь 1: обновить ComfyUI
и использовать нативные узлы с перепаковкой весов Comfy-Org.

## Цель

Добавить в мастерскую инструмент «RelayVSR» с выбором ×2/×4 на нативных узлах ComfyUI и обновить ComfyUI в образе.

## Что изменится

1. `config/components.lock.json`, `Dockerfile` — ComfyUI `5ba116a40f1944f64e2e4a8ace826656e6293bf4` →
   `8c0b9b2e2c908dc4c708eae46b65b08ee90a9d6a` (master на 2026-12-05). Требования ComfyUI ставятся из его
   `requirements.txt` (изменились версии frontend, templates, comfy-kitchen 0.2.42, comfy-aimdo 0.6.0, av>=17.1.0,
   убран torchaudio). Torch базового образа (2.7.1, CUDA 12.8) не меняется.
2. `config/models.lock.json` — 4 файла из HF `Comfy-Org/RelayVSR` @ `202c35eb0a5bb64b7017d5a09ea9acea87b7a081`
   (Apache-2.0) и два комплекта:
   - `relayvsr_x2`: `diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors` (5 163 295 248 Б,
     `240e75e0…c7b3c`) + `vae/relayvsr_flash_vae_x2_fp32.safetensors` (127 759 464 Б, `b5bb0339…2e21c`);
   - `relayvsr_x4`: `diffusion_models/relayvsr_x4_int8_convrot.safetensors` (5 164 179 952 Б, `21303b3c…2a2e`) +
     `vae/relayvsr_flash_vae_x4_fp32.safetensors` (127 759 784 Б, `7b8b8c99…f714`).
   Полные SHA-256 берутся из API Hugging Face при правке манифеста.
3. `config/custom-nodes.lock.json` — `RelayVSRConditioning` встроенный (`comfy_extras/nodes_wan.py`); комплекты
   требуют классы `LoadVideo`, `GetVideoComponents`, `UNETLoader`, `VAELoader`, `RelayVSRConditioning`,
   `KSampler` и `WorkbenchRelayVSRStream` (проверка через `/object_info` перед запуском).
4. Backend, новый модуль `features/relayvsr`:
   - `build_relayvsr_prompt(job_id, video_filename, scale, seed)` — граф строит опорные кадры штатными
     `LoadVideo` → `GetVideoComponents` → `UNETLoader` (weight_dtype `default`) + `VAELoader` →
     `RelayVSRConditioning` → `KSampler` (positive = negative = выход conditioning, steps 1, cfg 1,
     `euler`, `simple`, denoise 1), затем `WorkbenchRelayVSRStream` декодирует RelayFlash по кадру,
     пишет MP4 H.264 по мере готовности и подхватывает аудио/FPS исходного файла;
   - `relayvsr_bundle_id(scale)` → `relayvsr_x2` / `relayvsr_x4`.
   `features/jobs`: режим `relayvsr` (`start_relayvsr(video_id, scale)`), проверка комплекта и узлов как у FlashVSR.
   `features/api`: `POST /api/jobs` с `mode=relayvsr`, `videoId`, `scale ∈ {2, 4}`.
5. Frontend, модуль `features/upscale`: инструмент «RelayVSR» в группе «Улучшение видео» с выбором ×2/×4.
   Карточка «Модели» показывает комплект выбранного масштаба. Описание: «Быстрое увеличение ×2 или ×4,
   подавляет мерцание видео из генераторов; FPS и звук сохраняются».
6. Тесты: сборка графа (узлы, связи, выбор файлов по масштабу), валидация API, манифест (15 комплектов),
   e2e для нового инструмента в демо и реальном режиме (запрос `mode=relayvsr`).
7. `web/README.md` — раздел RelayVSR.

## Детали и риски

- Следующая спецификация `specs/relayvsr-streaming-output.md` заменяет цепочку `VSRDecode → CreateVideo → SaveVideo`
  на `WorkbenchRelayVSRStream`: полный decoded output tensor не создаётся. Исходный IMAGE batch и латенты
  всё ещё поступают целиком от штатных ComfyUI узлов. Реальный GPU smoke-test остаётся необходим для оценки
  RAM, FPS, длительности, аудио и качества.
- Обновление ComfyUI затрагивает все режимы и закреплённые узлы (MultiGPU, KJNodes, H3 Turbo, Context Loop,
  FlashVSR+, SeedVR2, WAS, Latent Upscaler). Локально это не проверить: после публикации нужен прогон на GPU.
  Прежний образ `sha-a921be0` остаётся в Docker Hub как запасной.

## Критерии приёмки

- [ ] Образ собирается в CI с новой ComfyUI; проверка импорта backend проходит.
- [ ] В мастерской есть «RelayVSR» с ×2/×4; загрузка моделей — только по кнопке, для нужного масштаба.
- [ ] Backend: unit-тесты, Ruff, basedpyright без новых ошибок; фронтенд: typecheck, ESLint, vitest, build, e2e.
- [ ] Тест слоёв проходит (новый модуль `features/relayvsr` и через публичные API).
- [ ] На свежем инстансе (после согласия Ани на GPU-прогон): RelayVSR ×2 даёт видео ровно 2W×2H с тем же FPS
      и звуком; ×4 — 4W×4H; остальные режимы стартуют без ошибок схемы узлов.
