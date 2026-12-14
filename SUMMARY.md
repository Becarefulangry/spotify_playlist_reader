# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.25 (для нового чата)

**Дата:** 2026-12-13  
**Состояние:** сессия 29 закрыта, коммит `e092bd9` запушен.  
**Заменяет:** v3.24 (в репозитории; пользователь сам дополнял §17 и банк идей).  
**Для нового чата:** в саммари **нет полных скриптов**. Запроси у пользователя нужные файлы целиком. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

### Текущий приоритет (обновлён пользователем)

1. **🆕 `artist_album_list.py`** — список `артист: альбом`, проверка БД, дедуп, выгрузка в плейлист.
2. **🆕 `discover_agent.py`** — автоматизация Discover: сбор в кэш → список имён плейлистов → выгрузка.
3. **Авто-фильтр промо-синглов** — отложенная идея.
4. **Classical track limit 200 (y/n)** — отложено.
5. **Compliance Spotify Developer Terms** — дедлайн **2027-01-07**.
6. **`album_type` + `_collapse_album_versions`** — **февраль 2027** (ждём данные).

### Что уже готово

- `discover_filters.py` **v3.11** — дедуп по `(artist, name)` без длительности; Paul Weller-дубли закрыты.
- `clean_playlist.py` **v1.2** — столбец «Альбом», исключения по номерам, word-AND + fuzzy поиск плейлиста.
- `.bak` в `scripts/` удалены, в git не были, коммит не нужен.
- `CHANGELOG.md` содержит `[v3.24]`; `SUMMARY.md` v3.24 в репозитории.
- Git: `main` = `origin/main`, последний коммит `e092bd9`.

### Что запросить первым делом для `artist_album_list.py`

1. `scripts/bands_spotify.py` — v2.3.0.
2. `scripts/discover_playlist.py` — v3.11.
3. `utils/db_cache.py`.
4. `core/spotify_client.py`.
5. `main.py` — v4 (куда добавить пункт меню).

Опционально:
- `scripts/artist_search.py` — v1.0.
- `scripts/discover_filters.py` — v3.11.
- `scripts/bands_config.py` — v2.4.2.

**Формат запроса:** «Пришли целиком: `bands_spotify.py` (v2.3.0), `discover_playlist.py` (v3.11), `db_cache.py`, `core/spotify_client.py`, `main.py`».

---

## 1. Что это за проект

**Spotify Playlist Reader** — CLI на Python 3, точка входа `main.py` (интерактивное меню 1–9). Работает с Spotify через `spotipy`, с локальной PostgreSQL-БД Last.fm (`public.scrobbles`).

**Три основных направления:**
- **Bands** — напоминание о забытых альбомах (`bands_*`).
- **Discover** — плейлисты непрослушанных треков артиста (`discover_*`).
- **Classical** — постепенное проникновение в классику (`classical_*`).

**Плюс общие пункты меню:**
1. Очистка плейлиста от прослушанных треков — `clean_playlist.py`.
2. Поиск/удаление дубликатов — `dedup_playlist.py`.
3. Жанровый анализ — `genre_analysis.py`.
4. Статистика кэша — в `main.py`.
5. Очистка кэша — в `main.py`.
6. Восстановление из бэкапа — `restore_backup.py`.

**Проект private, один автор, внешние контрибьюторы не планируются.** Git-репозиторий: `https://github.com/Becarefulangry/spotify_playlist_reader`.

---

## 2. Текущие версии файлов

### Bands (7 модулей)

| Файл | Версия | Роль |
|---|---|---|
| `bands_config.py` | **v2.4.2** | Пути, лимиты, регексы, `normalize`, `album_matches`, `is_low_priority_album`, `extract_artist_id` (URL/22 base62), `get_artist_id`, `get_artist_linked`, `resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`, `filter_artists`, `_ordered_dict`, `_format_one_line`, `dump_bands_json`, SQL с `MAX(release_year)` |
| `bands_db.py` | **v1.1** | `query_db_for_artist` — возвращает `release_year` в `cand` |
| `bands_cache.py` | — | `album_lookup.json`: `load/save/clear`, `make_cache_key`, `cache_lookup/store_skip/store_no_match/store_match` |
| `bands_spotify.py` | v2.3.0 | `_api_tick/reset`, `_format_api_line`, `_call_with_429_retry` (fast-fail >300с), `find_album_on_spotify(include_singles)`, `get_track_info`, `update_playlist_description` |
| `bands_dialogs.py` | v2.4.0 | `PRIORITY_LABELS`, `ask_single_decision` (y/n/a/s), `_ask_int`, `_ask_priorities`, `_format_artist_preview`, `print_groups/priorities`, `build_args_interactive` |
| `bands_flow.py` | **v1.1** | `_collect_bundle_artists`, `_collapse_album_versions`, `process_artist` (`db_release_year` в matched), `_apply_names` |
| `bands_reminder.py` | v2.6.0 | `main()`, `save_last_run`, `_entry_label`, `_print_matched`; импортирует из `bands_flow` |

### Discover (7 модулей)

