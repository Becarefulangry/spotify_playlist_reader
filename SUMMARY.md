## SUMMARY.md v3.23

```markdown
# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.23

**Дата обновления:** 2026-12-12 (сессия 28: remix-фильтр, 5-й режим, описание плейлиста)
**Заменяет:** v3.22 от 2026-12-07

> 🆕 **Для нового чата:** в саммари **нет полного кода**. **Запроси у пользователя** файлы по выбранной задаче — см. §13. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

**Состояние после сессии 28:**

### Discover (обновлено)
- `discover_config.py` **v3.9** — 5-й режим «Всё сразу + ремиксы», флаг `include_remixes`.
- `discover_filters.py` **v3.10** — `prune_remixes` (remix-фильтр), `deduplicate_tracks` с допуском ±2000 мс.
- `discover_playlist.py` **v3.11** — `update_playlist_description` (метаданные в описании), фикс `Enter=200`.
- `discover_artist.py` **v4.4** — remix-фильтр, 5-й режим, компактные labels для описания.
- `discover_dialogs.py`, `discover_flow.py`, `discover_storage.py`, `artist_search.py` — без изменений.

### Bands / Classical
- `bands_flow.py` **v1.1**, `bands_config.py` **v2.4.2**, `bands_db.py` **v1.1** — `db_release_year` в matched.
- `bands_reminder.py` v2.6.0, `bands_dialogs.py` v2.4.0, `bands_spotify.py` v2.3.0.
- `classical_discover.py` v5.1, `classical_playlist.py` v5.1.

### БД
- `release_year` заполнено на **75.4%** (378,371 / 501,567). Пайплайн соседа работает.
- `album_type` заполнено на **0.65%** (3,245 / 501,567). Только начали.
- **`_collapse_album_versions` с `album_type`** — **февраль 2027** (было январь).

### Git
- `48a1af7` — remix-фильтр + 5-й режим (v3.23, часть 1).
- Следующий коммит — описание + дедуп (v3.23, часть 2).

**🎯 Следующая активная задача — Paul Weller (диагностика дублей).**

Дубли `Above The Clouds` (4:12 vs 4:14) не схлопнулись, хотя `abs(252000 - 254000) = 2000` и допуск `<= 2000`. Значит, реальные `duration_ms` отличаются на 2002+ мс, либо в данных не точные ms. Нужна диагностика.

**Порядок для нового чата:**
1. **Запросить 3 файла** (§13.1): `discover_artist.py` (v4.4), `discover_filters.py` (v3.10), `data/bands_to_listen.json` (для Paul Weller — есть ли он в bands).
2. **Прочитать §11** (текущее состояние Discover).
3. **Диагностика Paul Weller:** собрать `duration_ms` для пары треков, проверить разницу.
4. **Фикс:** увеличить `DURATION_TOLERANCE_MS` до 3000 или нормализовать `name` (убрать `- Album / Single Version`).

**Банк задач:** `album_type` + collapse (февраль 2027), Compliance (до 07.01.2027), Bands LIVE P5, St. Vincent / White Stripes (JSON), Classical track limit 200.

---

## 1. Что сделано в сессии 28

### 1.1. Remix-фильтр в Discover — закрыт

**Проблема:** в плейлист попадали треки с remix / mix / edit / rework / bootleg / mashup / refix в названии. Пользователь их удалял руками.

**Решение:**
- `discover_filters.py` **v3.9** — регекс `_REMIX_HINT` (скопирован из `bands_config.py`, отлажен на Suede / Arctic Monkeys / FJM), функция `prune_remixes(tracks) -> (cleaned, removed)`.
- `discover_artist.py` **v4.1** — вызов `prune_remixes(solo)` после `filter_solo_tracks`, счётчик `remix_skipped_total`, строка `🎛️ Пропущено ремиксов: K` в итоговом отчёте.

**Проверено:** Paul Weller `Hit Parade Box Set` → `🎛️ ремиксов отброшено: 2`.

### 1.2. 5-й режим «Всё сразу + ремиксы» — закрыт

**Проблема:** remix-фильтр жёстко отбрасывал ремиксы во всех режимах. Иногда (артист с интересными remix-альбомами) нужен режим с ремиксами.

**Решение:**
- `discover_config.py` **v3.9** — `DISCOGRAPHY_MODES['5']` с `include_remixes: True`.
- `discover_artist.py` **v4.2** — `include_remixes = mode.get('include_remixes', False)`, условие вокруг `prune_remixes` (`if not include_remixes`).

**Проверено:** меню показывает 5 пунктов, `[5]` → в прогрессе `Ремиксы: включены`.

### 1.3. Описание плейлиста метаданными — закрыт

**Проблема:** в описании плейлиста не было информации, как он собран — какой режим, фильтр, направление, партия, дата.

**Решение:**
- `discover_playlist.py` **v3.10** — `update_playlist_description(reader, playlist_id, metadata, tracks_count, append_stats)`, параметр `metadata=None` в `create_or_update_playlist`. Вызов после `PlaylistCache().save_playlist_tracks(...)`.
- `discover_artist.py` **v4.3** — сборка `metadata` в `main()`, передача в `create_or_update_playlist`.
- `discover_playlist.py` **v3.11** — фикс: одна строка через `" · "` вместо `"\n"` (Spotify **не принимает** `\n` — 400 Bad Request), компактные метки, truncate ≤300.
- `discover_artist.py` **v4.4** — короткие labels (`[1] Строгий` вместо `[1] Строгий — только сольные треки`), `mode_short`.

**Формат описания (128 символов):**
```
[4] Всё сразу · Фильтр: [2] Мягкий · Порядок: [1] С начала · Партия: 1/92 · Заливка: Заменить · Треков: 200 · 🔄 2026-12-12 14:59
```

**Проверено:** `📝 Описание плейлиста обновлено (128/300)`.

### 1.4. Фикс `Enter = 200` в `create_or_update_playlist` — закрыт

**Проблема:** при `Треков больше 200` пустой `Enter` не применял `DEFAULT_TRACK_LIMIT` — оставалось 295. Причина: `if limit_input:` (False при пустой строке).

**Решение (`discover_playlist.py` v3.11):**
```python
if not limit_input:
    tracks = tracks[:DEFAULT_TRACK_LIMIT]
    print(con.ok(f"✅ Отобрано {len(tracks)} (по умолчанию)"))
