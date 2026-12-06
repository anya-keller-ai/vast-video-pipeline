# Удаление H3 Turbo, узлы WAS для Pika и узлы H3 Regenerate

## Контекст

После удаления старого CLI-конвейера (`7cc87ce`) в образе остались узлы H3 Turbo и в манифесте — Turbo LoRA,
которые ничем в мастерской не используются. При этом в образе не хватает узлов для двух работающих в интерфейсе
сценариев: Pika «Черновик → полный размер» и вкладки H3 Regenerate. Аня решила: Turbo убрать, недостающие узлы добавить.

## 1. Удаление H3 Turbo

- `Dockerfile`: `ARG H3_TURBO_COMMIT` и клонирование `Larryvrh/ComfyUI-MiniMax-H3-Turbo`.
- `config/components.lock.json`: запись `h3_turbo`.
- `config/models.lock.json`: ассет `h3_ref2v_turbo` (ни в одном комплекте не используется).
- `config/presets.json`: поле `turbo_lora` у H3-пресетов; в `features/h3/workflow.py` — проверка этого поля.
- `scripts/doctor.sh`: `ComfyUI-MiniMax-H3-Turbo` в списке узлов; упоминания Turbo в README.

## 2. WAS Node Suite для Pika «Черновик → полный размер»

- `WASasquatch/was-node-suite-comfyui` @ `44aec45c569849f6cb0415e143ecbdc4a19b16ec` (MIT) уже записан в
  `config/custom-nodes.lock.json`, но не ставится в образ. Проверено в исходниках этого коммита: узлы
  `WASH3HiresLatent` (`nodes/latent/h3_hires_latent.py`) и `WASPikaH3FlexSampling` есть; обязательных
  зависимостей нет (`requirements.txt` пустой), пакеты сам не ставит — только печатает подсказку `pip install`.
- `Dockerfile`: `ARG WAS_NODE_SUITE_COMMIT` и клонирование в `custom_nodes/was-node-suite-comfyui`;
  `config/components.lock.json`: запись `was_node_suite`.

## 3. Узлы H3 Regenerate

Пины уже выбраны в `specs/open-h3-regenerate-2k-ic-evaluation.md`:

- `rdh9616/ComfyUI-Open-H3-Regenerate` @ `46ff77854417ed6d6f99d10ee4430faa7e9e72bf` (Apache-2.0) —
  `OpenH3Regen*` для маршрута NVIDIA Regenerate 2K. Зависимости `av`, `safetensors` уже есть в ComfyUI.
  В пакете есть узел `OpenH3VideoToPrompt` с HTTP-запросом к LLM-серверу; мастерская его не использует.
- `slmonker/ComfyUI-OpenH3Regenerate2KIC` @ `a85bd9664a752637c5ec88bf4b1930b4688fc251` (Apache-2.0) —
  `OpenH3IC*` для маршрутов Open-H3 IC 2K/4K. Своих зависимостей нет.
- Проверено в исходниках: автоскачивания моделей и установки пакетов нет.
- `Dockerfile`: два `ARG` и клонирование; `config/custom-nodes.lock.json` и `config/components.lock.json`: записи
  с `provides` и `required_by`; `scripts/doctor.sh`: проверка наличия.

## Вопрос: блокировка по лицензиям

Сейчас у **всех четырёх** маршрутов H3 Regenerate есть `license_issues`, и backend всегда блокирует запуск. Даже
с узлами вкладка ничего не запустит, пока блокировка стоит. Варианты:

- **а)** Оставить блокировку: узлы будут в образе, запуск — после подтверждения лицензий.
- **б)** Снять блокировку: предупреждения о лицензиях остаются видны в интерфейсе, но запуск не запрещают.

**Решение Ани: б.** `license_issues` больше не влияют на `ready`; backend и интерфейс показывают их как
предупреждение. Недостающие узлы, модели и несовместимые схемы по-прежнему блокируют запуск.

## Критерии приёмки

- [ ] В образе нет H3 Turbo; в манифестах нет `h3_turbo`, `h3_ref2v_turbo`, `turbo_lora`.
- [ ] Маршрут H3 Regenerate с узлами, моделями и совместимой схемой готов к запуску; предупреждение о лицензиях видно.
- [ ] В образе есть WAS Node Suite, Open-H3 Regenerate и Open-H3 IC на закреплённых коммитах.
- [ ] Backend, фронтенд, e2e, CI-проверки и чистая сборка из индекса проходят; сборка образа на GitHub проходит.
- [ ] Не проверено без GPU: что узлы загружаются в ComfyUI 8c0b9b2e без ошибок импорта — проверяется на инстансе.
