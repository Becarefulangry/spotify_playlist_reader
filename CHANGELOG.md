## CHANGELOG

Сводка по версиям саммари. Для контекста проекта — `SUMMARY.md`.
Версия = версия саммари (не git-тег). Каждая — одна сессия работы или их группа.

**Как читать:** новый → старый (v3.26 → v3.1 → архив). Внутри версии — `Добавлено` / `Исправлено` / `Изменено` / `Проверено` / `Заметки` / `Открыто`.

---

## Эволюция проекта — краткий обзор

- **v3.1 → v3.4 (сессии 3–6)** — стабилизация API-модели. `ALBUMS_MAX_LIMIT=10` (после 3 неудачных итераций 10→50→20→10 на живом), двойная защита пустого кэша, `partial.json` для recoverability, фикс A (`try_create_playlist_quiet` убран — 403).
- **v3.6 → v3.9 (сессии 5–13)** — рождение `bands_reminder` («забытые альбомы»), открытие `playlist_change_details` без scope, `input_helpers` v1 (кириллица в y/n), fuzzy-Queen (первая неудачная попытка), `_LIVE_HINT` / `_SOUNDTRACK_HINT` / `_DEMO_HINT`, интерактивное меню v1.9.
- **v3.10 → v3.11 (сессии 14–15)** — кэш `album_lookup.json` в `bands_reminder` (ratio 26×), первый реальный 429 (скользящее окно 3–4 ч), цвета лога (`console_colors.py`), `input_helpers` v1.1 (`у → e`), откат `search(limit=20) → 10`.
- **v3.12 → v3.13 (сессии 16–18)** — первые два крупных рефакторинга: `bands_*` → 6 модулей, `discover_*` → 6 модулей.
- **v3.14 → v3.15.1 (сессии 19–21)** — D-patch (fast-fail 429, PRIORITY_LABELS, no_match), фича `include_singles`, `y` не кэшируется, плоский JSON, `--normalize-json`. `AttributeError 'normalize_json'`. Ложный след со stale `.pyc`.
- **v3.16 → v3.18 (сессии 22–24)** — append в `discover_playlist`, фикс `input_helpers` v1.2 (`_MULTI_CHOICE_PROMPT`), bundle group + solo (v2.5.0 = 1 слот), `_collapse_album_versions`, canonical order + multi-line linked в `dump_bands_json`, рефакторинг `bands_reminder` → `bands_flow.py`.
- **v3.19 → v3.20 (сессия 25)** — вынос `find_artist` в `artist_search.py` (общий для discover и classical), `refresh_discover_results` + `handle_all_processed` → `discover_flow.py`.
- **DB schema** — колонка `release_year` в `public.scrobbles`.

---

## [v3.27] — 2026-12-17 (сессия 33, закрыта)

### Добавлено
- **Fallback-поиск по треку (`find_track_fallback`) в `scripts/artist_album_list.py` (v1.4+):** если позиция в списке оказалась названием трека, а не альбома, ищет трек через `sp.search(type='track')` с проверкой совпадения артиста и похожести названия (`_track_title_similarity`).
- **Резервный поиск по дискографии артиста (`_find_album_in_discography`) в `scripts/artist_album_list.py` (v1.6+):** при промахе обычного album search (если в выдаче есть признаки совпавшего артиста) находит артиста и сверяет его релизы через `ArtistCache` (спасает названия со спецсимволами/дефисами вроде `Brudna - Bielizna`).
- **Локальный кэш резолва и промахов `cache/album_list_lookup.json` (v1.7–v1.8):**
  - Сохраняет найденные `album_id` / `track_id` и метаданные альбома (`name`, `release_date`, `album_type`, `total_tracks`, `artists`), чтобы на повторных прогонах с тёплым `ArtistCache` не тратить запросы на поиск и добор альбома.
  - Кэширует промахи (`kind='miss'`, TTL 24 часа), чтобы несуществующие/Bandcamp-only позиции повторно не сжигали лимит запросов в течение суток.
- **Прогресс-бар (`ProgressBar`) и аккуратная остановка `Spinner`** в `scripts/artist_album_list.py` без лишних строк времени и перезаписи 100% полосы прогресса.

### Исправлено
- **Оператор `NOT` в запросах `sp.search` (`v1.6`):** убран неэкранированный `' - '` из строк поиска (`_safe_search_terms`), поскольку пробел + дефис в Spotify Search работал как исключение слова и ломал поиск альбомов с дефисом в названии.
- **Отсев `Kwame Ba — Rivaj` (`Kwamé Ba`) из-за диакритики и строгого скоринга артиста (`v1.8`):** добавлено снятие диакритики (`_strip_diacritics`), мягкое сравнение имён артистов и приём точного совпадения названия альбома (`exact_title_only`), чтобы альбом не уходил в «похожие» и не терялся при выгрузке.
- **Преждевременный выход из цикла поиска в `find_album` (`v1.8.1`):** ранняя остановка срабатывает только при наличии кандидата с совпавшим артистом (`_artist_score > 0`), а не при любом совпадении названия у чужого артиста (исправлен промах на `Jon Onabowu — Now's The Time`).

### Изменено
- `scripts/artist_album_list.py` v1.1 → v1.8.1: парсинг разделителей `' - '` / `' — '` / `' – '` / `' | '` / табуляции, нормализация типографских кавычек/апострофов (`’`, `‘`, `“`, `”` → ASCII), оптимизация каскада запросов поиска и кэширования.

### Проверено
- Многократные живые прогоны пункта меню **10** (`Album list`) на смешанных форматах (`Артист - Альбом`, `- Артист: Альбом`, типографские апострофы, дуэты `Siril Malmedal Hauge & Kjetill Mulelid`, релизы с дефисами и диакритикой, а также недоступные в Spotify релизы `The Tomeka Reid Quartet` и `Tyshawn Sorey`).
- Расход API снижен с десятков запросов до ~2 запросов на новый альбом (поиск + треки) и минимизирован на повторных запусках за счёт `album_list_lookup.json` и `ArtistCache`.

### Заметки
- При высоких дневных значениях счётчика API (например, 678/500 или 1418/500) рекомендуется делать паузу, чтобы не ловить `429 Rate Limit`.

## [v3.26] — 2026-12-14 (сессия 32)

### Добавлено
- **`scripts/discover_agent.py` v1.0** — пункт меню **11** «🤖 Discover Agent —
  пакетный сбор и выгрузка плейлистов». Пакетный сбор непрослушанных треков
  по списку артистов из `data/artists_to_discover.json`:
  - **Авто-резолв имён новых артистов (`prefetch_missing_artist_names`):**
    принимает URL, голый 22-символьный `artist_id`, Markdown-ссылки
    `[Имя](url)`, `[Имя](id)`, `[](url)`, `[](id)`; для новых артистов без имени
    один раз вызывает `get_artist` и записывает `[Artist Name](url)` в JSON.
  - **Превью до траты API (`print_agent_preview`):** таблица состояния по
    локальному кэшу `cache/discover_agent/{artist_id}.json` (треки, прогресс
    `processed/total` альбомов, `[✅]` при полном прохождении, остаток,
    следующая партия, статус выгрузки).
  - **Гибкий выбор на запуске:** выбор действия (`[1]` Этап 1 / `[2]` Этап 1.5
    / `[3]` Этап 2), выбор артистов по порядковым номерам (`Enter` = все или
    `1, 3`), переопределение размера партии на лету, CLI-флаги
    `--config`, `--clear-cache`, `--names-only`, `--export-only`, `--yes` / `-y`.
  - **Этап 1:** обход партии альбомов (`ArtistCache`), `filter_solo_tracks`,
    `prune_remixes` (если не режим `[5]`), проверка по `DBCache`, дедуп
    (`deduplicate_tracks` v3.11), инкрементальное сохранение
    `processed_album_ids` в `cache/discover_agent/{artist_id}.json`.
  - **Этап 1.5:** построчный вывод `<artist_name> — Discover Artist` и
    `- <N> треков` для удобного копирования при ручном создании плейлистов
    в Spotify.
  - **Этап 2:** выгрузка в существующий плейлист `<artist_name> — Discover Artist`
    (`append_tracks_to_playlist` с дедупом по URIs + `update_playlist_description`),
    фиксация `exported_tracks_count` и `last_exported_at` в кэше агента.
