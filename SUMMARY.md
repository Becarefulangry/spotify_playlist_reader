# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.20

**Дата обновления:** 2026-11-30 (сессия 25 закрыта полностью: B + A)
**Заменяет:** v3.19 от 2026-11-30

> 🆕 **Для нового чата:** в саммари **нет полного кода**. **Запроси у пользователя** файлы по выбранной задаче — см. §13. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

**Состояние после сессии 25:**

### Bands
- `bands_config.py` **v2.4.1** — canonical order + multi-line linked.
- `bands_flow.py` **v1.0** — `_collect_bundle_artists`, `_collapse_album_versions`, `process_artist`, `_apply_names`.
- `bands_reminder.py` **v2.6.0** — тонкая точка входа: `main()`, `save_last_run`, `_entry_label`, `_print_matched`.
- `bands_dialogs.py` v2.4.0, `bands_spotify.py` v2.3.0, `bands_db.py`, `bands_cache.py` — без изменений.
- JSON: 98 enabled / 101 записей. ⚠️ У Arctic Monkeys **`include_singles` отсутствует** и **`linked` пустой** — уточнить намеренность (§14).
- Кэш: **1392–1393 записи** `album_lookup.json`.

### Discover
- **`discover_flow.py` v1.0** — **новый** (сессия 25). `refresh_discover_results`, `handle_all_processed`.
- `discover_artist.py` **v4.0** — тонкая точка входа: `main()`. Импортирует `refresh_discover_results` и `handle_all_processed` из `discover_flow`. `find_artist` из `artist_search`.
- `discover_playlist.py` v3.9 (append), `discover_config/storage/filters/dialogs` v3.8.

### Classical
- `classical_discover.py` **v5.1** — `find_artist` из `artist_search`.
- `classical_playlist.py` v5.1 (replace fix), `classical_config/storage/dialogs` v5.0.

### Общий
- **`artist_search.py` v1.0** — `find_artist(reader)`, общий для discover и classical.

### Utils
- `utils/input_helpers.py` v1.2 — `_MULTI_CHOICE_PROMPT`.

### API / Плейлисты
- API: **~589/500 (118%)** на конец сессии 25. **LIVE не запускать**, ждать сброса ниже ~350.
- Плейлисты: Bands (141), Karajan (69), Rachmaninoff (138), Suede (56), Kaidi Tatham (8).

**🎯 Следующая активная задача — Bands LIVE P5.**

После сброса API: cached-прогон `--dry-run --priority 5` → сверить с прошлым → LIVE. Перезапишет `Bands you should listen to`.

