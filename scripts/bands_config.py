#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_config.py — конфиг и чистые утилиты для bands_reminder.

v2.5.0: проверка и удаление дублей artist_id (root-root и внутри одного linked),
  DESCRIPTION_MAX_LEN = 300 для описания плейлиста.

v2.4.2 (сессия 26): SQL_ALBUMS_FOR_ARTIST — добавлен MAX(release_year)
  AS release_year. Нужно для отображения в matched (db_release_year) и
  как данные для будущих фич. _collapse_album_versions пока НЕ использует
  release_year — невозможно отличить Remaster от Live без album_type
  в БД (normalize убирает любые скобки). См. bands_flow.py.

v2.4.1 (сессия 23): канонический порядок полей в dump_bands_json + multi-line
  linked.
  - Top-level порядок: name, enabled, group, priority, include_singles,
    url, id, linked.
  - Linked порядок:    name, enabled, include_singles, url, id.
  - Нет linked → одна строка на артиста.
  - Есть linked → "linked": [ в конце базовой строки, каждый сольник
    на своей строке (indent 6), последний "]} }," или "]} }" (последний
    артист без запятой).
  - linked: [] трактуется как «нет linked» — выпиливается.

v2.4.0: bundle group + solo (linked) + url→id.
  - extract_artist_id принимает и URL, и голый ID (22 base62).
  - get_artist_id(entry): id из entry['id'] или entry['url'].
  - get_artist_linked(entry): enabled linked-сольники.
  - resolve_include_singles(parent, solo): solo override / parent.
  - migrate_urls_to_ids(cfg): url→id, у linked тоже.
  - get_linked_summary(entry): '+2: Jarvis Cocker, Alex Turner'.

v2.3.2: dump_bands_json() — плоский вид.
v2.3.0: include_singles + is_low_priority_album.
v1.1: категоризация, parse_csv_*, filter_artists.

⚠️ Константы, регексы и порядок в is_low_priority_album — не менять
   без причины (см. саммари §9).
"""

import json
import re
from difflib import SequenceMatcher
from pathlib import Path


# ---------- конфиг: пути ----------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BANDS_JSON = PROJECT_ROOT / 'data' / 'bands_to_listen.json'
CACHE_DIR = PROJECT_ROOT / 'cache' / 'bands_reminder'
LAST_RUN_JSON = CACHE_DIR / 'last_run.json'
ALBUM_LOOKUP_JSON = CACHE_DIR / 'album_lookup.json'
SPOTIFY_COOLDOWN_JSON = CACHE_DIR / 'spotify_cooldown.json'

CACHE_VERSION = 1
CACHE_TTL_DAYS = 30

PLAYLIST_ID_DEFAULT = '5WjOr9a8xcZ5EbNirlxtVs'
ALBUM_MATCH_THRESHOLD = 0.85
CHUNK_SIZE = 100
DESCRIPTION_MAX_LEN = 300  # лимит Spotify на описание плейлиста

DEFAULT_MAX_ARTISTS = 50
DEFAULT_MAX_SEARCHES = 15  # лимит некэшированных /v1/search за запуск (0 = без лимита)
DEFAULT_GROUP = 'other'
DEFAULT_PRIORITY = 2

# 429 retry (используется в bands_spotify.py)
RETRY_MAX_ATTEMPTS = 3
RETRY_MAX_WAIT = 60
RETRY_FALLBACK = 5


# ---------- конфиг: БД ----------

DB_DSN = (
    "host=localhost port=5432 dbname=lastfm "
    "user=artemrostokin password=''"
)

# v2.4.2: добавлен MAX(release_year) AS release_year.
# release_year может быть NULL — fallback в matched (db_release_year=None).
SQL_ALBUMS_FOR_ARTIST = """
    SELECT album,
           MAX(play_date) AS last_play,
           COUNT(*) AS plays,
           MAX(release_year) AS release_year
    FROM public.scrobbles
    WHERE LOWER(artist) = LOWER(%s)
      AND album IS NOT NULL
      AND album <> ''
    GROUP BY album
    ORDER BY last_play ASC, album ASC
"""


# ---------- канонический порядок полей (v2.4.1) ----------

_TOP_KEY_ORDER = [
    'name', 'enabled', 'group', 'priority',
    'include_singles', 'url', 'id', 'linked',
]
_SOLO_KEY_ORDER = [
    'name', 'enabled', 'include_singles', 'url', 'id',
]


# ---------- утилиты ----------

def extract_artist_id(url):
    """v2.4.0: принимает URL (artist/xxx) или голый ID (22 base62)."""
    if not url:
        return None
    s = url.strip()
    m = re.search(r'artist/([A-Za-z0-9]+)', s)
    if m:
        return m.group(1)
    if re.fullmatch(r'[A-Za-z0-9]{22}', s):
        return s
    return None


def get_artist_id(entry):
    """v2.4.0: artist_id из entry['id'] или entry['url']. None если нет."""
    if not isinstance(entry, dict):
        return None
    aid = entry.get('id')
    if aid:
        return aid
    return extract_artist_id(entry.get('url', ''))


def get_artist_linked(entry):
    """v2.4.0: список enabled linked-сольников (dict'ов) из entry['linked']."""
    result = []
    for solo in (entry.get('linked') or []):
        if not isinstance(solo, dict):
            continue
        if not solo.get('enabled', True):
            continue
        result.append(solo)
    return result


def resolve_include_singles(parent, linked=None):
    """
    v2.4.0: include_singles для solo — solo override, иначе parent.
    """
    if isinstance(linked, dict) and 'include_singles' in linked:
        return bool(linked['include_singles'])
    return bool(parent.get('include_singles', False))


def get_linked_summary(entry):
    """v2.4.0: '+2: Jarvis Cocker, Alex Turner' для preview, None если пусто."""
    linked = get_artist_linked(entry)
    if not linked:
        return None
    names = [s.get('name') or '?' for s in linked]
    return f"+{len(linked)}: {', '.join(names)}"


def migrate_urls_to_ids(cfg):
    """
    v2.4.0: url → id (удаляет url), у linked тоже.
    Идемпотентно. Возвращает (count_migrated, list_errors).
    Пустые disabled заготовки (url пуст, enabled=False) — пропускаются молча.
    """
    migrated = 0
    errors = []

    def _migrate_one(obj, label):
        nonlocal migrated
        if not isinstance(obj, dict):
            return
        aid = get_artist_id(obj)
        if not aid:
            if obj.get('enabled', True):
                errors.append(f'{label}: нет url/id')
            return
        if 'url' in obj:
            del obj['url']
        obj['id'] = aid
        migrated += 1

    for i, a in enumerate(cfg.get('artists', [])):
        label = a.get('name') or f'artist[{i}]'
        _migrate_one(a, label)
        for j, solo in enumerate(a.get('linked') or []):
            _migrate_one(solo, f'{label}.linked[{j}]')

    return migrated, errors


def find_duplicate_artist_ids(cfg):
    """
    v2.5.0: поиск дублей Spotify artist_id в bands_to_listen.json.
    Считает дублем ТОЛЬКО:
      1) одинаковые ID среди корневых записей cfg['artists'];
      2) одинаковые ID внутри одного массива artist['linked'].
    Пересечения root <-> linked дублями НЕ считаются.
    Пустые id/url (заглушки) игнорируются.

    Возвращает список dict'ов:
      {
        'scope': 'root' | 'linked',
        'id': str,
        'parent_idx': int | None,     # для scope='linked'
        'parent_name': str | None,    # для scope='linked'
        'keep_idx': int,              # первое вхождение (сохраняем)
        'keep_name': str,
        'dup_idx': int,               # повторное вхождение (кандидат на удаление)
        'dup_name': str,
      }
    """
    duplicates = []
    artists = cfg.get('artists', [])

    # 1) Дубли среди корневых записей
    seen_root = {}
    for i, entry in enumerate(artists):
        if not isinstance(entry, dict):
            continue
        aid = get_artist_id(entry)
        if not aid:
            continue
        name = entry.get('name') or f'artist[{i}]'
        if aid in seen_root:
            keep_idx, keep_name = seen_root[aid]
            duplicates.append({
                'scope': 'root',
                'id': aid,
                'parent_idx': None,
                'parent_name': None,
                'keep_idx': keep_idx,
                'keep_name': keep_name,
                'dup_idx': i,
                'dup_name': name,
            })
        else:
            seen_root[aid] = (i, name)

    # 2) Дубли внутри каждого linked[]
    for i, entry in enumerate(artists):
        if not isinstance(entry, dict):
            continue
        linked = entry.get('linked')
        if not isinstance(linked, list) or not linked:
            continue
        parent_name = entry.get('name') or f'artist[{i}]'
        seen_linked = {}
        for j, solo in enumerate(linked):
            if not isinstance(solo, dict):
                continue
            sid = get_artist_id(solo)
            if not sid:
                continue
            sname = solo.get('name') or f'linked[{j}]'
            if sid in seen_linked:
                keep_idx, keep_name = seen_linked[sid]
                duplicates.append({
                    'scope': 'linked',
                    'id': sid,
                    'parent_idx': i,
                    'parent_name': parent_name,
                    'keep_idx': keep_idx,
                    'keep_name': keep_name,
                    'dup_idx': j,
                    'dup_name': sname,
                })
            else:
                seen_linked[sid] = (j, sname)

    return duplicates


def remove_duplicate_artist_ids(cfg, duplicates):
    """
    v2.5.0: удаляет повторные записи из cfg по списку, возвращённому
    find_duplicate_artist_ids(cfg). Первое вхождение сохраняется.
    Возвращает количество удалённых записей.
    """
    if not duplicates:
        return 0

    artists = cfg.get('artists', [])
    removed = 0

    # Сначала удаляем дубли внутри linked[] (индексы root ещё не сдвинуты)
    linked_to_del = {}
    root_to_del = set()
    for d in duplicates:
        if d['scope'] == 'linked':
            p_idx = d['parent_idx']
            linked_to_del.setdefault(p_idx, set()).add(d['dup_idx'])
        elif d['scope'] == 'root':
            root_to_del.add(d['dup_idx'])

    for p_idx, idxs in linked_to_del.items():
        if 0 <= p_idx < len(artists):
            linked = artists[p_idx].get('linked')
            if isinstance(linked, list):
                for j in sorted(idxs, reverse=True):
                    if 0 <= j < len(linked):
                        del linked[j]
                        removed += 1

    for i in sorted(root_to_del, reverse=True):
        if 0 <= i < len(artists):
            del artists[i]
            removed += 1

    return removed


def normalize(s):
    if not s:
        return ''
    s = s.lower().strip()
    s = re.sub(r'[\(\[].*?[\)\]]', '', s)
    s = re.sub(r'\s*-\s*(deluxe|remaster(ed)?|special|expanded|anniversary).*$', '', s)
    s = re.sub(r'[^\w\s]', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


_ROMAN_OR_DIGITS_END = re.compile(r'(?:\b[IVX]+|\d+)$', re.IGNORECASE)


def _ends_with_number(s):
    m = _ROMAN_OR_DIGITS_END.search(s)
    return m.group(0) if m else None


def _base_without_number(s):
    return _ROMAN_OR_DIGITS_END.sub('', s).strip()


def album_matches(db_name, sp_name):
    a, b = normalize(db_name), normalize(sp_name)
    if not a or not b:
        return False
    if a == b:
        return True

    a_num = _ends_with_number(a)
    b_num = _ends_with_number(b)

    if a_num or b_num:
        if a_num and b_num and a_num != b_num:
            return False
        if _base_without_number(a) == _base_without_number(b):
            return False

    return SequenceMatcher(None, a, b).ratio() >= ALBUM_MATCH_THRESHOLD


# ---------- регексы ----------

_REMIX_HINT = re.compile(
    r'\b(?:remix|remixed|rework|reworked|refix|bootleg|mashup|mix|edit)\b',
    re.IGNORECASE,
)

_LIVE_HINT = re.compile(
    r'\b(?:live|unplugged)\b|\bin concert\b',
    re.IGNORECASE,
)

_SOUNDTRACK_HINT = re.compile(
    r'\bsoundtrack\b'
    r'|\boriginal soundtrack\b'
    r'|\bmusic from the\b'
    r'|\bmotion picture\b'
    r'|\boriginal score\b'
    r'|\bfilm score\b'
    r'|\btv series\b'
    r'|\bseries soundtrack\b',
    re.IGNORECASE,
)

_DEMO_HINT = re.compile(
    r'\bdemos?\b'
    r'|\bouttakes?\b'
    r'|\brarities\b'
    r'|\bb[-\s]?sides?\b'
    r'|\bearly versions?\b'
    r'|\bunreleased\b'
    r'|\balternate takes?\b'
    r'|\balternate versions?\b',
    re.IGNORECASE,
)

_DELUXE_HINT = re.compile(
    r'\bdeluxe\b'
    r'|\bexpanded\b'
    r'|\banniversary\b'
    r'|\bspecial edition\b'
    r'|\bbonus tracks?\b',
    re.IGNORECASE,
)

_PREFILTER_JUNK_HINT = re.compile(
    r'\b(?:podcast|dj[\s-]?mix|experimental show|radio show|vol\.?\s*\d+)\b'
    r'|\b(?:live\s+mix|dublab\s+mix|unreleased|outtakes?|demos?)\b'
    r'|\[\s*dj\s*mix\s*\]',
    re.IGNORECASE,
)

_JUNK_EXACT_NAMES = frozenset({'none', 'unknown', 'unknown album', 'null', 'n/a', '-'})


def is_pre_search_junk_album(album_name, include_singles=False):
    """
    Предфильтр до /v1/search: отсекает очевидные подкасты, миксы, ауттейки
    и заглушки (None / Unknown Album) из истории БД, чтобы не тратить
    квоту search на заведомый мусор.
    Возвращает (is_junk, reason).
    """
    if not album_name:
        return True, 'prefilter: пустое название'
    if album_name.strip().lower() in _JUNK_EXACT_NAMES:
        return True, 'prefilter: заглушка (None/Unknown)'
    if _PREFILTER_JUNK_HINT.search(album_name):
        return True, 'prefilter: подкаст/микс/ауттейк'
    if not include_singles:
        if _LIVE_HINT.search(album_name):
            return True, 'prefilter: live-альбом'
        if _SOUNDTRACK_HINT.search(album_name):
            return True, 'prefilter: саундтрек'
        if _DEMO_HINT.search(album_name):
            return True, 'prefilter: демо/ауттейки'
    return False, ''


def is_low_priority_album(uris, names, album_type=None, album_name=None,
                          include_singles=False, force_include=False):
    """
    Порядок проверок выстрадан — не менять.
    v2.3.0: force_include=True (ручное 'взять') — пропускает все проверки.
    v2.3.0: include_singles=True — пропускает только проверку №1
            (album_type='single'). Проверка №5 (len<=1) остаётся.
    """
    if force_include:
        return False, ''
    if not include_singles:
        if album_type == 'single':
            return True, 'сингл (album_type)'
        if album_type == 'compilation':
            return True, 'сборник (album_type)'
    if album_name and _LIVE_HINT.search(album_name):
        return True, 'live-альбом'
    if album_name and _SOUNDTRACK_HINT.search(album_name):
        return True, 'саундтрек'
    if album_name and _DEMO_HINT.search(album_name):
        return True, 'демо/ауттейки'
    if len(uris) <= 1:
        return True, 'сингл'
    if not names:
        return False, ''
    remix_n = sum(1 for n in names if _REMIX_HINT.search(n or ''))
    if remix_n == len(names):
        return True, 'все треки ремиксы'
    return False, ''


# ---------- категоризация (v1.1, шаг 5) ----------

def get_artist_group(artist_entry):
    return (artist_entry.get('group') or DEFAULT_GROUP).strip()


def get_artist_priority(artist_entry):
    try:
        return int(artist_entry.get('priority', DEFAULT_PRIORITY))
    except (ValueError, TypeError):
        return DEFAULT_PRIORITY


def get_artist_include_singles(artist_entry):
    """v2.3.0: флаг include_singles (default False)."""
    return bool(artist_entry.get('include_singles', False))


def parse_csv_groups(s):
    if not s:
        return None
    return {g.strip() for g in s.split(',') if g.strip()} or None


def parse_csv_priorities(s):
    if not s:
        return None
    result = set()
    for p in s.split(','):
        p = p.strip()
        if p.isdigit():
            result.add(int(p))
    return result or None


def filter_artists(all_artists, groups=None, priorities=None,
                   max_artists=DEFAULT_MAX_ARTISTS):
    result = [a for a in all_artists if a.get('enabled', True)]
    total_enabled = len(result)

    if groups:
        result = [a for a in result if get_artist_group(a) in groups]
    if priorities:
        result = [a for a in result if get_artist_priority(a) in priorities]

    result.sort(key=get_artist_priority)

    truncated = False
    if max_artists and max_artists > 0 and len(result) > max_artists:
        result = result[:max_artists]
        truncated = True

    return result, total_enabled, truncated


# ---------- сохранение JSON (v2.4.1) ----------

def _ordered_dict(obj, key_order):
    """Return dict with canonical key order; extras appended in original order."""
    if not isinstance(obj, dict):
        return obj
    result = {}
    for k in key_order:
        if k in obj:
            result[k] = obj[k]
    for k, v in obj.items():
        if k not in result:
            result[k] = v
    return result


def _format_one_line(obj, key_order):
    """Сериализует obj в каноническом порядке, БЕЗ внешних { }."""
    ordered = _ordered_dict(obj, key_order)
    s = json.dumps(ordered, ensure_ascii=False, separators=(', ', ': '))
    return s[1:-1]  # strip outer { }


def dump_bands_json(cfg, path):
    """
    v2.4.1: канонический порядок полей + multi-line linked.

    Формат:
      - Корень: playlist_id + artists, отступ 2.
      - Top-level артист: одна строка. Поля в порядке
        name, enabled, group, priority, include_singles, url, id, linked.
      - Если linked непустой → массив разворачивается:
          "linked": [
              { solo }] },   ← последний сольник, закрывает array+artist
      - Каждый solo: name, enabled, include_singles, url, id.
      - linked: [] — трактуется как «нет linked» (не печатается).
    """
    lines = ['{']
    lines.append(
        f'  "playlist_id": '
        f'{json.dumps(cfg.get("playlist_id", ""), ensure_ascii=False)},'
    )
    lines.append('  "artists": [')
    artists = cfg.get('artists', [])
    for i, a in enumerate(artists):
        last_artist = (i == len(artists) - 1)
        linked = a.get('linked') if isinstance(a, dict) else None

        if linked:
            base = {k: v for k, v in a.items() if k != 'linked'}
            base_inner = _format_one_line(base, _TOP_KEY_ORDER)
            lines.append(f'    {{ {base_inner}, "linked": [')
            for j, solo in enumerate(linked):
                solo_inner = _format_one_line(solo, _SOLO_KEY_ORDER)
                if j < len(linked) - 1:
                    lines.append(f'      {{ {solo_inner} }},')
                else:
                    ending = '}' if last_artist else '},'
                    lines.append(f'      {{ {solo_inner} }}] {ending}')
        else:
            inner = _format_one_line(a, _TOP_KEY_ORDER)
            comma = '' if last_artist else ','
            lines.append(f'    {{ {inner} }}{comma}')

    lines.append('  ]')
    lines.append('}')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