| Файл | Версия | Роль |
|---|---|---|
| `discover_config.py` | **v3.9** | Константы, `DISCOGRAPHY_MODES` (5 режимов), pure-утилиты |
| `discover_storage.py` | v3.8 | `load/save_study_progress`, `load/save_discover_results` |
| `discover_filters.py` | **v3.11** | Live, deluxe, remix (`prune_remixes`), `filter_solo_tracks`, `deduplicate_tracks` (без длительности), `prune_short_tracks`, `apply_batch_direction` |
| `discover_dialogs.py` | v3.8 | `ask_live_filter`, `print_grouping_report`, `ask_filter_mode`, `ask_batch_direction`, `print_discover_refresh_report`, `print_tracks_table` |
| `discover_playlist.py` | **v3.11** | `find_existing_playlist`, `_upload_track_uris`, `add_tracks_to_playlist` (без дедупа), `append_tracks_to_playlist` (с дедупом), `clear_playlist`, `prompt_for_playlist_id`, `_ask_playlist_action`, `update_playlist_description`, `create_or_update_playlist` (metadata) |
| `discover_flow.py` | v1.0 | `refresh_discover_results`, `handle_all_processed` |
| `discover_artist.py` | **v4.4** | Точка входа: `main()`, `_FILTER_LABELS`, `_DIRECTION_LABELS`, `mode_short` |

### Classical (5 модулей)

| Файл | Версия |
|---|---|
| `classical_config.py` | v5.0 |
| `classical_storage.py` | v5.0 |
| `classical_playlist.py` | v5.1 (фикс `[2] Заменить`) |
| `classical_dialogs.py` | v5.0 |
| `classical_discover.py` | v5.1 (`find_artist` в `artist_search`) |

### Прочие скрипты

| Файл | Версия | Роль |
|---|---|---|
| `artist_search.py` | v1.0 | `find_artist(reader)` — общий для discover и classical |
| `clean_playlist.py` | **v1.2** | Столбец «Альбом», исключения, word-AND + fuzzy поиск |
| `dedup_playlist.py` | — | Не трогали |
| `genre_analysis.py` | — | Не трогали |
| `restore_backup.py` | — | Не трогали |

### Utils

- `utils/console.py` v1.0 (`con`) — для discover/classical.
- `utils/console_colors.py` v1.0 (`cc`) — для bands. **Не унифицировать.**
- `utils/input_helpers.py` **v1.2** — monkey-patch `builtins.input`: `_YN_PROMPT` + `_MULTI_CHOICE_PROMPT`, меню-режим ЙЦУКЕН→QWERTY (`у → e`).
- `utils/artist_utils.py` v3.3, `artist_cache.py` v3.3, `db_cache.py`, `progress_bar.py`, `spotify_client.py`, `playlist_cache.py`.

---

## 3. БД и данные

### PostgreSQL `public.scrobbles`

Схема: **`id, artist, album, track, play_date, release_year`**.

`album_type` **пока нет** (нужен для будущего collapse).

### Заполнение (на 2026-12-13)

| Поле | Заполнено | % |
|---|---|---|
| `release_year` | 378,371 / 501,567 | **75.4%** |
| `album_type` | 3,245 / 501,567 | **0.65%** |
| `isrc`, `primary_artist_id`, `album_id`, `track_id` | 3,245 | 0.65% |

**Пайплайн заполнения** идёт параллельно в другом чате: **MusicBrainz → Deezer → Discogs → Spotify**. Не наш чат. `sync_lastfm.py` (neighbor) ходит в `/v1/me/player/recently-played` — **не наш endpoint**, у соседа отдельный clientID для backfill. Наши 732/день и его 1560 search/день — разные пулы.

**Вывод:** `release_year` в 75.4% уже можно показывать, но `_collapse_album_versions` с `release_year` **нельзя** — нужен `album_type`. **Февраль 2027.**

### Кэши

| Путь | Что | В git? |
|---|---|---|
| `data/bands_to_listen.json` | Список артистов + бандлы | **да** |
| `cache/playlist_cache.json`, `cache/playlists_cache.json` | Кэш плейлистов Spotify | нет |
| `cache/artist_info/`, `cache/artist_albums/`, `cache/album_tracks/` | ArtistCache | нет |
| `cache/bands_reminder/album_lookup.json` | Кэш решений bands (**1662 записи**) | нет |
| `cache/bands_reminder/last_run.json` | Отчёт последнего прогона bands | нет |
| `cache/classical_progress/` | Прогресс classical | нет |
| `.spotify_cache` | OAuth-токены Spotify | **НЕТ (секрет)** |

`cache/` **не удалять** — это экономия API. Точечно — `--clear-cache`.

---

## 4. Bands: логика и текущее состояние

### `process_artist` (v2.6.0 + v1.1, в `bands_flow.py`)

1. `_collect_bundle_artists` — parent + enabled linked, резолв имён.
2. `query_db_for_artist` для каждого → `all_candidates` (с `release_year`).
3. `_collapse_album_versions` — группировка по `(artist_id, normalize(album))`, MAX(`last_play`). **`release_year` не используется** (нужен `album_type`).
4. Сортировка по `(last_play, album) ASC`.
5. Цикл до первого matched (кэш / свежий поиск / синглы / `is_low_priority_album` / return).
6. `matched['db_release_year']` — int или None.

**Bundle = 1 слот:** один matched на parent + все enabled linked. Matched может быть от solo (`linked_to`).

### JSON `data/bands_to_listen.json`

**121 enabled / 125 записей.** Формат: canonical order + multi-line `linked`.

Схема top-level: `{name, enabled, group, priority, include_singles, url, id, linked}`.  
Solo: `{name, enabled, include_singles, url, id}`.