**Порядок для нового чата:**
1. **Запросить 5 файлов** (§13.1): `bands_flow.py` (v1.0), `bands_reminder.py` (v2.6.0), `bands_config.py` (v2.4.1), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`.
2. **Прочитать §11** (bundle / collapse / рефакторинг).
3. **Уточнить JSON Arctic Monkeys** (§14).
4. **cached-прогон P5** → LIVE.

**Банк идей:** новая задача «Дообогатить БД годом релиза» (§16).

---

## 1. Что сделано в сессии 25

### 1.1. B: вынос `find_artist` в `artist_search.py` — закрыт

**Проблема:** `find_artist` в `discover_artist.py` и `classical_discover.py` — **идентичны построчно** (~80 строк каждая). Реальное дублирование.

**Решение:**
- Создан **`scripts/artist_search.py`** v1.0 — `find_artist(reader)` с обработкой 429 / геоблок / сетевой сбой. Возвращает artist dict или None.
- `discover_artist.py` v3.9, `classical_discover.py` v5.1 — `from artist_search import find_artist`. Inline-функция удалена. Из импортов убраны `parse_artist_url`, `search_artist_by_name`, `get_artist` (использовались только в `find_artist`), `Optional` из typing.
- `main.py` не менялся, точка входа `main()` та же.

**Проверено:**
- Импорт из корня: `discover_artist.find_artist is artist_search.find_artist` → True, `classical_discover.find_artist is artist_search.find_artist` → True.
- Smoke-test через `main.py` → 7 (discover) и 8 (classical) — поиск работает, отмена на «Продолжить?» не ломает.

### 1.2. A: `discover_artist.py` → `discover_flow.py` — закрыт

**Проблема:** `discover_artist.py` ~600 строк, из них ~130 — `refresh_discover_results` + `handle_all_processed`. Монолитный модуль, сложно править.

**Решение (по образцу `bands_flow.py` v2.6.0):**
- Создан **`scripts/discover_flow.py`** v1.0 — `refresh_discover_results` (перепроверка накопленных через БД, prune + dedupe + refresh_for_artists) + `handle_all_processed` (меню 100% прогресса: плейлист / сброс / обновить альбомы / отмена). Логика 1:1.
- `discover_artist.py` **v4.0** — тонкая точка входа: `main()` (~370 строк). Импортирует `refresh_discover_results` и `handle_all_processed` из `discover_flow`. `find_artist` из `artist_search`.
- Из `discover_artist.py` убраны неиспользуемые импорты: `load_discover_results` (был в `refresh_discover_results`), `prune_short_tracks` (тоже), `typing` (аннотации были только в вынесенных функциях).
- `discover_config`, `discover_storage`, `discover_filters`, `discover_dialogs`, `discover_playlist` — 1:1.
- `main.py` не менялся.

**Проверено:** импорт из корня, smoke-test через `main.py` → 7.

### 1.3. Recap сессии 24

- Fix: схлопывание версий альбома (v2.5.1, `_collapse_album_versions`).
- Рефакторинг `bands_reminder.py` v2.5.1 → v2.6.0 (`bands_flow.py`).

### 1.4. Recap сессии 23

- Bundle = 1 слот (v2.5.0): `process_artist` bundle-aware.
- URL→id + canonical order + multi-line linked (`dump_bands_json` v2.4.1).
- `[2] Заменить` в classical (v5.1).

### 1.5. Recap сессии 22

- `discover_playlist.py` v3.9 — append.
- `utils/input_helpers.py` v1.2 — фикс «Не понял «a»».
- `classical_discover.py` v4 → v5 (5 модулей).

---

## 2. Структура `scripts/` (полная)

**25 плоских модулей.** Не пакет, нет `__init__.py`, только `from X import ...`.

### 2.1. Bands (7 модулей)

| Файл | Версия | Что содержит |
|---|---|---|
| `bands_config.py` | v2.4.1 | пути, лимиты, регексы, `extract_artist_id` (URL или 22 base62), `get_artist_id`, `get_artist_linked`, `resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`, `normalize`, `album_matches`, `is_low_priority_album`, `get_artist_group/priority/include_singles`, `filter_artists`, `_ordered_dict`, `_format_one_line`, `dump_bands_json` (multi-line linked + канон) |
| `bands_db.py` | — | `query_db_for_artist` |
| `bands_cache.py` | — | `album_lookup.json`: `load/save/clear`, `make_cache_key`, `cache_lookup/store_skip/store_no_match/store_match` |
| `bands_spotify.py` | v2.3.0 | `_api_tick/reset`, `_format_api_line`, `_call_with_429_retry` (fast-fail 429 > 300с), `find_album_on_spotify(include_singles)`, `get_track_info`, `update_playlist_description` |
| `bands_dialogs.py` | v2.4.0 | `PRIORITY_LABELS`, `ask_single_decision` (y/n/a/s), `_ask_int`, `_ask_priorities`, `_format_artist_preview`, `print_groups/priorities`, `build_args_interactive` |
| `bands_flow.py` | v1.0 | `_collect_bundle_artists`, `_collapse_album_versions`, `process_artist`, `_apply_names` |
| `bands_reminder.py` | v2.6.0 | `main()`, `save_last_run`, `_entry_label`, `_print_matched`. Импортирует из `bands_flow`. |

**Точка входа:** `scripts/bands_reminder.py` (`main()`).

### 2.2. Discover (7 модулей)

| Файл | Версия |
|---|---|
| `discover_config.py` | v3.8 |
| `discover_storage.py` | v3.8 |
| `discover_filters.py` | v3.8 |
| `discover_dialogs.py` | v3.8 |
| `discover_playlist.py` | v3.9 (append) |
| **`discover_flow.py`** | **v1.0** (`refresh_discover_results`, `handle_all_processed`) |
| `discover_artist.py` | **v4.0** (тонкая точка входа: `main()`) |

**Точка входа:** `scripts/discover_artist.py` (`main()`).

### 2.3. Classical (5 модулей)

| Файл | Версия |
|---|---|
| `classical_config.py` | v5.0 |
| `classical_storage.py` | v5.0 |
| `classical_playlist.py` | v5.1 (replace fix) |
| `classical_dialogs.py` | v5.0 |
| `classical_discover.py` | v5.1 (find_artist в artist_search) |

**Точка входа:** `scripts/classical_discover.py` (`main()`).

### 2.4. Общий (1 модуль)

| Файл | Версия | Что содержит |
|---|---|---|
| **`artist_search.py`** | v1.0 | `find_artist(reader)` — общий для discover и classical |

### 2.5. Utils

- `utils/console.py` v1.0 (`con`), `utils/console_colors.py` v1.0 (`cc`) — **не унифицировать**.
- `utils/input_helpers.py` v1.2 — `_MULTI_CHOICE_PROMPT`, фикс «Не понял «a»».
- `utils/artist_utils.py` v3.3, `utils/artist_cache.py` v3.3, `utils/db_cache.py`, `utils/progress_bar.py`, `utils/spotify_client.py`, `utils/playlist_cache.py` — не трогать.

---

## 3. Bands: логика `process_artist` (v2.6.0, в `bands_flow.py`)

См. v3.19 §3. Не изменилось.

**Шаги:**
1. `_collect_bundle_artists` — parent + enabled linked.
2. `query_db_for_artist` для каждого → `all_candidates`.
3. `_collapse_album_versions` — группировка по `(artist_id, normalize(album))`, MAX(`last_play`).
4. Сортировка по `(last_play, album) ASC`.
5. Цикл до первого matched (кэш / свежий поиск / синглы / is_low_priority / return).
6. Конец — `status='no_spotify_match'`.

---

## 4. Bundle + collapse (детали)

См. v3.19 §4.

---

## 5. Кэш `album_lookup.json`

**1392–1393 записи.** `version=1`.

**Список `skip_reason`:** `'сингл (album_type)'`, `'live-альбом'`, `'саундтрек'`, `'демо/ауттейки'`, `'все треки ремиксы'`, `'сингл'`, `'сингл (manual skip)'`, `'no_spotify_match'`, `null` (matched).

**`single_manual: 'include'`** — «взять всегда».

**Инвалидация при `include_singles=True`:** только `'сингл (album_type)'` + `total_tracks>=2`.

---

## 6. `data/bands_to_listen.json`

**98 enabled / 101 записей.**

**Формат после v2.4.1:** canonical order + multi-line linked.

**Схема top-level:** `{name, enabled, group, priority, include_singles, url, id, linked}`.
**Схема linked:** `{name, enabled, include_singles, url, id}`.

**⚠️ Изменение в JSON (сессия 24):** у Arctic Monkeys **`include_singles` отсутствует** и **`linked` пустой**. Уточнить (§14).

**2 бага данных:** St. Vincent (P8, URL в `name`), The White Stripes (P8 дубль).

---

## 7. API-бюджет

**~589/500 (118%)** на конец сессии 25. **LIVE не запускать.**

**Правило:** ~350/500 в день.

**`--dry-run` тратит 1–2 API** на cache-miss.

---

## 8. Плейлисты

| Плейлист | Треков | Источник |
|---|---|---|
| `Bands you should listen to` (`5WjOr9a8xcZ5EbNirlxtVs`) | 141 | v2.0.1 LIVE (сессия 14) |
| `Herbert von Karajan — Classical Discover` (`5lS7EYgCsQkDct4xLv5LpS`) | 69 | v5.1 |
| `Sergei Rachmaninoff — Classical Discover` | 138 | classical v4 |
| `Suede — Discover Artist` | 56 | discover |
| `Kaidi Tatham — Discover Artist` | 8 | discover |

**Следующий LIVE P5** — перезапишет Bands (7 артистов, ~64 трека).

---

## 9. Что НЕ делать (запреты)

**Bands:**
- НЕ менять `main.py`, регексы, порядок в `is_low_priority_album`.
- НЕ убирать `--max-artists 50`, `ALBUM_MATCH_THRESHOLD=0.85`, `search(limit=10)`.
- НЕ трогать The Beatles, НЕ перезаписывать JSON вручную (только `--normalize-json`), НЕ удалять disabled заготовки.
- НЕ запускать LIVE без cached-прогона, НЕ превышать ~350 API/день.
- НЕ инвалидировать `no_spotify_match`, НЕ возвращать `[main_album] + approved_singles`.
- НЕ добавлять флаги в парсер без синхронизации с `build_args_interactive`.
- Bundle: solo **без** `group`/`priority`. Disabled solo — не включать.
- **Collapse:** не менять `normalize` без отдельного решения.
- **Рефакторинг v2.6.0:** `process_artist` и хелперы — в `bands_flow.py`. `bands_reminder.py` — только точка входа.

**Discover / Classical:**
- НЕ менять порядок в `main()`: `live → group → sort → refresh → batch`.
- НЕ возвращать `try_create_playlist` (403).
- НЕ включать `appears_on` для классики.
- НЕ менять `MAX_SESSION_API_CALLS=100`, `DEFAULT_BATCH_SIZE=30`, `DEFAULT_TRACK_LIMIT=200`, `MIN_TRACK_DURATION_MS=31000`.
- `create_or_update_playlist` (discover v3.9, classical v5.1) — append/replace разделены. **Не сливать обратно.**
- НЕ пакет `classical/`, НЕ `__init__.py`, НЕ класс-обёртка.
- **A (discover_flow):** `refresh_discover_results` и `handle_all_processed` — в `discover_flow.py`. `discover_artist.py` — только точка входа.
- **Точка входа classical** — `scripts/classical_discover.py::main()`.

**Artist_search (v1.0):**
- НЕ трогать `find_artist` — общая для discover и classical. Логика 1:1.
- Если нужна вариативность вывода — параметризовать, но **не дублировать** обратно в точки входа.

**Общее:**
- НЕ смешивать рефакторинг с изменением логики.
- НЕ унифицировать `console.py` / `console_colors.py`.
- НЕ импортировать как `from utils.console import con` — только `from utils import console as con`.
- НЕ запускать `python3 -c "import X"` из `scripts/` — проверять из корня или через `main.py`.
- НЕ забывать `rm __pycache__` при замене `.py`.

---

## 10. Уроки (полный банк)

- **`builtins.input` может быть monkey-patch'нут.** «Не понял «a»» — в `input_helpers._YN_PROMPT`.
- **Широкие regex — источник тихих багов.** `_MULTI_CHOICE_PROMPT`.
- **Не верить, что фикс сработал, если совпал с другой операцией.**
- **`inspect.getsource` показывает `.py`, runtime идёт в `.pyc`, если mtime `.pyc` ≥ mtime `.py`.**
- **`from utils import console as con`, не `from utils.console import con`.**
- **Проверка импорта из `scripts/` — только из корня** с `sys.path.insert`.
- **`[2] Заменить` в classical:** add без дедупа / append с дедупом.
- **Рефакторинг = раскладка, не переписывание.** Копируй **весь блок импортов как был**.
- **`--normalize-json` идемпотентен.**
- **Bundle = 1 слот** (сессия 23). `process_artist` bundle-aware.
- **Collapse (сессия 24):** `_collapse_album_versions` группирует по `normalize(album)`, MAX(`last_play`).
- **Рефакторинг bands_reminder → bands_flow (сессия 24).**
- **Вынос `find_artist` в `artist_search.py` (сессия 25):** реальное дублирование ~80 строк, один общий модуль.
- **Вынос `refresh_discover_results` + `handle_all_processed` в `discover_flow.py` (сессия 25):** по образцу `bands_flow.py`, логика 1:1. Из `discover_artist` убраны неиспользуемые импорты (`load_discover_results`, `prune_short_tracks`, `typing`).
- **Формат изменений — только полные файлы, не патчи.**

---

## 11. Bundle + collapse + рефакторинг — детали

См. v3.19 §11.

**Шаблон рефакторинга (для будущих модулей):**
1. Создать `*_flow.py` с логикой. Импортирует всё, что нужно.
2. Точка входа импортирует из `*_flow`. Убрать неиспользуемые импорты.
3. Импорт-проверка из корня (`X is Y` → True).
4. Smoke-test побайтово как до рефакторинга.

---

## 12. Discover / Classical — состояние

### 12.1. Discover (7 модулей + artist_search)

- `discover_config`, `discover_storage`, `discover_filters`, `discover_dialogs` — v3.8.
- `discover_playlist` — v3.9 (append).
- **`discover_flow`** — v1.0 (refresh + handle).
- `discover_artist` — **v4.0** (тонкая точка входа).

**Все крупные модули разложены.** Дальше — только точечные фиксы и фичи.

### 12.2. Classical (5 модулей + artist_search)

- `classical_config`, `classical_storage`, `classical_dialogs` — v5.0.
- `classical_playlist` — v5.1.
- `classical_discover` — v5.1.

**Отложено:** лимит треков 200 (y/n), `allowed_album_ids`, Bach.

---

## 13. Что запросить у пользователя

> **⚠️ Саммари v3.20 не содержит полных скриптов.**

### 13.1. Для Bands LIVE P5 — **ПЕРВЫМ ДЕЛОМ**

1. **`scripts/bands_flow.py`** — v1.0.
2. **`scripts/bands_reminder.py`** — v2.6.0.
3. **`scripts/bands_config.py`** — v2.4.1.
4. **`scripts/bands_dialogs.py`** — v2.4.0.
5. **`data/bands_to_listen.json`** — текущий.

**Формат:** «Пришли целиком: `bands_flow.py` (v1.0), `bands_reminder.py` (v2.6.0), `bands_config.py` (v2.4.1), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`».

