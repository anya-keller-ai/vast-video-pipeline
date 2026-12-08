# Вендоринг ComfyUI-MultiGPU с правкой

## Проблема

`ComfyUI-MultiGPU` (`pollockjj`, коммит `b51c99a525`) в `distorch_2.py` импортирует `lowvram_available` из
`comfy.model_management`. В закреплённой ComfyUI `8c0b9b2e` этой функции нет. Из-за этого падают все запуски с
DisTorch: текстовый энкодер и UNET в Pika, FaceRefine и Viggle на ComfyUI.

Upstream репозиторий архивируется (объявление от 2026-09-20), обновления от автора не будет.

## Решение

1. Скопировать пакет `ComfyUI-MultiGPU` @ `b51c99a525` в монорепо: `comfy_nodes/multigpu/`, с файлом `LICENSE` автора
   (лицензия проверяется при копировании).
2. Правка: импорт `lowvram_available` заменить на безопасный вариант (через `getattr` с запасным значением, поведение
   без него — как в текущей ComfyUI). Все остальные правки не делаем.
3. Dockerfile: вместо `clone_at` — `COPY comfy_nodes/multigpu /opt/ComfyUI/custom_nodes/ComfyUI-MultiGPU`.
   Удалить `ARG MULTIGPU_COMMIT` и клонирование.
4. `config/components.lock.json`: запись `multigpu` с `vendored_at` и исходным коммитом для воспроизводимости.
5. Проверка: `ruff` исключает вендорный пакет (как Viggle); тест, что модуль импортируется без `lowvram_available`.
6. Новая проверка на сборке: запуск узла DisTorch (не только наличие класса) в интеграционном тесте на инстансе.

## Чего этот план не решает

- Остальные кастомные узлы (KJNodes, VideoHelperSuite, WAS, Open-H3, Impact Pack, FaceRefine, H3 latent upscaler,
  MultiRef) по-прежнему клонируются из GitHub при сборке. Если нужно «не зависеть от репозиториев» вообще, это
  отдельный объём: вендорить все пакеты. Решение по этому — после MultiGPU.
- ComfyUI `8c0b9b2e` клонируется из GitHub; её тоже можно вендорить, но это тяжёлая копия (~500 МБ кода).

## Не проверено без GPU

- Работа DisTorch после правки: распределение слоёв по GPU и CPU.
- Совпадение результатов с исходным MultiGPU на тех сценариях, где он работал.

## Критерии приёмки

- [ ] `comfy_nodes/multigpu` в репозитории, Dockerfile не клонирует MultiGPU.
- [ ] Импорт `distorch_2` не падает на ComfyUI `8c0b9b2e`.
- [ ] Образ собирается на GitHub и публикуется в Docker Hub.
- [ ] На инстансе Pika в ComfyUI доходит до сэмплинга (проверка на GPU).