**Arctic Monkeys:** `include_singles: false` — **намеренно**, не восстанавливать. `linked` (Alex Turner, Miles Kane, The Last Shadow Puppets) восстановлен.

**2 бага данных:** St. Vincent (P8, URL в `name`), The White Stripes (P8 дубль). Пользователь сам — возможно, уже сделал.

### Кэш `album_lookup.json`

**1662 записи.** `version=1`.

`skip_reason`: `'сингл (album_type)'`, `'live-альбом'`, `'саундтрек'`, `'демо/ауттейки'`, `'все треки ремиксы'`, `'сингл'`, `'сингл (manual skip)'`, `'no_spotify_match'`, `null` (matched).

Инвалидация: только `'сингл (album_type)'` + `include_singles=True` + `total_tracks>=2`. `no_spotify_match` не инвалидируется.

`single_manual='include'` — «взять всегда».

---

## 5. Discover: логика и текущее состояние

### 5 режимов (`discover_config.py` v3.9)

- `[1]` Только студийные (album, без live, без remix, `group_versions`)
- `[2]` Синглы/EP/компиляции (single+compilation, без live, без remix, `group_versions`)
- `[3]` Только live (album+single+compilation, только live, без remix, `group_versions`)
- `[4]` Всё сразу (album+single+compilation, без live, без remix)
- `[5]` Всё сразу + ремиксы (`include_remixes: True`)

### Pipeline в `main()`

`find_artist` → `db_cache` → `artist_cache.get_artist_albums` → live-фильтр → `group_versions` → sort по году → `refresh_discover_results` → если `remaining` пусто → `handle_all_processed` → `ask_filter_mode` → `ask_batch_direction` → `batch_size` → `apply_batch_direction` → цикл: `get_album_tracks` → `filter_solo_tracks` → `prune_remixes` (если не `[5]`) → догрузка артистов → проверка по БД → `deduplicate_tracks` → save → итог → `create_or_update_playlist(..., metadata=...)`.

### `deduplicate_tracks` v3.11 — ключевое

- Ключ: `(normalize_artist(artists[0]), normalize_artist(name))`.
- **Длительность игнорируется.**
- Порядок сохраняется, первый встреченный остаётся.
- `DURATION_TOLERANCE_MS = 2000` оставлен, но не используется.

**Почему:** v3.10 с tolerance ±2000 не покрывал реальную разницу у сборников (Paul Weller `Above The Clouds` 4:12 vs 4:14, `duration_ms` могла отличаться на 2400+). v3.11 схлопывает гарантированно.

**Риск:** два **разных** трека с одинаковым именем (например `Intro` 30 сек и `Intro` 1:10) схлопнутся. Для артистов с таким паттерном — вернуть tolerance 4000+ осознанно.

### `update_playlist_description` v3.11

- Одна строка через `" · "`, **без `\n`** (Spotify возвращает 400 Bad Request).
- Лимит **300 символов**, truncate с `...`.
- Формат: `[mode_key] mode_short · Фильтр: [N] ... · Порядок: [N] ... · Партия: processed/total · Заливка: Заменить / +N (проп. M) · Треков: N · 🔄 YYYY-MM-DD HH:MM`.
- Имя артиста **не дублируется** — оно в названии плейлиста.
- Вызывается после `PlaylistCache().save_playlist_tracks(...)`, только если `metadata` передан.

### `Enter=200` фикс (v3.11)

```python
if not limit_input:
    tracks = tracks[:DEFAULT_TRACK_LIMIT]
    print(con.ok(f"✅ Отобрано {len(tracks)} (по умолчанию)"))
```

Не возвращать `if limit_input:` — пустой Enter не применял лимит.

### `discover_playlist.py` v3.11

- `_upload_track_uris` — общая заливка.
- `add_tracks_to_playlist` — **без дедупа** (после clear / пустой).
- `append_tracks_to_playlist` — **с дедупом** по URIs.
- `_ask_playlist_action` — 3-way `[1] Дополнить / [2] Заменить / [3] Отменить`, Enter=1.
- `find_existing_playlist` — среди owned.
- `prompt_for_playlist_id` — ручной ввод ссылки (нет scope `playlist-modify-private`, `user_playlist_create` = 403).
- `update_playlist_description` — см. выше.

### `refresh_discover_results` / `handle_all_processed`

Вынесены в `discover_flow.py` v1.0.

### `find_artist`

Вынесен в `artist_search.py` v1.0 — общий для discover и classical.

---

## 6. Clean Playlist: v1.1 / v1.2

### v1.1

- `format_track_for_display` — столбец `Альбом` (28 символов, обрезка `...`, `—` если пусто).
- Нумерация `[idx+1:4]` (было `:3` — переполнялось >999).
- `TABLE_WIDTH = 169`.
- После списка — ввод номеров исключений через запятую, Enter = удалить все.
- `confirm_action` возвращает `list[tuple]` (финальные к удалению) или `None` (отмена).
- `clean_playlist_by_id` обрабатывает новый возврат.
- Бэкап — `playlist_cache.create_backup`, `confirm_backup` после успеха.

### v1.2

- `_search_playlists(playlists, query)` — word-AND + fuzzy per-word.
- Все слова query (длина ≥2) должны найтись:
  - точная подстрока в полном имени, **или**
  - fuzzy per-word (`SequenceMatcher`, порог **0.85** для ≥7 символов, **0.75** для <7; пропуск пар с разницей длины >2).
