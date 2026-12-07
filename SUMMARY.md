# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.22

**Дата обновления:** 2026-12-07 (сессия 26 закрыта: release_year в коде + git-инфраструктура)
**Заменяет:** v3.21 от 2026-12-06

> 🆕 **Для нового чата:** в саммари **нет полного кода**. **Запроси у пользователя** файлы по выбранной задаче — см. §13. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

**Состояние после сессии 26:**

### Инфраструктура
- **Git инициализирован** (2026-12-06). Репозиторий:
  `https://github.com/Becarefulangry/spotify_playlist_reader` (private).
- **История коммитов:**
  - `88cfa20` — `feat: release_year из БД в matched (v2.4.2/v1.1)`.
  - `1f26dde` — `feat: release_year из БД в cand/matched (CHANGELOG)`.
  - `aecf78f` — `docs: update README, CHANGELOG, SUMMARY (v3.21)`.
- **`.gitignore`** — исключены: `.env`, `.spotify_cache`, `venv/`, `__pycache__`, `cache/`, `*.bak`, `Summary/`.
- **`README.md`, `CHANGELOG.md`, `SUMMARY.md`, `requirements.txt`, `.env.example`** — в git.
- **Git-пейджер:** `git config --global core.pager cat` (чтобы `less` не залипал в терминале).
- **`requirements.txt`** — минимальный состав: `spotipy`, `psycopg2-binary`, `python-dotenv`, `requests`.

### БД
- Таблица `scrobbles` расширена: `id, artist, album, track, play_date, release_year`.
- **`release_year` заполнено на 0.4%** (2089 / 500849). Заполнение — отдельная задача,
  идёт параллельно в другом чате (MusicBrainz → Deezer → Discogs → Spotify).
- **Возврат к `_collapse_album_versions` с `album_type`** — **январь 2027**
  (нужны данные в БД + новая колонка `album_type`).

### Bands
- `bands_config.py` **v2.4.2** — SQL получает `MAX(release_year)`.
- `bands_db.py` **v1.1** — `release_year` в `cand`.
- `bands_flow.py` **v1.1** — `db_release_year` в `matched`. `_collapse_album_versions`
  **не использует** `release_year` — обоснование в docstring.
- `bands_reminder.py` v2.6.0, `bands_dialogs.py` v2.4.0, `bands_spotify.py` v2.3.0.
- JSON: **121 enabled / 125 записей** (было 98/101 — пользователь добавил много артистов).
  ⚠️ Arctic Monkeys `include_singles: false` — **намеренно** (решение пользователя).
  `linked` восстановлен (Alex Turner, Miles Kane, The Last Shadow Puppets).
- Кэш: **1662 записи** `album_lookup.json` (было 1392–1393).

### Discover / Classical
- `discover_flow.py` v1.0, `discover_artist.py` v4.0, `discover_playlist.py` v3.9.
- `classical_discover.py` v5.1, `classical_playlist.py` v5.1.
- `artist_search.py` v1.0 (общий `find_artist`).

### Utils
- `input_helpers.py` v1.2 — `_MULTI_CHOICE_PROMPT`.

### API / Плейлисты
- API: **45/500 (9%)** на 2026-12-07 после dry-run P1 — сброшен после v3.20.
- Плейлисты: Bands (141), Karajan (69), Rachmaninoff (138), Suede (56), Kaidi Tatham (8).

**🎯 Следующая активная задача — Bands LIVE P5** (отложен, сегодня не делаем).