```

**Проверено:** Paul Weller, `Enter=200` → `✅ Отобрано 200 (по умолчанию)`, в плейлист 200.

### 1.5. `deduplicate_tracks` с допуском ±2000 мс — частичный фикс Paul Weller

**Проблема:** `deduplicate_tracks` использовал `round(duration / 3000) * 3000`. Для `194000` → `195000` (бакет 65), для `192000` → `192000` (бакет 64) — **разные бакеты**, дубль остаётся.

**Решение (`discover_filters.py` v3.10):**
- Группировка по `(normalize_artist(artist), normalize_artist(name))`.
- Внутри группы — допуск `abs(duration - d) <= DURATION_TOLERANCE_MS` (2000).

**Проверено частично:** `Uh Huh Oh Yeh!` (3:14 vs 3:12) — схлопнулось. `Round & Round` (4:25 vs 4:25) — схлопнулось. **Но `Above The Clouds` (4:12 vs 4:14) — не схлопнулось**, хотя `abs(252000 - 254000) = 2000`. Значит, реальные `duration_ms` отличаются больше (2002+), либо данные в Spotify не точные ms.

**Открыто:** диагностика Paul Weller — завтра.

### 1.6. Recap сессии 27 (2026-12-11)

- Remix-фильтр + 5-й режим (часть 1 v3.23). Коммит `48a1af7`.
- `release_year` в БД → 75.4% (сессия 27).
- CHANGELOG v3.22, README-обновление.

### 1.7. Recap сессии 26 (2026-12-06/07)

- Git-инфраструктура, `README.md`, `CHANGELOG.md`, `SUMMARY.md`.
- `release_year` в БД → в код (`bands_config` v2.4.2, `bands_db` v1.1, `bands_flow` v1.1). Коммиты `88cfa20`, `1f26dde`, `2eab7d7`.

### 1.8. Recap сессий 23–25

- Bundle group + solo, `_collapse_album_versions` v2.5.1, `bands_flow.py` v1.0.
- `artist_search.py` v1.0, `discover_flow.py` v1.0.

---

## 2. Структура проекта (полная)

**25 плоских модулей в `scripts/` + core + utils + main.py.**

### 2.1. Bands (7 модулей)

| Файл | Версия | Что содержит |
|---|---|---|
| `bands_config.py` | v2.4.2 | пути, лимиты, регексы, `extract_artist_id`, `get_artist_id`, `get_artist_linked`, `resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`, `normalize`, `album_matches`, `is_low_priority_album`, `filter_artists`, `_ordered_dict`, `_format_one_line`, `dump_bands_json`, SQL с `MAX(release_year)` |
| `bands_db.py` | v1.1 | `query_db_for_artist` (release_year в cand) |
| `bands_cache.py` | — | `album_lookup.json`: `load/save/clear`, `make_cache_key`, `cache_lookup/store_*` |
| `bands_spotify.py` | v2.3.0 | `_api_tick/reset`, `_format_api_line`, `_call_with_429_retry` (fast-fail 429 > 300с), `find_album_on_spotify(include_singles)`, `get_track_info`, `update_playlist_description` |
| `bands_dialogs.py` | v2.4.0 | `PRIORITY_LABELS`, `ask_single_decision` (y/n/a/s), `_ask_int`, `_ask_priorities`, `_format_artist_preview`, `print_groups/priorities`, `build_args_interactive` |
| `bands_flow.py` | v1.1 | `_collect_bundle_artists`, `_collapse_album_versions`, `process_artist` (`db_release_year` в matched), `_apply_names` |
| `bands_reminder.py` | v2.6.0 | `main()`, `save_last_run`, `_entry_label`, `_print_matched`. Импортирует из `bands_flow`. |

**Точка входа:** `scripts/bands_reminder.py` (`main()`).

### 2.2. Discover (7 модулей)

| Файл | Версия | Что содержит |
|---|---|---|
| `discover_config.py` | **v3.9** | константы, `DISCOGRAPHY_MODES` (5 режимов), pure-утилиты |
| `discover_storage.py` | v3.8 | `load/save_study_progress`, `load/save_discover_results` |
| `discover_filters.py` | **v3.10** | live, deluxe, remix (`prune_remixes`), `filter_solo_tracks`, `deduplicate_tracks` (допуск ±2000), `prune_short_tracks`, `apply_batch_direction` |
| `discover_dialogs.py` | v3.8 | `ask_live_filter`, `print_grouping_report`, `ask_filter_mode`, `ask_batch_direction`, `print_discover_refresh_report`, `print_tracks_table` |
| `discover_playlist.py` | **v3.11** | `find_existing_playlist`, `_upload_track_uris`, `add_tracks_to_playlist` (без дедупа), `append_tracks_to_playlist` (с дедупом), `clear_playlist`, `prompt_for_playlist_id`, `_ask_playlist_action`, `update_playlist_description`, `create_or_update_playlist` (metadata) |
| `discover_flow.py` | v1.0 | `refresh_discover_results`, `handle_all_processed` |
| `discover_artist.py` | **v4.4** | тонкая точка входа: `main()`, `_FILTER_LABELS`, `_DIRECTION_LABELS`, `mode_short` |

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
- `artist_utils.py` v3.3, `artist_cache.py` v3.3, `db_cache.py`, `progress_bar.py`, `spotify_client.py`, `playlist_cache.py` — не трогать.

### 2.6. Инфраструктура (корень, git)

- `README.md` — обзор проекта (~155 строк).
- `CHANGELOG.md` — история версий (`v3.1 → v3.23` + `[DB schema]`).
- `SUMMARY.md` — этот файл (v3.23).
- `.gitignore` — секреты, `cache/`, `*.bak`, `Summary/`, `__pycache__`.
- `.env.example` — шаблон ключей.
- `requirements.txt` — `spotipy`, `psycopg2-binary`, `python-dotenv`, `requests`.
- `data/bands_to_listen.json` — список артистов + бандлы.

---

## 3. Bands: логика `process_artist` (v2.6.0 + v1.1, в `bands_flow.py`)

**Шаги:**
1. `_collect_bundle_artists` — parent + enabled linked.
2. `query_db_for_artist` для каждого → `all_candidates` (с `release_year`).
3. `_collapse_album_versions` — группировка по `(artist_id, normalize(album))`, MAX(`last_play`). **Не использует `release_year`** (нужен `album_type`).
4. Сортировка по `(last_play, album) ASC`.
5. Цикл до первого matched.
6. `matched['db_release_year']` — int или None.

---

## 4. Bundle + collapse (детали)

См. v3.19 §4.

**`release_year` в `_collapse_album_versions`** — **отложено до февраля 2027**.
Нужна колонка `album_type` в `scrobbles` + заполнение >50%. С `album_type` можно отличить `Album` (studio) + `Album (Remaster)` (studio) — схлопнуть, от `Album` (studio) + `Album (Live)` (live) — не схлопывать.

---

## 5. Кэш `album_lookup.json`

**1662 записи.** `version=1`.

**Список `skip_reason`:** `'сингл (album_type)'`, `'live-альбом'`, `'саундтрек'`, `'демо/ауттейки'`, `'все треки ремиксы'`, `'сингл'`, `'сингл (manual skip)'`, `'no_spotify_match'`, `null` (matched).

**Инвалидация при `include_singles=True`:** только `'сингл (album_type)'` + `total_tracks>=2`.

---

## 6. `data/bands_to_listen.json`

**121 enabled / 125 записей.**

**Формат:** canonical order + multi-line linked.

**Arctic Monkeys:** `include_singles: false` — **намеренное решение пользователя**.

**2 бага данных:** St. Vincent (P8, URL в `name`), The White Stripes (P8 дубль).

---

## 7. API-бюджет

**241/500 (48%)** на 2026-12-12 после тестов.

**Правило:** ~350/500 в день.

**Реальный usage** (dashboard Spotify, 2026-12-03 → 09): 5,123 / 7 дней ≈ **732/день**, без 429. Personal Tier спокойно держит 700–1500/день.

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
| **`Paul Weller — Discover Artist`** (`5DHCAEQFuKlkNyLUI8OFAP`) | **200** | **discover (сессия 28)** |

**Следующий LIVE P5** — перезапишет Bands (7 артистов, ~64 трека). Отложен.

---

## 9. Что НЕ делать (запреты)

**Bands:**
- НЕ менять `main.py`, регексы, порядок в `is_low_priority_album`.
- НЕ убирать `--max-artists 50`, `ALBUM_MATCH_THRESHOLD=0.85`, `search(limit=10)`.
- НЕ трогать The Beatles, НЕ перезаписывать JSON вручную (только `--normalize-json`).
- НЕ запускать LIVE без cached-прогона, НЕ превышать ~350 API/день.
- НЕ инвалидировать `no_spotify_match`, НЕ возвращать `[main_album] + approved_singles`.
- Bundle: solo **без** `group`/`priority`. Disabled solo — не включать.
- **Collapse:** не менять `normalize` без отдельного решения. `release_year` в `_collapse_album_versions` — **только после `album_type` в БД** (февраль 2027).
- **`release_year` в коде:** НЕ использовать в логике, пока данных <50% и нет `album_type`.
- **Рефакторинг v2.6.0:** `process_artist` и хелперы — в `bands_flow.py`.

**Discover / Classical:**
- НЕ менять порядок в `main()`: `live → group → sort → refresh → batch`.
- НЕ возвращать `try_create_playlist` (403).
- НЕ включать `appears_on` для классики.
- НЕ менять `MAX_SESSION_API_CALLS=100`, `DEFAULT_BATCH_SIZE=30`, `DEFAULT_TRACK_LIMIT=200`, `MIN_TRACK_DURATION_MS=31000`.
- `create_or_update_playlist` (discover v3.11) — append/replace разделены. **Не сливать обратно.**
- **Описание плейлиста:** НЕ использовать `\n` (Spotify возвращает 400). Только `" · "` или `" | "`. Лимит 300 символов — truncate с `...`.
- **`DURATION_TOLERANCE_MS = 2000`** в `discover_filters.py` — не понижать без диагностики. Возможно, надо 3000 (см. §16 Paul Weller).
- **`prune_remixes`** — применять только в режимах `[1]–[4]` (условие `if not include_remixes`).
- **`Enter=200` фикс** — `if not limit_input: tracks = tracks[:DEFAULT_TRACK_LIMIT]`. Не возвращать `if limit_input`.
- НЕ пакет `classical/`, НЕ `__init__.py`, НЕ класс-обёртка.
- `refresh_discover_results` / `handle_all_processed` — в `discover_flow.py`.
- Точка входа classical — `scripts/classical_discover.py::main()`.

**Artist_search (v1.0):**
- НЕ трогать `find_artist` — общая для discover и classical.

**Инфраструктура (git):**
- **НЕ коммитить** `.env`, `.spotify_cache`, `*.key`, `*.pem`, `secrets.json`.
- **НЕ удалять** `cache/` — это экономия API. Только точечно (`--clear-cache`).
- **НЕ возвращать** `.bak` файлы в git.

**Общее:**
- НЕ смешивать рефакторинг с изменением логики.
- НЕ унифицировать `console.py` / `console_colors.py`.
- НЕ импортировать как `from utils.console import con` — только `from utils import console as con`.
- НЕ запускать `python3 -c "import X"` из `scripts/` — проверять из корня или через `main.py`.
- При замене `.py` — `python3 -B` (или `PYTHONDONTWRITEBYTECODE=1`).

---

## 10. Уроки (полный банк)

- **`builtins.input` может быть monkey-patch'нут.** «Не понял «a»» — в `input_helpers._YN_PROMPT`.
- **Широкие regex — источник тихих багов.** `_MULTI_CHOICE_PROMPT`.
- **Не верить, что фикс сработал, если совпал с другой операцией.**
- **`inspect.getsource` показывает `.py`, runtime идёт в `.pyc`, если mtime `.pyc` ≥ mtime `.py`.** С `python3 -B` проблема исключена.
- **`from utils import console as con`, не `from utils.console import con`.**
- **Проверка импорта из `scripts/` — только из корня** с `sys.path.insert`.
- **`[2] Заменить` в classical:** add без дедупа / append с дедупом.
- **Рефакторинг = раскладка, не переписывание.**
- **`--normalize-json` идемпотентен.**
- **Bundle = 1 слот** (сессия 23). `process_artist` bundle-aware.
- **Collapse (сессия 24):** `_collapse_album_versions` группирует по `normalize(album)`, MAX(`last_play`).
- **Рефакторинг bands_reminder → bands_flow (сессия 24).**
- **`find_artist` в `artist_search.py` (сессия 25).**
- **`refresh_discover_results` в `discover_flow.py` (сессия 25).**
- **Git-гигиена (сессия 26):** `.gitignore` до первого `git add`. Секреты (`.env`, `.spotify_cache`) — никогда в git.
- **`release_year` в БД и в коде (сессия 26).**
- **`git show --stat HEAD` показывает только последний коммит.** `git log --oneline --name-only -N` — история.
- **`git rm --cached $(...)` опасен.** Всегда явно.
- **🆕 Remix-фильтр (сессия 28):** `_REMIX_HINT` — отдельная задача, `prune_remixes` после `filter_solo_tracks`, до БД. Счётчик в отчёте.
- **🆕 5-й режим (сессия 28):** `include_remixes: True` в `DISCOGRAPHY_MODES['5']`. Условие `if not include_remixes: prune_remixes(solo)`.
- **🆕 Описание плейлиста (сессия 28):** Spotify **не принимает `\n`** в `playlist_change_details` → 400 Bad Request. Только `" · "` или `" | "`. Лимит 300 символов — truncate с `...`. Имя артиста в описании **не** дублируется (оно в названии плейлиста).
- **🆕 `Enter=200` (сессия 28):** пустой `Enter` не применял `DEFAULT_TRACK_LIMIT` — `if limit_input:` (False при пустой строке). Фикс: `if not limit_input: tracks = tracks[:DEFAULT_TRACK_LIMIT]`.
- **🆕 `deduplicate_tracks` (сессия 28):** `round(duration/3000)*3000` даёт **разные бакеты** для 194000 (→195000) и 192000 (→192000). Фикс: группировка по `(artist, name)` + допуск `abs(d1-d2) <= DURATION_TOLERANCE_MS`.
- **🆕 Paul Weller — дубли (сессия 28):** `Above The Clouds` (4:12 vs 4:14) не схлопнулся, хотя `abs(252000-254000) = 2000`. Значит, реальные `duration_ms` отличаются на 2002+, либо данные неточные. **Открыто на сессию 29.**
- **Формат изменений — только полные файлы, не патчи.**

---

## 11. Discover — детали

**5 режимов:**
- `[1]` Студийные (album, без live, без remix, group_versions)
- `[2]` Синглы/EP/компиляции (single+compilation, без live, без remix, group_versions)
- `[3]` Live (album+single+compilation, только live, без remix, group_versions)
- `[4]` Всё сразу (album+single+compilation, без live, без remix)
- `[5]` Всё сразу + ремиксы (album+single+compilation, без live, **include_remixes**)

**Pipeline в `main()`:**
1. `find_artist` → `db_cache` → `artist_cache.get_artist_albums`
2. Live-фильтр → `group_versions` → sort по году
3. `refresh_discover_results`
4. Если `remaining` пусто → `handle_all_processed`
5. `ask_filter_mode` → `ask_batch_direction` → `batch_size` → `apply_batch_direction`
6. Цикл: `get_album_tracks` → `filter_solo_tracks` → **`prune_remixes`** (если не `[5]`) → догрузка артистов → проверка по БД → `deduplicate_tracks` → save
7. Итог → `create_or_update_playlist(..., metadata=...)`

**Описание плейлиста (v3.11):**
```
[{mode_key}] {mode_short} · Фильтр: {filter_label} · Порядок: {direction_label} · Партия: {processed_in_session}/{total_albums} · Заливка: {Заменить/+N (проп. M)} · Треков: {N} · 🔄 {YYYY-MM-DD HH:MM}
```

---

## 12. Discover / Classical — состояние

### 12.1. Discover (7 модулей + artist_search)

- `discover_config` v3.9, `discover_filters` v3.10, `discover_playlist` v3.11,
  `discover_artist` v4.4.
- `discover_storage` v3.8, `discover_dialogs` v3.8, `discover_flow` v1.0.

**Все крупные модули разложены.** Дальше — только точечные фиксы.

### 12.2. Classical (5 модулей + artist_search)

- `classical_config`, `classical_storage`, `classical_dialogs` — v5.0.
- `classical_playlist` — v5.1.
- `classical_discover` — v5.1.

**Отложено:** лимит треков 200 (y/n), `allowed_album_ids`, Bach.

---

## 13. Что запросить у пользователя

> **⚠️ Саммари v3.23 не содержит полных скриптов.**

### 13.1. Для Paul Weller (диагностика дублей) — **ПЕРВЫМ ДЕЛОМ**

1. **`scripts/discover_artist.py`** — v4.4.
2. **`scripts/discover_filters.py`** — v3.10 (там `deduplicate_tracks`).
3. **`data/bands_to_listen.json`** — для проверки, есть ли Paul Weller в bands (не обязательно).

**Формат:** «Пришли целиком: `discover_artist.py` (v4.4), `discover_filters.py` (v3.10), `data/bands_to_listen.json`».

### 13.2. Для Bands LIVE P5

- `bands_flow.py` (v1.1), `bands_reminder.py` (v2.6.0), `bands_config.py` (v2.4.2), `bands_dialogs.py` (v2.4.0), `data/bands_to_listen.json`.

### 13.3. Для других задач

- `scripts/discover_playlist.py` (v3.11), `discover_config.py` (v3.9), `discover_dialogs.py` (v3.8), `discover_flow.py` (v1.0), `artist_search.py` (v1.0).
- `scripts/classical_*.py` (5 модулей v5.x).
- `main.py`, `utils/input_helpers.py` (v1.2), `utils/artist_utils.py` (v3.3), `utils/artist_cache.py` (v3.3), `core/spotify_client.py`.

---

## 14. Открытые вопросы

**Discover:**
- **Paul Weller — дубли `Above The Clouds` (4:12 vs 4:14)** — не схлопнулись, хотя `abs(252000-254000)=2000`. Диагностика: реальные `duration_ms` в Spotify. Возможно, 251999 и 254001 → разница 2002 > 2000.
- **`Kosmos` (11:57) vs `Kosmos - Edited Album Version` (6:34)** — не дубль (разные версии, разные названия). Ожидаемо.
- **`Amongst Butterflies / Arrival Time` (3:13)** — medley, не дубль. Ожидаемо.

**Bands:**
- **Arctic Monkeys `include_singles: false`** — намеренно (пользователь).
- **`Why'd You Only Call Me...`** — `no_spotify_match` принят. Не чинить.
- **Submarine (Alex Turner)** — `skip_reason: null`, ждём старения до ~2030.
- **St. Vincent** (P8) — URL в `name`, переставить.
- **The White Stripes** (P8 дубль) — удалить.
- **The Beatles** — `group`/`priority`.