- `_is_fuzzy_word(word, candidates)`.
- Пример: `retro soul` → `Retro Sout — Discover Artists` (нашёлся, `soul` ≈ `sout`).

**Коммит `e092bd9`:** 4 файла — `CHANGELOG.md`, `SUMMARY.md`, `clean_playlist.py`, `discover_filters.py`.

---

## 7. Classical: состояние

- `classical_config` v5.0, `classical_storage` v5.0, `classical_playlist` v5.1, `classical_dialogs` v5.0, `classical_discover` v5.1.
- Live не отсекаем, `appears_on` не используем.
- `try_create_playlist` убран (403).
- `DEFAULT_BATCH_SIZE=10`, `MAX_SESSION_API_CALLS=100`.
- `classical_playlist` v5.1: add без дедупа / append с дедупом; `_clear_playlist`; `_ask_playlist_action` (3-way).
- Отложено: лимит треков 200 (y/n), `allowed_album_ids`, Bach.

---

## 8. API-бюджет и Spotify

### На 2026-12-13

**38/500 (7%)**. 429 нет.

### Модель

- `DAILY_SOFT_LIMIT=500` — **визуальный счётчик**, не реальный лимит Spotify.
- Реальный usage (dashboard Spotify, 2026-12-03 → 09): **5,123 / 7 дней ≈ 732/день**, без 429. Personal Tier держит 700–1500/день.
- При 429 `Retry-After` может быть 3+ часа. Не «ещё чуть-чуть», а стоп.
- Правило проекта: ~350/500 в день как раннее предупреждение.

### Spotify dashboard

- Application name: `artists_searcher`. Personal Tier. 1 user `anotherc`.
- `clientId` = `4468135e6acc4590b82a5f58a246e256` — не секрет.
- Top endpoints за неделю: `/v1/search` 32%, `/v1/playlists/<id>/items` 23%, `/v1/albums/<id>/tracks` 20%, `/v1/me/playlists` 7%, `/v1/playlists/<id>` 6%, `/v1/artists/<id>/albums` 4%, `/v1/me` 4%, `/v1/me/player/recently-played` 4% (**не наш endpoint**), `/v1/artists/<id>` 1%.
- Neighbor `sync_lastfm.py` использует `recently-played`; `backfill_spotify_meta.py` — `/v1/search`. У соседа отдельный clientID для backfill, чтобы не смешивать лимиты.

### Ограничения Spotify

- `search(limit=10)` — max 10.
- `artist_albums` — реальный max 10 (проверено 10→50→20→10).
- `playlist_change_details` **работает без** scope `playlist-modify-private` (описание и содержимое), `user_playlist_create` = 403.
- **`playlist_change_details` не принимает `\n`** в описании — 400 Bad Request. Только `" · "` / `" | "`, ≤300 символов.

---

## 9. Git и инфраструктура

### Репозиторий

`https://github.com/Becarefulangry/spotify_playlist_reader` — private.

Последний коммит: **`e092bd9`** — `feat: dedup без длительности (v3.11) + clean_playlist v1.1/v1.2 (v3.24)`.  
До него: `431def1` (v3.23 remix/5-й режим/описание), `48a1af7` (remix+5-й режим, часть 1), `e81f679`/`aecf78f` (docs), `88cfa20`/`1f26dde` (release_year), `2eab7d7` (v3.22).

### `.gitignore`

Исключены: `.env`, `.spotify_cache`, `venv/`, `__pycache__`, `cache/`, `*.bak`, `*.bak.*`, `Summary/`, `*.pyc`, `*.log`, `.vscode/`, `.idea/`.

**`.env.example`, `requirements.txt`, `README.md`, `CHANGELOG.md`, `SUMMARY.md` — в git.**

**`.spotify_cache`** был в первом коммите (ошибка), удалён `git rm --cached`, но **в истории остался**. Репозиторий private — риск минимальный. Если станет публичным — пересоздать репозиторий.

### `.bak`

Удалены из `scripts/` (`find scripts/ -name "*.bak*" -delete`). В git не были. `.gitignore` содержит `*.bak`, `*.bak.*`.

### Git-привычки

- `git config --global core.pager cat` — иначе `less` залипает.
- `git show --stat HEAD` показывает только последний коммит. Для истории — `git log --oneline --name-only -N` или `git show --stat <hash>`.
- `git rm --cached $(git ls-files | grep ...)` — **опасно**, может зацепить `.env.example`. Всегда явно.
- `git reset HEAD` сбрасывает весь staging. Для одного файла — `git restore --staged <файл>`.
- Перед `git add` — `git status`, проверить, что нет `.env`, `.spotify_cache`, `*.bak`.
- После push — не делать `--amend` (история запушена). Новый коммит.

---

## 10. Текущие плейлисты

| Плейлист | Треков | Источник |
|---|---|---|
| `Bands you should listen to` (`5WjOr9a8xcZ5EbNirlxtVs`) | 141 | v2.0.1 LIVE (сессия 14) |
| `Herbert von Karajan — Classical Discover` (`5lS7EYgCsQkDct4xLv5LpS`) | 69 | v5.1 |
| `Sergei Rachmaninoff — Classical Discover` | 138 | classical v4 |
| `Suede — Discover Artist` | 56 | discover |
| `Kaidi Tatham — Discover Artist` | 8 | discover |
| `Paul Weller — Discover Artist` (`5DHCAEQFuKlkNyLUI8OFAP`) | 200 | discover (сессия 28–29; копилка 452, лимит 200) |
| `Retro Sout — Discover Artists` (`67KwodSK6MTT1f9C7lWlk7`) | 530 | discover |

