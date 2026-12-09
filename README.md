# Vast Video Pipeline

Подготовленное окружение ComfyUI и веб-мастерская для одного инстанса Vast.ai с RTX 3090 или RTX 4090 24 GB. Образ требует драйвер NVIDIA 580+ (torch собран под CUDA 13): в фильтре Vast — «Max CUDA ≥ 13.0».

## Состояние

Исходный код проекта хранится в [публичном GitHub-репозитории](https://github.com/anya-keller-ai/vast-video-pipeline). Docker Hub repository: `anyakeller/vast-video-pipeline`.

Опубликованные образы и их digest перечислены в тегах Docker Hub; `latest` — последний опубликованный `main`. Docker на Mac не нужен и не устанавливается.



## Сборка окружения

GitHub Actions собирает только `linux/amd64`. В Docker-образ входят ComfyUI, custom nodes, FFmpeg, веб-мастерская и зависимости. Веса моделей в образ не входят.

На GitHub в репозитории нужно добавить:

- variable `DOCKER_USERNAME` со значением `anyakeller`;
- secret `DOCKER_PASSWORD` со значением Docker Hub access token, имеющим право push в `vast-video-pipeline`.

Workflow собирает образ на pull request и push в `main`. Публикация выполняется только через `workflow_dispatch` с `publish=true`. До запуска проверь квоту GitHub Actions: стандартный private Linux runner имеет ограниченные CPU/RAM/SSD, а платное превышение не включается автоматически.

## После публикации образа

1. Зафиксировать опубликованный digest.
2. В Vast создать приватный template на основе `anyakeller/vast-video-pipeline:<tag>`.
3. Добавить Docker Hub read-only credentials через поле Docker Repository Authentication.
4. Выбрать SSH launch mode, минимум 64 GB RAM, одну RTX 3090/4090 и диск, рассчитанный по `config/models.lock.json` и промежуточным FFV1-файлам.
5. В on-start script вызвать:

```bash
/opt/vast/scripts/start.sh
```

ComfyUI слушает только `127.0.0.1:8188`. Открывать его нужно через SSH-туннель:

```bash
ssh -p <SSH_PORT> root@<HOST> -L 8188:localhost:8188
```

Открыть на Mac: `http://localhost:8188`.

## Подготовка моделей

После запуска инстанса:

```bash
/opt/vast/scripts/doctor.sh
hf auth login
/opt/vast/scripts/prepare-models.sh --bundle h3_base
/opt/vast/scripts/doctor.sh --models --gpu
```



Объём диска и свободное место показываются для выбранного bundle, а полный lock находится в `config/models.lock.json`. Нужен дополнительный запас под кэш, входы и результаты. Все текущие H3 bundles используют только pruned checkpoints; базовый ComfyUI video VAE — закреплённый H3-VAE-MT. Веса остаются runtime-загрузками и в Docker image не входят. Manifest помечает Pika `execution_enabled: true`; доступность кнопки не подтверждает качество и не заменяет GPU smoke-test.







Опубликованный Docker image содержит закреплённые upstream nodes, но ComfyUI не перезапускался; перед активацией требуется отдельное согласование и повторная проверка очереди. GPU inference и GPU smoke-test этой функции не выполнялись, поэтому качество и реальная работа на моделях не подтверждены.

## Workflow

- `workflows/nvidia-h3/` и `workflows/open-h3/` — графы вкладки H3 Regenerate.

## Проверки

В локальной среде без Docker доступны проверки Python-файлов custom nodes:

```bash
python3 -m compileall -q comfy_nodes
ruff check comfy_nodes tests
ruff format --check comfy_nodes tests
pytest
```

Проверки мастерской описаны в [web/README.md](web/README.md).

Shell, Dockerfile и GitHub Actions проверяются удалённо в CI. Отсутствие GPU в CI не считается проверкой GPU-пайплайна.

## Важные ограничения

- Не коммить модели, видео, токены и пароли.
- Не хранить секреты в Dockerfile, workflow, template или логах.
- Local volume Vast привязан к конкретному физическому хосту.
- Не запускать аренду GPU, пока не согласованы стоимость и размер диска.
- Не считать образ готовым до отдельного smoke-test на RTX 3090/4090.
