Ниже — оба файла целиком. Сначала `README.md` (обзор проекта для «входа»), потом `CHANGELOG.md` (история по версиям саммари). README экономный (~100 строк), CHANGELOG полный — чтобы через полгода за 30 секунд вспомнить, «что было в той сессии».

---

## `README.md`

```markdown
# Spotify Playlist Reader

Набор инструментов для работы с плейлистами Spotify в связке с локальной базой
прослушиваний Last.fm (PostgreSQL, таблица `scrobbles`).

Проект — **CLI на Python 3**, точка входа — `main.py` (интерактивное меню).
Всё общение с Spotify — через `spotipy`; данные о прослушиваниях — из локальной БД.

---

## Что умеет

Меню из 9 пунктов, сгруппированных по трём направлениям:

### 🎵 Bands — напоминание о забытых альбомах
- Читает `data/bands_to_listen.json` (артисты, группы, приоритеты, бандлы).
- Для каждого артиста находит в БД его альбомы (`last_play ASC`) и подбирает в Spotify
  **самый давно не слушанный**.
- Поддерживает **бандлы** (`linked`): группа + сольные проекты участников = один слот
  ротации (например, `Arctic Monkeys + Alex Turner + Miles Kane + The Last Shadow Puppets`).
- Схлопывает версии одного альбома (оригинал / remaster / deluxe / anniversary),
  берёт `MAX(last_play)` — чтобы свежий ремастер не выглядел «забытым с 2013».
- Кэш решений (`album_lookup.json`), ручной review синглов (y/n/a/s).
- Флаги: `--group`, `--priority`, `--max-artists`, `--dry-run`, `--normalize-json`.

### 🎨 Discover — плейлист непрослушанных треков артиста
- 4 режима дискографии: студийные / остальное / только live / всё сразу.
- Партии по 30 альбомов, прогресс на диске (можно продолжать между сессиями).
- Кэш artist_info / artist_albums / album_tracks.
- Append в существующий плейлист (дедуп по URIs) или замена содержимого.

### 🎻 Classical — постепенное проникновение в классику
- Различает `completed` / `in_progress` / `new` для альбомов.
- Перепроверяет `in_progress` через БД при каждом запуске.
- Live не отсекает (для классики норма), `appears_on` не использует.

---

## Установка

Требуется **Python 3.11+**, **PostgreSQL** с локальной базой `lastfm`
(таблица `scrobbles`: минимум колонки `artist`, `album`, `track`, `play_date`).

```bash
git clone https://github.com/Becarefulangry/spotify_playlist_reader.git
cd spotify_playlist_reader
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # и заполнить ключи
```

### `.env`
См. `.env.example`. Нужны ключи Spotify API (client_id, client_secret,
redirect_uri) и Last.fm API key. Строка подключения к PostgreSQL — в
`scripts/bands_config.py` (`DB_DSN`).

---

## Запуск

```bash
python3 -B main.py
```

Флаг **`-B`** обязателен — отключает запись `.pyc`. В проекте был реальный баг
«stale `.pyc`» (Python подхватывал скомпилированный старый код при mtime
`.pyc` ≥ mtime `.py`). Подробнее — в `SUMMARY.md` §1.5 и §10.

### Интерактивное меню

```
1. 🧹 Очистка плейлиста от прослушанных треков
2. 🔄 Поиск и удаление дубликатов в плейлисте
3. 🎵 Жанровый анализ плейлиста (Last.fm)
4. 📊 Показать статистику кэша
5. 🗑️  Очистить кэш плейлистов
6. 💾 Восстановить плейлист из бэкапа
7. 🎨 Discover Artist — плейлист непрочитанных треков
8. 🎻 Classical Discover — постепенное проникновение в классику
9. 🎵 Bands you should listen to — напоминание о забытых альбомах
```

---

## Структура

```
scripts/              # 25 плоских модулей (не пакет, нет __init__.py)
  bands_*.py          # Bands (7 модулей)
  discover_*.py       # Discover (7 модулей)
  classical_*.py      # Classical (5 модулей)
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
main.py               # точка входа
```

**Важно:** `scripts/` — плоская директория. Импорты только `from X import ...`,
никаких `scripts.bands_flow`. Это осознанное решение (см. §9 в `SUMMARY.md`).

---

## Кэш и данные

| Путь | Что | В git? |
|---|---|---|
| `data/bands_to_listen.json` | Список артистов + бандлы | **да** |
| `cache/playlist_cache.json` | Кэш плейлистов Spotify | нет |
| `cache/artist_info/`, `cache/artist_albums/`, `cache/album_tracks/` | Кэш ArtistCache | нет |
| `cache/bands_reminder/album_lookup.json` | Кэш решений bands | нет |
| `cache/bands_reminder/last_run.json` | Отчёт последнего прогона | нет |
| `cache/classical_progress/` | Прогресс classical | нет |
| `.spotify_cache` | OAuth-токены Spotify | **НЕТ (секрет)** |

---

## API-бюджет

Spotify API — **500 запросов в день** (скользящее окно 3–4 часа).
Правило проекта: не превышать **~350/500 в день**.

`--dry-run` тратит 1–2 API на cache-miss. При активном 429 — не запускать.
Сообщения об ошибках в коде (`RateLimitError`, `GeoBlockError`) — человекочитаемые.

---

## Секреты

Никогда не коммитить:
- `.env` (ключи Spotify / Last.fm)
- `.spotify_cache` (access_token, refresh_token)
- `*.key`, `*.pem`, `secrets.json`

Шаблон `.env.example` — в git, без реальных значений. Паттерны — в `.gitignore`.

---

## Документация

- **`SUMMARY.md`** — полное саммари последней сессии. **Для нового чата**:
  приложить этот файл + запросить нужные `.py` по §13.
- **`CHANGELOG.md`** — история версий (v3.15.1 → …).

---

## Статус

Активная разработка. Проект **private**, используется локально одним автором.
Внешние контрибьюторы не планируются.

**Текущая задача:** Bands LIVE P5 (после сброса API).
**Банк идей:** «Дообогатить БД годом релиза» — см. `SUMMARY.md` §16.
```

---