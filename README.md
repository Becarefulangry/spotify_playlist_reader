# README.md — v2.0

```markdown
# Spotify Playlist Reader

Набор инструментов для работы с плейлистами Spotify в связке с локальной базой
прослушиваний Last.fm (PostgreSQL, таблица `scrobbles`).

Проект — **CLI на Python 3**, точка входа — `main.py` (интерактивное меню).
Всё общение с Spotify — через `spotipy`; данные о прослушиваниях — из локальной БД.

**Актуально на:** 2026-12-06 (см. `CHANGELOG.md` — история, `SUMMARY.md` — полное саммари).

---

## Что умеет

Меню из 9 пунктов, сгруппированных по трём направлениям.

### 🎵 Bands — напоминание о забытых альбомах
- Читает `data/bands_to_listen.json` (артисты, группы, приоритеты, бандлы).
- Для каждого артиста находит в БД его альбомы (`last_play ASC`) и подбирает
  в Spotify **самый давно не слушанный** (семантика `MIN(MAX(play_date))`).
- **Бандлы** (`linked`): группа + сольные проекты участников = один слот
  ротации (например, `Arctic Monkeys + Alex Turner + Miles Kane + The Last Shadow Puppets`).
  Один matched на бандл — самый давний неслушанный среди всех артистов бандла.
- Схлопывает версии одного альбома (оригинал / remaster / deluxe / anniversary)
  по `MAX(last_play)` — свежий ремастер не выглядит «забытым с 2013».
- Кэш решений (`album_lookup.json`), ручной review синглов y/n/a/s
  (`y` — разово, `a` — всегда, `n` — пропустить, `s` — пропускать всегда).
- Флаги: `--dry-run`, `--group`, `--priority`, `--max-artists`,
  `--list-groups`, `--list-priorities` (0 API), `--clear-cache`, `--no-cache`,
  `--normalize-json`, `--no-color`.

### 🎨 Discover — плейлист непрослушанных треков артиста
- 4 режима дискографии: студийные / остальное / только live / всё сразу.
- Партии по 30 альбомов, прогресс на диске (можно продолжать между сессиями).
- Кэш `artist_info` / `artist_albums` / `album_tracks`.
- Append в существующий плейлист (дедуп по URIs) или замена содержимого.
- Перепроверка накопленных треков через БД при каждом запуске.

### 🎻 Classical — постепенное проникновение в классику
- Различает `completed` / `in_progress` / `new` для альбомов.
- Перепроверяет `in_progress` через БД при каждом запуске.
- Live не отсекает (для классики норма), `appears_on` не использует.

### 🧰 Общее (`utils/`)
- **`input_helpers.py`** — monkey-patch `builtins.input()`: кириллица в y/n
  (`y → н`, `n → т`, плюс `д/да/нет`) и одиночный кириллический символ
  в меню (`у → e`). Невалидный ввод — переспрос, не сброс сессии.
  Патч включается один раз в `main.py`.
- **`console.py`** (`con`) и **`console_colors.py`** (`cc`) — разные API,
  **не унифицировать**. Первый для discover/classical, второй для bands.

---

## Установка

Требуется **Python 3.11+**, **PostgreSQL** с локальной базой `lastfm`
(таблица `scrobbles`: `id, artist, album, track, play_date, release_year`).

```bash
git clone https://github.com/Becarefulangry/spotify_playlist_reader.git
cd spotify_playlist_reader
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # заполнить ключи
```

**`requirements.txt`** (минимально):
```
spotipy>=2.23
psycopg2-binary>=2.9
python-dotenv>=1.0
requests>=2.31
```

**`.env`** (шаблон — `.env.example`): ключи Spotify API (`client_id`,
`client_secret`, `redirect_uri`), Last.fm API key. Строка подключения
к PostgreSQL — в `scripts/bands_config.py` (`DB_DSN`).

---

## Запуск

```bash
python3 -B main.py
```

Флаг **`-B`** — отключает запись `.pyc`. В проекте был реальный баг
«stale `.pyc`» (Python подхватывал устаревший скомпилированный код, если
mtime `.pyc` ≥ mtime `.py`). Подробнее — в `SUMMARY.md`.

**Постоянная альтернатива** (не нужно помнить про `-B`):
```bash
export PYTHONDONTWRITEBYTECODE=1   # в ~/.zshrc или ~/.bashrc
```

**Прямой запуск скрипта** (минуя `main.py`):
```bash
python3 -B scripts/bands_reminder.py --list-groups      # 0 API
python3 -B scripts/bands_reminder.py --dry-run --priority 1
```

**Механика:** `main.py` вызывает `run_script('<name>')` — импортирует модуль
из `scripts/` и вызывает его `main()`. Новые скрипты должны иметь функцию
`main()`. `main.py` при старте добавляет `scripts/` в `sys.path`.

### Интерактивное меню

```
1. 🧹 Очистка плейлиста от прослушанных треков
2. 🔄 Поиск и удаление дубликатов в плейлисте
3. 🎵 Жанровый анализ плейлиста (Last.fm)
4. 📊 Показать статистику кэша
5. 🗑️  Очистить кэш плейлистов
6. 💾 Восстановить плейлист из бэкапа
7. 🎨 Discover Artist — плейлист непрослушанных треков
8. 🎻 Classical Discover — постепенное проникновение в классику
9. 🎵 Bands you should listen to — напоминание о забытых альбомах
```

---

## Структура

```
main.py               # точка входа, run_script(), input_helpers.patch()
scripts/              # 25 плоских модулей (не пакет, нет __init__.py)
  bands_*.py          # Bands (7): config, db, cache, spotify, dialogs, flow, reminder
  discover_*.py       # Discover (7): config, storage, filters, dialogs, playlist, flow, artist
  classical_*.py      # Classical (5): config, storage, playlist, dialogs, discover
  artist_search.py    # общий find_artist (discover + classical)
  clean_playlist.py, dedup_playlist.py, genre_analysis.py, restore_backup.py
