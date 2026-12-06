# Анализ SUMMARY.md v3.20 → v3.21

## Что устарело с момента v3.20

### 1. **БД обновлена** — колонка `release_year`
- §16 «Дообогатить БД годом релиза» — **закрыто**. Теперь задача «использовать в коде».
- §14 — ссылки на release_year нет.
- §17 — приоритет «Дообогатить БД» устарел.
- §13.1 — не запрашиваются файлы для работы с release_year.

### 2. **Git инициализирован** (2026-12-06)
- §15 «`.bak` + `diff` (git нет)» — **устарело**. Git теперь есть.
- §9 «НЕ забывать `rm __pycache__` при замене `.py`» — можно заменить на «`PYTHONDONTWRITEBYTECODE=1` или `python3 -B`».
- §10 — уроки про stale `.pyc` остаются валидными, но контекст изменился.
- `.bak` файлы — теперь в `.gitignore`, не в git. Нет смысла упоминать про `.bak`.

### 3. **README.md и CHANGELOG.md созданы**
- §2 — не упомянуты.
- §13 — не запрашиваются.

### 4. **API и задачи устарели**
- §0 «API: ~589/500 (118%)» — на 2026-12-06 давно сбросился.
- §0 «Следующая задача — Bands LIVE P5» — устарело.
- §17 — приоритеты съехали.

### 5. **Мелочи**
- §2.5 Utils — нет `utils/playlist_cache.py` (v?), `utils/console_colors.py` версия указана неточно.
- §9 — нет блока про секреты (`.env`, `.spotify_cache`).
- §14 — мёртвая запись в кэше (`arctic monkeys||why'd...` с апострофами) — можно почистить или пометить.
- §16 «Авто-фильтр промо-синглов» — не упомянут в §17, но остаётся в банке.
- §11 «Шаблон рефакторинга» — можно уточнить, что `_flow.py` — паттерн для трёх модулей (bands, discover, classical).

---

## Полный обновлённый файл — `SUMMARY.md` v3.21

```markdown
# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.21

**Дата обновления:** 2026-12-06 (сессия 26: git + README + CHANGELOG + release_year в БД)
**Заменяет:** v3.20 от 2026-11-30

> 🆕 **Для нового чата:** в саммари **нет полного кода**. **Запроси у пользователя** файлы по выбранной задаче — см. §13. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

**Состояние после сессии 26:**

### Инфраструктура
- **Git инициализирован** (2026-12-06). Репозиторий:
  `https://github.com/Becarefulangry/spotify_playlist_reader` (private).
- **`.gitignore`** — исключены: `.env`, `.spotify_cache`, `venv/`, `__pycache__`, `cache/`, `*.bak`, `Summary/`.
- **`README.md`** — обзор проекта для «входа» (~155 строк).
- **`CHANGELOG.md`** — история версий `v3.1 → v3.20` + `[DB schema]`.
- **`SUMMARY.md`** — этот файл (v3.21).
- **`requirements.txt`** — минимальный состав: `spotipy`, `psycopg2-binary`, `python-dotenv`, `requests`.

### БД
- Таблица `scrobbles` расширена: `id, artist, album, track, play_date, release_year`.
- Задача «Дообогатить БД годом релиза» — **закрыта**.

### Bands (без изменений с v3.20)
- `bands_config.py` v2.4.1, `bands_flow.py` v1.0, `bands_reminder.py` v2.6.0,
  `bands_dialogs.py` v2.4.0, `bands_spotify.py` v2.3.0.
- JSON: 98 enabled / 101 записей. ⚠️ Arctic Monkeys потерял `include_singles` + `linked` — уточнить (§14).
- Кэш: **1392–1393 записи** `album_lookup.json`.

### Discover / Classical
- `discover_flow.py` v1.0, `discover_artist.py` v4.0, `discover_playlist.py` v3.9.
- `classical_discover.py` v5.1, `classical_playlist.py` v5.1.
- `artist_search.py` v1.0 (общий `find_artist`).

