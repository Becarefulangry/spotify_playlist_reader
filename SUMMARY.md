## SUMMARY.md v3.24

```markdown
# 📋 САММАРИ ПРОЕКТА Spotify Playlist Reader — v3.24

**Дата обновления:** 2026-12-13 (сессия 29: Paul Weller dedup, clean_playlist v1.1/v1.2)
**Заменяет:** v3.23 от 2026-12-12

> 🆕 **Для нового чата:** в саммари **нет полного кода**. **Запроси у пользователя** файлы по выбранной задаче — см. §13. Формат запроса: «вставь файл(ы) целиком».

---

## 0. TL;DR на следующую сессию

**Состояние после сессии 29:**

### Discover (обновлено)
- `discover_filters.py` **v3.11** — `deduplicate_tracks` без длительности: ключ `(artist, name)`, дубли схлопываются гарантированно. `DURATION_TOLERANCE_MS` оставлен, но не используется.
- `discover_config.py` v3.9, `discover_playlist.py` v3.11, `discover_artist.py` v4.4 — без изменений.

### Clean Playlist (обновлено)
- **`clean_playlist.py` v1.2** — столбец `Альбом` (28 симв.), исключение треков из удаления по номерам, word-AND + fuzzy per-word поиск плейлиста.

### Bands / Classical
- Без изменений. `bands_flow.py` v1.1, `bands_config.py` v2.4.2, `bands_db.py` v1.1, `classical_*` v5.x.

### БД
- `release_year` — **75.4%** (378,371 / 501,567).
- `album_type` — **0.65%** (3,245 / 501,567). `_collapse_album_versions` с `album_type` — **февраль 2027**.

### Инфраструктура
- `scripts/` — **уборка `.bak` файлов** (сессия 29, после SUMMARY).
- CHANGELOG.md обновлён (v3.24).

**🎯 Следующая активная задача — `.bak` уборка в `scripts/`.**

`.bak` файлы больше не нужны — git хранит историю. Удалить все `*.bak`, `*.bak.*`.

**Порядок для нового чата:**
1. **Запросить `scripts/` (ls) и `.gitignore`** — проверить, что `.bak` уже в ignore.
2. **Удалить `*.bak`, `*.bak.*`** — `find scripts/ -name "*.bak*" -delete`.
3. **Коммит** — если `.bak` не в git, коммит не нужен. Если были в git — `git rm --cached`.

**Банк задач:** Compliance (до 07.01.2027), `album_type` + collapse (февраль 2027), Classical track limit 200 (отложено).

---

## 1. Что сделано в сессии 29

### 1.1. Paul Weller — дубли схлопнуты (`discover_filters.py` v3.11) — закрыт

**Проблема:** `deduplicate_tracks` v3.10 использовал `abs(d1 - d2) <= DURATION_TOLERANCE_MS` (2000). У сборников `Paul Weller (Deluxe Edition)` / `Above The Clouds - Album / Single Version` (4:12 vs 4:14) реальная разница `duration_ms` была **2000+** (например 252100 vs 254500 = 2400) → не схлопывалось.

**Решение v3.11:**
- Ключ дедупа — `(normalize_artist(artists[0]), normalize_artist(name))`.
- **Длительность игнорируется** — если ключи совпадают, второй трек отбрасывается.
- `DURATION_TOLERANCE_MS = 2000` оставлен для будущего, но не используется.

**Тест (Paul Weller):** 7 дублей (`Uh Huh Oh Yeh!`, `Round & Round`, `Above The Clouds`, `Into Tomorrow`, `Amongst Butterflies`, `The Strange Museum`, `Bitterness Rising`) схлопнулись. Уникальные (medley `Amongst Butterflies / Arrival Time`, `Kosmos - Edited`, `Into Tomorrow - Demo`, `Here's A New Thing`, `That Spiritual Feeling - Instrumental`, `Arrival Time`, `Fly On The Wall`, `Always There To Fool You`) сохранены. Копилка: 465 → 452 (−13).

**Риск:** если у артиста есть два **разных** трека с одинаковым именем (например `Intro` 30 сек и `Intro` 1:10) — схлопнутся. Для Paul Weller таких нет. Если появится — вернуть `DURATION_TOLERANCE_MS = 4000` (или выше).

### 1.2. `clean_playlist.py` v1.1 — столбец «Альбом» + исключения — закрыт