**БД:**
- **`release_year`** — 75.4%. Пайплайн соседа работает.
- **`album_type`** — 0.65%. Заполнение продолжается. `_collapse_album_versions` с `album_type` — **февраль 2027**.

**Classical:**
- Лимит треков 200 — отложено.

**Spotify Developer Terms:**
- Обновлены 2026-12-08, вступают в силу **7 января 2027**. Compliance check — отдельная задача.

---

## 15. Стиль работы

- **Полные файлы** при изменении (**не патчи, не фрагменты**). Подтверждено **девять раз**.
- **`.bak` + `diff`** — **больше не нужно**, git инициализирован (2026-12-06). `git diff` и `git log`.
- **Смоук-тест на реальных данных**.
- **Один шаг за раз**, не смешивать рефакторинг с логикой.
- **Диагностика, а не гадание.**

---

## 16. Банк задач

### 🆕 Paul Weller — дубли (открыто)

**Проблема:** `Above The Clouds - Album / Single Version` 4:12 (Paul Weller) и 4:14 (Paul Weller Deluxe Edition) — не схлопнулись при `DURATION_TOLERANCE_MS=2000`.

**Гипотезы:**
1. Реальные `duration_ms` не 252000 и 254000, а 251999 и 254001 → разница 2002 > 2000.
2. В Spotify данные о длительности округлены (не точно ms).
3. Названия чуть разные — `Above The Clouds - Album / Single Version` (одинаковые суффиксы), ключ `normalize_artist` совпадает, `normalize_artist(name)` тоже должен совпасть.