**Порядок для нового чата:**
1. **Запросить 5 файлов** (§13.1): `bands_flow.py` (v1.1), `bands_reminder.py` (v2.6.0),
   `bands_config.py` (v2.4.2), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`.
2. **Прочитать §11** (bundle / collapse / рефакторинг).
3. **cached-прогон P5** → сверить → LIVE.

**Банк идей:**
- **Заполнить БД `release_year`** — идёт параллельно, **январь 2027**.
- **`_collapse_album_versions` с `album_type`** — **январь 2027** (нужны данные).
- **Авто-фильтр промо-синглов** — отложено.

---

## 1. Что сделано в сессии 26

### 1.1. Git-инфраструктура — закрыт

**Цель:** перевести проект на версионный контроль.

**Сделано:**
- `git init`, `.gitignore` с секретами.
- `git remote add origin https://github.com/Becarefulangry/spotify_playlist_reader.git` (private).
- **`.gitignore`** исключает: `.env`, `.spotify_cache`, `venv/`, `__pycache__`,
  `cache/`, `*.bak`, `*.bak.*`, `Summary/`, `*.pyc`, `*.log`, `.vscode/`, `.idea/`.
- **В git попали:** `README.md`, `CHANGELOG.md`, `SUMMARY.md`, `.env.example`,
  `.gitignore`, `requirements.txt`, `main.py`, `scripts/*.py`, `core/`, `utils/`,
  `data/bands_to_listen.json`.
- **`.spotify_cache`** был в первом коммите (ошибка) — **удалён** `git rm --cached`.
  Файл остался на диске, но больше не отслеживается. ⚠️ В **истории коммита** он
  остаётся. Репозиторий **private**, риск минимальный. Если станет публичным —
  пересоздать репозиторий.
- **Git-пейджер:** `git config --global core.pager cat`. `less` залипал в терминале
  после `git log` / `git show` без `--no-pager`. Теперь просто листается.

### 1.2. `README.md` — закрыт

**Содержит (~155 строк):**
- Что умеет (три направления: Bands, Discover, Classical + utils).
- Установка (`venv`, `requirements.txt`, `.env`).
- Запуск (`python3 -B main.py`, механика `run_script`).
- Структура `scripts/` (25 плоских модулей).
- Кэш и данные (таблица с «в git?»).
- API-бюджет (визуальный `DAILY_SOFT_LIMIT=500` vs реальное скользящее окно 3–4 ч, ~600–800).
- Секреты (`.env`, `.spotify_cache` — никогда в git).
- Ссылки на `SUMMARY.md` и `CHANGELOG.md`.

### 1.3. `CHANGELOG.md` — закрыт

**Содержит:**
- `[DB schema]` (2026-12-06) — release_year.
- `[v3.21]` (2026-12-07) — release_year в коде (инфраструктура).
- Полная хронология `v3.20 → v3.1` + архив «До v3.1».
- Сводка «Эволюция проекта» в начале (6 фаз).
- Соглашение о версиях: `vX.Y.Z` — **внутренняя** версия модуля, не git-тег.

### 1.4. `release_year` в БД — закрыт (сессия 26, ранее)

Добавлена колонка `release_year` в `public.scrobbles`.
Схема: `id, artist, album, track, play_date, release_year`.
Заполнено на **0.4%** (2089 / 500849).

### 1.5. `release_year` в коде — закрыт (сессия 26, инфраструктура)

**Сделано:**
- `bands_config.py` **v2.4.2** — SQL `SQL_ALBUMS_FOR_ARTIST` получает
  `MAX(release_year) AS release_year`.
- `bands_db.py` **v1.1** — `query_db_for_artist` кладёт `release_year`
  в `cand` (int или None).
- `bands_flow.py` **v1.1** — `process_artist` кладёт `db_release_year`
  в `result['matched']`.
- **`_collapse_album_versions` НЕ использует** `release_year` — обоснование
  в docstring: `normalize()` убирает любые скобки, без `album_type` в БД
  нельзя отличить remaster от live по году. Разделение по году сломает
  работающий фикс v2.5.1 (`Album` 1987 + `Album (Remaster)` 2018 = одна
  работа, схлопнуть; `Album` 1987 + `Album (Live)` 2020 = разные, не схлопывать).

**Проверено:**
- Dry-run P1: `matched['db_release_year'] = None` у Miles Kane
  `First Of My Kind EP` (в БД не заполнено). Цепочка работает, ошибок нет.
- Кэш не инвалидируется (`release_year` не влияет на ключ).

**Возврат к `_collapse_album_versions` с `album_type` — январь 2027.**

### 1.6. Recap сессии 25

