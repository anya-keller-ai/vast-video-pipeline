# Docker-образ: только pruned H3 и H3-VAE-MT

## Контекст

Аня подтвердила, что все комплекты должны использовать только pruned-веса H3 и что H3-VAE-MT нужен. Текущий `config/models.lock.json` этому противоречит: он всё ещё содержит unpruned checkpoint `h3_diffusion_ref2v_int8` и четыре комплекта с его ссылками. Pika также показывает выбор full/pruned. В текущем опубликованном образе нет H3-VAE-MT.

Веса моделей остаются runtime-загрузками через модельные комплекты; скачивать или встраивать веса в Docker-образ не нужно.

## Цель

Перевести модельные комплекты и маршруты на pruned-only, добавить H3-VAE-MT для декодирования видео в ComfyUI и опубликовать новый Docker-образ без включения весов в слои образа.

## Что изменится

1. `config/models.lock.json` — удалить unpruned asset и комплекты Pika full; перевести оставшиеся ссылки на pruned diffusion checkpoint; заменить ComfyUI video VAE источником H3-VAE-MT с закреплёнными revision, размером и SHA-256.
2. `config/custom-nodes.lock.json` — удалить ссылки custom-node packs на удалённые full-комплекты.
3. `web/backend/features/h3`, `pika`, `tela`, `jobs`, `api` и `platform/model_registry` — использовать pruned checkpoint во всех графах, убрать выбор full из Pika, обновить проверки комплектов и тесты.
4. `web/src/features/pika` и `web/e2e` — убрать выбор full/pruned; отправлять только pruned-вариант и проверять соответствующий комплект.
5. `workflows/open-h3/regenerate-2k-ic.json` и `workflows/open-h3/regenerate-4k-direct-ic.json` — заменить имя unpruned checkpoint на pruned.
6. `README.md` и `web/README.md` — описать pruned-only и H3-VAE-MT.
7. Не изменять Dockerfile для загрузки весов. Публикация нового образа выполняется после тестов и успешного GitHub quality/build.

## Детали реализации

- Все использования asset ID `h3_diffusion_ref2v_int8` заменить на `h3_diffusion_ref2va_pruned_int8`; удалить сам unpruned asset из реестра.
- В Pika оставить модельный вариант `pruned`, сделать его значением по умолчанию. Фронтенд не показывает выбора модели; API отклоняет запросы с `modelVariant: full`.
- H3-VAE-MT использовать только для ComfyUI **видео-VAE**. Закрепить официальный Comfy checkpoint `lovartai/H3-VAE-MT` на revision `16183521bfa3ced20b24c0e3ded1e0e458dd9f26`, SHA-256 `025977a74aef117795f030388b0cafd07e7dd1356d39310d6f17c803c17184ce`, размер 5,207,808,528 байт. Сохранить ожидаемое ComfyUI target-имя `minimax_h3_video_vae_fp16.safetensors`, чтобы не переписывать другие pinned workflow JSON.
- Оставить исходный аудио-VAE: официальный model card сообщает худшие метрики аудио на первом раунде. Не добавлять H3-MT audio checkpoint без отдельного решения.
- Не подменять Tela INT8 VAE на H3-VAE-MT: доступный официальный Comfy checkpoint не подтверждает совместимость с Tela-квантованием. Сохранить текущий Tela VAE decode setting `vae-video-dec=int8:bf16`.
- Модели скачиваются через runtime model bundles; ни Dockerfile, ни CI build не скачивают веса.
- GPU inference не запускать. Визуальный эффект H3-VAE-MT и качество pruned Pika остаются непроверенными.

## Критерии приёмки

- [x] В реестре и комплектах нет ссылок на `h3_diffusion_ref2v_int8`; H3 Base, Open-H3 IC, Pika ComfyUI и Tela используют pruned checkpoint.
- [x] Pika UI предлагает только pruned; API по умолчанию использует pruned и отклоняет `modelVariant: full`.
- [x] ComfyUI video VAE runtime-asset закреплён на указанном H3-VAE-MT revision, точном размере и SHA-256; аудио-VAE и Tela INT8 VAE не изменены.
- [ ] Все соответствующие backend/frontend tests, линтеры, typecheck, frontend build и `git diff --check` проходят.
- [ ] GitHub quality/build workflow проходит; Docker Hub image с новым commit опубликован с проверенным digest.
- [x] В Docker-образ не включены model weights; GPU inference не выполнялся.

## Результаты локальной проверки

- Backend unittest: 181/181; frontend unit: 44/44; E2E: 19/19; root pytest: 14/14.
- Ruff, frontend lint/typecheck/build, JSON validation и `git diff --check` прошли. Basedpyright на изменённых backend-файлах: 0 ошибок; предупреждения остаются.
- Полный `basedpyright web/backend` всё ещё завершается с 3 ранее существовавшими ошибками в `web/backend/features/open_h3/testing.py:157,179`; исправление фикстуры `test_route_bundles.py` сняло отдельную ошибку. На изменённых backend-файлах basedpyright показывает 0 ошибок.
- GitHub build и публикация Docker Hub не выполнялись: правки остаются локальными; коммит не создавался. GPU inference не запускался.