**Проблема:** в списке удаляемых треков не было альбома. Пользователь не мог отличить live-версию из нового альбома от старой live-версии с тем же именем.

**Решение:**
- В `format_track_for_display` добавлен столбец `Альбом` (28 символов, обрезка `...`, `—` если пусто).
- Нумерация `[idx+1:4]` (было `:3` — переполнялось >999).
- `TABLE_WIDTH` — 169.
- После списка — ввод номеров исключений через запятую, Enter = удалить все.
- `confirm_action` возвращает `list[tuple]` (финальные к удалению) или `None` (отмена).
- `clean_playlist_by_id` обрабатывает новый возврат.

**Тест:** плейлист `Retro Sout — Discover Artists` (530 треков), 1 прослушанный. Исключение `222` → «Исключено: 1, Будет удалено 0», «Ничего не будет удалено». ✅

### 1.3. `clean_playlist.py` v1.2 — word-AND + fuzzy поиск — закрыт

**Проблема:** подстрочный поиск `query_lower in name.lower()`. `retro soul` не находил `Retro Sout — Discover Artists` (опечатка `Soul`/`Sout`).

**Решение:**
- `_search_playlists(playlists, query)` — все слова query (длина ≥ 2) должны найтись в имени:
  - точная подстрока в полном имени, **или**
  - fuzzy-совпадение с одним из слов имени (`SequenceMatcher`, порог **0.85** для ≥7 символов, **0.75** для <7; пропуск пар с разницей длины > 2).
- `_is_fuzzy_word(word, candidates)` — реализация per-word fuzzy.

**Тест:** `retro soul` → `Retro Sout — Discover Artists` (нашёлся). `retro sout` (с опечаткой) → тоже нашёлся.

### 1.4. Recap сессии 28 (2026-12-12)

- Remix-фильтр (`discover_filters.py` v3.9, `discover_artist.py` v4.1).
- 5-й режим «Всё сразу + ремиксы» (`discover_config.py` v3.9, `discover_artist.py` v4.2).
- Описание плейлиста (`discover_playlist.py` v3.10/v3.11, `discover_artist.py` v4.3/v4.4).
- Фикс `Enter=200` (`discover_playlist.py` v3.11).
- Dedup ±2000 (`discover_filters.py` v3.10) — заменён в сессии 29 на v3.11 (без длительности).

### 1.5. Recap сессии 27–28 — Paul Weller

- `discover_playlist.py` v3.9 → v3.11.
- `discover_artist.py` v4.0 → v4.4.
- `discover_filters.py` v3.8 → v3.10 (затем v3.11).

### 1.6. Recap сессии 26

- Git-инфраструктура, README.md, CHANGELOG.md, SUMMARY.md.
- `release_year` в БД → в код.

---

## 2. Структура проекта (полная)

**25 плоских модулей в `scripts/` + core + utils + main.py.**

### 2.1. Bands (7 модулей)

| Файл | Версия |
|---|---|
| `bands_config.py` | v2.4.2 (SQL с `MAX(release_year)`) |
| `bands_db.py` | v1.1 (`release_year` в `cand`) |
| `bands_cache.py` | — |
| `bands_spotify.py` | v2.3.0 |
| `bands_dialogs.py` | v2.4.0 |
| `bands_flow.py` | v1.1 (`db_release_year` в matched) |
| `bands_reminder.py` | v2.6.0 |

**Точка входа:** `scripts/bands_reminder.py` (`main()`).

### 2.2. Discover (7 модулей)

| Файл | Версия | Что содержит |
|---|---|---|
| `discover_config.py` | v3.9 | константы, `DISCOGRAPHY_MODES` (5 режимов) |
| `discover_storage.py` | v3.8 | `load/save_study_progress`, `load/save_discover_results` |
| `discover_filters.py` | **v3.11** | live, deluxe, remix, `filter_solo_tracks`, `deduplicate_tracks` (без длительности), `prune_short_tracks`, `apply_batch_direction` |
| `discover_dialogs.py` | v3.8 | `ask_*`, `print_*` |
| `discover_playlist.py` | v3.11 | `find_existing_playlist`, `_upload_track_uris`, `add_tracks_to_playlist`, `append_tracks_to_playlist`, `clear_playlist`, `prompt_for_playlist_id`, `_ask_playlist_action`, `update_playlist_description`, `create_or_update_playlist` |
| `discover_flow.py` | v1.0 | `refresh_discover_results`, `handle_all_processed` |
| `discover_artist.py` | v4.4 | точка входа: `main()`, `_FILTER_LABELS`, `_DIRECTION_LABELS`, `mode_short` |

