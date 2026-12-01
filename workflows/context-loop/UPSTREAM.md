# Установка и происхождение Context Loop

Это отдельные **нативные ComfyUI workflows**, не режим web-workbench и не старый Fun ControlNet API.

## Закреплённые источники

- `ethanfel/ComfyUI-MiniMaxH3-Context-Loop`, commit `43afeffcc570beb5f7382593e79e4b211c7e02f6`, лицензия GPL-3.0. Полный текст лицензии — [`LICENSE`](LICENSE).
- Обязательная зависимость `seitanism/ComfyUI-H3-Motion-Context-MultiRef`, commit `361624fb406b63eb6694442eac6c895fc1533a70`, лицензия GPL-3.0.
- Обе зависимости закреплены в `config/custom-nodes.lock.json` и клонируются из этих commit в `Dockerfile`; исходные файлы узлов не копируются и не форкаются в код web-workbench. Лицензии остаются внутри соответствующих каталогов custom nodes образа.
- Рабочие графы взяты без изменений из `example_workflows/` первого источника:
  - `Masked Video Inpaint - MiniMax H3 0.6.json` — SHA-256 `fb2224d12002d7f11e027c52fd1de4c5523feceb268839befd5b595ba48b9eff`.
  - `Ref2V Masked Video Inpaint - MiniMax H3 0.6.json` — SHA-256 `61b9c3212c897497933d0381ade595fe1625bf40b91dfae1d59ae2b11cf15ff7`.

## Использование

Перетащи нужный JSON в ComfyUI. В узлах загрузки выбери собственные исходное видео, маску и, для Ref2V, изображение-референс; sample media из upstream сюда не копировались. Белое в маске означает генерацию, чёрное — сохранение source latent. Plan/Review, retry, checkpoint, resume и Assemble выполняются самим Context Loop в UI ComfyUI.

Графы требуют H3 diffusion model, текстовый энкодер и обе VAE-модели из lock-listed H3 assets. Подготовить их можно через существующий bundle `h3_base`. Context Loop использует штатный H3 sampler; совместимость с Pika H3 Flex/LCM не заявляется. Веб-вкладка Pika остаётся отдельной.

Закреплённый ComfyUI commit `5ba116a40f1944f64e2e4a8ace826656e6293bf4` содержит нужные upstream изменения PR #15375 (H3 latent masks) и #15439 (Add Guide). `ffmpeg` уже устанавливается образом и нужен Context Loop для полного review/assembly flow.

Локальные workflow JSON и тесты не являются GPU smoke-test. Текущий ComfyUI не обновлён и не перезапущен этой задачей: новые узлы появятся только после отдельного согласованного image deploy и безопасной проверки очереди.