- B: `find_artist` → `artist_search.py` (общий для discover и classical).
- A: `refresh_discover_results` + `handle_all_processed` → `discover_flow.py`.
- `discover_artist.py` v4.0 (тонкая точка входа).

### 1.7. Recap сессии 24

- Fix: `_collapse_album_versions` (v2.5.1, MAX(`last_play`)).
- Рефакторинг `bands_reminder.py` v2.5.1 → v2.6.0 (`bands_flow.py`).

### 1.8. Recap сессии 23

- Bundle = 1 слот (v2.5.0).
- URL→id + canonical order + multi-line linked (`dump_bands_json` v2.4.1).
- `[2] Заменить` в classical (v5.1).

---

## 2. Структура проекта (полная)

**25 плоских модулей в `scripts/` + core + utils + main.py.**

### 2.1. Bands (7 модулей)

| Файл | Версия | Что содержит |
|---|---|---|
| `bands_config.py` | **v2.4.2** | пути, лимиты, регексы, `extract_artist_id` (URL или 22 base62), `get_artist_id`, `get_artist_linked`, `resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`, `normalize`, `album_matches`, `is_low_priority_album`, `get_artist_group/priority/include_singles`, `filter_artists`, `_ordered_dict`, `_format_one_line`, `dump_bands_json`, `SQL_ALBUMS_FOR_ARTIST` (с `MAX(release_year)`) |
| `bands_db.py` | **v1.1** | `query_db_for_artist` (SQL, `release_year` в `cand`) |
| `bands_cache.py` | — | `album_lookup.json`: `load/save/clear`, `make_cache_key`, `cache_lookup/store_skip/store_no_match/store_match` |
| `bands_spotify.py` | v2.3.0 | `_api_tick/reset`, `_format_api_line`, `_call_with_429_retry` (fast-fail 429 > 300с), `find_album_on_spotify(include_singles)`, `get_track_info`, `update_playlist_description` |
| `bands_dialogs.py` | v2.4.0 | `PRIORITY_LABELS`, `ask_single_decision` (y/n/a/s), `_ask_int`, `_ask_priorities`, `_format_artist_preview`, `print_groups/priorities`, `build_args_interactive` |
| `bands_flow.py` | **v1.1** | `_collect_bundle_artists`, `_collapse_album_versions`, `process_artist` (`db_release_year` в `matched`), `_apply_names` |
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
| `discover_flow.py` | v1.0 (`refresh_discover_results`, `handle_all_processed`) |
| `discover_artist.py` | v4.0 (тонкая точка входа: `main()`) |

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
| `artist_search.py` | v1.0 | `find_artist(reader)` — общий для discover и classical |

### 2.5. Core + Utils + точки входа

**`main.py`** (корень) — точка входа, `run_script()`, `input_helpers.patch()`.
**`core/spotify_client.py`** — `SpotifyPlaylistReader`.
**`utils/`:**
- `console.py` v1.0 (`con`) — цвета для discover / classical.
- `console_colors.py` v1.0 (`cc`) — цвета для bands. **Не унифицировать.**
- `input_helpers.py` v1.2 — `_MULTI_CHOICE_PROMPT`, фикс «Не понял «a»».
- `artist_utils.py` v3.3, `artist_cache.py` v3.3, `db_cache.py`,
  `progress_bar.py`, `spotify_client.py`, `playlist_cache.py` — не трогать.

### 2.6. Инфраструктура (корень, git)

- `README.md` — обзор проекта (~155 строк).
- `CHANGELOG.md` — история версий (`v3.1 → v3.21` + `[DB schema]`).
- `SUMMARY.md` — этот файл (v3.22).
- `.gitignore` — секреты, `cache/`, `*.bak`, `Summary/`, `__pycache__`.
- `.env.example` — шаблон ключей.
- `requirements.txt` — `spotipy`, `psycopg2-binary`, `python-dotenv`, `requests`.
- `data/bands_to_listen.json` — список артистов + бандлы.

---

## 3. Bands: логика `process_artist` (v2.6.0 + v1.1, в `bands_flow.py`)