**Точка входа:** `scripts/discover_artist.py` (`main()`).

### 2.3. Classical (5 модулей)

| Файл | Версия |
|---|---|
| `classical_config.py` | v5.0 |
| `classical_storage.py` | v5.0 |
| `classical_playlist.py` | v5.1 |
| `classical_dialogs.py` | v5.0 |
| `classical_discover.py` | v5.1 |

**Точка входа:** `scripts/classical_discover.py` (`main()`).

### 2.4. Другие скрипты (меню 1–6)

| Файл | Версия | Что содержит |
|---|---|---|
| `clean_playlist.py` | **v1.2** | столбец «Альбом», исключения, word-AND + fuzzy поиск |
| `dedup_playlist.py` | — | (не трогали) |
| `genre_analysis.py` | — | (не трогали) |
| `restore_backup.py` | — | (не трогали) |
| `artist_search.py` | v1.0 | `find_artist(reader)` — общий для discover и classical |

### 2.5. Core + Utils

**`main.py`** (корень) — точка входа, `run_script()`, `input_helpers.patch()`.
**`core/spotify_client.py`** — `SpotifyPlaylistReader`.
**`utils/`:**
- `console.py` v1.0 (`con`), `console_colors.py` v1.0 (`cc`). **Не унифицировать.**
- `input_helpers.py` v1.2 (`_MULTI_CHOICE_PROMPT`).
- `artist_utils.py` v3.3, `artist_cache.py` v3.3, `db_cache.py`, `progress_bar.py`, `spotify_client.py`, `playlist_cache.py`.

### 2.6. Инфраструктура (корень, git)

- `README.md`, `CHANGELOG.md`, `SUMMARY.md`.
- `.gitignore`, `.env.example`, `requirements.txt`.
- `data/bands_to_listen.json`.

---

## 3. Bands: логика `process_artist` (v2.6.0 + v1.1, в `bands_flow.py`)

См. v3.23 §3. Не изменилось.

---

## 4. Bundle + collapse

См. v3.23 §4.

**`_collapse_album_versions` с `release_year`** — **февраль 2027** (ждём `album_type` > 50%).

---

## 5. Кэш `album_lookup.json`

**1662 записи.** Не менялся в сессии 29.

**Список `skip_reason`:** см. v3.23 §5.

---

## 6. `data/bands_to_listen.json`

**121 enabled / 125 записей.** Формат — canonical order + multi-line linked.

**Arctic Monkeys:** `include_singles: false` — намеренно (пользователь).

---

## 7. API-бюджет

**38/500 (7%)** на 2026-12-13.

**Правило:** ~350/500 в день.

**Реальный usage** (dashboard Spotify, неделя 2026-12-03 → 09): 5,123 / 7 дней ≈ **732/день**, без 429.

---

## 8. Плейлисты

| Плейлист | Треков | Источник |
|---|---|---|
| `Bands you should listen to` (`5WjOr9a8xcZ5EbNirlxtVs`) | 141 | v2.0.1 LIVE (сессия 14) |
| `Herbert von Karajan — Classical Discover` (`5lS7EYgCsQkDct4xLv5LpS`) | 69 | v5.1 |
| `Sergei Rachmaninoff — Classical Discover` | 138 | classical v4 |
| `Suede — Discover Artist` | 56 | discover |
| `Kaidi Tatham — Discover Artist` | 8 | discover |
| `Paul Weller — Discover Artist` (`5DHCAEQFuKlkNyLUI8OFAP`) | 200 (после v3.11 — 452 до лимита) | discover (сессия 28–29) |
| `Retro Sout — Discover Artists` (`67KwodSK6MTT1f9C7lWlk7`) | 530 | discover |

---

## 9. Что НЕ делать (запреты)

**Bands / Discover / Classical:** см. v3.23 §9. Не изменилось.