**Диагностика:** собрать `duration_ms` для обоих треков из `discover_results` (или `get_album_tracks`), вывести `abs(d1-d2)`.

**Фикс (вероятный):**
- Поднять `DURATION_TOLERANCE_MS` до **3000** (или 3500).
- Или нормализовать `name` — убрать `- Album / Single Version`, `- Remastered`, `(Deluxe)`, и т.п. — отдельный regex в `deduplicate_tracks`.

**Оценка:** ~20 мин диагностики + ~10 мин фикса.

### Заполнить БД `release_year` + `album_type`

- `release_year` — 75.4%, продолжается.
- `album_type` — 0.65%, продолжается.
- Возврат к `_collapse_album_versions` с `album_type` — **февраль 2027**.

### Compliance Spotify Developer Terms (2026-12-08)

- Дедлайн **7 января 2027**.
- Прочитать [Developer Terms](https://developer.spotify.com/terms) и [Developer Policy](https://developer.spotify.com/policy).
- Проверить: кэш метаданных TTL 30 дней, rate limits Personal Tier, требования к атрибуции.
- При необходимости — снизить TTL кэша, `MAX_SESSION_API_CALLS`, `DEFAULT_BATCH_SIZE`.
- **Оценка:** ~1 час.

### Bands LIVE P5

- После сброса API. cached-прогон P5 → LIVE.
- **Отложен**, дата не назначена.

### Прочее (банк идей)

- Авто-фильтр промо-синглов (отложено).
- `PRIORITY_LABELS` p4-p8 — расшифровка (1 строка).
- Classical track limit 200 (y/n) — отложено.
- St. Vincent / White Stripes (JSON) — пользователь сам.

---

## 17. 🎯 Задачи на следующие сессии (приоритет)

1. **Paul Weller — дубли** (§16) — диагностика + фикс. ~30 мин.
2. **`SUMMARY.md` v3.23** — этот файл (готов).
3. **CHANGELOG v3.23** — добавить блок `[v3.23]` (remix-фильтр, 5-й режим, описание плейлиста, dedup, Enter=200).
4. **Bands LIVE P5** — отложен.
5. **Compliance Spotify Developer Terms** — до 2027-01-07.
6. **`album_type` + `_collapse_album_versions`** — февраль 2027.
7. **St. Vincent / White Stripes P8** — пользователь сам.
8. **Classical track limit 200** — отложено.

---

**Готово к продолжению.** 🎯

**Короткий путь в новом чате:**
1. **Приложи это саммари** (v3.23) первым сообщением.
2. **Приложи 3 файла** (§13.1): `discover_artist.py` (v4.4), `discover_filters.py` (v3.10), `data/bands_to_listen.json`.
3. **Напиши:** «Диагностика Paul Weller: дубли `Above The Clouds` 4:12 vs 4:14 не схлопываются. Файлы приложены».
4. Ассистент прочитает §16 (Paul Weller), начнёт с диагностики `duration_ms`.

**Сессия 28 закрыта. Remix-фильтр (v3.9/v4.1), 5-й режим (v3.9/v4.2), описание плейлиста (v3.10/v3.11/v4.3/v4.4), фикс Enter=200, dedup ±2000 — сделаны. Paul Weller — частично (часть дублей схлопнулась, `Above The Clouds` — нет). Git-коммит `48a1af7`. Следующая задача — диагностика Paul Weller.**
```