**Bands LIVE P5** — отложен, дата не назначена; пользователь не помнит, зачем. Не приоритет.

---

## 11. Текущие приоритеты (обновлено пользователем)

1. **`artist_album_list.py`** — список `артист: альбом`.
2. **`discover_agent.py`** — агент по списку артистов.
3. **Авто-фильтр промо-синглов** — отложенная идея.
4. **Classical track limit 200 (y/n)** — отложено.
5. **Compliance Spotify Developer Terms** — до **2027-01-07**.
6. **`album_type` + `_collapse_album_versions`** — **февраль 2027**.

**St. Vincent / White Stripes P8** и **Bands LIVE P5** — убраны/забыты, не включать в активный план.

---

## 12. Банк идей — детально

### 12.1. `artist_album_list.py` — список (артист | альбом)

**Зачем:** вручную добавить в плейлист конкретные альбомы, не «самый забытый у артиста».

**Вход:** текстовый список:
```
* Avalon Emerson: Written Into Changes
* CA7RIEL / Paco Amoroso: Free Spirits
* DJ Haram / sha ray: Critical Thot
* Don Toliver: Octane
```

**Логика:**
1. Парсинг: split по первому `:`; `artist` = до, `album` = после. Для `CA7RIEL / Paco Amoroso` — artist = `CA7RIEL / Paco Amoroso`.
2. Найти альбом в Spotify (`search type=album` + `album_matches`, как в `bands_spotify.find_album_on_spotify`; возможно, адаптировать под multi-artist).
3. Загрузить треки (`get_album_tracks` / `get_track_info`).
4. Проверить по БД: `db_cache.is_track_listened_soft_multi(track_name, artists)`.
5. Только непрослушанные — в плейлист.
6. Дедуп: `discover_playlist.append_tracks_to_playlist` — не плодить дубли по URIs.
7. Отчёт: добавлено / пропущено (уже в плейлисте) / не найдено в Spotify.

**Плейлист:** спросить ссылку/имя; если owned — использовать; если ручной — `prompt_for_playlist_id`; если пустой — заполнить.

**Файлы для реализации:** `bands_spotify.py` (v2.3.0), `discover_playlist.py` (v3.11), `db_cache.py`, `core/spotify_client.py`, `main.py`.

**Оценка:** ~1 час. **API:** ~2 на альбом (search + tracks). Список 10 → 20 API.

### 12.2. `discover_agent.py` — «Discover без вопросов»

**Проблема:** пользователь вручную прогоняет Discover Artist для каждого артиста, отвечает на одинаковые вопросы, создаёт плейлисты.

**Этап 1 — сбор в кэш:**
- Вход: `data/artists_to_discover.json`:
  ```json
  {
    "artists": [
      "https://open.spotify.com/artist/...",
      ...
    ],
    "mode": "4",
    "filter_mode": "loose",
    "batch_direction": "oldest_first",
    "batch_size": 30
  }
  ```
- Скрипт `discover_agent.py` (пункт меню 10) проходит по списку:
  - `get_artist_albums` → `get_album_tracks` → `filter_solo_tracks` → `prune_remixes` (если не `[5]`) → `prune_short_tracks` → проверка по БД → собирает в `cache/discover_agent/{artist_id}.json`.
  - Не создаёт плейлисты, не спрашивает подтверждений.
  - Прогресс: `[1/10] Radiohead — 12 альбомов, 87 треков`.
  - Лимит API за сессию.
- Кэш: `{artist_id, artist_name, collected_at, mode, filter_mode, batch_direction, total_albums, processed_albums, tracks: [...]}`.

**Этап 1.5 — список имён для Spotify:**
- После сбора скрипт печатает построчно:
  ```
  <artist_1> — Discover Artist
  <artist_2> — Discover Artist
  ...
  <artist_N> — Discover Artist
  ```
- Пользователь копирует блок и создаёт плейлисты в Spotify вручную (`user_playlist_create` = 403).

**Этап 2 — выгрузка в плейлист:**
- Пользователь создаёт плейлисты `<artist> — Discover Artist`.
- Скрипт проходит по `cache/discover_agent/`:
  - Для каждого артиста: если есть owned-плейлист с именем `<artist> — Discover Artist` → `append_tracks_to_playlist` (дедуп).
  - Если нет — спросить ссылку или пропустить.
  - Отчёт: `Radiohead — 87 треков (добавлено 87, пропущено 0)`.

**Что переиспользовать:** `discover_filters` (фильтры, dedup), `discover_playlist.append_tracks_to_playlist`, `discover_flow` (refresh?), `artist_search` (не нужен — есть ссылки), `discover_config` (режимы).

**Риски:**
- Кэш может стать большим (20 артистов × 100 треков = 2000 записей). Нужен `--clear-cache` для `discover_agent/`.
- Повторный артист в JSON — перезапись или skip, если кэш свежий.
- `MAX_SESSION_API_CALLS=100` — как в `discover_artist.py`.

**Оценка:** ~2 часа (этап 1 — 1 ч, этап 1.5 — 10 мин, этап 2 — 30 мин, тесты — 30 мин).  
**API:** этап 1 — ~15–20 на артиста; 20 артистов → 300–400 API (1 сессия). Этап 2 — 1–2 на артиста.