### Utils
- `input_helpers.py` v1.2 — `_MULTI_CHOICE_PROMPT`.

### API / Плейлисты
- API: **неизвестно на 2026-12-06** — давно сбросился после v3.20. Перед LIVE — проверить.
- Плейлисты: Bands (141), Karajan (69), Rachmaninoff (138), Suede (56), Kaidi Tatham (8).

**🎯 Следующая активная задача — использовать `release_year` в коде.**

**Порядок для нового чата:**
1. **Запросить 4 файла** (§13.1): `bands_db.py`, `bands_flow.py` (v1.0), `bands_config.py` (v2.4.1), `data/bands_to_listen.json`.
2. **Прочитать §11** (bundle / collapse / рефакторинг) + §16 (release_year).
3. **cached-прогон** (dry-run) → проверить, что ничего не сломалось.
4. **Реализовать `release_year` в `_collapse_album_versions`** (§16).

**Банк идей:** Bands LIVE P5 (отложен, API сброшен), авто-фильтр промо-синглов.

---

## 1. Что сделано в сессии 26

### 1.1. Git инициализирован — закрыт

**Цель:** перевести проект на версионный контроль.

**Сделано:**
- `git init`, `.gitignore` с секретами.
- Первый коммит (`initial commit`).
- `git remote add origin https://github.com/Becarefulangry/spotify_playlist_reader.git` (private).
- **`.gitignore`** исключает: `.env`, `.spotify_cache`, `venv/`, `__pycache__`,
  `cache/`, `*.bak`, `*.bak.*`, `Summary/`, `*.pyc`, `*.log`, `.vscode/`, `.idea/`.
- **В git попали:** `README.md`, `CHANGELOG.md`, `SUMMARY.md`, `.env.example`,
  `.gitignore`, `requirements.txt`, `main.py`, `scripts/*.py`, `core/`, `utils/`,
  `data/bands_to_listen.json`.

**⚠️ Важно:**
- **`.spotify_cache`** был в первом коммите (ошибка) — **удалён** `git rm --cached`,
  файл остался на диске, но больше не отслеживается.
- `.bak` файлы — в `.gitignore`, не в git. Локально их можно удалить.
- `cache/` целиком в `.gitignore` — кэш накапливается только локально.

### 1.2. `README.md` — закрыт

**Цель:** обзор проекта для «входа» (человек или новый чат).

**Содержит (~155 строк):**
- Что умеет (три направления: Bands, Discover, Classical + utils).
- Установка (`venv`, `requirements.txt`, `.env`).
- Запуск (`python3 -B main.py`, механика `run_script`).
- Структура `scripts/` (25 плоских модулей).
- Кэш и данные (таблица с «в git?»).
- API-бюджет (визуальный `DAILY_SOFT_LIMIT=500` vs реальное скользящее окно 3–4 ч, ~600–800).
- Секреты (`.env`, `.spotify_cache` — никогда в git).
- Ссылки на `SUMMARY.md` и `CHANGELOG.md`.
- Статус проекта.

### 1.3. `CHANGELOG.md` — закрыт

**Цель:** история версий для «через полгода вспомнить, что было».

**Содержит:**
- Заголовок + `[DB schema]` (2026-12-06) — release_year.
- Полная хронология `v3.20 → v3.1` + архив «До v3.1».
- Сводка «Эволюция проекта» в начале (6 фаз).
- Соглашение о версиях: `vX.Y.Z` — **внутренняя** версия модуля, не git-тег.

### 1.4. БД: `release_year` — закрыт

**Проблема:** в PostgreSQL не было года релиза. Сейчас год берётся из Spotify API —
требует запроса, кэшируется в `artist_albums`, не работает для `bands_reminder`.

**Решение:** добавлена колонка `release_year` в `public.scrobbles`.
Схема: `id, artist, album, track, play_date, release_year`.

**Следующий шаг (§16):** использовать `release_year` в коде — например,
для точного схлопывания версий в `_collapse_album_versions` (сейчас по
`normalize(album)` склеивает `Album` и `Album (Live)` — с годом можно
различать live-версии по году).