**Шаги:**
1. `_collect_bundle_artists` — parent + enabled linked.
2. `query_db_for_artist` для каждого → `all_candidates` (с `release_year`).
3. `_collapse_album_versions` — группировка по `(artist_id, normalize(album))`,
   MAX(`last_play`). **Не использует `release_year`** (см. §1.5).
4. Сортировка по `(last_play, album) ASC`.
5. Цикл до первого matched (кэш / свежий поиск / синглы / is_low_priority / return).
6. Конец — `status='no_spotify_match'`.

**Matched** получает `db_release_year` (int или None).

---

## 4. Bundle + collapse (детали)

См. v3.19 §4.

**`release_year` в `_collapse_album_versions`** — **отложено до января 2027**.
Нужна колонка `album_type` в `scrobbles` (studio / live / remaster / compilation).
С `album_type` можно отличить `Album` (studio) + `Album (Remaster)` (studio) —
схлопнуть, от `Album` (studio) + `Album (Live)` (live) — не схлопывать.

---

## 5. Кэш `album_lookup.json`

**1662 записи.** `version=1`. (Было 1392–1393 в v3.20 — пользователь добавил артистов.)

**Список `skip_reason`:** `'сингл (album_type)'`, `'live-альбом'`, `'саундтрек'`,
`'демо/ауттейки'`, `'все треки ремиксы'`, `'сингл'`, `'сингл (manual skip)'`,
`'no_spotify_match'`, `null` (matched).

**`single_manual: 'include'`** — «взять всегда».

**Инвалидация при `include_singles=True`:** только `'сингл (album_type)'` + `total_tracks>=2`.

---

## 6. `data/bands_to_listen.json`

**121 enabled / 125 записей.** (Было 98/101 в v3.20 — пользователь добавил артистов.)

**Формат после v2.4.1:** canonical order + multi-line linked.

**Схема top-level:** `{name, enabled, group, priority, include_singles, url, id, linked}`.
**Схема linked:** `{name, enabled, include_singles, url, id}`.

**Arctic Monkeys:** `include_singles: false` — **намеренное решение пользователя**
(не баг, не восстанавливать). `linked` восстановлен (Alex Turner, Miles Kane,
The Last Shadow Puppets). Dry-run P1 → `First Of My Kind EP` от Miles Kane
(следствие смены флага, ожидаемо).

**2 бага данных:** St. Vincent (P8, URL в `name`), The White Stripes (P8 дубль).

---

## 7. API-бюджет

**45/500 (9%)** на 2026-12-07 после dry-run P1. Сбросился после v3.20 (было 589/500).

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

**Следующий LIVE P5** — перезапишет Bands (7 артистов, ~64 трека). **Отложен**
(сегодня не делаем, дата не назначена).

---

## 9. Что НЕ делать (запреты)

**Bands:**
- НЕ менять `main.py`, регексы, порядок в `is_low_priority_album`.
- НЕ убирать `--max-artists 50`, `ALBUM_MATCH_THRESHOLD=0.85`, `search(limit=10)`.
- НЕ трогать The Beatles, НЕ перезаписывать JSON вручную (только `--normalize-json`),
  НЕ удалять disabled заготовки.
- НЕ запускать LIVE без cached-прогона, НЕ превышать ~350 API/день.
- НЕ инвалидировать `no_spotify_match`, НЕ возвращать `[main_album] + approved_singles`.
- НЕ добавлять флаги в парсер без синхронизации с `build_args_interactive`.
- Bundle: solo **без** `group`/`priority`. Disabled solo — не включать.
- **Collapse:** не менять `normalize` без отдельного решения. `release_year`
  в `_collapse_album_versions` — **только после появления `album_type` в БД**
  (январь 2027).
- **`release_year` в коде:** НЕ использовать в логике, пока данных <50%
  и нет `album_type`. Только отображение / аналитика / future-proof.
- **Рефакторинг v2.6.0:** `process_artist` и хелперы — в `bands_flow.py`.
  `bands_reminder.py` — только точка входа.