- **`main.py` v6** — пункт **11** `🤖 Discover Agent — пакетный сбор и выгрузка
  плейлистов` → `run_script('discover_agent')`, 
- **`scripts/discover_agent.py` v1.0 → v1.1** — проверка наличия плейлистов пользователя на Этапе 1.5 (`_fetch_existing_playlist_names` через `current_user_playlists` без учёта  регистра): недостающие плейлисты поднимаются наверх списка с меткой `🆕 СОЗДАТЬ В SPOTIFY`, существующие помечаются `✅ уже есть в Spotify`.
- Проверено на живом списке из 11 артистов: `Battles — Discover Artist` автоматически поднялся наверх с пометкой `🆕 СОЗДАТЬ В SPOTIFY` и итогом `Нужно создать в Spotify: 1 плейлист(ов)`..

### Изменено
- `main.py` v5 → v6 — добавлен пункт 11.

### Проверено
- Живой прогон `discover_agent.py` на 5 артистах (`Paul Quinichette`,
  `Frank Wess`, `Shed Seven`, `Oneohtrix Point Never`, `Şatellites`):
  авто-резолв имён новых артистов в `data/artists_to_discover.json`, превью
  состояния, сбор партий в `cache/discover_agent/*.json` (286 треков),
  построчный вывод Этапа 1.5.

### Заметки
- Этап 2 (выгрузка в Spotify) реализован; живой прогон отложен на свежий
  дневной лимит API (на конец сессии счётчик был ~494/500).
- Если на первой партии нового артиста получено `0 треков` (как у
  `Oneohtrix Point Never` 1/50), это значит, что все треки первого
  отфильтрованного релиза уже есть в БД прослушиваний либо отсеяны фильтрами.

### Коммиты
- `4e39d40` — `feat: artist_album_list v1.1 + main v5 (пункт 10)`.
- Следующий — `feat: discover_agent v1.0 + main v6 (пункт 11)`.

## [v3.25] — 2026-12-14 (сессии 30–31)

### Добавлено
- **`scripts/artist_album_list.py` v1.1** — пункт меню **10** «📋 Album list —
  добавить конкретные альбомы в плейлист». Вход: список `Артист: Альбом`
  (маркеры `*`/`-`/`1.` снимаются; первая строка может быть путём к `.txt`).
  Логика: поиск альбома в Spotify (`artist:"X" album:"Y"` → `album:"Y"` →
  fallback `X Y`, `album_matches`, проверка артиста по токенам, deluxe-preference
  через `_DELUXE_HINT`) → `ArtistCache.get_album_tracks` → **отброс коротких
  (<31 сек) и ремиксов** (`prune_remixes`) → проверка БД
  (`is_track_listened_soft_multi`) → `deduplicate_tracks` v3.11 →
  выгрузка (`append_tracks_to_playlist` / `add_tracks_to_playlist` /
  `clear_playlist`, 3-way). API: ~2 на альбом (search + tracks; треки
  кэшируются в `cache/album_tracks`). Лимит сессии `MAX_SESSION_API_CALLS=100`,
  предупреждения 80/95.
- **`main.py` v5** — пункт **10** `📋 Album list — добавить конкретные альбомы
  в плейлист` → `run_script('artist_album_list')`.

- **`scripts/artist_album_list.py` v1.1 → v1.7**:
  - Поддержка разделителя `' - '` (обычный дефис с пробелами) и нормализация типографских кавычек/апострофов (`’`, `‘`, `“`, `”` → ASCII).
  - Интерактивный прогресс-бар (`ProgressBar` из `utils/progress_bar.py`) и чистая остановка `Spinner`.
  - Резервный поиск альбома по полной дискографии артиста через `ArtistCache` (без неэкранированного `' - '` в `sp.search`, который работал как оператор `NOT`) и fallback-поиск по треку (`type='track'`), если в списке оказалось название трека.
  - Локальный кэш резолва позиций `cache/album_list_lookup.json` и ранняя остановка `find_album` для снижения расхода API-запросов.

### Исправлено
- **`utils/db_cache.py` v1.1** — `TRIM` в SQL-нормализации (в `refresh` × 2,
  в `refresh_for_artists` × 3). Баг: `REGEXP_REPLACE(artist, '[^\w\s]', ' ', 'g')`
  заменял `.` → `' '`, но **не обрезал** trailing пробел. `artist_norm` в SQL
  был `'patchwork inc '` (с пробелом), Python-нормализация — `'patchwork inc'`
  (без). `WHERE ... IN ('patchwork inc')` ≠ `'patchwork inc '` → 0 строк →
  артист «не прослушан». Затрагивает всех артистов с `.`/`)`/`!`/`,` в
  конце/начале имени (`Patchwork Inc.`, `Sunn O)))`, `M83`, `Lo Moon`, `!!!`).
  Bands **не затронут** (`bands_db` использует `LOWER(artist) = LOWER(%s)`).
  Тест: `clean_playlist` на `{Retro} Soul — Discover Artists` (798 треков,
  497 артистов) — было 0 прослушанных `Patchwork Inc.`, стало 4 (совпало с
  фактом: в плейлисте 4 трека `Patchwork Inc.`).

### Изменено
- `utils/db_cache.py` v1.0 → v1.1 — TRIM в SQL.
- `scripts/artist_album_list.py` v1.0 → v1.1 — короткие и ремиксы
  отбрасываются, как в `discover_artist` (в v1.0 включались).
- `main.py` v4 → v5 — пункт 10.

### Заметки
- Решение по `artist_album_list`: короткие и ремиксы отбрасываются
  (пользователь попросил вернуть фильтры после теста v1.0).
- Частичное совпадение артиста (multi-artist, `_artist_score < 1.0`) —
  альбом берётся, но в логе помечается `⚠️ артист совпал частично (N%)`.
- `find_tracks_batch` в `clean_playlist` использует строгое сравнение
  (без fuzzy/remaster). Для ремастеров/alternate-версий — не находит.
  **Банк идей:** `find_tracks_batch_soft` в `db_cache` — обёртка над
  `is_track_listened_soft_multi`, ~15 минут.

### Коммиты
- `71a8c20` — `fix: TRIM в SQL-нормализации db_cache`.
- `4e39d40` — `feat: artist_album_list v1.1 + main v5 (пункт 10)`.

## [v3.24] — 2026-12-13 (сессия 29)

### Исправлено
- **`deduplicate_tracks` — дедуп по (artist, name) без длительности**
  (`discover_filters.py` v3.10 → v3.11). Проблема v3.10: tolerance
  ±2000 мс не покрывал реальную разницу у сборников (Paul Weller
  «Above The Clouds» 4:12 из альбома vs 4:14 из Deluxe Edition/compilation —
  реальная разница `duration_ms` могла быть 2400+ мс). Теперь если
  `(normalize_artist(artists[0]), normalize_artist(name))` совпадает —
  второй трек отбрасывается. Порядок сохраняется.
  `DURATION_TOLERANCE_MS` оставлен для будущего, но не используется.
  Тест: Paul Weller — 7 дублей схлопнулись. Уникальные (medley
  `Amongst Butterflies / Arrival Time`, `Kosmos - Edited`,
  `Into Tomorrow - Demo`) сохранены. Копилка: 465 → 452 (−13).