### 1.5. Recap сессии 25

- B: `find_artist` → `artist_search.py` (общий для discover и classical).
- A: `refresh_discover_results` + `handle_all_processed` → `discover_flow.py`.
- `discover_artist.py` v4.0 (тонкая точка входа).

### 1.6. Recap сессии 24

- Fix: `_collapse_album_versions` (v2.5.1, MAX(`last_play`)).
- Рефакторинг `bands_reminder.py` v2.5.1 → v2.6.0 (`bands_flow.py`).

### 1.7. Recap сессии 23

- Bundle = 1 слот (v2.5.0).
- URL→id + canonical order + multi-line linked (`dump_bands_json` v2.4.1).
- `[2] Заменить` в classical (v5.1).

---

## 2. Структура проекта (полная)

**25 плоских модулей в `scripts/` + core + utils + main.py.**

### 2.1. Bands (7 модулей)

| Файл | Версия | Что содержит |
|---|---|---|
| `bands_config.py` | v2.4.1 | пути, лимиты, регексы, `extract_artist_id` (URL или 22 base62), `get_artist_id`, `get_artist_linked`, `resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`, `normalize`, `album_matches`, `is_low_priority_album`, `get_artist_group/priority/include_singles`, `filter_artists`, `_ordered_dict`, `_format_one_line`, `dump_bands_json` |
| `bands_db.py` | — | `query_db_for_artist` (SQL) |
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

### 2.6. Инфраструктура (корень)

- `README.md` — обзор проекта (~155 строк).
- `CHANGELOG.md` — история версий (`v3.1 → v3.20` + `[DB schema]`).
- `SUMMARY.md` — этот файл (v3.21).
- `.gitignore` — секреты, `cache/`, `*.bak`, `Summary/`, `__pycache__`.
- `.env.example` — шаблон ключей.
- `requirements.txt` — `spotipy`, `psycopg2-binary`, `python-dotenv`, `requests`.
- `data/bands_to_listen.json` — список артистов + бандлы.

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

**Список `skip_reason`:** `'сингл (album_type)'`, `'live-альбом'`, `'саундтрек'`,
`'демо/ауттейки'`, `'все треки ремиксы'`, `'сингл'`, `'сингл (manual skip)'`,
`'no_spotify_match'`, `null` (matched).

**`single_manual: 'include'`** — «взять всегда».

**Инвалидация при `include_singles=True`:** только `'сингл (album_type)'` + `total_tracks>=2`.

---

## 6. `data/bands_to_listen.json`

**98 enabled / 101 записей.**

**Формат после v2.4.1:** canonical order + multi-line linked.

**Схема top-level:** `{name, enabled, group, priority, include_singles, url, id, linked}`.
**Схема linked:** `{name, enabled, include_singles, url, id}`.

**⚠️ Изменение в JSON (сессия 24):** у Arctic Monkeys **`include_singles` отсутствует**
и **`linked` пустой**. Уточнить (§14).

**2 бага данных:** St. Vincent (P8, URL в `name`), The White Stripes (P8 дубль).

---

## 7. API-бюджет

**На 2026-12-06 — неизвестно.** После v3.20 (было 589/500) прошло больше недели,
скорее всего сбросился. Перед LIVE — проверить.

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

**Следующий LIVE P5** — перезапишет Bands (7 артистов, ~64 трека). Отложен.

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
- **Collapse:** не менять `normalize` без отдельного решения. С `release_year`
  — можно улучшать (§16), но **отдельная задача**.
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
  `rm __pycache__` — по ситуации, если подозрение на stale `.pyc`.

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
- **Вынос `refresh_discover_results` + `handle_all_processed` в `discover_flow.py` (сессия 25):**
  по образцу `bands_flow.py`, логика 1:1.
- **🆕 Git-гигиена (сессия 26):** `.gitignore` — до первого `git add`. Секреты
  (`.env`, `.spotify_cache`) — никогда в git, даже в private. Проверка: `git status`
  перед каждым `git add` + `git show --stat HEAD` после.