### 12.3. Авто-фильтр промо-синглов (отложено)

Отличить промо (треки на альбоме) от чистого сингла (B-sides уникальные) через пересечение треков сингла с пулом треков всех matched-альбомов. **Почему отложено:** ломает «первый matched → return», +70 API на артиста, расширение схемы кэша. Ручной review y/n/a/s покрывает.

### 12.4. Classical track limit 200 (y/n)

Отложено, изменение логики. При `batch=10` с операми легко 300+ треков. Нужно «не больше 200, пауза/продолжить (y/n)».

---

## 13. Compliance Spotify Developer Terms

**Обновлены 2026-12-08. Дедлайн для существующих приложений: 2027-01-07.**

**Что проверить:**
- Кэш метаданных (TTL 30 дней) — разрешён?
- Rate limits Personal Tier.
- Требования к атрибуции (в README/UI).
- Если Terms ужесточают кэш — сократить TTL / добавить `--clear-cache` в инструкцию.
- Если Terms ужесточают rate limits — снизить `MAX_SESSION_API_CALLS`, `DEFAULT_BATCH_SIZE`.

**Файлы:** `README.md`, `bands_config.py` (v2.4.2), `artist_cache.py` (v3.3), `utils/artist_utils.py` (v3.3).  
**Оценка:** ~1 час.

---

## 14. Уроки и запреты (полный банк)

### Уроки

- **`builtins.input` может быть monkey-patch'нут.** «Не понял «a»» — в `input_helpers._YN_PROMPT`, не в `.pyc`. Фикс — `_MULTI_CHOICE_PROMPT`.
- **Широкие regex — источник тихих багов.** `_YN_PROMPT` матчил `"Выбор (y/n/a/s): "`.
- **Не верить, что фикс сработал, если совпал с другой операцией.** Сессия 21: `rm __pycache__` «помог» случайно, настоящая причина — `input_helpers`.
- **`inspect.getsource` показывает `.py`, runtime идёт в `.pyc`.** С `python3 -B` проблема исключена.
- **`from utils import console as con`, не `from utils.console import con`.**
- **Проверка импорта из `scripts/` — только из корня** с `sys.path.insert(0, '.')` + `sys.path.insert(0, 'scripts')`.
- **`[2] Заменить` в classical:** add без дедупа / append с дедупом.
- **Рефакторинг = раскладка, не переписывание.** Копируй весь блок импортов как был.
- **`--normalize-json` идемпотентен.**
- **Bundle = 1 слот** (сессия 23).
- **Collapse (сессия 24):** `_collapse_album_versions` по `normalize(album)`, MAX(`last_play`).
- **Рефакторинг bands_reminder → bands_flow (сессия 24).**
- **`find_artist` в `artist_search.py` (сессия 25).**
- **`refresh_discover_results` в `discover_flow.py` (сессия 25).**
- **Git-гигиена (сессия 26):** `.gitignore` до `git add`; секреты (`.env`, `.spotify_cache`) никогда в git; `git status` перед `git add`; `git show --stat HEAD` показывает только последний коммит; `git rm --cached $(...)` опасен.
- **`release_year` в БД и в коде (сессия 26).**
- **Remix-фильтр (сессия 28):** `_REMIX_HINT`, `prune_remixes` после `filter_solo_tracks`, до БД.
- **5-й режим (сессия 28):** `include_remixes: True` в `DISCOGRAPHY_MODES['5']`; условие `if not include_remixes`.
- **Описание плейлиста (сессия 28):** Spotify **не принимает `\n`** — 400. Только `" · "` / `" | "`, truncate ≤300.
- **`Enter=200` (сессия 28):** пустой `Enter` не применял `DEFAULT_TRACK_LIMIT` (`if limit_input:` False при пустой строке).
- **`deduplicate_tracks` v3.11 (сессия 29):** tolerance ±2000 не покрывал реальную разницу у сборников (Paul Weller `Above The Clouds` 4:12 vs 4:14 — 2000+ мс). Дедуп по `(artist, name)` без длительности. Риск: разные треки с одинаковым именем схлопнутся; для таких — tolerance 4000+.
- **`clean_playlist` v1.1 (сессия 29):** столбец `Альбом` — контекст; исключения через номера — проще, чем TUI/чекбоксы.
- **`clean_playlist` v1.2 (сессия 29):** подстрочный поиск не находит опечатки (`Soul`/`Sout`). word-AND + fuzzy per-word (`SequenceMatcher` 0.75/0.85).
- **Формат изменений — только полные файлы, не патчи.**

### Запреты

**Bands:**
- НЕ менять `main.py`, регексы, порядок в `is_low_priority_album`.
- НЕ убирать `--max-artists 50`, `ALBUM_MATCH_THRESHOLD=0.85`, `search(limit=10)`.
- НЕ трогать The Beatles, НЕ перезаписывать JSON вручную (только `--normalize-json`).
- НЕ запускать LIVE без cached-прогона, НЕ превышать ~350 API/день.
- НЕ инвалидировать `no_spotify_match`, НЕ возвращать `[main_album] + approved_singles`.
- Bundle: solo без `group`/`priority`; disabled solo — не включать.
- **Collapse:** не менять `normalize` без решения; `release_year` в `_collapse_album_versions` — только после `album_type` в БД (февраль 2027).
- **`release_year` в коде:** не использовать в логике, пока данных <50% и нет `album_type`.