### Добавлено
- **`clean_playlist.py` v1.1** — столбец `Альбом` (28 симв.) +
  исключение треков из удаления по номерам. После списка —
  ввод номеров через запятую, Enter = удалить все. `confirm_action`
  возвращает `list[tuple]` (финальные) или `None` (отмена).
  Нумерация `[idx+1:4]` (было `:3`, переполнялось >999).
- **`clean_playlist.py` v1.2** — word-AND + fuzzy per-word поиск
  плейлиста. Подстрочный поиск не находил опечатки (`retro soul`
  не матчил `Retro Sout`). Теперь все слова query должны найтись:
  точная подстрока в полном имени, **или** fuzzy per-word
  (`SequenceMatcher`, порог 0.85 для ≥7 символов, 0.75 для <7;
  пропуск пар с разницей длины > 2). Тест: `retro soul` и
  `retro sout` → `Retro Sout — Discover Artists`.

### Изменено
- `discover_filters.py` v3.10 → v3.11 — `deduplicate_tracks` без длительности.
- `clean_playlist.py` v1.0 → v1.2 — `format_track_for_display`,
  `confirm_action`, `_search_playlists`, `_is_fuzzy_word`.

### Заметки
- `DURATION_TOLERANCE_MS = 2000` в `discover_filters.py` оставлен, но
  не используется. Если у артиста два разных трека с одинаковым именем —
  поднять до 4000+, но осознанно.

---

## [v3.23] — 2026-12-12 (сессия 28)

### Добавлено
- **Remix-фильтр в Discover.** `discover_filters.py` v3.9 — `prune_remixes`
  с регексом `_REMIX_HINT` (из `bands_config.py`): remix / remixed / rework /
  reworked / refix / bootleg / mashup / mix / edit. Применяется в
  `discover_artist.main()` после `filter_solo_tracks`, до проверки по БД.
  Счётчик: `🎛️ Пропущено ремиксов: K` (только если K > 0).
- **5-й режим дискографии — «Всё сразу + ремиксы»** (`discover_config.py` v3.9).
  `include_remixes: True` в `DISCOGRAPHY_MODES['5']`. В [1]–[4] ремиксы
  отбрасываются, в [5] — оставляются.
- **Описание плейлиста метаданными** (`discover_playlist.py` v3.10/v3.11,
  `discover_artist.py` v4.3/v4.4). `update_playlist_description` получает:
  режим, фильтр, направление, партию (N/M), режим заливки (Заменить /
  Дополнить +N), треков в плейлисте, дату. Одна строка через `" · "`
  (Spotify не принимает `\n` — 400 Bad Request), truncate ≤300 символов.
  Имя артиста в описании **не** дублируется — оно в названии плейлиста.

### Исправлено
- **`Enter = 200`** (`discover_playlist.py` v3.11) — пустой `Enter` не применял
  `DEFAULT_TRACK_LIMIT` (`if limit_input:` False при пустой строке). Фикс:
  `if not limit_input: tracks = tracks[:DEFAULT_TRACK_LIMIT]`. Тест:
  Paul Weller, `Enter` → `Отобрано 200 (по умолчанию)`, в плейлист 200.
- **`deduplicate_tracks`** (`discover_filters.py` v3.10) — `round(duration/3000)*3000`
  даёт **разные бакеты** для 194000 (→195000) и 192000 (→192000) → дубль
  не схлопывается. Фикс: группировка по `(artist, name)` + допуск
  `abs(d1-d2) <= DURATION_TOLERANCE_MS` (2000). Тест: `Uh Huh Oh Yeh!`
  (3:14 vs 3:12) и `Round & Round` (4:25 vs 4:25) — схлопнулись.
- **Описание плейлиста — 400 Bad Request** (`discover_playlist.py` v3.11).
  Причина: `\n` в `playlist_change_details`. Фикс: одна строка через `" · "`,
  компактные метки, truncate ≤300.

### Изменено
- `discover_config.py` v3.8 → v3.9 — 5-й режим, `include_remixes` флаг.
- `discover_filters.py` v3.8 → v3.10 — `prune_remixes`, `deduplicate_tracks` с допуском.
- `discover_playlist.py` v3.9 → v3.11 — `update_playlist_description`, `metadata`,
  фикс `Enter=200`, описание одной строкой.
- `discover_artist.py` v4.0 → v4.4 — remix-фильтр, 5-й режим, `metadata`,
  компактные labels, `mode_short`.

### Открыто
- **Paul Weller — дубли `Above The Clouds` (4:12 vs 4:14)** не схлопнулись,
  хотя `abs(252000-254000)=2000`. Значит, реальные `duration_ms` отличаются
  на 2002+, либо данные в Spotify неточные. Диагностика — сессия 29.

## [v3.22] — 2026-12-07 (сессия 26 закрыта)

### Добавлено
- **Git-инфраструктура.** Репозиторий:
  `https://github.com/Becarefulangry/spotify_playlist_reader` (private).
  `.gitignore` исключает: `.env`, `.spotify_cache`, `venv/`, `__pycache__`,
  `cache/`, `*.bak`, `Summary/`. `.env.example`, `requirements.txt`,
  `README.md`, `CHANGELOG.md`, `SUMMARY.md` — в git.
- **`README.md`** — обзор проекта (~155 строк): что умеет, установка,
  запуск, структура, API-бюджет, секреты, ссылки на SUMMARY/CHANGELOG.
- **`CHANGELOG.md`** — история `v3.1 → v3.21` + `[DB schema]` +
  «Эволюция проекта» (6 фаз).
- **`release_year` из БД в код** (детали — в `[v3.21]`):
  SQL → `cand` → `matched['db_release_year']`. Логика не меняется
  (`_collapse_album_versions` не использует `release_year` — обоснование
  в docstring).

### Изменено
- **`scripts/bands_config.py` v2.4.1 → v2.4.2** — SQL `SQL_ALBUMS_FOR_ARTIST`
  получает `MAX(release_year) AS release_year`.
- **`scripts/bands_db.py` v1.0 → v1.1** — `query_db_for_artist` кладёт
  `release_year` в `cand` (int или `None`).
- **`scripts/bands_flow.py` v1.0 → v1.1** — `process_artist` кладёт
  `db_release_year` в `result['matched']`.

### Заметки
- **Заполнение БД `release_year`** — 0.4% (2089 / 500849). Идёт параллельно:
  MusicBrainz → Deezer → Discogs → Spotify. `release_year=None` в matched —
  ожидаемо.
- **`_collapse_album_versions` с `release_year`** — отложено до появления
  колонки `album_type` в `scrobbles` (studio/live/remaster/compilation).
  Иначе разделение по году сломает фикс v2.5.1.
- **Git-пейджер:** `git config --global core.pager cat` — `less` залипал
  после `git log` / `git show`.
- **Arctic Monkeys `include_singles: false`** — намеренное решение
  пользователя. Не восстанавливать.

### Проверено
- `--dry-run --priority 1 --max-artists 1` — `matched['db_release_year']`
  = `None` у Miles Kane `First Of My Kind EP` (в БД не заполнено).
  API 1, кэш цел.
- `query_db_for_artist` возвращает `release_year` в `cand`
  (проверено через `last_run.json`).


## [v3.21] — 2026-12-07 (сессия 26, продолжение)

### Добавлено
- **`release_year` из БД → в `matched`.** SQL `SQL_ALBUMS_FOR_ARTIST`
  (`bands_config.py` v2.4.2) получает `MAX(release_year) AS release_year`.
  `query_db_for_artist` (`bands_db.py` v1.1) кладёт `release_year` в `cand`.
  `process_artist` (`bands_flow.py` v1.1) кладёт `db_release_year` в
  `result['matched']` (int или `None`).
  **Логика не меняется:** `_collapse_album_versions` пока **не использует**
  `release_year` — обоснование в docstring функции (normalize убирает любые
  скобки, без `album_type` в БД нельзя отличить remaster от live по году).

