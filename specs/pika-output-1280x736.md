# Выход Pika 1280×736

## Контекст

Стандартный выход Pika H3 Flex сейчас 1344×768 (`config/presets.json`, `h3.production`). Этот же размер
использует режим «Черновик → полный размер» (refine) через `H3_DEFAULT_RESOLUTION = "standard"`. Черновик уже
832×480 (сделано). Аня решила: выход Pika — 1280×736.

## Что изменится

1. `config/presets.json`: `h3.production` 1344×768 → 1280×736 (кратно 32). `h3.hero_base` не трогаем.
2. Backend-тесты: `features/pika/test_pika.py` (граф refine, узел 65), `features/h3/test_workflow.py` (production).
3. Фронтенд: `PikaTool.tsx` (подписи «Стандарт», «1344×768» в описании refine), e2e `workbench.spec.ts`
   и `real-workbench.spec.ts`, если там захардкожен размер.
4. Tela: `--size` берётся из того же пресета, отдельного кода не требует; тест `test_tela.py` обновить.
5. README `web/README.md` и `README.md`: упоминания 1344×768 у Pika.

Viggle Remake (1344×768 на Tela) и `hero_base` не меняются.

## Критерии приёмки

- [ ] Pika standard и refine выводят 1280×736 (граф и подписи в интерфейсе).
- [ ] `hero_base` остаётся 1344×768.
- [ ] Backend, frontend, e2e, ruff, pyright (без новых ошибок) проходят.
- [ ] Не проверено на GPU.
