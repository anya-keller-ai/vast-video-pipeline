# Шаблон Vast.ai

Статус: приватный template создан в Vast.ai. Для новых инстансов используй образ `latest` и хост с драйвером NVIDIA 580+ («Max CUDA ≥ 13.0»).

## Идентификация

- Имя: `H3 Video Pipeline — RTX 3090/4090`
- Описание: `ComfyUI и мастерская MiniMax H3 (Pika, RelayVSR, Context Loop, H3 Regenerate) на одной GPU`
- Видимость template: приватный

## Docker

- Image Path:Tag: `anyakeller/vast-video-pipeline:sha-91fd633`
- Registry: Docker Hub, репозиторий public по явному решению Ани
- Проверенный manifest digest: `sha256:3213fd0cb4aec53c11fd76fdbd7db76d8f96aeb4b2805c1f8b9b2daf859a1598`
- Docker Repository Authentication: не требуется для public image; credentials в template не внесены
- Launch mode: Interactive shell server, SSH
- On-start script:

```bash
/opt/vast/scripts/start.sh
```

Не передавать пароль, токен или access token в это поле.

## Ресурсы

- GPU: 1 × RTX 3090 24 GB или RTX 4090 24 GB
- RAM: минимум 64 GB
- CPU: x86_64
- Диск template: 150 GB
- Сеть: быстрая загрузка Hugging Face

## Доступ

ComfyUI не публикуется на внешнем интерфейсе. Скрипт запускает его на `127.0.0.1:8188`. Доступ с Mac:

```bash
ssh -p <SSH_PORT> root@<HOST> -L 8188:localhost:8188
```

Затем открыть `http://localhost:8188`.

## Проверка перед Rent

- [x] Docker Hub image существует и manifest digest проверен независимо для тегов `latest` и `sha-91fd633`.
- [x] Public image credentials не внесены в template.
- [ ] Выбран x86_64 host с одной RTX 3090/4090 и RAM от 64 GB.
- [x] Размер диска template — 150 GB; покрытие моделей и промежуточных lossless-файлов нужно подтвердить на host.
- [ ] Цена/час и стоимость диска проверены.
- [ ] Максимальный бюджет и аренда отдельно согласованы.

## После запуска

```bash
/opt/vast/scripts/doctor.sh
hf auth login
/opt/vast/scripts/prepare-models.sh
/opt/vast/scripts/doctor.sh --models --gpu
```

До отдельного согласования максимальной стоимости GPU аренду не запускать.
