#!/usr/bin/env python3
"""
Classical Config — константы, режимы, pure-утилиты.

v5.0 (сессия 23): вынесено из classical_discover.py v4. Логика не менялась.

Содержит:
- Константы сессии, размеры чанков, TTL, путь к прогрессу.
- Pure-функции: normalize_artist, truncate, format_duration,
  parse_album_release_year, is_long_enough, parse_playlist_url,
  deduplicate_tracks, filter_tracks_loose, apply_direction.
"""
import re
from typing import Dict, List, Optional, Tuple

from utils.artist_utils import extract_track_info


# ========== НАСТРОЙКИ ==========
MAX_SESSION_API_CALLS = 100
DEFAULT_BATCH_SIZE = 10
CHUNK_SIZE = 100
PAUSE_BETWEEN_CHUNKS = 1.5
MIN_TRACK_DURATION_MS = 31000

CLASSICAL_PROGRESS_DIR = 'cache/classical_progress'
# ==============================


# ========== ЧИСТЫЕ УТИЛИТЫ ==========

def normalize_artist(s: str) -> str:
    s = re.sub(r'[^\w\s]', ' ', s)
    s = ' '.join(s.split())
    return s.lower().strip()


def truncate(s: str, length: int) -> str:
    if len(s) <= length:
        return s
    return s[:length - 1] + '…'


def format_duration(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def parse_album_release_year(release_date: str) -> int:
    if not release_date:
        return 0
    m = re.match(r'(\d{4})', release_date)
    return int(m.group(1)) if m else 0


def is_long_enough(track: Dict) -> bool:
    return track.get('duration_ms', 0) >= MIN_TRACK_DURATION_MS


def parse_playlist_url(text: str) -> Optional[str]:
    for pattern in (
        r'open\.spotify\.com/playlist/([a-zA-Z0-9]+)',
        r'spotify:playlist:([a-zA-Z0-9]+)',
    ):
        m = re.search(pattern, text)
        if m:
            return m.group(1)
    return None


# ========== ДЕДУПЛИКАЦИЯ ==========

def deduplicate_tracks(tracks: List[Dict]) -> List[Dict]:
    seen = set()
    result = []
    for t in tracks:
        artist = t.get('artists', [''])[0] if t.get('artists') else ''
        name = t.get('name', '').strip()
        duration = t.get('duration_ms', 0)
        if not artist or not name:
            continue
        rounded = round(duration / 3000) * 3000
        key = (normalize_artist(artist), normalize_artist(name), rounded)
        if key in seen:
            continue
        seen.add(key)
        result.append(t)
    return result


# ========== ФИЛЬТРАЦИЯ ТРЕКОВ ==========

def filter_tracks_loose(raw_tracks: List[Dict], album: Dict,
                        artist_name: str) -> Tuple[List[Dict], int]:
    target_norm = normalize_artist(artist_name)
    result = []
    short_skipped = 0

    for t in raw_tracks:
        info = extract_track_info(t, album)
        if not info:
            continue
        if not is_long_enough(info):
            short_skipped += 1
            continue
        track_artists = info.get('artists', [])
        if not track_artists:
            continue
        if not any(normalize_artist(a) == target_norm for a in track_artists):
            continue
        result.append(info)

    return result, short_skipped


# ========== ВЫБОР ПАРТИИ ==========

def apply_direction(sorted_albums: List[Dict], direction: str,
                    batch_size: int) -> List[Dict]:
    if not sorted_albums:
        return []

    if direction == 'oldest_first':
        return sorted_albums[:batch_size]

    if direction == 'newest_first':
        return list(reversed(sorted_albums))[:batch_size]

    half = batch_size // 2
    oldest = sorted_albums[:half]
    newest = list(reversed(sorted_albums))[:half]
    seen_ids = set()
    result = []
    for a in oldest + newest:
        aid = a.get('id')
        if aid and aid not in seen_ids:
            seen_ids.add(aid)
            result.append(a)
    if len(result) < batch_size:
        for a in sorted_albums:
            aid = a.get('id')
            if aid and aid not in seen_ids:
                seen_ids.add(aid)
                result.append(a)
                if len(result) >= batch_size:
                    break
    return result[:batch_size]