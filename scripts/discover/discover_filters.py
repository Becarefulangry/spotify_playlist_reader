#!/usr/bin/env python3
"""
Discover Filters — live-фильтр, deluxe-группировка, remix-фильтр,
фильтрация треков, дедупликация, обрезка коротких, партии.

v3.11 (сессия 29): deduplicate_tracks — дедуп по (artist, name) БЕЗ учёта
  длительности. Проблема v3.10: tolerance ±2000 мс не покрывал реальную
  разницу у сборников (Above The Clouds 4:12 vs 4:14, разница могла быть
  2400+ мс). Теперь если (normalize_artist(artists[0]),
  normalize_artist(name)) совпадает — второй трек отбрасывается.
  Порядок сохраняется. DURATION_TOLERANCE_MS оставлен для будущего,
  но не используется.

v3.10: deduplicate_tracks — допуск ±DURATION_TOLERANCE_MS (отменён в v3.11).
v3.9: prune_remixes + _REMIX_HINT.
Перенесено из discover_artist.py v3.5 без изменения логики.
"""
import re
from collections import defaultdict
from typing import Dict, List, Tuple

from scripts.discover.discover_config import normalize_artist, is_long_enough
from utils.artist_utils import extract_track_info


# ========== LIVE-ФИЛЬТР ==========

LIVE_PATTERNS = [
    r'\[[^\]]*\blive\b[^\]]*\]',
    r'\([^)]*\blive\b[^)]*\)',
    r'[-–—:]\s*live\b',
    r'\blive\s+(?:album|recording|session|edition)\b',
    r'^\s*live\s+(?:at|in|from|on)\s+',
    r'^\s*live[!.]?\s*(?:\(|\[|$)',
    r'\blive\b',
]


def looks_like_live(album_name: str) -> bool:
    if not album_name:
        return False
    name_lower = album_name.lower()
    return any(re.search(p, name_lower) for p in LIVE_PATTERNS)


