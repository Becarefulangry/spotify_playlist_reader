#!/usr/bin/env python3
"""
Discover Config — константы, режимы дискографии, чистые утилиты.

v3.9 (сессия 27): 5-й режим дискографии — «Всё сразу + ремиксы».
  Флаг include_remixes=True. В режимах [1]–[4] — ремиксы отбрасываются
  (prune_remixes), в [5] — оставляются.

Листовой модуль: импортирует только stdlib.
"""
import re
from typing import Dict, Optional


# ========== НАСТРОЙКИ ==========
MAX_SESSION_API_CALLS = 100
DEFAULT_BATCH_SIZE = 30
DEFAULT_TRACK_LIMIT = 200
CHUNK_SIZE = 100
PAUSE_BETWEEN_CHUNKS = 1.5

MIN_TRACK_DURATION_MS = 31000
LARGE_DISCOGRAPHY_THRESHOLD = 200
# ==============================


DISCOGRAPHY_MODES = {
    '1': {
        'name': 'Только студийные альбомы (без live, без ремиксов)',
        'include_groups': 'album',
        'types': {'album'},
        'live_filter': 'exclude',
        'group_versions': True,
    },
    '2': {
        'name': 'Всё остальное (синглы, EP, компиляции — без live, без ремиксов)',
        'include_groups': 'single,compilation',
        'types': {'single', 'compilation'},
        'live_filter': 'exclude',
        'group_versions': True,
    },
    '3': {
        'name': 'Только live (концертные записи, без ремиксов)',
        'include_groups': 'album,single,compilation',
        'types': {'album', 'single', 'compilation'},
        'live_filter': 'only',
        'group_versions': True,
    },
    '4': {
        'name': 'Всё сразу (студийное + live, без ремиксов)',
        'include_groups': 'album,single,compilation',
        'types': {'album', 'single', 'compilation'},
        'live_filter': 'all',
        'group_versions': False,
    },
    '5': {
        'name': 'Всё сразу + ремиксы (включая remix / mix / edit)',
        'include_groups': 'album,single,compilation',
        'types': {'album', 'single', 'compilation'},
        'live_filter': 'all',
        'group_versions': False,
        'include_remixes': True,
    },
}


# ========== ЧИСТЫЕ УТИЛИТЫ ==========

def normalize_artist(s: str) -> str:
    """Нормализация имени артиста для сравнения."""
    s = re.sub(r'[^\w\s]', ' ', s)
    s = ' '.join(s.split())
    return s.lower().strip()


def format_duration(ms: int) -> str:
    """Миллисекунды → 'M:SS'."""
    seconds = ms // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def truncate(s: str, length: int) -> str:
    """Обрезать строку до length символов с '…' на конце."""
    if len(s) <= length:
        return s
    return s[:length - 1] + '…'


def parse_playlist_url(text: str) -> Optional[str]:
    """Извлечь ID плейлиста из URL / URI."""
    for pattern in (
        r'open\.spotify\.com/playlist/([a-zA-Z0-9]+)',
        r'spotify:playlist:([a-zA-Z0-9]+)',
    ):
        m = re.search(pattern, text)
        if m:
            return m.group(1)
    return None


def parse_album_release_year(release_date: str) -> int:
    """'2011-05-01' → 2011. Пусто/мусор → 0."""
    if not release_date:
        return 0
    m = re.match(r'(\d{4})', release_date)
    return int(m.group(1)) if m else 0


def is_long_enough(track: Dict) -> bool:
    """True, если длительность трека ≥ MIN_TRACK_DURATION_MS."""
    return track.get('duration_ms', 0) >= MIN_TRACK_DURATION_MS