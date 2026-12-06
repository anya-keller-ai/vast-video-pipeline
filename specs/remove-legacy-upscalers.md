# Удаление SeedVR2, FlashVSR+, RealESRGAN и старого CLI-конвейера

## Контекст

В «Улучшении видео» сейчас пять старых апскейлеров: SeedVR2, FlashVSR+ Turbo, FlashVSR+ Base,
RealESRGAN x2plus и RealESRGAN AnimeVideo-v3. Аня решила оставить из апскейлеров только RelayVSR ×2/×4
и H3 Regenerate, а остальные удалить полностью (вариант «б»). Старый CLI-конвейер
«H3 → FlowDenoise → V-BM3D → SeedVR2» тоже удаляется целиком.

## Цель

Убрать пять инструментов из интерфейса, backend, манифестов моделей и Docker-образа. Остальные вкладки
(Pika H3 Flex, RelayVSR, Повышение FPS, Context Loop, H3 Regenerate) не меняются.

## Что удаляется

1. **Интерфейс** `web/src/features/upscale`: инструменты SeedVR2, FlashVSR+ Turbo/Base, RealESRGAN x2plus/AnimeVideo-v3,
   их типы запросов и подписи; навигация, unit- и e2e-тесты.
2. **Backend:**
   - модули `features/seedvr2`, `features/flashvsr`, `features/upscale_model` с тестами;
   - режимы `upscale`/`flashvsr`/`upscale_model` в `features/jobs` и `features/api` (запрос к ним даёт 400 `Unknown job mode.`);
   - ссылки в тестах реестра, jobs, API и слоёв.
3. **Манифесты:**
   - `config/models.lock.json`: ассеты `seedvr2_*`, `flashvsr_plus_*`, `realesrgan_*` и комплекты `seedvr2_upscale`,
     `flashvsr_plus_turbo`, `flashvsr_plus_base`, `realesrgan_x2plus`, `realesrgan_animevideo_v3`;
   - `config/custom-nodes.lock.json`: запись `flashvsr_plus`;
   - `config/components.lock.json`: запись `seedvr2`;
   - `config/presets.json`: блок `seedvr2`.
4. **Docker-образ:** `ARG SEEDVR2_COMMIT`, `ARG FLASHVSR_PLUS_COMMIT`, клонирование обоих custom nodes и установка
   их `requirements.txt` (включая шаг с закреплением torch для FlashVSR+).
5. **Старый CLI-конвейер «H3 → FlowDenoise → V-BM3D → SeedVR2»** удаляется целиком:
   - `postprocess/` (`vbm3d_pipeline.py`, `h3_staged_latent.py`) и тесты `tests/test_vbm3d_pipeline.py`,
     `tests/test_h3_staged_latent.py`;
   - workflow `01-text-to-video-24gb.json`, `02-text-to-video-1344-q4-tiled.json`,
     `02-text-to-video-1344-q4-8step-staged.json`, `03-h3-staged-video-audio-decode.json`,
     `flowdenoise-raft-example.json`, `seedvr2-sharp-video-example.json` и тест реестра на них;
   - в Dockerfile: `ARG FLOW_DENOISE_COMMIT` и клонирование ComfyUI-FlowDenoise, пакеты `vapoursynth`,
     `vapoursynth-bm3d`, `vapoursynth-bestsource`, `COPY postprocess` и узел `h3_staged_latent.py`;
   - запись `flowdenoise` в `config/components.lock.json`, связанные блоки `config/presets.json`;
   - шаги CI для `postprocess` и удалённых workflow в `.github/workflows/build.yml`; FlowDenoise и SeedVR2 в
     `scripts/doctor.sh` и `scripts/prepare-models.sh`; `postprocess` в списке деплоя `scripts/deploy_workbench.py`;
   - описание конвейера в `README.md` и `vast/template.md`.
   Остаются: узлы `workbench_h3` и `workbench_interpolate` (их использует мастерская) и комплект `h3_base`
   (Context Loop отмечает его как используемый).
6. **Документация:** `web/README.md` (разделы SeedVR2, FlashVSR+, RealESRGAN, число вкладок), корневой `README.md`.

## Что не трогаем

- Старые спецификации в `specs/`, `vast-video-pipeline.md` и артефакты в `outputs/` — это история.
- Модели, уже скачанные на инстансы: новый образ их не видит и не удаляет.

## Критерии приёмки

- [ ] В навигации «Улучшение видео» только RelayVSR и Повышение FPS; «Перерисовка H3» — Context Loop и H3 Regenerate.
- [ ] `grep -ri "seedvr\|flashvsr\|realesrgan\|flowdenoise\|vbm3d\|vapoursynth\|postprocess"` вне `specs/`,
      `outputs/`, `vast-video-pipeline.md` и `CONTEXT.md` ничего не находит.
- [ ] Backend: тесты, Ruff, pyright (не больше 4 старых ошибок), тест слоёв проходят.
- [ ] Фронтенд: typecheck, ESLint, vitest, build, e2e проходят.
- [ ] Чистая сборка из индекса git проходит; сборка образа на GitHub проходит.
