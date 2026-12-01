# Активация снятия лимита опорных кадров

## Контекст
Локальный и staged-релиз уже допускают опорные кадры по числу кадров клипа. Live `current` всё ещё указывает на старый релиз с лимитом 4. Его legacy manifest не учитывает фактические runtime-артефакты: `web/.env` — ссылка на `/workspace/video-creation/shared/workbench.env`, Python-кэш и `deploy-state.json`.

## Цель
Безопасно активировать релиз со снятым лимитом и перезапустить только отслеживаемый backend, сохранив runtime-конфигурацию. При занятой или неизвестной ComfyUI queue ничего не переключать и не перезапускать.

## Что изменится
1. `scripts/deploy_workbench_remote.py` — legacy-проверка допускает только подтверждённую shared-env ссылку и Python `.pyc`-кэш; каждый файл из manifest по-прежнему проверяется по размеру/SHA-256. `deploy-state.json` проверяется, если входит в legacy manifest. Для `current` принимается только точный старый ID `YYYYMMDDTHHMMSS-workbench` наряду с новым hashed-форматом.
2. `scripts/test_deploy_workbench.py` — регрессии для этих legacy runtime-артефактов и отказа для небезопасной ссылки/неучтённых файлов.
3. `web/README.md` — заменить устаревшее описание лимита 4 на лимит по числу кадров клипа.
4. Пересобрать и stage-нуть релиз, затем активировать его при подтверждённой пустой очереди. Перед перезапуском backend повторно проверить очередь; перезапустить только отслеживаемый backend job, загрузив конфигурацию из shared env. ComfyUI не перезапускать.

## Критерии приёмки
- [x] Legacy manifest проверяет каждый объявленный файл и принимает только ожидаемые runtime-артефакты; точный legacy ID `20261128T130834-workbench` поддержан.
- [x] Отказ для небезопасного `.env` symlink, изменённых файлов и произвольных незаявленных файлов подтверждён регрессиями.
- [x] Deploy regression tests: 19 passed; frontend Vitest: 33 passed; lint, typecheck, build и targeted five-frame E2E прошли.
- [x] Перед активацией и отдельно перед backend restart очередь подтверждённо была `0/0`; activation helper повторно проверил её под lock.
- [x] Live UI принял 5 кадров (`5 / 124`); backend health сообщает `realConnection=true`.
- [x] Генерации, ComfyUI, модели и GPU inference не запускались/не перезапускались; commit не сделан.

## Результат
Активирован `20261130T180358Z-e535c3c1b277`; backend PID `340637` работает из этого release с shared runtime env. Последняя read-only проверка queue после restart обнаружила `1 running / 0 pending`; задача не исследовалась и не прерывалась. Никакие дальнейшие restart/deploy действия при этой очереди не выполнялись.