**Discover / Classical:**
- НЕ менять порядок в `main()`: `live → group → sort → refresh → batch`.
- НЕ возвращать `try_create_playlist` (403).
- НЕ включать `appears_on` для классики.
- НЕ менять `MAX_SESSION_API_CALLS=100`, `DEFAULT_BATCH_SIZE=30`,
  `DEFAULT_TRACK_LIMIT=200`, `MIN_TRACK_DURATION_MS=31000`.
- `create_or_update_playlist` (discover v3.9, classical v5.1) — append/replace
  разделены. **Не сливать обратно.**
- НЕ пакет `classical/`, НЕ `__init__.py`, НЕ класс-обёртка.
- `refresh_discover_results` / `handle_all_processed` — в `discover_flow.py`.
- Точка входа classical — `scripts/classical_discover.py::main()`.

**Artist_search (v1.0):**
- НЕ трогать `find_artist` — общая для discover и classical. Логика 1:1.
- Если нужна вариативность вывода — параметризовать, но **не дублировать**.

**Инфраструктура (git):**
- **НЕ коммитить** `.env`, `.spotify_cache`, `*.key`, `*.pem`, `secrets.json`.
  Проверка: `git status` перед `git add`.
- **НЕ удалять** `cache/` — это экономия API. Только точечно (`--clear-cache`).
- **НЕ возвращать** `.bak` файлы в git — они в `.gitignore`. Git сам хранит историю.

**Общее:**
- НЕ смешивать рефакторинг с изменением логики.
- НЕ унифицировать `console.py` / `console_colors.py`.
- НЕ импортировать как `from utils.console import con` — только `from utils import console as con`.
- НЕ запускать `python3 -c "import X"` из `scripts/` — проверять из корня или через `main.py`.
- При замене `.py` — `python3 -B` (или `PYTHONDONTWRITEBYTECODE=1` в окружении).

---

## 10. Уроки (полный банк)

- **`builtins.input` может быть monkey-patch'нут.** «Не понял «a»» — в `input_helpers._YN_PROMPT`.
- **Широкие regex — источник тихих багов.** `_MULTI_CHOICE_PROMPT`.
- **Не верить, что фикс сработал, если совпал с другой операцией.**
- **`inspect.getsource` показывает `.py`, runtime идёт в `.pyc`, если mtime
  `.pyc` ≥ mtime `.py`.** С `python3 -B` проблема исключена.
- **`from utils import console as con`, не `from utils.console import con`.**
- **Проверка импорта из `scripts/` — только из корня** с `sys.path.insert`.
- **`[2] Заменить` в classical:** add без дедупа / append с дедупом.
- **Рефакторинг = раскладка, не переписывание.** Копируй **весь блок импортов как был**.
- **`--normalize-json` идемпотентен.**
- **Bundle = 1 слот** (сессия 23). `process_artist` bundle-aware.
- **Collapse (сессия 24):** `_collapse_album_versions` группирует по `normalize(album)`,
  MAX(`last_play`).
- **Рефакторинг bands_reminder → bands_flow (сессия 24).**
- **Вынос `find_artist` в `artist_search.py` (сессия 25):** реальное дублирование
  ~80 строк, один общий модуль.
- **Вынос `refresh_discover_results` + `handle_all_processed` в `discover_flow.py` (сессия 25).**
- **Git-гигиена (сессия 26):** `.gitignore` — до первого `git add`. Секреты
  (`.env`, `.spotify_cache`) — никогда в git, даже в private.
- **`release_year` в БД и в коде (сессия 26):** данные 0.4%. Инфраструктура
  готова, но `_collapse_album_versions` пока не использует. Нужен `album_type`
  в БД (январь 2027).
- **`git show --stat HEAD` показывает только последний коммит.** Чтобы увидеть
  все — `git log --oneline --name-only -N` или `git show --stat <hash>`.
- **`git log` / `git show` открывают `less`** (пейджер). Выйти — `q`.
  Отключить: `git config --global core.pager cat`.
