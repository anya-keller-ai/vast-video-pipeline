# Мастерская внутри Docker-образа с автозапуском

## Статус

Реализация начата 2026-12-04 по указанию Ани. Без коммита и публикации до её подтверждения.

## Цель

После аренды инстанса из образа достаточно выполнить на Mac команду туннеля:

```sh
ssh -p <port> root@<host> -L 8080:localhost:8080
```

и открыть `http://localhost:8080`: там уже работает последняя версия мастерской из того же коммита, что и образ. Отдельный ZIP-деплой и ручной запуск backend не нужны.

## Сейчас

- Образ содержит ComfyUI, узлы, `config/`, `scripts/`, `workflows/`, но не `web/`.
- `start.sh` запускает только ComfyUI.
- Мастерскую после каждой аренды разворачивают ZIP-деплоем и запускают backend вручную.

## Решение

### Dockerfile

- Отдельная стадия `web-build` на закреплённом по digest `node:24-bookworm-slim`: `pnpm@11.9.0` через corepack, `pnpm install --frozen-lockfile`, `pnpm build`. Для сборки копируются `web/`, `config/` и `workflows/`.
- В основной образ копируются `web/backend` и собранный `web/dist` в `/opt/vast/web`. Корень проекта мастерской — `/opt/vast` (там уже лежат `config/`, `scripts/`, `workflows/`).
- `comfy_nodes/workbench_h3` копируется в `custom_nodes` (helper для Pika draft-to-full; раньше в образ не попадал).
- Сборка проверяет, что в образе есть `aiohttp` 3.12+ и `<4`, и что backend импортируется.

### `scripts/start.sh`

- После запуска ComfyUI запускает мастерскую: `python -B -m web.backend.server` из `/opt/vast` с `REAL_CONNECTION=true`, лог `/workspace/workbench.log`, PID `/workspace/workbench.pid`.
- Повторный вызов не создаёт второй backend: при живом PID запуск пропускается.
- `WORKBENCH_AUTOSTART=0` отключает автозапуск.
- Backend слушает только `127.0.0.1:8080`, наружу порт не открывается; доступ — через SSH-туннель.

### Backend

- Когда backend сам запускает ComfyUI через `start.sh`, он передаёт `WORKBENCH_AUTOSTART=0`, чтобы не запускать себя повторно.

### `.dockerignore`

- Исключаются `web/node_modules`, `web/dist`, `web/test-results`, `.hallmark`, `.vite`.

## Ограничения

- Модели при старте не скачиваются: загрузка по-прежнему по кнопке.
- ZIP-деплой остаётся для срочных правок. Перед ним встроенный backend нужно остановить, иначе порт 8080 занят.
- Мастерская запускается, только если инстанс выполняет `start.sh` (как сейчас для ComfyUI). Это проверяется на новом инстансе.

## Критерии приёмки

- [ ] Образ собирается в CI, в нём есть `/opt/vast/web/dist/index.html` и `/opt/vast/web/backend`.
- [ ] `start.sh` запускает ComfyUI и мастерскую, повторный вызов не создаёт второй backend.
- [ ] На новом инстансе после команды туннеля `http://localhost:8080/api/health` отвечает `ok` без ручных шагов.
- [ ] Backend-тесты, Ruff, `bash -n`, `shellcheck` проходят.
