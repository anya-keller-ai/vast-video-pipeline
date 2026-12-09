# Исправление обязательных temporal-полей в Open-H3 Regenerate

## Проблема
ComfyUI возвращает `prompt_outputs_failed_validation`: `VAEDecodeTiled` требует `temporal_size` и `temporal_overlap`, а графы Open-H3 передают только `tile_size` и `overlap`. Это затрагивает динамически собранные графы и поставляемые workflow-файлы.

## Объём
- В `web/backend/features/open_h3/open_h3.py` передавать для каждого используемого `VAEDecodeTiled` явные `temporal_size=64` и `temporal_overlap=8` вместе с уже заданными `tile_size=512` и `overlap=64`.
- В readiness-проверках `web/backend/features/open_h3/open_h3.py` и `web/backend/features/open_h3/testing.py` считать все четыре поля обязательными.
- Обновить статические workflow `regenerate-2k-ic.json`, `regenerate-4k-direct-ic.json` и `upscale-2k-to-4k.json`: добавить входные sockets `temporal_size` и `temporal_overlap`, а в `widgets_values` задать `[512, 64, 64, 8]`.
- Добавить/обновить unit-тесты на наличие temporal-полей в графах и на обнаружение отсутствующего поля readiness-проверкой.

Значения 64 и 8 соответствуют defaults в сохранённой схеме ComfyUI для `VAEDecodeTiled` (`web/backend/features/open_h3/fixtures/comfyui_8c0b9b2e_dynamic_nodes.json`). Граф `nvidia_regenerate_2k` не менять: он не содержит этот узел.

## Ограничения
- Только Open-H3 workflow и соответствующие проверки; не менять модель, VAE, tile size/overlap, интерфейс, другие маршруты или Tela.
- Не запускать GPU-инференс и не выполнять удалённые изменения для этого исправления.

## Проверки и критерии успеха
- Тесты `web.backend.features.open_h3.test_open_h3` и связанных Open-H3 readiness-тестов проходят.
- В сформированных prompt-графах все `VAEDecodeTiled` содержат `tile_size`, `overlap`, `temporal_size`, `temporal_overlap`.
- Readiness сообщает проблему, если любое из четырёх обязательных полей отсутствует в схеме узла.
- Все три JSON workflow валидны и содержат temporal-значения 64/8.
- Ruff для изменённых Python-файлов и `git diff --check` проходят.
