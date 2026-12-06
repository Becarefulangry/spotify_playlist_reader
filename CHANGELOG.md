## `CHANGELOG.md`

Формат — по версиям саммари. До v3.15.1 — сводка, дальше — по сессиям.

```markdown
# Changelog

Все значимые изменения проекта. Формат близок к [Keep a Changelog](https://keepachangelog.com/ru/1.0.0/).
Версии — это версии **саммари проекта** (не git-теги), привязанные к сессиям работы.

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
- Импорт из корня: `discover_artist.refresh_discover_results is discover_flow.refresh_discover_results` → True.
- Smoke-test через `main.py` → 7.

---

## [v3.19] — 2026-11-30 (сессия 25, часть 1)

### Добавлено
- **`scripts/artist_search.py` v1.0** — общий `find_artist(reader)` для
  `discover_artist` и `classical_discover`. Убрано дублирование ~80 строк.

### Изменено
- **`discover_artist.py` v3.8 → v3.9** — `from artist_search import find_artist`.
  Inline `find_artist` удалена. Убраны `parse_artist_url`, `search_artist_by_name`,
  `get_artist`, `Optional` из typing (использовались только в `find_artist`).
- **`classical_discover.py` v5.0 → v5.1** — то же самое.

### Проверено
- `discover_artist.find_artist is artist_search.find_artist` → True.
- `classical_discover.find_artist is artist_search.find_artist` → True.
- Smoke-test через `main.py` → 7/8.

---

## [v3.18] — 2026-11-30 (сессия 24)

### Добавлено
- **`scripts/bands_flow.py` v1.0** — вынесено из `bands_reminder.py`:
  `_collect_bundle_artists`, `_collapse_album_versions`, `process_artist`,
  `_apply_names`. По образцу classical v5 (сессия 23).
- **`_collapse_album_versions`** (v2.5.1) — схлопывание версий одного альбома
  (remaster / deluxe / anniversary) по `normalize(album)`, `MAX(last_play)` в группе.
  Фикс бага: у Bowie `Never Let Me Down` (2013) и `Never Let Me Down (2018 remaster)`
  (2026) — скрипт matched на старую, возвращал `db_last_play = 2013-03-25`,
  хотя ремастер слушали в 2026.

### Изменено
- **`bands_reminder.py` v2.5.1 → v2.6.0** — тонкая точка входа: `main()`,
  `save_last_run`, `_entry_label`, `_print_matched`. Импортирует из `bands_flow`.

### Проверено
- `process_artist is bands_flow.process_artist` → True.
- Smoke-test `--dry-run --priority 1 --max-artists 1|2` — Bundle, collapse,
  manual singles работают как в v2.5.1.

### Открыто
- ⚠️ JSON Arctic Monkeys потерял `include_singles` и `linked` (намеренно? уточнить).

---

## [v3.17] — 2026-11-28 (сессия 23)

### Добавлено
- **Bundle group + solo** (v2.5.0): в JSON у артиста может быть массив `linked`
  с сольниками. `_expand_with_linked` удалена в v2.5.0 → переделана в
  **bundle = 1 слот** в `process_artist` (`_collect_bundle_artists`).
  Один matched на бандл (самый давний неслушанный среди parent + всех linked).
- **`dump_bands_json` v2.4.1** — canonical order полей + multi-line `linked`:
  ```json
  { "name": "Interpol", "enabled": true, ..., "id": "...", "linked": [
    { "name": "", "enabled": true, "include_singles": false, "id": "..." },
    { "name": "", "enabled": true, "include_singles": false, "id": "..." }] },
  ```
- **`bands_config.py` v2.4.0 → v2.4.1** — `extract_artist_id` принимает и URL,
  и голый ID (22 base62). `get_artist_id`, `get_artist_linked`,
  `resolve_include_singles`, `get_linked_summary`, `migrate_urls_to_ids`.
- **`bands_reminder.py` v2.4.0** — bundle group + solo, url→id.
- **`bands_dialogs.py` v2.4.0** — `_format_artist_preview` показывает `+N: имя`.

### Изменено
- `--normalize-json` расширен: миграция `url → id` + reformat + flat.

---

## [v3.16] — 2026-11-27 (сессия 22)

### Добавлено
- **Append в `discover_playlist.py` v3.9** — режим `[1] Дополнить` (с дедупом
  по URIs), `[2] Заменить` (без дедупа, после clear), `[3] Отмена`.
  Вынесено `_upload_track_uris` (общая заливка), `append_tracks_to_playlist`
  (с дедупом), `add_tracks_to_playlist` (без дедупа, для replace).
  Тест: White Stripes → Jack White в один плейлист.
- **`utils/input_helpers.py` v1.2** — фикс бага «Не понял «a»»: настоящая причина
  в широком `_YN_PROMPT`, который матчил `"Выбор (y/n/a/s): "`. Добавлен
  `_MULTI_CHOICE_PROMPT` — если промпт матчит, **не** y/n.
- **`classical_playlist.py` v5.1** — фикс `[2] Заменить`: после clear кэш
  `get_playlist_tracks` не инвалидируется, `add` возвращал «все уже в плейлисте».
  Разведены `add` (без дедупа) и `append` (с дедупом), вынесен `_clear_playlist`.

### Изменено
- **`classical_discover.py` v4 → v5** — разложен на 5 модулей:
  `classical_config`, `classical_storage`, `classical_playlist`,
  `classical_dialogs`, `classical_discover`. Логика 1:1.

---

## [v3.15.1] — 2026-11-26 (сессия 21)

### Добавлено
- **Фича `include_singles`** (v2.3.0): флаг в JSON `"include_singles": true|false`
  для артиста. При `true` — пропускается только проверка №1
  `is_low_priority_album` (`album_type='single'`). Ручной review y/n/a/s
  для синглов 2+ треков.
- **Плоский JSON** (v2.3.2): `dump_bands_json` — каждый артист одной строкой.
- **`--normalize-json`** (v2.3.2): пересохраняет JSON в плоском виде, 0 API.

### Исправлено
- **`AttributeError 'normalize_json'`** (v2.3.2) — забыли поле в
  `build_args_interactive` при добавлении флага в парсер.
- **`a` в `ask_single_decision`** — подозрение на stale `.pyc`.
  Оказалось — **ложный след**. Настоящая причина в `input_helpers.py`
  (фикс в v3.16, сессия 22). Удаление `__pycache__` в сессии 21 «помогло»
  случайно.

### Изменено
- `bands_config.py` v2.3.2, `bands_dialogs.py` v2.3.2, `bands_reminder.py` v2.3.2,
  `bands_spotify.py` v2.3.0 — фиксы и фичи.

---

## До v3.15.1

Сессии 1–21, точная хронология не зафиксирована по отдельным версиям. Ключевые вехи:

- **v2.0.1** — первый рабочий bands_reminder + плейлист `Bands you should listen to`.
- **v2.2.1** — fast-fail 429, `PRIORITY_LABELS`, `[no_match]` в свежем прогоне.
- **v2.2.0** — рефакторинг bands (модули `bands_config`, `bands_db`, `bands_cache`,
  `bands_spotify`, `bands_dialogs`, `bands_reminder`).
- **v3.5 / v3.8** — `discover_artist.py` разложен на 6 модулей
  (`discover_config`, `discover_storage`, `discover_filters`, `discover_dialogs`,
  `discover_playlist`, `discover_artist`).
- **v4 (classical)** — базовый `classical_discover.py` (~900 строк монолит),
  затем v5 (сессия 22–23) → 5 модулей.

---

## Условные обозначения версий файлов

Версия файла в шапке (`v2.6.0`) — **внутренняя**, не git-тег. Она меняется при
любом изменении кода модуля и указана в `SUMMARY.md` §2. Git-коммиты —
отдельная история (`git log`).
```

