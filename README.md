# CrossPoint Reader — Calibre Plugin

Плагин для [Calibre](https://calibre-ebook.com/), добавляющий беспроводное устройство CrossPoint Reader. Загружает EPUB-файлы на устройство по WebSocket.

## Установка

1. Скачайте `CrossPoint Reader.zip` из [Releases](https://github.com/iktvi/crosspoint_reader/releases)
2. В Calibre: **Настройки** → **Плагины** → **Загрузить плагин из файла**
3. Выберите скачанный ZIP и перезапустите Calibre

## Возможности

- Автообнаружение устройства через UDP
- Загрузка книг по WebSocket с поддержкой русских имён
- Оптимизация EPUB (масштабирование изображений, grayscale, автообрезка)
- Разбивка длинных абзацев/глав для firmware с ограниченным RAM
- Кеширование метаданных, retry-логика

## Настройки

| Параметр | Описание |
|----------|----------|
| Host / Port | Запасные значения (автообнаружение по умолчанию) |
| Upload path | Путь загрузки на устройстве |
| Upload template | Шаблон Calibre для структуры папок |
| Upload retries | Количество повторных попыток |
| Socket timeout | Таймаут соединения (сек) |
| Optimize EPUBs | Оптимизация перед отправкой |
| Split text | Разбивка абзацев, удаление шрифтов |

## Структура

```
crosspoint_reader/
  __init__.py       # Точка входа плагина
  driver.py         # Драйвер устройства
  ws_client.py      # WebSocket клиент и UDP обнаружение
  config.py         # UI настроек
  optimizer.py      # Оптимизация EPUB
  textsplit.py      # Разбивка текста
  summary.py        # Диалог прогресса
  log.py            # Логирование
  metadata_cache.py # Кеш метаданных
```

## Сборка

```bash
# Установить в Calibre
make install

# Собрать ZIP
make zip

# Создать релиз
make bump-patch
git commit -am "Bump version"
make release
```

## Лицензия

MIT