**Также:** ответ по Arctic Monkeys — намеренно ли убраны `include_singles` / `linked`.

### 13.2. Для других задач

- `scripts/discover_flow.py` (v1.0), `discover_artist.py` (v4.0), `artist_search.py` (v1.0) — для discover.
- `scripts/classical_*.py` (5 модулей v5.x), `artist_search.py` — для classical.
- `main.py`, `utils/input_helpers.py` (v1.2), `utils/artist_utils.py` (v3.3), `utils/artist_cache.py` (v3.3), `core/spotify_client.py`.

---

## 14. Открытые вопросы

**Bands:**
- **Arctic Monkeys JSON (сессия 24):** убраны `include_singles` и `linked` — **намеренно?** Если случайно — вернуть.
- **`Why'd You Only Call Me...`** — `no_spotify_match` принят. Не чинить.
- **Submarine (Alex Turner)** — `skip_reason: null` в кэше. Не выиграет у Come Closer (2011) до ~2030. Ждём старения.
- **St. Vincent** (P8) — URL в `name`, переставить.
- **The White Stripes** (P8 дубль) — удалить.
- **The Beatles** — `group`/`priority`.
- **Артефакт в кэше:** ручная запись `'arctic monkeys||why'd you only call me when you're high'` (с апострофами) — мёртвый груз.