- **`git rm --cached $(git ls-files | grep …)` — опасная команда.** `grep` цепляет
  лишнее (например, `.env.example`). Всегда явно: `git rm --cached <файл>`.
- **`git reset HEAD` сбрасывает весь staging.** Если нужно убрать один файл —
  `git restore --staged <файл>`.
- **Формат изменений — только полные файлы, не патчи.**

---

## 11. Bundle + collapse + рефакторинг — детали

См. v3.19 §11.

**Шаблон рефакторинга (`*_flow.py`):**
1. Создать `*_flow.py` с логикой. Импортирует всё, что нужно.
2. Точка входа импортирует из `*_flow`. Убрать неиспользуемые импорты.
3. Импорт-проверка из корня (`X is Y` → True).
4. Smoke-test побайтово как до рефакторинга.

**Применён к трём модулям:** `bands_flow.py` (v1.0), `discover_flow.py` (v1.0),
`artist_search.py` (v1.0).

---

## 12. Discover / Classical — состояние

### 12.1. Discover (7 модулей + artist_search)

- `discover_config`, `discover_storage`, `discover_filters`, `discover_dialogs` — v3.8.
- `discover_playlist` — v3.9 (append).
- `discover_flow` — v1.0 (refresh + handle).
- `discover_artist` — v4.0 (тонкая точка входа).

**Все крупные модули разложены.** Дальше — только точечные фиксы и фичи.

### 12.2. Classical (5 модулей + artist_search)

- `classical_config`, `classical_storage`, `classical_dialogs` — v5.0.
- `classical_playlist` — v5.1.
- `classical_discover` — v5.1.

**Отложено:** лимит треков 200 (y/n), `allowed_album_ids`, Bach.

---

## 13. Что запросить у пользователя

> **⚠️ Саммари v3.22 не содержит полных скриптов.**

### 13.1. Для Bands LIVE P5 — **ПЕРВЫМ ДЕЛОМ**

1. **`scripts/bands_flow.py`** — v1.1.
2. **`scripts/bands_reminder.py`** — v2.6.0.
3. **`scripts/bands_config.py`** — v2.4.2.
4. **`scripts/bands_dialogs.py`** — v2.4.0.
5. **`data/bands_to_listen.json`** — текущий.

**Формат:** «Пришли целиком: `bands_flow.py` (v1.1), `bands_reminder.py` (v2.6.0),
`bands_config.py` (v2.4.2), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`».

### 13.2. Для других задач

- `scripts/discover_flow.py` (v1.0), `discover_artist.py` (v4.0), `artist_search.py` (v1.0).
- `scripts/classical_*.py` (5 модулей v5.x).
- `main.py`, `utils/input_helpers.py` (v1.2), `utils/artist_utils.py` (v3.3),
  `utils/artist_cache.py` (v3.3), `core/spotify_client.py`.

### 13.3. Для заполнения БД `release_year` (январь 2027)

- `scripts/bands_config.py` (v2.4.2) — SQL, `DB_DSN`.
- `scripts/bands_db.py` (v1.1) — `query_db_for_artist`.
- Скрипт заполнения (писать с нуля).

---

## 14. Открытые вопросы

**Bands:**
- **Arctic Monkeys `include_singles: false`** — **намеренно** (решение пользователя).
  Не восстанавливать. Dry-run P1 → `First Of My Kind EP` от Miles Kane — следствие,
  не баг.
- **`Why'd You Only Call Me...`** — `no_spotify_match` принят. Не чинить.
- **Submarine (Alex Turner)** — `skip_reason: null` в кэше. Не выиграет у
  Come Closer (2011) до ~2030. Ждём старения.
- **St. Vincent** (P8) — URL в `name`, переставить.
- **The White Stripes** (P8 дубль) — удалить.
- **The Beatles** — `group`/`priority`.
- **Артефакт в кэше:** ручная запись `'arctic monkeys||why'd you only call me when you're high'`
  (с апострофами) — мёртвый груз. Правильный ключ (`...whyd...`) уже есть.
  Можно почистить вручную — не мешает.

**Classical:**
- Лимит треков 200 — отложено.