**Discover (обновление):**
- **`deduplicate_tracks` v3.11:** НЕ возвращать `DURATION_TOLERANCE_MS` в активную логику без причины. Дедуп по `(artist, name)`. Если понадобится для разных треков с одинаковым именем — поднять tolerance до 4000+, но **осознанно**.
- **`update_playlist_description`:** НЕ использовать `\n` (Spotify 400). Только `" · "` / `" | "`. Лимит 300 — truncate с `...`.
- **`Enter=200` фикс:** `if not limit_input: tracks = tracks[:DEFAULT_TRACK_LIMIT]`. Не возвращать `if limit_input`.
- **`prune_remixes`:** только в режимах `[1]–[4]` (`if not include_remixes`).
- **`create_or_update_playlist` v3.11:** append/replace разделены. Не сливать обратно.
- **`refresh_discover_results` / `handle_all_processed`:** в `discover_flow.py`.
- НЕ пакет `discover/`, НЕ `__init__.py`, НЕ класс-обёртка.

**Clean Playlist:**
- **НЕ убирать бэкап** — создаётся до удаления, `status='pending'`, `confirm_backup` после успеха.
- **НЕ убирать исключения** — номера через запятую, Enter = все.
- **Поиск:** word-AND + fuzzy per-word. НЕ возвращать подстрочный `if query in name` — не находит опечатки.
- **`TABLE_WIDTH = 169`** — не менять без пересчёта столбцов.

**Инфраструктура (git):**
- **НЕ коммитить** `.env`, `.spotify_cache`, `*.key`, `*.pem`, `secrets.json`.
- **НЕ удалять** `cache/` — экономия API.
- **`.bak` файлы — удалить из `scripts/`** (сессия 29).

**Общее:**
- НЕ смешивать рефакторинг с изменением логики.
- НЕ унифицировать `console.py` / `console_colors.py`.
- НЕ импортировать как `from utils.console import con` — только `from utils import console as con`.
- НЕ запускать `python3 -c "import X"` из `scripts/` — из корня или через `main.py`.
- При замене `.py` — `python3 -B` (или `PYTHONDONTWRITEBYTECODE=1`).

---

## 10. Уроки (полный банк, дополнено)

- **`builtins.input` может быть monkey-patch'нут.**
- **Широкие regex — источник тихих багов.**
- **Не верить, что фикс сработал, если совпал с другой операцией.**
- **`inspect.getsource` показывает `.py`, runtime идёт в `.pyc`.**
- **`from utils import console as con`, не `from utils.console import con`.**
- **Проверка импорта из `scripts/` — только из корня** с `sys.path.insert`.
- **`[2] Заменить` в classical:** add без дедупа / append с дедупом.
- **Рефакторинг = раскладка, не переписывание.**
- **`--normalize-json` идемпотентен.**
- **Bundle = 1 слот (сессия 23).**
- **Collapse (сессия 24):** `_collapse_album_versions` по `normalize(album)`, MAX(`last_play`).
- **Рефакторинг bands_reminder → bands_flow (сессия 24).**
- **`find_artist` в `artist_search.py` (сессия 25).**
- **`refresh_discover_results` в `discover_flow.py` (сессия 25).**
- **Git-гигиена (сессия 26).**
- **`release_year` в БД и в коде (сессия 26).**
- **`git show --stat HEAD` показывает только последний коммит.**
- **`git rm --cached $(...)` опасен.**
- **Remix-фильтр (сессия 28):** `_REMIX_HINT`, `prune_remixes` после `filter_solo_tracks`.
- **5-й режим (сессия 28):** `include_remixes: True` в `DISCOGRAPHY_MODES['5']`.
- **Описание плейлиста (сессия 28):** Spotify **не принимает `\n`** — 400. Только `" · "` / `" | "`, truncate ≤300.
- **`Enter=200` (сессия 28):** пустой `Enter` не применял `DEFAULT_TRACK_LIMIT` (`if limit_input:` False при пустой строке).
- **🆕 `deduplicate_tracks` v3.11 (сессия 29):** tolerance ±2000 мс не покрывал реальную разницу у сборников (Paul Weller `Above The Clouds` 4:12 vs 4:14 — 2000+ мс). Дедуп по `(artist, name)` без длительности. Риск: разные треки с одинаковым именем схлопнутся. Для артистов с таким паттерном — tolerance 4000+.
- **🆕 `clean_playlist` v1.1 (сессия 29):** столбец `Альбом` — контекст для решения «удалять или нет». Исключения через номера — проще, чем TUI/чекбоксы, работает в любом терминале.
- **🆕 `clean_playlist` v1.2 (сессия 29):** подстрочный поиск не находит опечатки в имени плейлиста (`Soul`/`Sout`). word-AND + fuzzy per-word (`SequenceMatcher` 0.75/0.85).
- **Формат изменений — только полные файлы, не патчи.**