**Classical:**
- Лимит треков 200 — отложено.

**Spotify:**
- `playlist_change_details` для чужих/публичных — не проверяли.

---

## 15. Стиль работы

- **Полные файлы** при изменении (**не патчи, не фрагменты**). Подтверждено **шесть раз**.
- **`.bak` + `diff`** после каждого изменения (git нет).
- **Смоук-тест на реальных данных**.
- **Один шаг за раз**, не смешивать рефакторинг с логикой.
- **Диагностика, а не гадание.**

---

## 16. Банк идей

- **Авто-фильтр промо-синглов** — отложено.
- **Ротация** — закрыто (`last_play ASC`).
- **Идеи v2.0.3+** для bands: `--min-tracks`, `--no-deluxe`, `--year-range`, расшифровка `p4`–`p8`.
- **Отложено по классике:** `allowed_album_ids`, Bach, лимит треков 200 (y/n).

### 🆕 Дообогатить БД годом релиза

**Проблема:** в PostgreSQL (таблица `scrobbles` или отдельная `album_metadata`) нет года релиза. Сейчас год берётся из Spotify API (`album.get('release_date')`) — это:
- требует API-запроса (кэшируется в `artist_albums`),
- не работает для `bands_reminder`, где данные из БД (только `album`, `last_play`, `plays`).