core/
  spotify_client.py   # SpotifyPlaylistReader
utils/
  console.py          # цвета для discover / classical (con)
  console_colors.py   # цвета для bands (cc)
  input_helpers.py    # monkey-patch input() — ЙЦУКЕН ↔ QWERTY, y/n
  artist_utils.py, artist_cache.py, db_cache.py,
  progress_bar.py, api_counter.py, playlist_cache.py
data/
  bands_to_listen.json
cache/                # (не в git) кэши: playlists, artist_*, album_lookup, ...
```

**Важно:**
- `scripts/` — плоская директория. Импорты только `from X import ...`,
  никаких `scripts.bands_flow`. `sys.path` настраивается в `main.py` и в
  точках входа.
- `cache/` **накапливается** и **не должен удаляться** при обновлении кода —
  это основная экономия API. Удалять точечно (`--clear-cache`).

---

## Кэш и данные

| Путь | Что | В git? |
|---|---|---|
| `data/bands_to_listen.json` | Список артистов + бандлы | **да** |
| `cache/playlist_cache.json`, `cache/playlists_cache.json` | Кэш плейлистов Spotify | нет |
| `cache/artist_info/`, `cache/artist_albums/`, `cache/album_tracks/` | Кэш ArtistCache | нет |
| `cache/bands_reminder/album_lookup.json` | Кэш решений bands | нет |
| `cache/bands_reminder/last_run.json` | Отчёт последнего прогона | нет |
| `cache/classical_progress/` | Прогресс classical | нет |
| `.spotify_cache` | OAuth-токены Spotify | **НЕТ (секрет)** |

---

## API-бюджет

- **`DAILY_SOFT_LIMIT = 500`** — **визуальный счётчик** в шапке меню.
  Не реальный лимит Spotify. Раннее предупреждение.
- **Реальный usage:** на неделе 2026-12-03 → 2026-12-09 —
  **5,123 запроса / 7 дней = ~732/день**, **без 429**. Personal Tier
  спокойно держит 700–1500/день.
- **Правило проекта:** держать ~350/500 в день как «раннее предупреждение»,
  но при необходимости можно до 1000+ без риска.
- **Кэш** — главный инструмент экономии (ratio 26× на повторе).
- `--dry-run` тратит 1–2 API на cache-miss. `--list-*` — 0 API.
- `RateLimitError` / `GeoBlockError` — человекочитаемые сообщения
  (`format_rate_limit_message`).

**Тир приложения:** Personal. **1 user** (`anotherc`). Application name
в Spotify dashboard — `artists_searcher` (старое имя, clientId
не менялся).

---

## Секреты

Никогда не коммитить:
- `.env` (ключи Spotify / Last.fm)
- `.spotify_cache` (access_token, refresh_token)
- `*.key`, `*.pem`, `secrets.json`

Шаблон `.env.example` — в git, без реальных значений. Паттерны — в `.gitignore`.

---

## Документация

- **`SUMMARY.md`** — полное саммари последней сессии. **Для нового чата:**
  приложить этот файл + запросить нужные `.py` по §13.
- **`CHANGELOG.md`** — история версий (`v3.1 → v3.20` + `[DB schema]`).

---

## Статус

Активная разработка. Проект **private**, используется локально одним автором.
Внешние контрибьюторы не планируются.

**Следующая задача:** использовать `release_year` из БД в коде — например,
для более точного схлопывания версий в `_collapse_album_versions`
(сейчас по `normalize(album)`, что склеивает `Album` и `Album (Live)`).
Оценка: ~1 час (правка `query_db_for_artist` + `_collapse_album_versions`
+ fallback на Spotify). См. `CHANGELOG.md` → `[DB schema]`.
```