- **🆕 `release_year` в БД (сессия 26):** следующий шаг — использовать в коде,
  начиная с `_collapse_album_versions` (§16).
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
`artist_search.py` (v1.0). Планируется ли `classical_flow.py`? — нет,
`classical_discover.py` v5 уже тонкий (~500 строк после сессии 23).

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

> **⚠️ Саммари v3.21 не содержит полных скриптов.**

### 13.1. Для `release_year` в коде — **ПЕРВЫМ ДЕЛОМ**

1. **`scripts/bands_db.py`** — SQL (`query_db_for_artist`), куда добавлять `release_year`.
2. **`scripts/bands_flow.py`** — v1.0, `_collapse_album_versions` — куда добавлять
   логику с годом.
3. **`scripts/bands_config.py`** — v2.4.1, `normalize` / `album_matches` — для
   решения «схлопывать или нет».
4. **`data/bands_to_listen.json`** — для проверки, что не сломается.

**Формат:** «Пришли целиком: `bands_db.py`, `bands_flow.py` (v1.0),
`bands_config.py` (v2.4.1), `data/bands_to_listen.json`».

### 13.2. Для Bands LIVE P5 (отложено)

- `bands_flow.py` (v1.0), `bands_reminder.py` (v2.6.0), `bands_config.py` (v2.4.1),
  `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`.

### 13.3. Для других задач

- `scripts/discover_flow.py` (v1.0), `discover_artist.py` (v4.0), `artist_search.py` (v1.0).
- `scripts/classical_*.py` (5 модулей v5.x).
- `main.py`, `utils/input_helpers.py` (v1.2), `utils/artist_utils.py` (v3.3),
  `utils/artist_cache.py` (v3.3), `core/spotify_client.py`.

---

## 14. Открытые вопросы

**Bands:**
- **Arctic Monkeys JSON (сессия 24):** убраны `include_singles` и `linked` —
  **намеренно?** Если случайно — вернуть.
- **`Why'd You Only Call Me...`** — `no_spotify_match` принят. Не чинить.
- **Submarine (Alex Turner)** — `skip_reason: null` в кэше. Не выиграет у
  Come Closer (2011) до ~2030. Ждём старения.
- **St. Vincent** (P8) — URL в `name`, переставить.
- **The White Stripes** (P8 дубль) — удалить.
- **The Beatles** — `group`/`priority`.
- **Артефакт в кэше:** ручная запись `'arctic monkeys||why'd you only call me when you're high'`
  (с апострофами) — мёртвый груз. Правильный ключ (`...whyd...`) уже есть от
  `cache_store_no_match`. Можно почистить вручную — не мешает.

**Classical:**
- Лимит треков 200 — отложено.

**Spotify:**
- `playlist_change_details` для чужих/публичных — не проверяли.

**Git:**
- `.spotify_cache` был в первом коммите (ошибка) — удалён `git rm --cached`,
  но **история коммита** его содержит. Репозиторий **private**, риск утечки
  минимальный. Если станет публичным — пересоздать репозиторий.

---

## 15. Стиль работы

- **Полные файлы** при изменении (**не патчи, не фрагменты**). Подтверждено **семь раз**.
- **`.bak` + `diff`** — **больше не нужно**, git инициализирован (2026-12-06).
  Используй `git diff` и `git log`.
- **Смоук-тест на реальных данных**.
- **Один шаг за раз**, не смешивать рефакторинг с логикой.
- **Диагностика, а не гадание.**

---

## 16. Использовать `release_year` в коде

**Состояние:** колонка `release_year` добавлена в `public.scrobbles` (сессия 26).
Задача — **использовать в коде**.

**Что даст:**
- **Bands:** точнее схлопывать версии в `_collapse_album_versions`. Сейчас
  группировка по `(artist_id, normalize(album))` склеивает `Album` и `Album (Live)`.
  С `release_year` можно различать live-версии по году.