### Заметки
- **Заполнение БД `release_year`** — отдельная задача, идёт параллельно
  (MusicBrainz → Deezer → Discogs → Spotify). На момент коммита:
  **2089 / 500849 (0.4%)**. `release_year=None` в matched — ожидаемо.
- **`_collapse_album_versions` с `release_year`** — отложено до появления
  колонки `album_type` в `scrobbles` (studio/live/remaster/compilation).
  Иначе разделение по году сломает работающий фикс v2.5.1:
  `Album` (1987) + `Album (Remaster)` (2018) — одна работа, схлопнуть;
  `Album` (1987) + `Album (Live)` (2020) — разные, не схлопывать.
  По `release_year` оба случая «разные годы». Нужен `album_type`.
- **Arctic Monkeys JSON:** `include_singles: false` (был `true` в v3.20).
  `linked` восстановлен. Если `false` не намеренно — вернуть `true`.
  Dry-run P1 показал `First Of My Kind EP` от Miles Kane вместо
  `Come Closer` — это следствие смены флага, не баг.

### Проверено
- `--dry-run --priority 1 --max-artists 1` — цепочка работает,
  `matched['db_release_year']` = `None` (Miles Kane `First Of My Kind EP`,
  в БД не заполнено). API 1, кэш цел.
- Импорт из корня: `bands_db.query_db_for_artist` возвращает
  `release_year` в `cand` (проверено через `last_run.json`).


### Добавлено
- Колонка `release_year` в `public.scrobbles`.
  Схема: `id, artist, album, track, play_date, release_year`.
  Закрывает задачу «Дообогатить БД годом релиза» (была в банке v3.20 §16).
  Открывает следующую: **использовать `release_year` в коде** — например,
  для точного схлопывания версий альбомов в `_collapse_album_versions`
  (сейчас по `normalize(album)` склеивает `Album` и `Album (Live)`).
  Оценка: ~1 час.

---

## [v3.20] — 2026-11-30 (сессия 25, закрыта)

### Добавлено
- **`scripts/discover_flow.py` v1.0** — `refresh_discover_results` и
  `handle_all_processed` вынесены из `discover_artist.py`. По образцу `bands_flow.py`.

### Изменено
- **`discover_artist.py` v3.9 → v4.0** — тонкая точка входа: только `main()`.
  Импортирует из `discover_flow`. `find_artist` — из `artist_search`.
  Убраны неиспользуемые импорты: `load_discover_results`, `prune_short_tracks`, `typing`.

### Проверено
- `discover_artist.refresh_discover_results is discover_flow.refresh_discover_results` → True.
- Smoke-test через `main.py` → 7.

---

## [v3.19] — 2026-11-30 (сессия 25, часть 1)

### Добавлено
- **`scripts/artist_search.py` v1.0** — общий `find_artist(reader)` для
  `discover_artist` и `classical_discover`. Убрано реальное дублирование
  ~80 строк (две функции были идентичны построчно).

### Изменено
- **`discover_artist.py` v3.8 → v3.9** — `from artist_search import find_artist`.
  Inline `find_artist` удалена. Убраны `parse_artist_url`,
  `search_artist_by_name`, `get_artist`, `Optional` из typing.
- **`classical_discover.py` v5.0 → v5.1** — то же самое.

### Проверено
- `discover_artist.find_artist is artist_search.find_artist` → True.
- `classical_discover.find_artist is artist_search.find_artist` → True.
- Smoke-test через `main.py` → 7/8.

---

## [v3.18] — 2026-11-30 (сессия 24)

### Добавлено
- **`scripts/bands_flow.py` v1.0** — `_collect_bundle_artists`,
  `_collapse_album_versions`, `process_artist`, `_apply_names` вынесены из
  `bands_reminder.py`. По образцу classical v5 (сессия 23).

### Исправлено
- **`_collapse_album_versions` (v2.5.1)** — схлопывание версий одного
  альбома (remaster / deluxe / anniversary) по `normalize(album)`,
  `MAX(last_play)` в группе.
  **Баг:** у David Bowie `Never Let Me Down` (2013) и
  `Never Let Me Down (2018 remaster)` (2026) — `process_artist` matched
  на старую, возвращал `db_last_play = 2013-03-25`, хотя ремастер слушали
  в 2026 → один и тот же альбом возвращался из раза в раз.
  **После фикса:** группа → MAX = 2026-11-25, ушла из «самого забытого».
  Затронуты: Ziggy Stardust ×4, Low ×3, Aladdin Sane ×3, Let's Dance ×3 и др.

### Изменено
- **`bands_reminder.py` v2.5.1 → v2.6.0** — тонкая точка входа: `main()`,
  `save_last_run`, `_entry_label`, `_print_matched`. Импортирует из `bands_flow`.
  `bands_config.py` v2.4.1, `bands_dialogs.py` v2.4.0, `bands_spotify.py` v2.3.0,
  `bands_db.py`, `bands_cache.py`, `main.py` — не менялись.

### Проверено
- `bands_reminder.process_artist is bands_flow.process_artist` → True.
- `bands_reminder._apply_names is bands_flow._apply_names` → True.
- Smoke-test `--dry-run --priority 1 --max-artists 1|2` — Bundle, collapse,
  manual singles работают как в v2.5.1.

### Открыто
- ⚠️ JSON Arctic Monkeys потерял `include_singles` и `linked`
  (намеренно или случайно — уточнить).

---

## [v3.17] — 2026-11-28 (сессия 23)

### Добавлено
- **Bundle group + solo (v2.5.0):** в JSON у артиста может быть массив
  `linked` с сольниками. Первая реализация (v2.4.0) — `_expand_with_linked`
  разворачивал bundle в N независимых записей → N matched на бандл.
  **Переделано в v2.5.0:** `_expand_with_linked` удалена, `process_artist`
  bundle-aware (`_collect_bundle_artists`). Один matched на бандл
  (самый давний неслушанный среди parent + всех linked).
- **`dump_bands_json` v2.4.1** — canonical order полей + multi-line `linked`:
  ```json
  { "name": "Interpol", "enabled": true, ..., "id": "...", "linked": [
    { "name": "", "enabled": true, "include_singles": false, "id": "..." },
    { "name": "", "enabled": true, "include_singles": false, "id": "..." }] },

```

* **`bands_config.py` v2.4.0 → v2.4.1** — `extract_artist_id` принимает и URL,
и голый ID (22 base62). `get_artist_id`, `get_artist_linked`,
`resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`.
* **`bands_reminder.py` v2.4.0** — bundle group + solo, url→id.
* **`bands_dialogs.py` v2.4.0** — `_format_artist_preview` показывает `+N: имя`.

### Исправлено

* **`[2] Заменить` в classical → v5.1** — после clear кэш
`get_playlist_tracks` не инвалидировался, `add_tracks_to_playlist` возвращал
«все уже в плейлисте» → 0 added. Пользователь видел «✅ ГОТОВО», но плейлист
пустел. Разведены `add` (без дедупа) и `append` (с дедупом), вынесен
`_clear_playlist`, `_upload_track_uris`, `_ask_playlist_action` (3-way,
Enter = `1` — безопасно, не стирает). Тест: Karajan replace → 69 треков.

### Изменено

* `--normalize-json` расширен: миграция `url → id` + reformat + flat.

### Открыто

* Не проверена идемпотентность `--normalize-json` (два прогона → md5).
* Не проверен `--dry-run --priority 1` целиком после bundle v2.5.0.
* Submarine (Alex Turner) `skip_reason: null` — в bundle не выигрывает
у Come Closer (2011), ждёт старения.

---

## [v3.16] — 2026-11-27 (сессия 22)

### Добавлено

