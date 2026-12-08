# Вендоринг всех внешних зависимостей из GitHub в монорепо

## Цель

Сборка образа не обращается к GitHub и сторонним репозиториям: ComfyUI, кастомные узлы и патчи лежат в монорепо,
образ публикуется в Docker Hub. Заменяет `specs/vendor-multigpu.md` (он входит сюда как первый шаг).

## Инвентаризация (что сейчас клонируется при сборке)

| Компонент | Источник | Лицензия | Коммит |
|---|---|---|---|
| ComfyUI | comfyanonymous/ComfyUI | GPL-3.0 | 8c0b9b2e |
| ComfyUI-MultiGPU | pollockjj/ComfyUI-MultiGPU | — (проверить) | b51c99a5 (+ правка) |
| ComfyUI-KJNodes | kijai/ComfyUI-KJNodes | GPL-3.0 | d3cfe216 |
| ComfyUI-VideoHelperSuite | Kosinkadink/ComfyUI-VideoHelperSuite | GPL-3.0 | 4d907bee |
| WAS Node Suite | WASasquatch/was-node-suite-comfyui | MIT | 44aec45c |
| Open-H3 Regenerate | rdh9616/ComfyUI-Open-H3-Regenerate | Apache-2.0 | 46ff7785 |
| Open-H3 IC | slmonker/ComfyUI-OpenH3Regenerate2KIC | Apache-2.0 | a85bd966 |
| H3 Latent Upscaler | LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler | MIT | f34cadb1 |
| FaceRefine | Carasibana/ComfyUI-H3-FaceRefine | MIT | d8521d14 |
| Impact Pack | ltdrdata/ComfyUI-Impact-Pack | GPL-3.0 | ae36fec6 |
| Viggle Remake nodes | Hugging Face Viggle/Viggle-Remake | Apache-2.0 | 7e5be143 (уже в monorepo) |
| workbench_h3, workbench_interpolate | монорепо | — | — |
| Tela v0.5.8 | GitHub Releases sfumato-ai/tela | BUSL-1.1 | тарбол cu134 |

Примечание: ссылки на H3 Context Loop и Motion MultiRef удалены вместе с Context Loop.

## Что нужно решить до начала

1. **Размер.** Исходный код ComfyUI и пакетов — десятки МБ. Тяжёлая часть — история git и модели; модели в репозиторий не
   кладём, они остаются в манифесте с SHA-256. Поправка к прежней оценке «500 МБ» — она была завышена.
2. **Лицензии.** Копии GPL-3.0 (ComfyUI, KJNodes, VideoHelperSuite, Impact Pack) в монорепо: сохранить `LICENSE` каждого
   пакета, указать в `NOTICE`. Лицензия MultiGPU не найдена — выяснить до копирования.
3. **Tela-бинарник.** Это исполняемый файл под CUDA, в git его класть не стоит. Варианты: (а) оставить скачивание с
   GitHub Releases при сборке — это внешняя зависимость; (б) хранить бинарник в Docker Hub как отдельный слой или
   в собственном хранилище и проверять SHA-256. По умолчанию предлагаю (б) — но это внешний хостинг, нужно согласие.
4. **Python-зависимости** (`pip`) из PyPI — это пакетный реестр, а не GitHub. Оставляем, но версии закрепляем (уже сделано
   частично).
5. **Базовый образ** `pytorch/pytorch` — Docker Hub, уже закреплён по digest. Оставляем.

## Порядок работ

1. MultiGPU: копия с правкой (как в `vendor-multigpu.md`), проверка импорта.
2. Остальные пакеты: копия каждого в `comfy_nodes/vendor/<имя>/` с файлом `VENDOR.md` (источник, коммит, лицензия).
3. ComfyUI: копия в `vendor/comfyui/` (или отдельным шагом, если размер и история неприемлемы).
4. Dockerfile: убрать все `clone_at` и `git clone`, оставить `COPY` и `pip install -r` из закреплённых requirements.
5. CI: сборка без сети к GitHub (кроме Docker Hub и PyPI); проверка, что в Dockerfile нет `git clone`.
6. Публикация образа, проверка на инстансе: ComfyUI стартует, DisTorch работает.

## Критерии приёмки

- [ ] `grep -n "git clone\|github.com" Dockerfile` ничего не находит (кроме комментариев).
- [ ] Каждый вендорный пакет имеет `VENDOR.md` с источником, коммитом и лицензией.
- [ ] Образ собирается и публикуется; на инстансе ComfyUI стартует без ошибок импорта, DisTorch выполняется.
- [ ] Не проверено на GPU: все запуски H3, Viggle, FaceRefine, Pika (см. прежние спецификации).

## Решения, которые нужно подтвердить

- A. Вендорим **ComfyUI** тоже (да/нет)?
- B. **Tela-бинарник**: в Docker Hub как слой (да/нет)? Или продолжаем скачивать с GitHub Releases?
- C. Лицензия MultiGPU: если не найдём, пакет **не вендорим**, а переписываем DisTorch-загрузчик сами (это большой объём) — согласны на такой вариант?