---

## 11. Discover — детали (v3.11)

**5 режимов:** см. v3.23 §11.

**Pipeline в `main()`:** см. v3.23 §11.

**Описание плейлиста (v3.11):** одна строка `" · "`, ≤300 символов, метки `[N] ...`.

**`deduplicate_tracks` v3.11:** группировка по `(normalize_artist, normalize_artist(name))`, без длительности.

---

## 12. Discover / Classical — состояние

### 12.1. Discover (7 модулей + artist_search)

- `discover_config` v3.9, `discover_filters` **v3.11**, `discover_playlist` v3.11, `discover_artist` v4.4.
- `discover_storage` v3.8, `discover_dialogs` v3.8, `discover_flow` v1.0.

### 12.2. Classical (5 модулей + artist_search)

- `classical_*` v5.0/v5.1. Отложено: лимит треков 200 (y/n), `allowed_album_ids`, Bach.

---

## 13. Что запросить у пользователя

> **⚠️ Саммари v3.24 не содержит полных скриптов.**

### 13.1. Для `.bak` уборки (сессия 30) — **ПЕРВЫМ ДЕЛОМ**

1. **`ls scripts/*.bak* scripts/*.bak.*`** — список `.bak` файлов.
2. **`.gitignore`** — проверить, что `.bak` в ignore.
3. **`git status`** — проверить, что `.bak` не в git.

**Формат:** «Пришли `ls scripts/*.bak*`, `.gitignore`, `git status`».

### 13.2. Для Compliance Spotify Terms (до 07.01.2027)