* **Append в `discover_playlist.py` v3.9** — режим `[1] Дополнить` (дедуп
по URIs), `[2] Заменить` (без дедупа, после clear), `[3] Отмена`.
Вынесено `_upload_track_uris`, `append_tracks_to_playlist`,
`add_tracks_to_playlist`. Тест: White Stripes → Jack White в один плейлист.
* **`utils/input_helpers.py` v1.2** — фикс «Не понял «a»». Настоящая причина —
широкий `_YN_PROMPT` матчил `"Выбор (y/n/a/s): "`. Добавлен
`_MULTI_CHOICE_PROMPT` — если промпт матчит, **не** y/n.
* **`classical_playlist.py` v5.1** — фикс `[2] Заменить` (см. v3.17).

### Изменено

* **`classical_discover.py` v4 → v5** — разложен на 5 модулей:
`classical_config`, `classical_storage`, `classical_playlist`,
`classical_dialogs`, `classical_discover`. Логика 1:1.

---

## [v3.15.1] — 2026-11-26 (сессия 21)

### Добавлено

* **Фича `include_singles**` (v2.3.0) — флаг в JSON `"include_singles": true|false`.
**Вариант B:** отключает **только** проверку №1 `is_low_priority_album`
(`album_type='single'`). Проверка №5 (`len(uris)<=1`) остаётся. Ручной
review y/n/a/s для синглов 2+ треков.
* **Плоский JSON** (v2.3.2): `dump_bands_json` — каждый артист одной строкой.
* **`--normalize-json`** (v2.3.2): пересохраняет JSON в плоском виде, 0 API.

### Исправлено

* **`AttributeError 'normalize_json'`** (v2.3.2) — забыли поле в
`build_args_interactive` при добавлении флага в парсер.
* **`a` в `ask_single_decision**` — подозрение на stale `.pyc`.
Оказалось — **ложный след**. Настоящая причина в `input_helpers.py`
(фикс в v3.16). Удаление `__pycache__` в сессии 21 «помогло» случайно.

### Изменено

* `bands_config.py` v2.3.2, `bands_dialogs.py` v2.3.2, `bands_reminder.py` v2.3.2,
`bands_spotify.py` v2.3.0 — фиксы и фичи.

---

## [v3.14] — 2026-11-25 (сессии 16–20 + работа вне чата)

⚠️ v2.3.0–v2.3.2 восстановлены **по коду**, не по истории чата (сессии
19–20 шли в другом чате). Детали решений могут расходиться с фактом.

### Добавлено

* **D-patch (v2.2.1):**
* **Fast-fail 429** (`bands_spotify._call_with_429_retry`):
`RETRY_FAST_FAIL_THRESHOLD = 300`. При `Retry-After > 300` — не спит,
печатает `🛑 ... fast-fail, не ждём`, пробрасывает исключение.
* **`PRIORITY_LABELS`** (`bands_dialogs`) — вынесен на уровень модуля:
`{1:'must', 2:'normal', 3:'low', 4:'p4', ..., 7:'p7'}`.
⚠️ Для p4–p7 — просто номера (осмысленные метки — задача на будущее).
* **`[no_match]`** в свежем прогоне `process_artist` — симметрия с `[cached]`.


* **Фича `include_singles` (v2.3.0–v2.3.2)** — детали в v3.15.1:
флаг в JSON, `Вариант B` (пропускает только проверку №1
`album_type='single'`), ручной review y/n/a/s для 2+ треков,
`single_manual='include'` в кэше, auto-invalidation при `include_singles=True`.
**Preference в `find_album_on_spotify`:** album → compilation → **single**
→ non_deluxe → deluxe fallback.
* **`y` не кэшируется (v2.3.1):** `y` → `skip_cache=True`,
`a` → `pending_manual_include=True`. До фикса `y` и `a` кэшировались
одинаково, `y` переставал спрашивать.
* **Плоский JSON (v2.3.2):** `dump_bands_json` — каждый артист одной
строкой. `--normalize-json` — пересохранить (0 API).

### Исправлено

* **`AttributeError 'normalize_json'` (v2.3.2):** `build_args_interactive`
возвращает ручной `Namespace` — новый флаг `--normalize-json` не был в нём.
Через CLI работало, через интерактив — падало. Фикс: `normalize_json=False`
в Namespace + `getattr(args, 'normalize_json', False)` в reminder.

### Заметки

* **`single_manual`** — не аргумент `cache_store_match`, а **постфактум
дописывается** в `process_artist`. API `bands_cache.py` не менялся.
* `include_singles: true` пользователь сам расставил у 5 артистов
(Arctic Monkeys, Interpol, Kings of Leon, Morrissey, Broken Social Scene).
* Кэш bands: **456 записей** (было 164 в v3.13 — пользователь сам нагнал).
* JSON: **74 enabled / 80 записей**.

### Открыто

* **`PRIORITY_LABELS` p4–p7** — механизм есть, осмысленных меток нет.
* **`Why'd You Only Call Me...`** (Arctic Monkeys) — `no_spotify_match`.
* St. Vincent (P8, URL в `name`), The White Stripes (P8 дубль) — пользователь сам.
* The Beatles — `group`/`priority`.
* Рефакторинг `classical_discover.py` v4 — отложен, цель сессии 19–20.

---

## [v3.13] — 2026-11-22 (сессии 16–18)

### Добавлено

* **Второй рефакторинг завершён:** `discover_artist.py` v3.5 → **v3.8**,
разложен на **6 плоских модулей** (по образцу `bands_*`):
| Модуль | ~строк | Содержимое |
| --- | --- | --- |
| `discover_config.py` | 110 | константы, `DISCOGRAPHY_MODES`, pure-утилиты |
| `discover_storage.py` | 70 | `study_progress` + `discover_results` JSON |
| `discover_filters.py` | 250 | live, deluxe, solo, dedup, prune, партии |
| `discover_dialogs.py` | 210 | меню, отчёты, `print_tracks_table` |
| `discover_playlist.py` | 197 | Spotify-обёртки |
| `discover_artist.py` | 602 | оркестрация (было 1400) |


**Порядок шагов 4↔5 изменён:** `dialogs` раньше `playlist`. Причина:
`create_or_update_playlist` вызывает `print_tracks_table` — иначе цикл.
Логика 1:1. Граф импортов плоский, циклов нет.

### Исправлено

* **`grep limit > 10`** — закрыт. В исходниках нет, только в `__pycache__/*.pyc`.

### Проверено

* **Смоук-тест Suede, режим 1** — все стадии вызвались, отмена на `apply_batch_direction`. 0 записей в Spotify. API ~2–4.

### Заметки

* `print_tracks_table` — в `dialogs`, не в `playlist` (визуализация).
* `handle_all_processed` + `refresh_discover_results` — в `discover_artist.py` (оркестрация).
* Кэш bands: **164 записи**. JSON: **80/70**. API: **~332–334/500**.

### Открыто

* Рефакторинг `classical_discover.py` v4 — следующая цель.
* Флаг `singles` — идея, требует решения по варианту (A/B/C).
* Мелочи bands: fast-fail 429, p4–p7, no_match — отложены.

---

## [v3.12] — 2026-11-20 (сессии 16–17)

### Добавлено

* **Первый крупный рефакторинг завершён:** `bands_reminder.py`
v2.0.2 → **v2.2.0**, разложен на **6 плоских модулей** (не пакет,
нет `__init__.py`):
| Модуль | ~строк | Содержимое |
| --- | --- | --- |
| `bands_config.py` | 260 | константы, регексы, утилиты, категоризация |
| `bands_db.py` | 30 | `query_db_for_artist` |
| `bands_cache.py` | 150 | `album_lookup.json` |
| `bands_spotify.py` | 200 | 429 retry, Spotify-обёртки, счётчик API |
| `bands_dialogs.py` | 250 | меню, `print_groups/priorities`, `build_args_interactive` |
| `bands_reminder.py` | 450 | оркестрация (было 1500) |


