# Потоковый вывод RelayVSR

Статус: утверждена пользователем: реализовать, опубликовать на GitHub и в Docker Hub, затем обновить текущий инстанс.

## Контекст

На Vast-инстансе RelayVSR дважды убил процесс ComfyUI при декодировании видео примерно на 61–62% (220–223 из 362 кадров). Cgroup зафиксировал `oom_kill=2`, пик RAM достиг лимита 52,826,222,592 байт при лимите 52,826,210,304 байт. Лог обрывается посреди `RelayVSR Flash decode`, без Python traceback. После падения GPU свободен и ComfyUI недоступен.

В ComfyUI `VSRDecode.execute()` вызывает `vae.decode(...)` и возвращает весь результат как IMAGE batch. `RelayFlash.decode()` заранее выделяет полный output tensor на `intermediate_device`; последующие `CreateVideo` и `SaveVideo` запускаются только после завершения декодирования. Для 362 кадров x4 полный RGB float32 output имеет размер порядка 60 ГиБ и не помещается в лимит RAM контейнера около 49,2 ГиБ. Наличие 24 ГиБ VRAM не устраняет это накопление в host RAM.

## Цель

Для обоих масштабов RelayVSR (x2 и x4) декодировать кадры ограниченными порциями и записывать результат в MP4 по мере готовности, не создавая в RAM/V RAM полного IMAGE batch.

## Что изменится

1. `comfy_nodes/workbench_relayvsr/WorkbenchRelayVSRStream` — output node вызывает `RelayFlash.prepare_condition` и `decode_frame` по keyframe-окнам и передаёт каждый готовый RGB-кадр в ffmpeg через stdin.
2. `web/backend/features/relayvsr/relayvsr.py` — построение RelayVSR-графа использует потоковый output вместо цепочки `VSRDecode → CreateVideo → SaveVideo`.
3. `web/backend/features/jobs/jobs.py` и тесты — сохранить существующий интерфейс результата и распознавание output-файла задачи.
4. `comfy_nodes/workbench_video` — общий ffprobe, color-matrix и H.264 streaming API. Устанавливать helper-пакет в `/opt/ComfyUI/workbench_video`, вне `custom_nodes`, чтобы ComfyUI не принимал его за node pack; оба node pack копировать в `custom_nodes`. Добавить regression/unit tests без GPU.

## Требования

- Вывод кадров по порядку; не накапливать полный decoded output tensor. ComfyUI пока держит весь исходный IMAGE batch в RAM, поэтому требования ограничивают именно decoded output, а не input frames.
- Сохранить соответствие FPS исходного видео, аудиодорожку, разрешение x2/x4 и H.264 MP4.
- Сохранять файл в стандартную папку/подпапку ComfyUI, чтобы Workbench возвращал результат тем же API.
- При отмене или ошибке закрыть encoder и удалить неполный итоговый MP4; корректно завершённый файл доступен backend.
- Использовать штатный lifecycle загрузки/выгрузки модели ComfyUI. Не править upstream ComfyUI напрямую без отдельного согласования спецификации.
- Не менять Pika, Viggle и другие графы.

## Проверки

- Unit-тесты: mock encoder и decoder; кадры записываются по порядку, аудио/FPS и output path переданы корректно; ошибка/отмена закрывает encoder и удаляет незавершённый результат.
- Graph-тест: RelayVSR больше не создаёт полный `IMAGE batch` через `VSRDecode → CreateVideo`.
- Backend-тест: output node/file распознаётся и скачивается существующим API.
- На Vast: после обновления проверить, что ComfyUI API и custom node доступны, очередь пуста, backend healthy. Реальный GPU smoke-test x4 / 362 кадра — только после отдельного подтверждения; проверить MP4, FPS/длительность/аудио, `memory.peak` ниже cgroup лимита и отсутствие роста `oom_kill`.

## Не входит

- Увеличение RAM/swap, смена Vast-инстанса, выгрузка модели как основное решение.
- Запуск GPU smoke-test (реальная генерация) без отдельного подтверждения. Обновление образа и нужный перезапуск текущего инстанса пользователь разрешил.

## Критерии приёмки

- RelayVSR x2 и x4 не материализуют весь decoded video как единый тензор.
- Docker image опубликован, Vast обновлён; ComfyUI API и новый узел доступны, backend healthy, очередь пуста.
- x4 / 362 кадра на GPU не проверен: для этого требуется отдельное подтверждение реальной генерации.
- Тесты, Ruff и типовые проверки проходят без новых ошибок.