**Spotify:**
- `playlist_change_details` для чужих/публичных — не проверяли.

**Git:**
- `.spotify_cache` был в первом коммите (ошибка) — удалён `git rm --cached`,
  но **история коммита** его содержит. Репозиторий **private**, риск минимальный.
  Если станет публичным — пересоздать репозиторий.

---

## 15. Стиль работы

- **Полные файлы** при изменении (**не патчи, не фрагменты**). Подтверждено **восемь раз**.
- **`.bak` + `diff`** — **больше не нужно**, git инициализирован (2026-12-06).
  Используй `git diff` и `git log`.
- **Смоук-тест на реальных данных**.
- **Один шаг за раз**, не смешивать рефакторинг с логикой.
- **Диагностика, а не гадание.**

---

## 16. Банк задач на январь 2027

### 16.1. Заполнить БД `release_year`

**Состояние:** колонка `release_year` в `public.scrobbles` есть, заполнено 0.4%
(2089 / 500849).

**Заполнение идёт параллельно** (в другом чате) по цепочке:
**MusicBrainz → Deezer → Discogs → Spotify** (что не найдётся — аккуратно
добирается из Spotify).

**Возврат к коду — январь 2027**, когда данных станет >50%.

### 16.2. `_collapse_album_versions` с `album_type`

**Отложено до января 2027.** Нужна:
1. Колонка `album_type` в `scrobbles` (studio / live / remaster / compilation).
2. Заполнение (можно в той же задаче, что `release_year` — из Spotify API
   `album.get('album_type')`).
3. Правка `_collapse_album_versions`: группировать по
   `(artist_id, normalize(album), album_type)`. Тогда:
   - `Album` (studio, 1987) + `Album (Remaster)` (studio, 2018) — схлопнуть
     (один `album_type='album'`).
   - `Album` (studio, 1987) + `Album (Live)` (live, 2020) — не схлопывать
     (`album_type` разный).

**Оценка:** ~1–2 часа кодинга + данные из БД.

---

## 17. 🎯 Задачи на следующие сессии (приоритет)

1. **Bands LIVE P5** — cached-прогон → сверить → LIVE. **Отложен**, дата не назначена.
2. **`SUMMARY.md` v3.22** — этот файл (готов).
3. **`README.md` / `CHANGELOG.md`** — обновить под v3.22 (release_year в коде).
4. **Заполнение БД `release_year` + `album_type`** — идёт параллельно, **январь 2027**.
5. **`_collapse_album_versions` с `album_type`** — **январь 2027** (после данных).
6. **St. Vincent / White Stripes P8** — пользователь сам.
7. **Classical track limit 200, y/n** — отложено.
8. **`Why'd You Only Call Me...`** — закрыто.

**Банк идей (не план):**
- **Авто-фильтр промо-синглов.** Отличить промо (треки на альбоме) от чистого
  сингла. Ломает «первый matched → return», +70 API, расширение кэша.
  Ручной review y/n/a/s покрывает.
- **Ротация** — закрыто (`last_play ASC`).
- **`--min-tracks`, `--no-deluxe`, `--year-range`** для bands.
- **Расшифровка `p4`–`p8`** в `PRIORITY_LABELS` — 1 строка.

---

**Готово к продолжению.** 🎯

**Короткий путь в новом чате:**
1. **Приложи это саммари** (v3.22) первым сообщением.
2. **Приложи 5 файлов** (§13.1): `bands_flow.py` (v1.1), `bands_reminder.py` (v2.6.0),
   `bands_config.py` (v2.4.2), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`.
3. **Напиши:** «Готовим Bands LIVE P5. Файлы приложены».
4. Ассистент прочитает §11, §13.1, начнёт с cached-прогона P5.

**Сессия 26 закрыта полностью. Git-инфраструктура, README, CHANGELOG, SUMMARY — готовы.
`release_year` в БД (0.4%) и в коде (инфраструктура) — есть. Возврат к `_collapse_album_versions`
с `album_type` — январь 2027. Bands LIVE P5 — отложен, дата не назначена.**