Логика 1:1. Поведение подтверждено 8 прогонами.
* **`bands_config.py` v1.0 → v1.1** — категоризация (`get_artist_group`,
`get_artist_priority`, `parse_csv_groups`, `parse_csv_priorities`,
`filter_artists`) перенесена из `bands_reminder.py`. Причина: избежать
цикла `reminder ↔ dialogs`.
* **`get_session_api_calls()`** — публичный геттер в `bands_spotify.py`.
Причина: `from bands_spotify import _session_api_calls` дал бы снимок
значения на момент импорта; геттер всегда читает актуальное.

### Проверено

* `--list-groups` / `--list-priorities` (0 API) — 10 групп, P1–P7 по 10, 70 enabled.
* `--dry-run --priority 1 --max-artists 3` — **3 API / 90 hit / 0 miss / 48 треков**.
* Интерактив (TTY) — меню открывается, P1–P7 видны.
* Стресс-тест `--no-cache` (122 API) — кэш не тронут
(`cache=None` → `save_cache(None)` = no-op).

### Заметки

* **`DB_DSN` / `SQL_ALBUMS_FOR_ARTIST**` — только в `bands_config.py`.
`RETRY_*` — тоже. `bands_db.py` их импортирует.
* **`_now_iso()`** — только в `bands_cache.py` (приватный).
* **`save_last_run`** — в `bands_reminder.py` (оркестрация, не кэш).
* **`_format_api_line`** — в `bands_spotify.py`.
* Кэш bands: **164 записи**. JSON: **80/70**. API: **330/500 (66%)**.
* **10 пустых заготовок в JSON — не чистить.**

### Открыто

* Рефакторинг `discover_artist.py` v3.5 — следующая цель.
* `grep limit > 10` — не проверено (закрыто в v3.13).
* The Beatles — `group`/`priority`.

---

## [v3.11] — 2026-11-18 (сессии 14–15)

### Добавлено

* **`utils/console_colors.py` v1.0** — ANSI-обёртки для цветов лога:
`c_artist`, `c_matched`, `c_skip`, `c_cached`, `c_cached_matched`, `c_api`,
`c_warn`, `c_error`, `c_bold`, `c_dim`. Автономный, автоотключение по
`NO_COLOR` / не-TTY. Пока используется только в `bands_reminder.py`.
* **`utils/input_helpers.py` v1.1** — новый режим «меню»: одиночный
кириллический символ → QWERTY. Главный кейс: **`у` → `e**` (выход в
`main.py`). Цифры/латиница/многосимвольный ввод — как есть. y/n-промпты
без изменений.
* **Цветной лог** в `bands_reminder.py` v2.0.2 — `--no-color`, `NO_COLOR=1`,
не-TTY. Флаг вычищается из `sys.argv` перед interactive-детектом, чтобы
`python3 main.py → 9` без флагов не уходил в LIVE.

### Исправлено

* **`search(limit=20)` → `limit=10**` (v2.0.2, откат). Причина: Spotify
Search API принимает `limit` только 0–10 (`limit=20 → 400 Invalid limit`).
Interpol остаётся на deluxe (28 треков, Tenth Anniversary Edition).
Пользователь: «иногда послушать делюкс — не проблема, могу скипнуть».

### Проверено

* `--list-groups` / `--list-priorities` (0 API) — 70 enabled, P1–P7 по 10.
* `--dry-run --priority 1 --max-artists 3` (3 API, 90 hit / 0 miss).
* `у` в главном меню → выход (input_helpers v1.1).
* `n` / `т` / `д` в y/n-промптах → работают.
* Ctrl-C в `_pause()` — безопасно, плейлист не тронут.

### Заметки

* Кэш bands: **164 записи**. JSON: **80/70**. API: **36/500 (7%)**.
* **Рефакторинг `bands_reminder.py` приоритетнее `discover_artist.py**`
(используется чаще, растёт быстрее).

### Открыто

* Рефакторинг `discover_artist.py` v3.5 — следующая цель (5 модулей).
* Рефакторинг `classical_discover.py` v4 — отложен.
* `grep limit > 10` — не проверено (закрыто в v3.13).

---

## [v3.10] — 2026-11-17 (сессия 14)

### Добавлено

* **`bands_reminder.py` v2.0.1** — полная перезапись с кэшем
`album_lookup.json` (TTL 30 дней, атомарная запись). Флаги
`--clear-cache`, `--no-cache`.
* **Кэш `album_lookup.json**` — `version=1`, ключ
`normalize(artist) + "||" + normalize(album)`. Записи: `spotify_album_id`,
`spotify_album_name`, `album_type`, `total_tracks`, `skip_reason`,
`deluxe_fallback`, `checked_at`. **uris не кэшируются** (треки могут
меняться). Кэшируются skip, no_match, matched.
* **`_DELUXE_HINT` preference (v2.0.1)** — 4-уровневая: album (обычный) →
compilation → deluxe fallback → fuzzy. `_DELUXE_HINT` — preference,
**не фильтр** (если обычной версии нет, делюкс остаётся).

### Исправлено

* **v2.0.1 preference делюкса работает на живом.** The Cure: `The Top (Deluxe Edition)`
27 треков → `The Top (Remastered Version)` 10 треков.
* **`deluxe_fallback` впервые на живом:** Interpol → `Turn On The Bright Lights (Tenth Anniversary Edition)`, 28 треков. Обычной версии в первых
10 результатах search не было. Правило «делюкс, если обычной нет»
работает как задумано. **Не баг** — ограничение `limit=10`.

### Проверено

* **Кэш на 3 артистах:** 1-й прогон — 79 API (53 miss). 2-й — **3 API**
(53 hit / 0 miss). **Ratio 26×**.
* **LIVE P1** — 10/10 артистов → **141 трек** в плейлист.
`Bands you should listen to` = 141 треков (было 62). API 146.
* **429 с `Retry-After: 13186 s**` (~3.66 часа) при 462/500. Модель
бюджета уточнена: `DAILY_SOFT_LIMIT=500` — визуальный счётчик,
реальный лимит — скользящее окно 3–4 ч, ~600–800. После паузы 8+ ч
окно обнулилось → 621/500 (124%) прошло без 429.

### Заметки

* **JSON переразмечен:** 80 записей, **70 enabled / 10 disabled**.
P1–P7 по 10 (было 16/28/24). Метки `must/normal/low` только для P1–P3.
* **`single_manual`** — не аргумент `cache_store_match`, а постфактум
дописывается в `process_artist`.
* API: **671/500 (134%)** на конец сессии 14, 429 не было (после паузы).

### Открыто

* **Interpol на deluxe (28 треков)** — фикс через `search(limit=20)`
(1 строка, +0 API) — сделано в v3.11.
* `input_helpers` v1 — **не проверен на живом**. Проверен в v3.11.
* The Beatles — `group`/`priority`.

---

## [v3.9] — 2026-11-17 (сессии 5–13)

### Добавлено

* **`bands_reminder.py` v1.5–v1.9** — категоризация (Вариант A): поля
`group` + `priority` в JSON + флаги `--group`, `--priority`,
`--max-artists`, `--list-groups`, `--list-priorities`.
* **v1.6:** `album_type='single'` (вместо `len(uris)<=1`) — надёжнее.
`Who The F*** Are Arctic Monkeys?` (5 треков) ловится корректно.
* **v1.7:** `_LIVE_HINT` — пропуск концертников.
* **v1.8/v1.9:** интерактивное меню при запуске без флагов в TTY.
`main.py` не меняется — `module.main()` подхватывает меню автоматически.
v1.9 — единый пункт «По приоритету» + подменю динамически из `p_counts`.
* **`_SOUNDTRACK_HINT`** (v1.9) — фикс Tindersticks →
`Les Salauds (Original Soundtrack)`.
* **`_DEMO_HINT`** (v1.9) — фикс FJM → `I Love You, Honeybear Demos, etc.`

### Исправлено

