# ComfyUI-MultiGPU

- Источник: https://github.com/pollockjj/ComfyUI-MultiGPU
- Коммит: `b51c99a525e9607e43545ee2a8b7694c74a4775a`
- Скопировано архивом коммита, история git не включена.
- Лицензия: файл LICENSE (если есть) лежит в этой папке; upstream-лицензия сохранена.
- Правка (монорепо): импорт `lowvram_available` в `distorch_2.py` заменён на `getattr(..., False)`, так как функции нет в ComfyUI `8c0b9b2e`.