def split_live_albums(albums: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    kept, live = [], []
    for a in albums:
        (live if looks_like_live(a.get('name', '')) else kept).append(a)
    return kept, live

# ========== КОНЕЦ LIVE-ФИЛЬТРА ==========


# ========== DELUXE-ГРУППИРОВКА ==========

DELUXE_PATTERNS = [
    r'\([^)]*(?:deluxe|anniversary|expanded|remaster(?:ed)?|special|bonus)[^)]*\)',
    r'\[[^\]]*(?:deluxe|anniversary|expanded|remaster(?:ed)?|special|bonus)[^\]]*\]',
    r'\s*[-–—:]\s*(?:\d+\w*\s+)?(?:deluxe|anniversary|expanded|remaster(?:ed)?|special|bonus)(?:\s+edition)?(?:\s*\([^)]*\))*\s*$',
    r'\s*\([^)]*\bedition\b[^)]*\)\s*$',
]


def base_album_name(name: str) -> str:
    if not name:
        return ''
    cleaned = name
    for pattern in DELUXE_PATTERNS:
        cleaned = re.sub(pattern, '', cleaned, flags=re.IGNORECASE)
    cleaned = ' '.join(cleaned.split()).strip()
    return cleaned.lower()


def _is_base_version(name: str) -> bool:
    if not name:
        return False
    return base_album_name(name) == name.lower().strip()


def group_albums(albums: List[Dict]) -> Tuple[List[Dict], List[Tuple[str, List[str]]]]:
    groups: Dict[str, List[Dict]] = {}
    for a in albums:
        key = base_album_name(a.get('name', ''))
        groups.setdefault(key, []).append(a)

    result: List[Dict] = []
    grouped_details: List[Tuple[str, List[str]]] = []

    for key, versions in groups.items():
        if len(versions) == 1:
            result.append(versions[0])
            continue

        base = [v for v in versions if _is_base_version(v.get('name', ''))]

        if len(base) == 1:
            chosen = base[0]
            result.append(chosen)
            removed = [v.get('name', '') for v in versions if v['id'] != chosen['id']]
            if removed:
                grouped_details.append((chosen.get('name', ''), removed))
        elif len(base) > 1:
            result.extend(base)
            removed = [v.get('name', '') for v in versions if v not in base]
            if removed:
                grouped_details.append((f"{len(base)} базовых версии", removed))
        else:
            versions.sort(key=lambda v: len(v.get('name', '')))
            chosen = versions[0]
            result.append(chosen)
            removed = [v.get('name', '') for v in versions if v['id'] != chosen['id']]
            if removed:
                grouped_details.append((chosen.get('name', ''), removed))

    return result, grouped_details

# ========== КОНЕЦ DELUXE-ГРУППИРОВКИ ==========


# ========== REMIX-ФИЛЬТР ==========

_REMIX_HINT = re.compile(
    r'\b(?:remix|remixed|rework|reworked|refix|bootleg|mashup|mix|edit)\b',
    re.IGNORECASE,
)


def prune_remixes(tracks: List[Dict]) -> Tuple[List[Dict], int]:
    """v3.9: отбрасывает треки с remix/mix/edit/... в названии."""
    cleaned: List[Dict] = []
    removed = 0
    for t in tracks:
        if _REMIX_HINT.search(t.get('name', '') or ''):
            removed += 1
        else:
            cleaned.append(t)
    return cleaned, removed

# ========== КОНЕЦ REMIX-ФИЛЬТРА ==========


# ========== ФИЛЬТРАЦИЯ / ДЕДУПЛИКАЦИЯ ==========

# v3.11: константа оставлена для обратной совместимости, но не используется.
# Если понадобится дедуп по длительности (например, для разных треков
# с одинаковым именем) — раскомментировать в deduplicate_tracks.
DURATION_TOLERANCE_MS = 2000


def filter_solo_tracks(raw_tracks: List[Dict], album: Dict,
                       artist_name: str,
                       mode: str = 'strict') -> Tuple[List[Dict], int]:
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

        if mode == 'strict':
            if len(track_artists) != 1:
                continue
            if normalize_artist(track_artists[0]) != target_norm:
                continue
        else:
            if not any(normalize_artist(a) == target_norm for a in track_artists):
                continue

        result.append(info)

    return result, short_skipped


def deduplicate_tracks(tracks: List[Dict]) -> List[Dict]:
    """
    v3.11: дедупликация по (artist, name) БЕЗ учёта длительности.

    Проблема v3.10: tolerance ±2000 мс не покрывал реальную разницу
    у сборников (Above The Clouds 4:12 vs 4:14, разница могла быть
    2400+ мс). Пользователь видел дубли.

    v3.11: если (normalize_artist(artists[0]), normalize_artist(name))
    совпадает — второй трек отбрасывается. Порядок сохраняется —
    первый встреченный в группе остаётся.

    Пример: Paul Weller «Above The Clouds - Album / Single Version»
    из альбома (4:12) и из сборника Deluxe Edition (4:14) — теперь
    схлопываются в один.

    Kosmos (11:57) vs Kosmos - Edited Album Version (6:34) — разные
    имена, не схлопываются. Amongst Butterflies (3:13) vs
    Amongst Butterflies / Arrival Time (3:13) — разные имена,
    не схлопываются.
    """
    seen_keys = set()
    result = []
    for t in tracks:
        artist = t.get('artists', [''])[0] if t.get('artists') else ''
        name = t.get('name', '').strip()
        if not artist or not name:
            continue
        key = (normalize_artist(artist), normalize_artist(name))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        result.append(t)
    return result


def prune_short_tracks(tracks: List[Dict]) -> Tuple[List[Dict], int]:
    result = [t for t in tracks if is_long_enough(t)]
    return result, len(tracks) - len(result)


def apply_batch_direction(remaining: List[Dict], direction: str,
                          batch_size: int) -> List[Dict]:
    if not remaining:
        return []

    if direction == 'oldest_first':
        return remaining[:batch_size]

    if direction == 'newest_first':
        return list(reversed(remaining))[:batch_size]

    half = batch_size // 2
    oldest = remaining[:half]
    newest = list(reversed(remaining))[:half]
    result = []
    for a in oldest + newest:
        if a not in result:
            result.append(a)
    if len(result) < batch_size:
        for a in remaining:
            if a not in result:
                result.append(a)
            if len(result) >= batch_size:
                break
    return result[:batch_size]