**Что даст:**
- **Bands:** можно точнее схлопывать версии (`_collapse_album_versions` сейчас по `normalize(album)` — схлопывает `Album` и `Album (Live)`). С годом можно различать live-версии по году.
- **Аналитика:** «какие альбомы какого года я слушаю».
- **Discover / Classical:** меньше зависимости от Spotify API для сортировки.

**Как заполнять:**
- Один прогон `artist_albums` для каждого артиста из `bands_to_listen.json` + discovery.
- `UPDATE scrobbles SET release_year = ... WHERE artist = ... AND album = ...` — сопоставление через `normalize`/`album_matches`.
- Или отдельная таблица `album_metadata(artist, album, release_date, spotify_album_id)` — не трогает `scrobbles`.

**Оценка:** ~2–3 часа (миграция + скрипт заполнения + чтение года из БД).

---

## 17. 🎯 Задачи на следующие сессии (приоритет)

1. **Bands LIVE P5** — cached-прогон → сверить → LIVE. После сброса API (сейчас 589/500).
2. **Уточнить JSON Arctic Monkeys** — `include_singles`/`linked` намеренно убраны?
3. **St. Vincent / White Stripes P8** — пользователь сам.
4. **Дообогатить БД годом релиза** (§16) — отдельная задача, ~2–3 часа.
5. **Classical track limit 200, y/n** — отложено.
6. **`Why'd You Only Call Me...`** — закрыто.

---

**Готово к продолжению.** 🎯

**Короткий путь в новом чате:**
1. **Приложи это саммари** (v3.20) первым сообщением.
2. **Приложи 5 файлов** (§13.1): `bands_flow.py` (v1.0), `bands_reminder.py` (v2.6.0), `bands_config.py` (v2.4.1), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`.
3. **Напиши:** «Готовим Bands LIVE P5. Файлы приложены. Arctic Monkeys JSON — [намеренно / случайно убрал linked+include_singles]».
4. Ассистент прочитает §11, §13.1, начнёт с cached-прогона P5.

**Сессия 25 закрыта полностью. B (artist_search.py) + A (discover_flow.py) выполнены. Логика 1:1, smoke-test через `main.py` → 7/8 пройден. Следующая задача — Bands LIVE P5, в банк добавлена «Дообогатить БД годом релиза».** 👍