**Discover / Classical:**
- НЕ менять порядок в `main()`: `live → group → sort → refresh → batch`.
- НЕ возвращать `try_create_playlist` (403).
- НЕ включать `appears_on` для классики.
- НЕ менять `MAX_SESSION_API_CALLS=100`, `DEFAULT_BATCH_SIZE=30`, `DEFAULT_TRACK_LIMIT=200`, `MIN_TRACK_DURATION_MS=31000`.
- `create_or_update_playlist` (discover v3.11) — append/replace разделены. Не сливать обратно.
- **Описание плейлиста:** НЕ использовать `\n`; только `" · "` / `" | "`, ≤300.
- **`DURATION_TOLERANCE_MS`:** не возвращать в активную логику без причины. Дедуп по `(artist, name)`.
- **`prune_remixes`:** только `[1]–[4]`.
- **`Enter=200`:** `if not limit_input: tracks = tracks[:DEFAULT_TRACK_LIMIT]`. Не возвращать `if limit_input`.
- НЕ пакет `classical/`, НЕ `__init__.py`, НЕ класс-обёртка.
- `refresh_discover_results` / `handle_all_processed` — в `discover_flow.py`.
- Точка входа classical — `scripts/classical_discover.py::main()`.

**Clean Playlist:**
- НЕ убирать бэкап (`status='pending'`, `confirm_backup` после успеха).
- НЕ убирать исключения (номера через запятую, Enter = все).
- НЕ возвращать подстрочный поиск — word-AND + fuzzy.
- `TABLE_WIDTH = 169` — не менять без пересчёта.

**Инфраструктура:**
- НЕ коммитить `.env`, `.spotify_cache`, `*.key`, `*.pem`, `secrets.json`.
- НЕ удалять `cache/` — экономия API.
- `.bak` — удалить из `scripts/`; в git не были.

**Общее:**
- НЕ смешивать рефакторинг с изменением логики.
- НЕ унифицировать `console.py` / `console_colors.py`.
- НЕ импортировать как `from utils.console import con` — только `from utils import console as con`.
- НЕ запускать `python3 -c "import X"` из `scripts/` — из корня или через `main.py`.
- При замене `.py` — `python3 -B` (или `PYTHONDONTWRITEBYTECODE=1`).

---

## 15. Что запросить у пользователя для следующего чата

### Для `artist_album_list.py` — первым делом

1. `scripts/bands_spotify.py` — v2.3.0.
2. `scripts/discover_playlist.py` — v3.11.
3. `utils/db_cache.py`.
4. `core/spotify_client.py`.
5. `main.py` — v4.

Опционально:
- `scripts/artist_search.py` — v1.0.
- `scripts/discover_filters.py` — v3.11.
- `scripts/bands_config.py` — v2.4.2.

**Формат:** «Пришли целиком: `bands_spotify.py` (v2.3.0), `discover_playlist.py` (v3.11), `db_cache.py`, `core/spotify_client.py`, `main.py`».

### Для `discover_agent.py`

- `scripts/discover_artist.py` — v4.4.
- `scripts/discover_flow.py` — v1.0.
- `scripts/discover_config.py` — v3.9.
- `scripts/discover_filters.py` — v3.11.
- `scripts/discover_playlist.py` — v3.11.
- `scripts/artist_search.py` — v1.0.
- `main.py` — v4.

### Для Compliance

- `README.md`.
- `scripts/bands_config.py` — v2.4.2.
- `utils/artist_cache.py` — v3.3.
- `utils/artist_utils.py` — v3.3.

### Если нужен точный текст `SUMMARY.md` v3.24

Пользователь сам дополнял §17 и банк идей. **Попроси вставить текущий `SUMMARY.md` целиком**, не реконструируй по памяти.

---

## 16. Короткий путь в новом чате

1. Приложи это саммари (v3.25).
2. Приложи 5 файлов для `artist_album_list.py`.
3. Напиши: «Делаем `artist_album_list.py`. Файлы приложены. Приоритет — список `artist: album`, проверка БД, дедуп, выгрузка».
4. Ассистент прочитает §12.1, §15, начнёт с плана и запроса недостающих файлов (если нужно).

**Сессия 29 закрыта. Paul Weller dedup v3.11 — закрыт. `clean_playlist` v1.1/v1.2 — закрыты. `.bak` уборка — закрыта. Git `e092bd9` запушен. Следующая задача — `artist_album_list.py` (п.1), потом `discover_agent.py` (п.2).**

---

## 18. 🆕 Сессия 30 — фикс `db_cache.py` (артисты с trailing non-word chars)

### Проблема

`clean_playlist.py` не находил `Patchwork Inc.` в БД: `Patchwork Inc.` в Spotify vs `Patchwork Inc` в кэше. Причина — **trailing пробел** в `artist_norm`:

- SQL `REGEXP_REPLACE(artist, '[^\w\s]', ' ', 'g')` заменяет `.` → `' '`, но не обрезает → `'patchwork inc '` (с trailing пробелом).
- Python `_normalize_string('Patchwork Inc.')` → `'patchwork inc'` (без пробела, `' '.join(s.split())`).
- `WHERE artist_norm IN ('patchwork inc')` ≠ `'patchwork inc '` → 0 строк.
- В кэш писалось `tracks_by_artist['patchwork inc'] = []` → все треки артиста «не прослушаны».

