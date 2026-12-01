# Pika: поднять разрешение готового черновика

## Цель

В режиме Pika галочка «Черновик → полный размер» должна брать уже готовый черновой MP4 и выполнять по нему H3/Pika refinement. Она не должна запускать новую низкоразрешённую генерацию перед увеличением.

## Поведение

- Галочка выключена по умолчанию. Выключена — существующий Pika Ref2VA workflow остаётся без изменений.
- При включении появляется отдельное обязательное поле «Готовый черновик (MP4)». Оно не заменяет и не занимает поле optional motion-reference video.
- Загруженный MP4 является исходным видео для latent refinement. Текстовый промт, изображения-референсы, отдельный optional motion-reference video, аудио-референсы и опорные кадры используются как conditioning Pika.
- Не запускать draft-generation pass. Закодировать кадры и исходный звук из MP4 в H3 latent; увеличить кадры до 1344×768, выполнить `WASH3HiresLatent` и Pika refinement с knots `100, 40, 0`.
- Декодированное видео смонтировать с аудио из исходного MP4, не с аудио повторного sampler pass. Выход сохраняет исходный fps и количество кадров/длительность.
- Текущий motion-reference video, если указан, остаётся дополнительным conditioning-входом и не служит исходным draft.

## Ограничения входного MP4

- Видео должно содержать аудиодорожку, чтобы сохранить её в результате.
- 24 fps и H3 frame grid `17*k + 5`, в диапазоне настроенного профиля H3; не конвертировать частоту кадров, не обрезать и не менять длительность молча.
- Неподдерживаемые fps, frame count, отсутствие аудио или слишком большой кадр должны отклоняться до submit с понятной ошибкой.
- Размер входа не обязан совпадать с целевым; итоговая геометрия — 1344×768.

## Граф

`LoadVideo(draft)` → `GetVideoComponents` → `EncodeVideoComponents(video VAE)` + `VAEEncodeAudio(audio VAE)` → локальный `WorkbenchH3PackLatents` → `ImageScale` кадров → `WASH3HiresLatent` → `SamplerCustomAdvanced` с Pika H3 Flex и conditioning → video decode → `CreateVideo` с исходным аудио → SaveVideo.

`MiniMaxH3ReferenceToVideo` задаёт Pika conditioning на целевом размере и длине исходника; его пустой-generation latent не заменяет закодированный latent draft. Опорные кадры подключаются к conditioning как в существующем Pika workflow.

В API graph для `EncodeVideoComponents.keep_proportion` передавать выбранный вариант DynamicCombo V3 как строку `"stretch"`. ComfyUI раскроет её в аргумент `execute`; вложенный dict `{"keep_proportion": "stretch"}` будет проигнорирован при раскрытии combo и приведёт к отсутствующему аргументу. До submit проверять наличие всех required node classes в `/object_info`, включая `EncodeVideoComponents`, `VAEEncodeAudio`, WAS nodes и локальный pack node. Не отправлять граф, если любой из них отсутствует.

## Проверка

- Unit-тест графа: источник latent — загруженный draft, pass генерации отсутствует, Pika conditioning и guides подключены, в `CreateVideo` поступает исходное аудио; `keep_proportion` передан как scalar `"stretch"`.
- Unit/API-тесты: draft upload обязателен только при включённой галочке; source/reference video IDs раздельны; неподдерживаемый файл отклоняется до ComfyUI submit.
- Unit-тест локального pack node на валидные/невалидные video/audio latent shapes.
- Regression: checkbox off создаёт прежний граф без изменений.
- Backend/frontend tests, lint, typecheck, E2E и production build.
- Не скачивать модели и не запускать GPU inference без отдельного согласования; качество картинки без smoke-test не заявлять.