- **Аналитика:** «какие альбомы какого года я слушаю».
- **Discover / Classical:** меньше зависимости от Spotify API для сортировки.

**Оценка:** ~1 час (правка `query_db_for_artist` + `_collapse_album_versions`
+ fallback на Spotify, если `release_year` = NULL).

**Открытые вопросы:**
- Что делать, если `release_year` = NULL? (fallback на Spotify API — 1 API на альбом).
- Схлопывать ли `Album` и `Album (Live)` **одного года**? (нет, разные записи).
- Схлопывать ли `Album (Deluxe)` и `Album` **одного года**? (да, это одна студийная работа).
- Как обновлять `release_year` при появлении новых scrobbles? (при `INSERT`, если NULL
  — фоном через Spotify API, но это отдельная задача).

**План:**
1. `bands_db.py` — добавить `release_year` в SQL (`SELECT ... release_year ...`).
2. `bands_flow.py` — `_collapse_album_versions` использовать `release_year` как
   tie-breaker: если `normalize` совпадает и `release_year` разный — не схлопывать.
3. `bands_config.py` — если нужен `normalize` вариант «без live» для отдельных групп.

---

## 17. 🎯 Задачи на следующие сессии (приоритет)

1. **Использовать `release_year` в коде** (§16) — ~1 час.
2. **Уточнить JSON Arctic Monkeys** — `include_singles`/`linked` намеренно убраны?
3. **Bands LIVE P5** — cached-прогон → сверить → LIVE. После сброса API (проверить).
4. **St. Vincent / White Stripes P8** — пользователь сам.
5. **Classical track limit 200, y/n** — отложено.
6. **`Why'd You Only Call Me...`** — закрыто, не чинить.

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
1. **Приложи это саммари** (v3.21) первым сообщением.
2. **Приложи 4 файла** (§13.1): `bands_db.py`, `bands_flow.py` (v1.0),
   `bands_config.py` (v2.4.1), `data/bands_to_listen.json`.
3. **Напиши:** «Реализуем `release_year` в `_collapse_album_versions`.
   Файлы приложены. Arctic Monkeys JSON — [намеренно / случайно убрал linked+include_singles]».
4. Ассистент прочитает §11, §13.1, §16, начнёт с плана.

**Сессия 26 закрыта. Git, README, CHANGELOG — готовы. `release_year` в БД — есть.
Следующая задача — использовать `release_year` в коде. Bands LIVE P5 — отложен.**
```

---

## Что изменилось от v3.20 → v3.21

| Что | Было (v3.20) | Стало (v3.21) |
|---|---|---|
| §0 «API» | 589/500 (118%) | «неизвестно, сбросился» |
| §0 «Следующая задача» | Bands LIVE P5 | release_year в коде |
| §1 | Recap 22–25 | + recap 26 (git + README + CHANGELOG + release_year) |
| §2 | Только `scripts/` + utils | + инфраструктура (`.gitignore`, `requirements.txt`, `README.md`, `CHANGELOG.md`) |
| §9 | «НЕ забывать `rm __pycache__`» | «`python3 -B` или `PYTHONDONTWRITEBYTECODE=1`» |
| §9 | нет про git | **блок «Инфраструктура (git)»** — не коммитить секреты |
| §10 | — | + «Git-гигиена», + «release_year» |
| §11 | Шаблон рефакторинга | + уточнение, что `*_flow.py` применён к трём модулям |
| §13 | — | **ПЕРВЫМ ДЕЛОМ — release_year** (4 файла) |
| §14 | нет про git | + про `.spotify_cache` в истории первого коммита |
| §15 | «`.bak` + `diff` (git нет)» | «**git есть** с 2026-12-06» |
| §16 | «Дообогатить БД годом релиза» | **«Использовать `release_year` в коде»** (задача была закрыта) |
| §17 | Bands LIVE P5 — приоритет 1 | release_year — приоритет 1, Bands LIVE P5 — отложен |

**Длина:** было ~400 строк, стало ~430 (+30, но с заменой больших блоков).