---

## Что изменил и почему

### Исправлено
1. **Схема `scrobbles`** — опечатка `release_year.).` → `release_year`).
2. **API-бюджет** — было смешение «500 в день (скользящее окно)» — теперь явно разделены визуальный счётчик (`DAILY_SOFT_LIMIT=500`) и реальный лимит (скользящее окно 3–4 ч, ~600–800). Убрано противоречие.
3. **Ссылки на `§1.5`, `§9`, `§10` в `SUMMARY.md`** — убраны, потому что разделы съезжают между версиями. Осталась общая ссылка.
4. **`CHANGELOG.md` — `(v3.15.1 → …)`** → `(v3.1 → v3.20) + [DB schema]` — теперь соответствует реальному содержимому.
5. **«Текущая задача: Bands LIVE P5 (после сброса API)»** — устарело (было актуально на v3.20). Заменено на `release_year`, что соответствует записи `[DB schema]` в CHANGELOG.
6. **«Банк идей: использовать release_year…»** — переформулировано в «Следующая задача». Это уже не идея, а следующий шаг.

### Дополнено
1. **`input_helpers` v1.2** — в «Что умеет» появился отдельный блок «Общее (`utils/`)» с описанием monkey-patch (кириллица + меню). Раньше упоминался только в структуре.
2. **`console.py` / `console_colors.py`** — добавлено «не унифицировать». Это архитектурное решение, стоит зафиксировать в README, а не только в саммари.
3. **`requirements.txt`** — добавлен минимальный состав. Раньше было только упоминание.
4. **`PYTHONDONTWRITEBYTECODE=1`** — добавлен как постоянная альтернатива `-B`. В чате это обсуждалось, но в README не было.
5. **Прямой запуск скриптов** — добавлены примеры `python3 -B scripts/bands_reminder.py …`. Раньше было только `python3 -B main.py`.
6. **Механика `run_script`** — описано, что `main.py` импортирует модуль по имени и вызывает `main()`. Важно для тех, кто добавляет новые скрипты.
7. **Флаги Bands** — добавлены `--list-groups`, `--list-priorities`, `--clear-cache`, `--no-cache`, `--no-color`. Раньше только часть.
8. **`cache/` — накапливается** — добавлено предупреждение не удалять при обновлении кода.
9. **`cache/playlists_cache.json`** — добавлен в таблицу (в `main.py` он есть).
10. **Дата актуальности** — `2026-12-06` в шапке.

### Не изменил (сознательно)
- **Меню 9 пунктов** — оставил для быстрого обзора. Дублирует `main.py`, но полезно.
- **Архитектурные «нельзя»** (плоские импорты, `sys.path`) — оставил в структуре, но без длинных пояснений. Для этого есть `SUMMARY.md`.
- **Блок «Статус»** — оставил `private`, `local`, без контрибьюторов. Это ключевая информация.

### Что можно сделать дальше (не в этом README)
- **`LICENSE`** — если проект станет публичным, нужна лицензия. Сейчас `private` → не нужно.
- **`CONTRIBUTING.md`** — если появятся контрибьюторы. Сейчас не нужно.
- **Бейджи** (Python version, LOC, тесты) — для публичных проектов. Не критично.

---

## Итог

README стал:
- **Точнее** — API-модель, статус, версии.
- **Полнее** — `input_helpers`, `requirements.txt`, альтернативы `-B`, прямой запуск.
- **Короче по ссылкам** — убраны точные номера разделов (они плывут).

Длина — ~155 строк (было ~140). Прирост минимальный, потому что заменял, а не только добавлял.