* **fuzzy-Queen (v1.4 → v1.6).** v1.4 не работал: `_ROMAN_OR_DIGITS_END`
без `IGNORECASE`. После `normalize()` строки строчные → `[IVX]` не матчит
`i`/`iii` → `SequenceMatcher` 0.9375 ≥ 0.85 → ложный матч.
**Фикс:** `re.compile(r'(?:\b[IVX]+|\d+)$', re.IGNORECASE)`.
**Урок:** «проверено в голове» ≠ проверено.
* **`try_create_playlist_quiet` убран** из `discover_artist.py` —
`user_playlist_create` всегда 403. Сразу `prompt_for_playlist_id`.
* **Первое успешное LIVE `--group classic-rock,art-rock**` — 6 артистов
→ 62 трека, описание обновлено, end-to-end работает.

### Заметки

* **`playlist_change_details` работает без scope `playlist-modify-***`
(открытие сессии 8).
* **`DAILY_SOFT_LIMIT=500` — визуальный.** 671/500 (134%) → 0 × 429.
* **FJM = 31 API из 68 (46%)** в LIVE-сессии 13 — аргумент за кэш.
* Пользователь включил 23 артиста: **64 enabled / 2 disabled**
(было 41/25). The Beatles резолвнулся через `get_artist`.
* **`_LIVE_HINT` / `_SOUNDTRACK_HINT` / `_DEMO_HINT` / `_REMIX_HINT**` —
не менять без причины. `\bscore\b` не включён (Fugees «The Score»),
`alternate` — только в связке `takes/versions`.

### Открыто

* **Кэш `album_lookup.json**` — реализован в v3.10.
* **`input_helpers` v1** — не проверен на живом.
* `5Wabl1lPdNOeIn0SQ5A1mp` — `enabled:true`, `name:""` — случайный enable?
* The Beatles — `group`/`priority`.
* `allowed_album_ids`, Bach, Sibelius — отложены.

---

## [v3.8] — 2026-11-14 (сессии 5–10, инкремент к v3.6)

### Добавлено

* **`bands_reminder.py` v1.2–v1.4:**
* **v1.2** — retry при 429 для search / playlist-операций /
`playlist_change_details` (до 3 попыток, `Retry-After`).
* **v1.3** — счётчик API (session + daily), вывод после каждого артиста.
* **v1.4** — fuzzy-фикс (римские/арабские цифры в конце названия) +
skip синглов (`len(uris) <= 1`) + skip remix-альбомов (все треки
содержат `remix/edit/mix/rework/refix/bootleg/mashup`).


* **`utils/input_helpers.py` v1 (новый, сессия 10)** — monkey-patch
`builtins.input()` для кириллицы в y/n:
* **Да:** `y`, `yes`, `yeah`, `yep`, `д`, `да`, `н` (физическая `y`).
* **Нет:** `n`, `no`, `nope`, `нет`, `т` (физическая `n`).
* Невалидный ввод → warning + **переспрос** (не сбрасывает сессию).
* Пустой Enter → `''`, caller решает.
* Работает только для промптов с `y/n` (regex `_YN_PROMPT`).
* Патч в `main.py`: `from utils import input_helpers; input_helpers.patch()`.



### Исправлено

* **`try_create_playlist_quiet` убран** из `discover_artist.py` (фикс A, v3.5).
Глотал 403 молча + тратил 2 сек паузы + 1 API. Теперь сразу
`prompt_for_playlist_id`, как в `classical_discover.py`.

### ⚠️ Заявлено, но на живом не работало (фикс в v3.9)

* **fuzzy-Queen** — `Greatest Hits I` vs `Greatest Hits III` (ratio ~0.97).
v1.4 добавил `_ROMAN_OR_DIGITS_END` **без `IGNORECASE**` → ложный матч.
* **skip синглов** — v1.4 использовал `len(uris) <= 1`, но 2-трековые
синглы (`Who The F*** Are Arctic Monkeys?` — 5 треков) проходили.
**Фикс — v3.9 (v1.6): `album_type='single'**` (надёжнее).
* **skip remix-альбомов** — работает (все треки матчат `_REMIX_HINT`).

### Проверено

* **LIVE `bands_reminder` v1.2:** 40 артистов → **288 треков** в плейлист,
API ~260, 0 × 429. Массовый прогон.
* **LIVE 15 артистов:** 136 треков (сессия 8).
* `input_helpers` v1 — **не проверен на живом**.

### Заметки

* **`playlist_change_details` работает без `playlist-modify-***` (открытие
сессии 8): можно менять описание и содержимое существующего плейлиста,
нельзя только создавать новые.
* **Кириллица в y/n — реальная проблема** (сессия 10): пользователь дважды
нажал `н` вместо `y`, сессия отменилась, 10 API впустую.
* `check_unused_imports.py` — `discover_artist.py` 0 мёртвых импортов после
v3.5 (`to_api_exception` убран).

### Открыто

* **`input_helpers` v1** — не проверен на живом.
* **fuzzy-Queen и skip-singles** — фикс в v3.9 (v1.6), не в v3.8.

---

## [v3.6] — 2026-11-05 (сессии 5–8, заменяет v3.5)

### Добавлено

* **`bands_reminder.py` v1.0–v1.1 (новая фича, сессии 7–8)** —
«Bands you should listen to»:
* **SQL к PostgreSQL** `public.scrobbles`, семантика `MIN(MAX(play_date))`
— альбом с самым старым `MAX(play_date)` среди всех треков.
* **Fuzzy-match** через `SequenceMatcher` с порогом **0.85**
(нормализация: lower, strip, убрать скобки, убрать
`- deluxe/remaster/...`, убрать `[^\w\s]`).
* **Перебор кандидатов:** если альбома нет в Spotify (`search(type='album')`),
берётся следующий по `last_play ASC`. Проверено на
`The War On Drugs → BIRP! February 2012` (не найден) → `Barrel of Batteries`.
* **v1.1:** обновление описания плейлиста через `playlist_change_details`
(`🔄 Обновлено: YYYY-MM-DD HH:MM (N треков)`).
* `cache/bands_reminder/last_run.json` — перезаписывается после
каждого артиста (без истории).
* `--dry-run` — только `last_run.json`.
* **БД — PostgreSQL напрямую через `psycopg2.connect()**`, не через
`db_cache.py`. DSN захардкожен.
* `data/bands_to_listen.json` — `playlist_id` + `artists[]` (`url`, `name`, `enabled`).



### Проверено (на живом API)

* **LIVE 15 артистов:** 15/15 matched с первого кандидата → **136 треков**
в плейлист, API ~45. Перебора не было (кроме 8 старых из сессии 7).
* **LIVE 8 артистов (сессия 7):** 59 треков, API ~20. Перебор сработал
на `The War On Drugs → BIRP! February 2012`.
* **`playlist_change_details` работает без `playlist-modify-***` —
описание обновляется, несмотря на 403 в `user_playlist_create`.

### Заметки

* **`playlist_change_details` — открытие сессии 8:**
| Метод | Результат |
| --- | --- |
| `user_playlist_create` | **403** (нет scope) |
| `playlist_change_details` | **✅ работает** |
| `playlist_replace_items` | ✅ работает |
| `playlist_add_items` | ✅ работает |


Spotify даёт менять содержимое и описание существующего плейлиста даже
без `playlist-modify-*`, но не даёт создавать новые.
* **JSON `bands_to_listen.json`:** 31 артист (8 старых + 23 новых),
**15 enabled / 16 disabled.** Пользователь сам включает disabled
порциями для контроля API-затрат.
* **Не проверено:** `playlist_change_details` для публичных/чужих плейлистов.

### Открыто

* **fuzzy-Queen (v1.4) и skip singles (v1.4)** — см. v3.8.
* **`input_helpers` v1** — появится в v3.8.
* **`try_create_playlist_quiet` убран** — в v3.5, см. v3.8.

---