- [Developer Terms](https://developer.spotify.com/terms), [Developer Policy](https://developer.spotify.com/policy) — прочитать.
- `README.md` — проверить про атрибуцию.
- `bands_config.py` (v2.4.2), `artist_cache.py` (v3.3) — проверить TTL кэша.

### 13.3. Для других задач

- `scripts/discover_filters.py` (v3.11), `discover_playlist.py` (v3.11), `discover_artist.py` (v4.4) — при правках discover.
- `scripts/clean_playlist.py` (v1.2) — при правках clean.
- `scripts/bands_*.py` (7 модулей v2.4.x/v1.1/v2.6.0) — при правках bands.
- `main.py`, `utils/input_helpers.py` (v1.2), `utils/artist_utils.py` (v3.3), `utils/artist_cache.py` (v3.3), `core/spotify_client.py`.

---

## 14. Открытые вопросы

**Discover:**
- **Paul Weller — закрыто.** Все 7 дублей схлопнулись.
- **Риск `deduplicate_tracks` v3.11:** два разных трека с одинаковым именем (например `Intro` 30 сек и `Intro` 1:10) схлопнутся. Для артистов с таким паттерном — `DURATION_TOLERANCE_MS = 4000+` (по факту).

**Clean Playlist:**
- **`Retro Sout — Discover Artists`** в Spotify — опечатка. Поиск находит, но пользователь может переименовать.

**Bands:**
- Arctic Monkeys `include_singles: false` — намеренно.
- `Why'd You Only Call Me...` — `no_spotify_match`, не чинить.
- Submarine (Alex Turner) — ждёт старения до ~2030.
- St. Vincent (P8), The White Stripes (P8 дубль) — пользователь сам (забыл, что хотел — возможно, уже сделал).
- The Beatles — `group`/`priority`.

**БД:**
- `release_year` — 75.4%, пайплайн соседа работает.
- `album_type` — 0.65%, заполнение продолжается.

**Compliance:**
- Spotify Developer Terms — до 07.01.2027.

**Clean Playlist (поиск):**
- **Fuzzy-поиск** — word-AND, порог 0.75/0.85. Если будут ложные срабатывания (например `pulp` ≈ `pulp` — ок, но `pulp` ≈ `pool` — 0.75, может ложно) — поднять до 0.8/0.9.

---

## 15. Стиль работы

- **Полные файлы** при изменении. Подтверждено **десять раз**.
- **`.bak` + `diff`** — не нужно, git инициализирован (2026-12-06).
- **Смоук-тест на реальных данных.**
- **Один шаг за раз.**
- **Диагностика, а не гадание.**

---

## 16. Банк задач

### 1. 🆕 Скрипт `artist_album_list.py` — список (артист | альбом)

**Проблема:** иногда хочется вручную добавить в плейлист конкретные альбомы, а не «самый забытый у артиста». Сейчас это либо руками в Spotify, либо через `discover` с фильтрами.

**Идея:** отдельный скрипт (или пункт меню 10), который принимает **список** в формате:
Avalon Emerson: Written Into Changes
CA7RIEL / Paco Amoroso: Free Spirits
DJ Haram / sha ray: Critical Thot
Don Toliver: Octane
text

**Логика:**
1. Парсинг списка: `artist: album` (разделитель `:` — первый, остальное — часть альбома).
2. Для каждого:
   - Найти альбом в Spotify (`search` + `album_matches`, как в `bands_spotify.find_album_on_spotify`).
   - Загрузить треки (`get_album_tracks`).
   - Проверить по БД: какие треки уже прослушаны (`db_cache.is_track_listened_soft_multi`).
   - Только непрослушанные — в плейлист.
3. **Дедуп** — не добавлять в плейлист то, что там уже есть (по URIs, как в `discover_playlist.append_tracks_to_playlist`).
4. Отчёт: сколько добавлено / пропущено (уже в плейлисте) / не найдено в Spotify.

**Файлы для реализации:**
- `scripts/artist_album_list.py` (новый) — парсинг + оркестрация.
- `scripts/artist_search.py` — `find_artist` (если нужно).
- `scripts/discover_playlist.py` — `append_tracks_to_playlist` (переиспользовать дедуп).
- `scripts/bands_spotify.py` — `find_album_on_spotify` (поиск альбома).
- `scripts/bands_db.py` / `utils/db_cache.py` — проверка прослушанного.

**Оценка:** ~1 час.

**API:** ~2 на альбом (search + tracks). Список 10 → 20 API.

---

### 2. 🆕 Агент по списку артистов — «Discover без вопросов»

**Проблема:** пользователь «набивает» артистов в Discover Artist вручную — каждый раз отвечает на одни и те же вопросы (режим, фильтр, направление, batch), потом создаёт плейлист `<artist> — Discover Artist` в Spotify. Надоедает.

**Идея:** автоматизация в 2 этапа.

**Этап 1 — сбор в кэш:**
- Вход: `data/artists_to_discover.json` — список ссылок на артистов Spotify:
  ```json
  {
    "artists": [
      "https://open.spotify.com/artist/6tFUAdGM0jUjbElEb50xRn",
      "https://open.spotify.com/artist/5kPBcUdkq1hxUdpdyc1X0Y",
      ...
    ],
    "mode": "4",           // режим дискографии по умолчанию
    "filter_mode": "loose", // мягкий/строгий
    "batch_direction": "oldest_first",
    "batch_size": 30
  }
Скрипт discover_agent.py (новый, пункт меню 10) проходит по списку:

Для каждого артиста: get_artist_albums → get_album_tracks → фильтры (filter_solo_tracks, prune_remixes, prune_short_tracks) → проверка по БД → собирает в cache/discover_agent/{artist_id}.json.
Не создаёт плейлисты, не спрашивает подтверждений. Просто копит.
Прогресс: [1/10] Radiohead — 12 альбомов, 87 треков, лимит API за сессию.
Кэш — cache/discover_agent/{artist_id}.json: {artist_name, tracks: [...], collected_at, total_albums, processed_albums}.

**Этап 1.5 — список имён для Spotify:**

После сбора кэша скрипт печатает **список имён плейлистов** — пользователь копирует и вставляет в Spotify (создать плейлист с таким именем):
<artist_1> — Discover Artist
<artist_2> — Discover Artist
...
<artist_N> — Discover Artist

Формат — построчно, без маркеров. Можно скопировать блоком. `<artist>` — `name` из Spotify (как в `discover_artist.create_or_update_playlist` при формировании `playlist_name = f"{artist_name} — Discover Artist"`).

**Зачем:** `user_playlist_create` возвращает 403 (нет scope) — плейлисты пользователь создаёт вручную. Список экономит время — не нужно вспоминать/открывать каждого артиста, чтобы узнать точное имя.

**Этап 2 — выгрузка в плейлист:**

Пользователь вручную создаёт плейлист <artist> — Discover Artist в Spotify (как и раньше — user_playlist_create = 403).
Скрипт discover_agent_dump.py (или тот же, подкоманда):

Проходит по кэшу cache/discover_agent/.
Для каждого артиста: если есть плейлист <artist> — Discover Artist в owned → append_tracks_to_playlist (с дедупом).
Если плейлиста нет — спросить ссылку (или пропустить).
Отчёт: Radiohead — 87 треков (добавлено 87, пропущено 0).
Что переиспользуем:

artist_search.find_artist — не нужен (есть ссылки).
discover_artist.py — main() цикл обработки батча (вынести в discover_flow.py — process_batch_for_artist?).
discover_playlist.append_tracks_to_playlist — дедуп.
discover_storage — формат JSON кэша (похож на discover_results).
Оценка: ~2 часа (этап 1 — 1 ч, этап 2 — 30 мин, тесты — 30 мин).

API:

Этап 1: ~15–20 API на артиста (albums + tracks + search). Список 20 → 300–400 API (1 сессия).
Этап 1.5 — список имён для Spotify: После сбора кэша скрипт печатает список имён плейлистов. 
Этап 2: 1–2 API на артиста (append).
Риски:

Кэш может стать большим (20 артистов × 100 треков = 2000 записей). Нужен --clear-cache для discover_agent/.
Если артист добавлен в artists_to_discover.json повторно — перезапись кэша (или skip, если свежий).
MAX_SESSION_API_CALLS — как в discover_artist.py (100).

Итого этапы: 1 (сбор) → 1.5 (список имён) → 2 (выгрузка).

### 3. Compliance Spotify Developer Terms (2026-12-08)

**Дедлайн:** 7 января 2027.

**Что проверить:**
- Кэш метаданных TTL 30 дней — разрешён?
- Rate limits Personal Tier.
- Требования к атрибуции.

**Оценка:** ~1 час.

### 4. `album_type` + `_collapse_album_versions` (февраль 2027)

**Ждём:** `album_type` > 50% в БД.

### 5. Classical track limit 200 (y/n)

**Отложено.** Изменение логики, не критично.

---

## 17. 🎯 Задачи на следующие сессии (приоритет)

1. **🆕 Скрипт `artist_album_list.py` — список (артист | альбом)** (§16).
   Парсинг `artist: album`, поиск альбома в Spotify, проверка прослушанного
   в БД, дедуп по URIs при выгрузке в плейлист. ~1 час.

2. **🆕 Агент по списку артистов — «Discover без вопросов»** (§16).
   Этап 1 (сбор в кэш) → этап 1.5 (список имён для Spotify) → этап 2
   (выгрузка в плейлист с дедупом). ~2 часа.

3. **Авто-фильтр промо-синглов** (§16, отложено с v3.15).
   Отличить промо (треки на альбоме) от чистого сингла через пересечение
   треков сингла с пулом треков всех matched-альбомов. Ломает «первый
   matched → return», +70 API на артиста, расширение схемы кэша.
   Ручной review y/n/a/s покрывает. Не критично.

4. **Classical track limit 200 (y/n)** (§12.2).
   Изменение логики, отдельная задача.

5. **Compliance Spotify Developer Terms** — до **2027-01-07**.
   Прочитать [Developer Terms](https://developer.spotify.com/terms) +
   [Developer Policy](https://developer.spotify.com/policy).
   Проверить: кэш метаданных TTL 30 дней, rate limits Personal Tier,
   требования к атрибуции. ~1 час.

6. **`album_type` + `_collapse_album_versions`** — **февраль 2027**.
   Ждём `album_type` > 50% в БД. Сейчас 0.65%.

**Банк идей (не план):**
- `PRIORITY_LABELS` p4–p8 — расшифровка (1 строка).

---

**Готово к продолжению.** 🎯

**Короткий путь в новом чате:**
1. **Приложи это саммари** (v3.24) первым сообщением.
2. **Приложи `ls scripts/*.bak*`, `.gitignore`, `git status`.**
3. **Напиши:** «Убираем `.bak` из `scripts/`. Проверяем CHANGELOG v3.24».
4. Ассистент прочитает §16 (`.bak`), начнёт с уборки.

**Сессия 29 закрыта. Paul Weller dedup (v3.11) — закрыт. Clean Playlist v1.1 (album + исключения) + v1.2 (fuzzy поиск) — закрыты. Следующая задача — `.bak` уборка в `scripts/`.**
```

---
