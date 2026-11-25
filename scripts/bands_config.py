#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_config.py — конфиг и чистые утилиты для bands_reminder.

v2.3.2 (сессия 20): dump_bands_json() — сохранение data/bands_to_listen.json
  в «плоском» виде (каждый артист — одной строкой). Заменяет json.dump(indent=2)
  в bands_reminder, чтобы ручные правки пользователя не разваливались
  на многострочный вид при авторезолве имён.

v2.3.0 (сессия 19): поддержка флага include_singles.
  - get_artist_include_singles(artist_entry) -> bool
  - is_low_priority_album(..., include_singles=False, force_include=False)
    При include_singles=True пропускается проверка №1 (album_type='single').
    Проверка №5 (len<=1) остаётся — 1-трековые не берём (вариант B).
    force_include=True — ручное решение 'взять', пропускает все проверки.

v1.1 (сессия 16, шаг 5): категоризация артистов (get_artist_group /
get_artist_priority / parse_csv_* / filter_artists) перенесена сюда,
чтобы избежать циклического импорта reminder ↔ dialogs.

⚠️ Константы, регексы и порядок в is_low_priority_album — не менять
   без причины (см. саммари §12).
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

CACHE_VERSION = 1
CACHE_TTL_DAYS = 30

PLAYLIST_ID_DEFAULT = '5WjOr9a8xcZ5EbNirlxtVs'
ALBUM_MATCH_THRESHOLD = 0.85
CHUNK_SIZE = 100

DEFAULT_MAX_ARTISTS = 50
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

SQL_ALBUMS_FOR_ARTIST = """
    SELECT album,
           MAX(play_date) AS last_play,
           COUNT(*) AS plays
    FROM public.scrobbles
    WHERE LOWER(artist) = LOWER(%s)
      AND album IS NOT NULL
      AND album <> ''
    GROUP BY album
    ORDER BY last_play ASC, album ASC
"""


# ---------- утилиты ----------

def extract_artist_id(url):
    m = re.search(r'artist/([A-Za-z0-9]+)', url or '')
    return m.group(1) if m else None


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
    if album_type == 'single' and not include_singles:
        return True, 'сингл (album_type)'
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


# ---------- сохранение JSON (v2.3.2) ----------

def dump_bands_json(cfg, path):
    """
    Сохраняет bands_to_listen.json в «плоском» виде:
      - корень (playlist_id, artists) — с отступом 2,
      - каждый артист — в одну строку: { "url": "...", "name": "...", ... }

    Заменяет json.dump(indent=2) для этого файла, чтобы ручные правки
    пользователя не разваливались на многострочный вид при авторезолве имён.

    Порядок ключей внутри артиста сохраняется как в dict (Python 3.7+),
    что соответствует порядку в исходном файле.
    """
    lines = ['{']
    lines.append(f'  "playlist_id": '
                 f'{json.dumps(cfg.get("playlist_id", ""), ensure_ascii=False)},')
    lines.append('  "artists": [')
    artists = cfg.get('artists', [])
    for i, a in enumerate(artists):
        comma = ',' if i < len(artists) - 1 else ''
        inner = json.dumps(a, ensure_ascii=False, separators=(', ', ': '))
        inner = inner[1:-1]  # снять внешние { }
        lines.append(f'    {{ {inner} }}{comma}')
    lines.append('  ]')
    lines.append('}')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')