---

### Что важно перед коммитом

**1. Проверить, что `requirements.txt` существует.** В README ссылка на него. Если его нет — создать перед коммитом:

```bash
pip freeze > requirements.txt
```

Или вручную (минимально):
```
spotipy>=2.23
psycopg2-binary>=2.9
python-dotenv>=1.0
requests>=2.31
```

**2. `.env.example` уже есть** (я видел в вашем `git status`). Хорошо.

**3. После сохранения `README.md` и `CHANGELOG.md` — `git status` должен показать их в untracked, дальше:**

```bash
git add README.md CHANGELOG.md
git commit -m "docs: add README and CHANGELOG"
```

**4. Если `SUMMARY.md` уже лежит в корне** (вы скопировали в предыдущем шаге) — он тоже пойдёт в коммит (`git add SUMMARY.md`), если ещё не добавлен.

**5. Финальная последовательность (если ещё не запушили):**

```bash
git add .gitignore README.md CHANGELOG.md SUMMARY.md
git status   # проверьте, что там нет .spotify_cache, .bak, Summary/
git commit --amend --no-edit   # если хотите объединить с первым коммитом
# ИЛИ
git commit -m "docs: add README and CHANGELOG"   # если хотите отдельным коммитом

git remote add origin https://github.com/Becarefulangry/spotify_playlist_reader.git
git branch -M main
git push -u origin main
```

Если хотите **один** первый коммит (что логично для initial commit) — `--amend`. Если готовы **двумя** коммитами (`initial` + `docs`) — второй вариант тоже нормально.

---