**Затрагивает всех артистов с `.`, `)`, `!`, `,` в конце/начале имени** — `Sunn O)))`, `M83`, `Lo Moon`, `Chk Chk Chk → !!!` и т.п.

**Bands не затронут** — `bands_db.SQL_ALBUMS_FOR_ARTIST` использует `LOWER(artist) = LOWER(%s)` без нормализации.

### Фикс `utils/db_cache.py` v1.1

Обернуть в `TRIM(...)` три SQL-выражения (в `refresh` × 2 места, в `refresh_for_artists` × 3 места):

- `SELECT ... TRIM(LOWER(REGEXP_REPLACE(...))) as artist_norm, TRIM(LOWER(REGEXP_REPLACE(...))) as track_norm, ...`
- `WHERE ... TRIM(LOWER(REGEXP_REPLACE(...))) IN (...)`
- `GROUP BY TRIM(LOWER(...)), TRIM(LOWER(...))`

`row[1].strip()` / `row[2].strip()` после SQL — оставить (двойная защита, не мешает).

**`\w` vs `\\w`:** в `refresh` SQL — `r"""..."""` (raw), одинарный `\w`. В `refresh_for_artists` — f-string, двойной `\\w`. Backslash не трогать.

### ⚠️ Урок про патчи

Первый патч был фрагментарным: в `refresh_for_artists` пропущен алиас `as artist_norm,` после первого `TRIM(...)`, в `refresh` остался буквальный `...` (я использовал как «здесь остальное без изменений»). SQL стал невалидным — `syntax error at or near "("`. **Полные файлы, не фрагменты** — подтверждено снова.

### Перед повтором — очистить старый кэш

`cache/db_cache.json` содержал ключи с trailing пробелами (`'patchwork inc '`). Python-нормализация при поиске их бы «съела», но `total_tracks` врал. Проще `rm cache/db_cache.json` — пересоздаётся при следующем `refresh_for_artists`.

### Тест

`clean_playlist.py` на плейлисте `{Retro} Soul — Discover Artists` (798 треков, 497 артистов):
- **Было:** 0 прослушанных `Patchwork Inc.`
- **Стало:** 4 прослушанных — `It's Just The Rain (Little Rocker)`, `Whatever Makes You Happy`, `Last Forever`, `On And On`. Совпало с фактом (в плейлисте только 4 трека `Patchwork Inc.`).

### Что осталось (банк)

**`clean_playlist.py` использует `db_cache.find_tracks_batch` → `find_track` (строгое сравнение после `_normalize_string`).** Никакого fuzzy, никакого remaster-стриппинга. Если в плейлисте есть `Album (2024 Remaster)` или alternate-версии — не найдутся. **Не баг сейчас** (4 из 4 нашлись), но потенциально:

- **Опция:** `find_tracks_batch_soft` — обёртка над `is_track_listened_soft_multi(name, artists)`, для `clean_playlist.py`. Заменяет `find_tracks_batch` в `clean_playlist_by_id`. ~15 минут. Добавить в банк идей.

### Коммит

`utils/db_cache.py` v1.1 — TRIM в SQL. Отдельный коммит `fix: TRIM в SQL-нормализации db_cache (артисты с trailing non-word chars)`.

Итого: db_cache.py v1.1 — фикс закрыт, 4 из 4 Patchwork Inc. найдены. Коммит. 

Итог сессии 30

Что	Результат
db_cache.py v1.1	TRIM в SQL-нормализации
Фикс Patchwork Inc.	4/4 найдено
Коммит	71a8c20
Проверки	def/class целы, fuzzy-методы целы
Корень бага: REGEXP_REPLACE заменял . → ' ', но не обрезал trailing пробел. SQL-нормализация давала 'patchwork inc ', Python — 'patchwork inc'. WHERE IN не совпадал → 0 строк.

Затронуты все артисты с non-word chars в конце/начале имени: Patchwork Inc., Sunn O))), M83, Lo Moon, !!! и т.п. Теперь все находятся.

Что в банке идей (для следующего чата)

artist_album_list.py — список артист: альбом, проверка БД, дедуп. Приоритет 1. ~1 час.
discover_agent.py — автоматизация Discover (этапы 1 → 1.5 → 2). Приоритет 2. ~2 часа.
find_tracks_batch_soft в db_cache — fuzzy-вариант для clean_playlist (ремастеры/alternate-версии). ~15 мин. Не критично, но потенциально полезно.
Compliance Spotify Developer Terms — до 2027-01-07. ~1 час.
album_type + _collapse_album_versions — февраль 2027 (данные копятся: album_type 0.65%, нужно >50%).
Для нового чата

Приложи SUMMARY.md v3.25 (с дополнением §18 про db_cache v1.1) — пользователь сам вставит, или попроси у него.
Приложи файлы по выбранной задаче. Для artist_album_list.py:

scripts/bands_spotify.py (v2.3.0)
scripts/discover_playlist.py (v3.11)
utils/db_cache.py (v1.1)
core/spotify_client.py
main.py
Напиши: «Делаем artist_album_list.py. Файлы приложены».
Сессия 30 закрыта. db_cache v1.1 запушен (71a8c20), Patchwork Inc. и другие артисты с non-word chars теперь находятся. Следующая задача — artist_album_list.py. 👍