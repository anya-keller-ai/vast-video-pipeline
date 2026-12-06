# LoRA «Реализм лиц» для Pika

## Контекст

`fal/MiniMax-H3-Realism-People-LoRA` @ `039cc8579d7aa357a882d7f4111b25da4f72dccc` — LoRA для MiniMax H3, обученная на
реалистичных людях (лица, кожа, мимика). Файл `h3-realism-people-t2v-i2v-r2v.safetensors`: 131 229 656 байт,
SHA-256 `acc529601d2da117fb81179e76c56e488a3beab1171659d305f04fa3655b787e`, rank 32. Работает для t2v, i2v и r2v,
грузится обычным `LoraLoaderModelOnly`. Триггер-слово `r34l1sm` в начале промта; сила 1.0 по замыслу автора,
0.6–0.8 — мягче. Лицензия — MiniMax H3 Community License.

## Решения Ани

- Только вкладка Pika.
- Сила — три кнопки: 0.6 / 0.8 / 1.0; по умолчанию LoRA выключена.
- Триггер `r34l1sm` подставляется в начало промта автоматически, когда LoRA включена.
- Файл входит в оба комплекта Pika (`pika_h3_flex_ref2va`, `pika_h3_flex_ref2va_pruned`).

## Что изменится

1. `config/models.lock.json`: ассет `h3_realism_people_lora` (`target: loras/h3-realism-people-t2v-i2v-r2v.safetensors`,
   `required: false`) в обоих комплектах Pika.
2. `features/pika`:
   - `PIKA_REALISM_STRENGTHS = (0.6, 0.8, 1.0)`, `PIKA_REALISM_TRIGGER = "r34l1sm"`;
   - `build_pika_ref2va_prompt(..., realism_strength: float | None = None)`: при значении добавляет узел
     `LoraLoaderModelOnly` после LoRA Pika и подключает к нему сэмплер (и guider режима «Черновик → полный размер»);
     промт начинается с `r34l1sm, `, если он уже не начинается с триггера; неизвестная сила — ошибка.
3. `features/jobs` и `features/api`: поле `realismStrength` в `mode=pika` — `null` (по умолчанию) или 0.6/0.8/1.0,
   иначе 400.
4. Фронтенд Pika: в шаге «Параметры» выбор «Реализм лиц»: «Выкл» / «Мягко 0.6» / «Средне 0.8» / «Полностью 1.0»,
   подсказка про автоматический триггер; поле в запросе.
5. Тесты: граф (узел, связи, триггер, без LoRA — граф как раньше), API, манифест, e2e; README.

## Критерии приёмки

- [ ] Без выбора граф и промт Pika не меняются.
- [ ] С выбором граф содержит вторую LoRA с нужной силой, промт начинается с `r34l1sm`.
- [ ] Все проверки backend и фронтенда проходят; чистая сборка из индекса проходит.
- [ ] Не проверено на GPU: совместное действие с LoRA Pika и работа на int8/pruned модели.
