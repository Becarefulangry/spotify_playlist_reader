Ниже — полные обновлённые файлы **`SUMMARY.md`** (версия `v3.27`) и **`CHANGELOG.md`** (новый блок `[v3.26]`) с фиксацией закрытой задачи `discover_agent.py` + `main.py` v6, а также готовые команды для коммита и пуша в GitHub.

(Примечание: на твой прошлый вопрос про `Backfill Spotify Metadata` — теперь видно по полному `SUMMARY.md`, что эта задача в нём не упоминается; следующая задача по приоритетам в §16 — `find_tracks_batch_soft` в `db_cache`.)

---

### 1. Полный файл `SUMMARY.md` (`v3.27`)

```markdown
# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.27

**Дата обновления:** 2026-12-14 (сессия 32: discover_agent.py, main.py v6)
**Заменяет:** v3.26 от 2026-12-14

> 🆕 **Для нового чата:** в саммари **нет полного кода**. **Запроси у пользователя** файлы по выбранной задаче — см. §13. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

**Состояние после сессии 32:**

### Инфраструктура / Git
- HEAD: `4e39d40` (`artist_album_list v1.1 + main v5`) → следующий коммит `feat: discover_agent v1.0 + main v6 (пункт 11)`.
- `.gitignore`: `.env`, `.spotify_cache`, `*.bak`, `*.bak.*`, `cache/`, `Summary/`, `venv/`, `__pycache__`.
- `git config --global core.pager cat` — `less` не залипает.
- `scripts/*.bak*` — удалены (сессия 29).

### Bands / Classical (без изменений)
- Bands: `bands_config.py` v2.4.2, `bands_db.py` v1.1, `bands_flow.py` v1.1, `bands_reminder.py` v2.6.0, `bands_dialogs.py` v2.4.0, `bands_spotify.py` v2.3.0.
- Classical: `classical_*` v5.0/v5.1.
- JSON: **121 enabled / 125 записей**. Arctic Monkeys `include_singles: false` — намеренно.
- Кэш `album_lookup.json`: **1662 записи**.

### Discover + Discover Agent (обновлено в сессии 32)
- **`scripts/discover_agent.py` v1.0** — пункт меню **11** «🤖 Discover Agent — пакетный сбор и выгрузка плейлистов». Конфиг `data/artists_to_discover.json`, кэш `cache/discover_agent/{artist_id}.json`. Этап 1 (сбор в кэш с `processed_album_ids`) → Этап 1.5 (построчный список `<artist> — Discover Artist`) → Этап 2 (выгрузка в плейлисты с описанием и отметкой статуса выгрузки).
- `discover_filters.py` **v3.11** — `deduplicate_tracks` без длительности.
- `discover_playlist.py` **v3.11** — `update_playlist_description`, `Enter=200`, append/replace разделены.
- `discover_artist.py` **v4.4**, `discover_config.py` v3.9 (5 режимов), `discover_flow.py` v1.0.
- **`scripts/discover_agent.py` v1.1** — пункт меню **11** «🤖 Discover Agent». На Этапе 1.5 (`print_playlist_names`) сверяет список с существующими плейлистами пользователя через `current_user_playlists`, поднимает отсутствующие наверх и помечает их `🆕 СОЗДАТЬ В SPOTIFY` (существующие — `✅ уже есть в Spotify`).

### Clean Playlist / Db Cache
- `clean_playlist.py` **v1.2** — столбец «Альбом», исключения, word-AND + fuzzy поиск.
- `utils/db_cache.py` **v1.1** — `TRIM` в SQL-нормализации. Фикс артистов с trailing non-word chars (`Patchwork Inc.`, `Sunn O)))`, `M83`, `Lo Moon`, `!!!`). Bands не затронут.

### Album list (сессия 31)
- **`scripts/artist_album_list.py` v1.7** — пункт меню **10** «📋 Album list». Поддерживает ввод «Артист: Альбом» и «Артист - Альбом», нормализацию типографских апострофов/кавычек, прогресс-бар (`ProgressBar` + `Spinner` из `utils/progress_bar.py`), резервный поиск по дискографии артиста (`ArtistCache`, спасает дефисы в названиях вроде `Brudna - Bielizna`), fallback-поиск по треку (`type='track'`), если вместо альбома указан трек, а также локальный кэш резолва `cache/album_list_lookup.json` для экономии API-запросов.
- **`main.py` v6** — пункт **11** `🤖 Discover Agent` (добавлен к пункту 10 `📋 Album list`).

### Utils
- `utils/console.py` v1.0 (`con`), `utils/console_colors.py` v1.0 (`cc`) — **не унифицировать**.
- `utils/input_helpers.py` v1.2 — `_MULTI_CHOICE_PROMPT`.
- `utils/artist_utils.py` v3.3, `utils/artist_cache.py` v3.3, `db_cache.py` v1.1, `progress_bar.py`, `spotify_client.py`, `playlist_cache.py`.

### БД
- `release_year` — **75.4%** (378,371 / 501,567).
- `album_type` — **0.65%** (3,245 / 501,567). `_collapse_album_versions` с `album_type` — **февраль 2027**.

### API / плейлисты
- API: **~494/500 (98%)** на 2026-12-14 (после тестовых прогонов `discover_agent.py`, без 429).
- Реальный usage (dashboard, неделя 2026-12-03→09): 5,123 / 7 дней ≈ **732/день**, без 429.

**🎯 Следующая активная задача — `find_tracks_batch_soft` в `db_cache` (§12.2).**

**Порядок для нового чата:**
1. **Запросить файлы** (§13.2): `utils/db_cache.py` (v1.1), `scripts/clean_playlist.py` (v1.2).
2. **Прочитать §12.2** (`find_tracks_batch_soft` — обёртка над `is_track_listened_soft_multi`).
3. **Реализовать и проверить** на плейлисте с ремастерами / alternate-версиями.

**Банк идей:** `find_tracks_batch_soft` (fuzzy для clean_playlist, ~15 мин), Compliance Spotify Terms (до 2027-01-07), `album_type` + collapse (февраль 2027).

---

## 1. Что сделано в сессии 32 (и recap 30–31)

### 1.1. `scripts/discover_agent.py` v1.0 + `main.py` v6 — закрыт (сессия 32)

**Задача:** пакетный режим Discover без лишних вопросов на каждом артисте с промежуточным шагом для ручного создания плейлистов в Spotify (`user_playlist_create` = 403).

**Реализация:**
- **Конфиг `data/artists_to_discover.json`:** автосоздание шаблона при отсутствии; поля `artists`, `mode` (`"4"`), `filter_mode` (`"loose"`), `batch_direction` (`"oldest_first"`), `batch_size` (`5`).
- **Парсинг и авто-обогащение артистов (`parse_artist_entry`, `prefetch_missing_artist_names`):** принимает URL, голый 22-символьный `artist_id`, Markdown-ссылки `[Имя](url)`, `[Имя](id)`, `[](url)`, `[](id)` и dict. Для новых артистов без имени один раз вызывает `get_artist` и записывает в конфиг `[Artist Name](https://open.spotify.com/artist/<id>)`.
- **Превью до траты API (`print_agent_preview`):** показывает состояние каждого артиста из `cache/discover_agent/{artist_id}.json` — число треков, прогресс `processed/total` альбомов, `[✅]` при полном прохождении, остаток, размер следующей партии и статус выгрузки (`не выгружалось` / `не выгружено: +N` / `выгружено (N)`).
- **Интерактивное управление и CLI-флаги:**
  - Меню действий: `[1]` Этап 1 (сбор в кэш), `[2]` Этап 1.5 (список имён, 0 API), `[3]` Этап 2 (выгрузка кэша в плейлисты), `[e]` выход.
  - Выбор артистов по порядковым номерам (`Enter` = все `1-N`, или `1, 3`).
  - Переопределение размера партии на лету (не меняя JSON).
  - CLI-флаги: `--config`, `--clear-cache`, `--names-only`, `--export-only`, `--yes` / `-y`.
- **Этап 1 (`_process_single_artist`):** реюзает `ArtistCache.get_artist_albums`, `ArtistCache.get_album_tracks`, `filter_solo_tracks`, `prune_remixes` (если не режим `[5]`), `DBCache` (`is_track_listened_soft_multi` / `is_track_listened_soft`), `deduplicate_tracks` v3.11, `apply_batch_direction`. Сохраняет `processed_album_ids` и накопленные треки в `cache/discover_agent/{artist_id}.json` после каждого альбома. Контроль лимита `MAX_SESSION_API_CALLS = 100`.
- **Этап 1.5 (`print_playlist_names`):** печать построчно для удобного копирования в Spotify:
  ```text
  <artist_name> — Discover Artist
  - <N> треков

```

* **Этап 2 (`export_cached_to_playlists`):** поиск плейлиста `<artist_name> — Discover Artist` (`find_existing_playlist` или `prompt_for_playlist_id`), заливка через `append_tracks_to_playlist` (с дедупом по URIs), обновление описания (`update_playlist_description`) и фиксация `exported_tracks_count` + `last_exported_at` в кэше агента.
* **`main.py` v6:** пункт **11** `🤖 Discover Agent — пакетный сбор и выгрузка плейлистов` → `run_script('discover_agent')`.

**Тест на живом API:**

* Прогон 5 артистов (`Paul Quinichette`, `Frank Wess`, `Shed Seven`, `Oneohtrix Point Never`, `Şatellites`) с `batch_size=1` и `2`: авто-резолв имён новых артистов в `data/artists_to_discover.json` сработал, кэш `cache/discover_agent/*.json` накопил 286 треков, Этап 1.5 вывел список имён построчно.

### 1.2. Recap сессий 30–31 (2026-12-14)

* `utils/db_cache.py` v1.1 (`71a8c20`) — `TRIM` в SQL-нормализации. Фикс `Patchwork Inc.` и др.
* `scripts/artist_album_list.py` v1.1 + `main.py` v5 (`4e39d40`) — пункт меню 10 `📋 Album list`.

### 1.3. Recap сессий 28–29 (2026-12-12..13)

* `discover_filters.py` v3.11 — дедуп по `(artist, name)` без длительности; `prune_remixes`.
* `discover_playlist.py` v3.11 — `update_playlist_description` (одна строка `" · "`, ≤300), `Enter=200`.
* `discover_config.py` v3.9 — 5-й режим `[5] Всё сразу + ремиксы`.
* `clean_playlist.py` v1.2 — столбец «Альбом», исключения по номерам, word-AND + fuzzy поиск.

---

## 2. Структура проекта (полная)

**27 плоских модулей в `scripts/` + core + utils + main.py.**

### 2.1. Bands (7 модулей)

| Файл | Версия |
| --- | --- |
| `bands_config.py` | v2.4.2 (SQL с `MAX(release_year)`) |
| `bands_db.py` | v1.1 |
| `bands_cache.py` | — |
| `bands_spotify.py` | v2.3.0 |
| `bands_dialogs.py` | v2.4.0 |
| `bands_flow.py` | v1.1 |
| `bands_reminder.py` | v2.6.0 |

**Точка входа:** `scripts/bands_reminder.py` (`main()`).

### 2.2. Discover (8 модулей)

| Файл | Версия |
| --- | --- |
| `discover_config.py` | v3.9 (5 режимов) |
| `discover_storage.py` | v3.8 |
| `discover_filters.py` | **v3.11** (dedup без длительности) |
| `discover_dialogs.py` | v3.8 |
| `discover_playlist.py` | **v3.11** (`update_playlist_description`, `Enter=200`) |
| `discover_flow.py` | v1.0 |
| `discover_artist.py` | **v4.4** |
| `discover_agent.py` | **v1.0** (пакетный сбор в кэш, список имён, выгрузка) |

**Точки входа:** `scripts/discover_artist.py` (пункт 7), `scripts/discover_agent.py` (пункт 11).

### 2.3. Classical (5 модулей)

| Файл | Версия |
| --- | --- |
| `classical_config.py` | v5.0 |
| `classical_storage.py` | v5.0 |
| `classical_playlist.py` | v5.1 |
| `classical_dialogs.py` | v5.0 |
| `classical_discover.py` | v5.1 |

**Точка входа:** `scripts/classical_discover.py` (`main()`).

### 2.4. Прочие скрипты

| Файл | Версия | Роль |
| --- | --- | --- |
| `artist_search.py` | v1.0 | `find_artist(reader)` — общий для discover и classical |
| `clean_playlist.py` | **v1.2** | Очистка плейлиста: столбец «Альбом», исключения, fuzzy |
| `artist_album_list.py` | **v1.1** | Список `Артист: Альбом` → плейлист |
| `dedup_playlist.py` | — | Не трогали |
| `genre_analysis.py` | — | Не трогали |
| `restore_backup.py` | — | Не трогали |

### 2.5. Core + Utils

**`main.py`** v6 — точка входа, `run_script()`, `input_helpers.patch()`, пункты 1–11.
**`core/spotify_client.py`** — `SpotifyPlaylistReader`.
**`utils/`:**

* `console.py` v1.0 (`con`), `console_colors.py` v1.0 (`cc`). **Не унифицировать.**
* `input_helpers.py` v1.2.
* `artist_utils.py` v3.3, `artist_cache.py` v3.3, **`db_cache.py` v1.1**, `progress_bar.py`, `spotify_client.py`, `playlist_cache.py`.

### 2.6. Инфраструктура

* `README.md`, `CHANGELOG.md`, `SUMMARY.md`.
* `.gitignore`, `.env.example`, `requirements.txt`.
* `data/bands_to_listen.json`, `data/artists_to_discover.json`.

---

## 3. Bands: логика `process_artist` (v2.6.0 + v1.1, в `bands_flow.py`)

1. `_collect_bundle_artists` — parent + enabled linked.
2. `query_db_for_artist` для каждого → `all_candidates` (с `release_year`).
3. `_collapse_album_versions` — группировка по `(artist_id, normalize(album))`, MAX(`last_play`). `release_year` не используется (нужен `album_type`).
4. Сортировка по `(last_play, album) ASC`.
5. Цикл до первого matched (кэш / свежий поиск / синглы / `is_low_priority_album` / return).
6. `matched['db_release_year']` — int или None.

**Bundle = 1 слот:** один matched на parent + все enabled linked. Matched может быть от solo (`linked_to`).

---

## 4. Bundle + collapse

**`_collapse_album_versions` с `release_year**` — **февраль 2027** (нужен `album_type` > 50%).

---

## 5. Кэш `album_lookup.json`

**1662 записи.** `skip_reason`: `'сингл (album_type)'`, `'live-альбом'`, `'саундтрек'`, `'демо/ауттейки'`, `'все треки ремиксы'`, `'сингл'`, `'сингл (manual skip)'`, `'no_spotify_match'`, `null` (matched).

Инвалидация: только `'сингл (album_type)'` + `include_singles=True` + `total_tracks>=2`.

`single_manual='include'` — «взять всегда».

---

## 6. `data/bands_to_listen.json`

**121 enabled / 125 записей.** Canonical order + multi-line `linked`.

Arctic Monkeys `include_singles: false` — **намеренно** (пользователь).

---

## 7. API-бюджет

**~494/500 (98%)** на конец 2026-12-14.

**Модель:** `DAILY_SOFT_LIMIT=500` — визуальный счётчик. Реальный usage (dashboard, 2026-12-03→09) — **732/день**, без 429. Personal Tier.

**Правило:** ~350/500 в день.

`RateLimitError` / `GeoBlockError` — человекочитаемые (`format_rate_limit_message`).

---

## 8. Плейлисты

| Плейлист | Треков | Источник |
| --- | --- | --- |
| `Bands you should listen to` (`5WjOr9a8xcZ5EbNirlxtVs`) | 141 | v2.0.1 LIVE (сессия 14) |
| `Herbert von Karajan — Classical Discover` | 69 | v5.1 |
| `Sergei Rachmaninoff — Classical Discover` | 138 | classical v4 |
| `Suede — Discover Artist` | 56 | discover |
| `Kaidi Tatham — Discover Artist` | 8 | discover |
| `Paul Weller — Discover Artist` (`5DHCAEQFuKlkNyLUI8OFAP`) | 200 | discover (сессия 29) |
| `{Retro} Soul — Discover Artists` (`67KwodSK6MTT1f9C7lWlk7`) | 798 | discover |
| `Album list` (тестовый) | — | `artist_album_list.py` (сессия 31) |

---

## 9. Что НЕ делать (запреты)

**Bands:** не менять `main.py`, регексы, порядок `is_low_priority_album`; не убирать `--max-artists 50`, `ALBUM_MATCH_THRESHOLD=0.85`, `search(limit=10)`; не трогать The Beatles; не запускать LIVE без cached-прогона; `release_year` в `_collapse_album_versions` только после `album_type` (февраль 2027).

**Discover / Classical:** не менять порядок в `main()` (`live → group → sort → refresh → batch`); не возвращать `try_create_playlist` (403); не включать `appears_on` для классики; не менять `MAX_SESSION_API_CALLS=100`, `DEFAULT_BATCH_SIZE=30`, `DEFAULT_TRACK_LIMIT=200`, `MIN_TRACK_DURATION_MS=31000`; `create_or_update_playlist` append/replace разделены — не сливать; описание плейлиста — только `" · "` / `" | "`, ≤300 (`\n` → 400).

**`deduplicate_tracks` v3.11:** дедуп по `(artist, name)` без длительности. Не возвращать tolerance без причины (риск: разные треки с одинаковым именем; для таких — 4000+ осознанно).

**Clean Playlist:** не убирать бэкап; не убирать исключения; не возвращать подстрочный поиск — word-AND + fuzzy; `TABLE_WIDTH = 169`.

**`db_cache.py` v1.1:** не убирать `TRIM` из SQL — иначе `Patchwork Inc.` и др. не находятся.

**Artist_album_list v1.1:** короткие и ремиксы **отбрасываются** (пользователь просил). Не возвращать «альбом целиком, кроме прослушанного».

**Инфраструктура:** не коммитить `.env`, `.spotify_cache`, `*.key`, `*.pem`, `secrets.json`; не удалять `cache/`; `.bak` не в git.

**Общее:** не смешивать рефакторинг с логикой; не унифицировать `console.py` / `console_colors.py`; `from utils import console as con`, не `from utils.console import con`; не `python3 -c "import X"` из `scripts/` — из корня или `main.py`; `python3 -B`.

---

## 10. Уроки (полный банк)

* **`builtins.input` может быть monkey-patch'нут.** «Не понял «a»» — в `input_helpers._YN_PROMPT`.
* **Широкие regex — источник тихих багов.** `_MULTI_CHOICE_PROMPT`.
* **Не верить, что фикс сработал, если совпал с другой операцией.**
* **`inspect.getsource` показывает `.py`, runtime идёт в `.pyc`.** `python3 -B` решает.
* **`from utils import console as con`, не `from utils.console import con`.**
* **Проверка импорта из `scripts/` — только из корня** с `sys.path.insert`.
* **`[2] Заменить` в classical:** add без дедупа / append с дедупом.
* **Рефакторинг = раскладка, не переписывание.**
* **`--normalize-json` идемпотентен.**
* **Bundle = 1 слот** (сессия 23).
* **Collapse (сессия 24):** `_collapse_album_versions` по `normalize(album)`, MAX(`last_play`).
* **`find_artist` в `artist_search.py` (сессия 25).**
* **`refresh_discover_results` в `discover_flow.py` (сессия 25).**
* **Git-гигиена (сессия 26):** `.gitignore` до `git add`; секреты никогда в git; `git show --stat HEAD` показывает только последний коммит; `git rm --cached $(...)` опасен.
* **`release_year` в БД и в коде (сессия 26).**
* **Remix-фильтр (сессия 28):** `_REMIX_HINT`, `prune_remixes` после `filter_solo_tracks`.
* **5-й режим (сессия 28):** `include_remixes: True` в `DISCOGRAPHY_MODES['5']`.
* **Описание плейлиста (сессия 28):** Spotify **не принимает `\n**` — 400. Только `" · "` / `" | "`, ≤300.
* **`Enter=200` (сессия 28):** `if not limit_input: tracks = tracks[:DEFAULT_TRACK_LIMIT]`.
* **`deduplicate_tracks` v3.11 (сессия 29):** tolerance ±2000 мс не покрывал реальную разницу у сборников (Paul Weller `Above The Clouds` 4:12 vs 4:14 — 2000+ мс). Дедуп по `(artist, name)` без длительности.
* **`clean_playlist` v1.1 (сессия 29):** столбец `Альбом`; исключения по номерам.
* **`clean_playlist` v1.2 (сессия 29):** word-AND + fuzzy per-word (`SequenceMatcher` 0.75/0.85).
* **`db_cache.py` v1.1 (сессия 30):** `REGEXP_REPLACE` не обрезает trailing пробел. `TRIM` обязателен.
* **Патчи фрагментами опасны** (сессия 30). **Полные файлы, не фрагменты.**
* **`artist_album_list` v1.1 (сессия 31):** короткие и ремиксы отбрасываются, как в discover.
* **`discover_agent` v1.0 (сессия 32):** превью состояния из локального кэша до API-вызовов; авто-резолв имён новых артистов в `data/artists_to_discover.json` в формате `[Artist Name](url)`; выбор номеров артистов и размера партии на лету; построчный вывод Этапа 1.5 для удобного копирования.
* **Формат изменений — только полные файлы.**

---

## 11. Discover — детали (v3.11)

**5 режимов:** `[1]` студийные, `[2]` синглы/EP/компиляции, `[3]` только live, `[4]` всё сразу, `[5]` всё сразу + ремиксы.

**Pipeline в `main()`:** `find_artist → db_cache → artist_cache.get_artist_albums → live-фильтр → group_versions → sort → refresh_discover_results → ask_filter_mode → ask_batch_direction → batch_size → apply_batch_direction → цикл → итог → create_or_update_playlist(metadata)`.

**Описание:** одна строка `" · "`, ≤300, метки `[N] ...`.

---

## 12. Банк идей — детально

### 12.1. `discover_agent.py` — «Discover без вопросов» (ЗАКРЫТА в v1.0, сессия 32)

Реализовано в `scripts/discover_agent.py` v1.0 + `main.py` v6 (пункт 11).

### 12.2. `find_tracks_batch_soft` в `db_cache` (СЛЕДУЮЩАЯ, ~15 мин)

`clean_playlist` использует `db_cache.find_tracks_batch` → строгое `find_track` (без fuzzy/remaster). Для ремастеров/alternate-версий не находит.

**Идея:** `find_tracks_batch_soft(tracks)` — обёртка над `is_track_listened_soft_multi(name, artists)`. Заменяет `find_tracks_batch` в `clean_playlist_by_id`.

### 12.3. Авто-фильтр промо-синглов (отложено)

Ломает «первый matched → return», +70 API, расширение кэша. Ручной review y/n/a/s покрывает.

### 12.4. Classical track limit 200 (y/n)

Отложено, изменение логики.

---

## 13. Что запросить у пользователя

> **⚠️ Саммари v3.27 не содержит полных скриптов.**

### 13.1. Для `find_tracks_batch_soft` — **ПЕРВЫМ ДЕЛОМ**

1. **`utils/db_cache.py`** — v1.1.
2. **`scripts/clean_playlist.py`** — v1.2.

**Формат:** «Пришли целиком: `utils/db_cache.py` (v1.1), `scripts/clean_playlist.py` (v1.2)».

### 13.2. Для Compliance Spotify Terms (до 2027-01-07)

* `README.md`, `scripts/bands_config.py` (v2.4.2), `utils/artist_cache.py` (v3.3), `utils/artist_utils.py` (v3.3).

### 13.3. Для Discover / Discover Agent

* `scripts/discover_agent.py` (v1.0), `scripts/discover_artist.py` (v4.4), `scripts/discover_flow.py` (v1.0), `scripts/discover_config.py` (v3.9), `scripts/discover_filters.py` (v3.11), `scripts/discover_playlist.py` (v3.11), `scripts/artist_search.py` (v1.0), `main.py` (v6), `utils/artist_cache.py` (v3.3).

### 13.4. Для других задач

* `scripts/bands_*.py` (7 модулей), `scripts/classical_*.py` (5 модулей), `scripts/artist_album_list.py` (v1.1), `core/spotify_client.py`.

---

## 14. Открытые вопросы

**Discover / Discover Agent:**

* `deduplicate_tracks` v3.11 — риск для артистов с разными треками одного имени (`Intro`). Если появится — tolerance 4000+.
* Этап 2 (`export_cached_to_playlists`) в `discover_agent.py` v1.0 реализован и готов к живому тесту при свежем дневном лимите API (на конец сессии 32 счётчик был ~494/500).

**Clean Playlist:** `find_tracks_batch` без fuzzy (см. §12.2).

**Artist_album_list:** `_artist_score < 1.0` — альбом берётся с пометкой. Если ложные срабатывания — поднять порог.

**Bands:** Arctic Monkeys `include_singles: false` — намеренно; `Why'd You Only Call Me...` — `no_spotify_match`; Submarine (Alex Turner) — ждёт старения.

**БД:** `release_year` — 75.4%; `album_type` — 0.65%. `_collapse_album_versions` с `album_type` — февраль 2027.

**Compliance Spotify Terms:** до **2027-01-07**.

---

## 15. Стиль работы

* **Полные файлы** при изменении. Подтверждено **двенадцать раз**.
* **`.bak` + `diff**` — не нужно, git есть.
* **Смоук-тест на реальных данных.**
* **Один шаг за раз.**
* **Диагностика, а не гадание.**

---

## 16. Приоритеты (обновлено пользователем)

1. **🆕 `find_tracks_batch_soft**` в `db_cache` (§12.2).
2. **Авто-фильтр промо-синглов** (§12.3, отложено).
3. **Classical track limit 200** (§12.4, отложено).
4. **Compliance Spotify Developer Terms** — до **2027-01-07**.
5. **`album_type` + `_collapse_album_versions**` — февраль 2027.

---

## 17. Короткий путь в новом чате

1. Приложи это саммари (v3.27).
2. Приложи 2 файла для `find_tracks_batch_soft` (§13.1): `utils/db_cache.py` (v1.1) и `scripts/clean_playlist.py` (v1.2).
3. Напиши: «Делаем `find_tracks_batch_soft` в `db_cache` и подключаем в `clean_playlist.py`. Файлы приложены».

**Сессия 32 закрыта. `discover_agent.py` v1.0 + `main.py` v6 (пункт 11) — готовы. Следующая задача — `find_tracks_batch_soft` в `db_cache` (§12.2).**

```

---