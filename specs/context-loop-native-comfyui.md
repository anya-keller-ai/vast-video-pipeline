# Context Loop в ComfyUI и удаление старых H3-вкладок

## Контекст

Текущая вкладка «Дорисовка по маске» основана на Fun ControlNet: она генерирует весь ролик, а область вне маски затем вклеивает из оригинала. Аня решила удалить этот режим. Вместо него выбран полный MiniMax H3 Context Loop из upstream-проекта — с многосценовым Plan/Review/Checkpoint/Resume/Assemble и настоящим masked target latent.

Аня также решила убрать из web-workbench вкладки MiniMax H3 и MiniMax H3 Turbo, оставив Pika H3 Flex. Upstream Context Loop использует штатный H3 sampler и собственные ComfyUI Plan/Review-ноды; Pika H3 Flex остаётся отдельным workflow. Совместимость Context Loop с Pika LCM не заявляется.

## Цель

Убрать старую Fun ControlNet-интеграцию и обычные H3/H3 Turbo вкладки web-workbench, сохранив Pika H3 Flex и остальные вкладки. Добавить в ComfyUI полноценный upstream Context Loop и masked-edit workflows, управляемые штатным интерфейсом ComfyUI.

## Что изменится

1. `web/src/App.tsx` и frontend tests — убрать H3/H3 Turbo и старую масочную вкладку из web UI; оставить Pika, SeedVR2, апскейлеры и интерполяцию. Pika станет исходной H3-вкладкой. Shared H3 conditioning/guides, нужные Pika, сохранить.
2. `web/backend/server.py`, `jobs.py`, `media.py`, `h3_inpaint.py`, `real-connection.ts` и связанные tests — удалить старую Fun ControlNet `inpaint` API/job/graph и только принадлежащую ей подготовку маски. Обычный H3 `generation` API не менять: запрос удаляет вкладки, а не контракт этого endpoint; shared builder и API, используемые Pika, сохранить.
3. `config/models.lock.json` и model-config tests — удалить только старые Fun ControlNet bundle и pruned/Fun ControlNet assets. Сохранить `h3_base`, `h3_turbo`, общую базовую H3-модель и VAEs: они остаются lock-listed API/model dependencies и нужны Pika/Context Loop. Никакие уже скачанные файлы на сервере не удалять.
4. `config/custom-nodes.lock.json` и `Dockerfile` — закрепить `ethanfel/ComfyUI-MiniMaxH3-Context-Loop` на `43afeffcc570beb5f7382593e79e4b211c7e02f6` и его обязательный `seitanism/ComfyUI-H3-Motion-Context-MultiRef` на `361624fb406b63eb6694442eac6c895fc1533a70`; зафиксировать лицензии GPL-3.0 и необходимые node IDs. Не копировать реализацию узлов в код web-workbench.
5. `workflows/context-loop/` — добавить официальные masked-video-inpaint и Ref2V masked-inpaint workflow JSON из закреплённой версии с upstream attribution/license; полноценные Plan/Studio/Review/Checkpoint/Resume/Assemble и остальные примеры предоставляет установленный upstream pack.
6. `README.md`, `web/README.md`, `CONTEXT.md` и notice/документация — описать разделение интерфейсов: Context Loop открывается в ComfyUI; Pika H3 Flex и остальные инструменты остаются в web-workbench.

## Детали реализации

- Context Loop работает через нативный ComfyUI UI и его Plan/Review-ноды; отдельный web UI для многосценового плана в этой задаче не создаётся.
- Masked workflow использует исходный AV latent как sampler target, H3-совместимую exact-маску (белое — генерировать, чёрное — сохранять) и штатную логику сохранения/сшивки цепочки из upstream workflow. Аудио сохраняется согласно политике примера.
- Обычные H3/H3 Turbo вкладки исчезают из web-workbench, но H3 base assets, необходимые Context Loop и Pika, остаются. Pika не переводится на Context Loop sampler и остаётся отдельным режимом; текущий `execution_enabled` Pika (в manifest сейчас `true`) не меняется. Никаких утверждений о качестве без отдельного GPU smoke-test.
- Закреплённый в `Dockerfile` ComfyUI commit `5ba116a40f1944f64e2e4a8ace826656e6293bf4` уже содержит ComfyUI PR #15375 (native H3 token masks) и #15439 (native Add Guide). Его не обновлять без необходимости.
- Upstream node code устанавливается только при сборке ComfyUI image/отдельной операторской установке. Эта реализация не меняет живой ComfyUI, не перезапускает backend/ComfyUI, не удаляет серверные модели и не запускает GPU inference. Live установка/activation — отдельный шаг после разрешения Ани и новой проверки queue `0/0`.

## Критерии приёмки

- [x] В web-workbench нет вкладок MiniMax H3, MiniMax H3 Turbo и старой «Дорисовки по маске»; Pika и все не-H3 инструменты остаются.
- [x] Старый API mode `inpaint`, Fun ControlNet graph, mask preprocessing и bundle/assets удалены; запрос старого режима отвергается.
- [x] Pika graph/API и его общие H3 conditioning/guides проходят backend/frontend regressions.
- [x] Оба upstream custom-node pack закреплены по commit/license; Dockerfile сохраняет Torch constraints; node IDs Context Loop перечислены в lock.
- [x] В репозитории доступны официальные masked-video-inpaint и Ref2V masked-inpaint workflow JSON с source attribution; SHA-256 и node IDs проверяются тестом.
- [x] Frontend tests (33), lint, typecheck, build, E2E (16); backend tests (145), Ruff и targeted basedpyright (0 errors/warnings) проходят; `git diff --check` чист.
- [x] GPU smoke-test не запускался, качество результата не заявляется.
- [ ] Live deploy/activation не выполнялся. Перед отдельной активацией повторно проверить очередь; при busy/unknown ничего не активировать и не перезапускать.