## [v3.4] — 2026-11-05 (сессии 5–6)

### Добавлено

* **Вариант B (recoverability)** в `artist_utils` / `artist_cache`:
* **`ALBUMS_MAX_LIMIT = 10`** — реальный max для `artist_albums`
у этого приложения (см. ниже).
* **Адаптивная пауза:** `_pause_current`, `_on_429()`, `_on_success()`,
`reset_pause()`. `PAUSE_BACKOFF=2.0`, `PAUSE_MAX=30.0`,
`PAUSE_RECOVERY_AFTER=5`. Цикл: `2→4→8→2(5 успехов)→30(потолок)→reset→2`.
* **Постраничное кэширование** (`partial.json`): `PARTIAL_TTL_HOURS=24`,
`_partial_path`, `_load_partial`, `_save_partial`, `_delete_partial`.
При Ctrl+C или 429 — `partial.json` сохранён, следующий запуск
продолжит с offset.
* **`format_rate_limit_message(retry_after, context)`** — короткий
(`< 3600`) и длинный (`>= 3600`) варианты.
* **`on_page` callback** в `get_artist_albums` (через `ArtistCache`).



### Исправлено

* **`ALBUMS_MAX_LIMIT`: путь 10 → 50 → 20 → 10.**
* Сессия 5: `50` по документации Spotify → `400 Invalid limit` на Kaidi Tatham.
* Сессия 6: `20` → снова `400 Invalid limit` на Sibelius.
* Сессия 6: `10` → **работает** (Kaidi Tatham 51 альбом).


**Урок:** проверять лимиты на живом API, а не по документации.
Реальный max зависит от типа приложения (Dev Mode?) или региона.
* **Пустой кэш — двойная защита (сессия 6):**
* **Не сохранять пустой результат** — `if not albums: return`.
* **Не читать пустой кэш** — `cached_albums = cached.get('albums') or []; if cached_albums: return`.


Причина: после `400 Invalid limit` пустой результат кэшировался на 30 дней
(Sibelius / Kaidi Tatham «без альбомов»). `_load_json` возвращал
`{'albums': [], 'fetched_at': ...}` — truthy, `if cached` = True.

### Проверено

* **Discover Artist, Kaidi Tatham** (режим `[4]`, мягкий): 51 альбом
из кэша, 8 треков в плейлист.
* **Classical Discover, Kaidi Tatham:** 7 альбомов, отменено пользователем.
* **`classical_progress`:** Караян `0/5/637`, Рахманинов `0/5/880`,
Kaidi Tatham `0/0/7`, Sibelius — нет (429).

### Заметки

* **«5× быстрее» не получилось.** Рахманинов 730 альбомов = 73 страницы
= ~3.5 мин. Вариант B — это **recoverability**, не скорость.
* **Sibelius отложен** — пользователь 2 дня подряд ловил 429.
План: `classical_discover.py` (`batch=5`), проверить 429 заранее.
* **`playlist_change_details`** ещё не открыт (будет в v3.6).
* **`bands_reminder`** ещё не существует (будет в v3.6).
* **`input_helpers`** ещё не существует (будет в v3.8).

### Открыто

* **Sibelius** — аккуратный тест, `batch=5`.
* **Рефакторинг `discover_artist.py**` — приоритет 1.

---

## [v3.1] — 2026-11-02 (сессия 3)

### Исправлено

* **Live-фильтр (catch-all).** Не ловил `Live` в середине названия перед
тире (`Dog Man Star 20th Anniversary Live - Royal Albert Hall`, 26 треков,
18 «новых» проскочили в студийную выборку). Добавлен `r'\blive\b'`.
* **Deluxe-группировка (3 фикса):**
* `(?:\d+\w*\s+)?` перед маркерами — ловит `20th Anniversary Edition`.
* `(?:\s*\([^)]*\))*\s*$` в конце — ловит `(Audio Version)` после `Edition`.
* `:` в character class `[-–—:]` — ловит `Autofiction: Expanded`,
`Antidepressants: Expanded`.


* **Ввод `0` в размере партии → отмена.** Было `max(1, int('0'))` → 1.
* **Проверка имени плейлиста при вводе ID.** Раньше пользователь создал
«Мой плейлист № 385» вместо `Suede — Discover Artist`, скрипт молча
проглотил. Теперь сравнивает и переспрашивает.

### Добавлено

* **Итоговый отчёт Discover** — «Найдено / из них дублей / Копилка».
* **`[DEBUG]`-строки в `main()**` (временные) — диагностика потерь
альбомов между стадиями.

### Проверено (на живом, Suede)

* Режим `[1]` строгий: 30 → 4 live → 5 версий → **13 альбомов, 56 треков,
0 API** (всё из кэша). Плейлист создан и заполнен.
* Итоговый отчёт сходится (`Найдено 56 = Копилка 56`).

### Заметки

* **B-sides и компиляции считаем альбомами.** `Sci-Fi Lullabies`,
`See You in the Next Life` остаются в `[1]`. Spotify помечает их
`album_type='album'` — скрипт не отличает.
* **Мягкий режим для коллаборационных артистов.** Для Nouvelle Vague —
**только `[2]` мягкий**. Строгий `[1]` отсекает все треки с фитами.

### Открыто

* **🥇 Диагностика потерь альбомов (30 → 13).** Блокер для Караяна и Баха.
* **🥈 Retry на `RemoteDisconnected`.** `TransientNetworkError`,
`_call_with_retry` (3 попытки × 3 сек), `albums_skipped_network`.
* **🟢 Рефакторинг `discover_artist.py**` — после классики.
* **🔴 Классика (Bach / Караян).** Караян: вариант C (через композиторов).
* **`allowed_album_ids`** — не добавлен, могут всплывать «фантомы».

---

## До v3.1 — сессии 1–2 (архив)

Точная хронология не зафиксирована. **Между v3.1 и v3.4 — сессия 4**
(детали не сохранились, покрыты v3.4).

**Базовая линия (сессии 1–2):**

* `discover_artist.py` v1.0 — 4 режима дискографии, live-фильтр,
deluxe-группировка, партии.
* `classical_discover.py` v1.0 — три статуса
(`completed`/`in_progress`/`new`), `appears_on` не используется.
* `main.py` v2 — цветная плашка API, пункты 7 (Discover) + 8 (Classical).
* `utils/` — `api_counter.py`, `lastfm_client.py` (+`_api_increment('lastfm')`),
`spotify_client.py` (+хук api_counter), `db_cache.py`, `artist_utils.py`,
`artist_cache.py`, `console.py`, `progress_bar.py`.

**Сессия 4 (между v3.1 и v3.4):** видно по v3.4:

* `discover_artist.py` v3.2–v3.3 — `TransientNetworkError` + `continue` +
`albums_skipped_network`.
* `discover_artist.py` v3.4 — `find_artist` через `get_artist`.
* `classical_discover.py` v4 — три статуса, `try_create_playlist` убран.
* `artist_utils.py` v3.0–v3.2 — `SEARCH_MAX_LIMIT=10`,
`ALBUM_TRACKS_MAX_LIMIT=20`, `REQUEST_PAUSE=2.0`, `_call_with_retry`
(3 попытки × 3 сек), `RateLimitError` / `GeoBlockError`.
* `artist_cache.py` v3.0–v3.2 — `DEFAULT_TTL_DAYS=30`, `invalidate_artist`.
* `db_cache.py` — `FUZZY_MIN_LEN=5`, `FUZZY_THRESHOLD=0.85`,
`CONTAINS_LEN_RATIO=0.75`, `CONTAINS_BOOST=0.9`.

---

## Соглашение о версиях

Версия файла в шапке (например, `v2.6.0`) — **внутренняя**, не git-тег.
Меняется при любом изменении кода модуля. Полная карта текущих версий —
в `SUMMARY.md` §2. Git-коммиты — отдельная история (`git log`).

```

---