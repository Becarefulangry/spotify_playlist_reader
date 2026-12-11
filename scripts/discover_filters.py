#!/usr/bin/env python3
"""
Discover Filters — live-фильтр, deluxe-группировка, remix-фильтр,
фильтрация треков, дедупликация, обрезка коротких, партии.

Листовой модуль (кроме artist_utils): импортирует только stdlib,
discover_config и extract_track_info из utils.artist_utils.

v3.9 (сессия 27): добавлен remix-фильтр (prune_remixes).
  Регекс _REMIX_HINT скопирован из bands_config.py (отлажен на Suede,
  Arctic Monkeys, FJM). Отбрасывает треки с remix / remixed / rework /
  reworked / refix / bootleg / mashup / mix / edit в названии.
  Применяется в discover_artist.main() после filter_solo_tracks,
  до проверки по БД.

Перенесено из discover_artist.py v3.5 без изменения логики.
"""
import re
from typing import Dict, List, Tuple

from discover_config import normalize_artist, is_long_enough
from utils.artist_utils import extract_track_info


# ========== LIVE-ФИЛЬТР ==========

LIVE_PATTERNS = [
    r'\[[^\]]*\blive\b[^\]]*\]',                # [Live], [Live;Expanded Edition]
    r'\([^)]*\blive\b[^)]*\)',                   # (Live), (Live at X)
    r'[-–—:]\s*live\b',                          # - Live, : Live
    r'\blive\s+(?:album|recording|session|edition)\b',  # Live Album, Live Session
    r'^\s*live\s+(?:at|in|from|on)\s+',          # Live at X, Live In Y (в начале)
    r'^\s*live[!.]?\s*(?:\(|\[|$)',              # Live, Live!, Live (X) — как отдельное слово
    r'\blive\b',                                 # catch-all: любое отдельное слово "Live"
                                                 # (\b защищает Alive/Deliver/Liverpool/Outlive)
]


def looks_like_live(album_name: str) -> bool:
    """
    True, если в названии есть ЯВНЫЙ маркер live-альбома:
    - в квадратных или круглых скобках: [Live], (Live at X)
    - через тире/двоеточие: - Live, : Live
    - фраза "Live Album/Session/..."
    - начало названия: "Live at X", "Live In Y"
    - одиночное "Live" / "Live!" / "Live (X)" как основное название
    - ЛЮБОЕ отдельное слово "Live" в названии (через \\b — не ловит Alive/Deliver)

    Единственный теоретический false-positive — название типа "Live and Let Die"
    (это саундтрек, не live-запись). На практике редкость.
    """
    if not album_name:
        return False
    name_lower = album_name.lower()
    return any(re.search(p, name_lower) for p in LIVE_PATTERNS)


def split_live_albums(albums: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """Делит альбомы на (не-live, live) по названию."""
    kept, live = [], []
    for a in albums:
        (live if looks_like_live(a.get('name', '')) else kept).append(a)
    return kept, live

# ========== КОНЕЦ LIVE-ФИЛЬТРА ==========


# ========== DELUXE-ГРУППИРОВКА ==========

DELUXE_PATTERNS = [
    # (Deluxe), (Remastered), (20th Anniversary Edition) — в скобках
    r'\([^)]*(?:deluxe|anniversary|expanded|remaster(?:ed)?|special|bonus)[^)]*\)',
    # [Deluxe], [Remastered] — в квадратных скобках
    r'\[[^\]]*(?:deluxe|anniversary|expanded|remaster(?:ed)?|special|bonus)[^\]]*\]',
    # - Deluxe / : Expanded / - 20th Anniversary Edition (Audio Version)
    #   опциональный числовой префикс "20th ", "25th "
    #   опциональный суффикс "(Audio Version)" и подобные в конце
    r'\s*[-–—:]\s*(?:\d+\w*\s+)?(?:deluxe|anniversary|expanded|remaster(?:ed)?|special|bonus)(?:\s+edition)?(?:\s*\([^)]*\))*\s*$',
    # (… edition) в самом конце названия
    r'\s*\([^)]*\bedition\b[^)]*\)\s*$',
]


def base_album_name(name: str) -> str:
    """
    Возвращает "базовое" имя альбома без суффиксов
    Deluxe/Anniversary/Expanded/Remastered/Special/Bonus Edition.

    Пример:
      "Burnin' (Deluxe Edition)" → "burnin'"
      "Kaya (40th Anniversary Edition)" → "kaya"
      "Album [Remastered 2011]" → "album"
      "Album - Deluxe Edition" → "album"
      "Coming Up - 20th Anniversary Edition (Audio Version)" → "coming up"
      "Autofiction: Expanded" → "autofiction"
    """
    if not name:
        return ''
    cleaned = name
    for pattern in DELUXE_PATTERNS:
        cleaned = re.sub(pattern, '', cleaned, flags=re.IGNORECASE)
    cleaned = ' '.join(cleaned.split()).strip()
    return cleaned.lower()


def _is_base_version(name: str) -> bool:
    """True, если название не содержит маркеров расширенной версии."""
    if not name:
        return False
    return base_album_name(name) == name.lower().strip()


def group_albums(albums: List[Dict]) -> Tuple[List[Dict], List[Tuple[str, List[str]]]]:
    """
    Группирует альбомы по базовому имени и оставляет базовую версию.

    Логика:
    - 1 версия в группе → оставляем как есть.
    - Несколько версий, ровно одна базовая → берём базовую, убираем расширенные.
    - Несколько версий, >1 базовой (разные годы выпуска одного и того же имени
      типа "Greatest Hits" 1980 и 1990) → оставляем ВСЕ базовые (это разные
      альбомы), убираем расширенные.
    - Несколько версий, 0 базовых → берём самую короткую по имени
      (наименее расширенную).

    Возвращает (отфильтрованный_список, [(имя_базовой, [удалённые имена])]).
    """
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
            # Ровно одна базовая — берём её
            chosen = base[0]
            result.append(chosen)
            removed = [v.get('name', '') for v in versions if v['id'] != chosen['id']]
            if removed:
                grouped_details.append((chosen.get('name', ''), removed))
        elif len(base) > 1:
            # Несколько базовых — оставляем все (вероятно, разные годы)
            result.extend(base)
            removed = [v.get('name', '') for v in versions if v not in base]
            if removed:
                grouped_details.append((f"{len(base)} базовых версии", removed))
        else:
            # Нет базовой — берём самую короткую по имени
            versions.sort(key=lambda v: len(v.get('name', '')))
            chosen = versions[0]
            result.append(chosen)
            removed = [v.get('name', '') for v in versions if v['id'] != chosen['id']]
            if removed:
                grouped_details.append((chosen.get('name', ''), removed))

    return result, grouped_details

# ========== КОНЕЦ DELUXE-ГРУППИРОВКИ ==========


# ========== REMIX-ФИЛЬТР (v3.9) ==========

_REMIX_HINT = re.compile(
    r'\b(?:remix|remixed|rework|reworked|refix|bootleg|mashup|mix|edit)\b',
    re.IGNORECASE,
)


def prune_remixes(tracks: List[Dict]) -> Tuple[List[Dict], int]:
    """
    v3.9: отбрасывает треки, в названии которых есть маркер ремикса:
    remix / remixed / rework / reworked / refix / bootleg / mashup / mix / edit.

    Возвращает (очищенный_список, сколько_удалено).

    Регекс отлажен в bands_config._REMIX_HINT — ложных срабатываний
    на реальных данных (Suede, Arctic Monkeys, FJM) не было.
    `\\b` защищает от Mixtape, Mixer, Edition (нет word boundary после mix/edit).

    Применяется только к трекам, не к альбомам. Альбом с ремиксами
    всё равно загружается (API), но все треки-ремиксы отбрасываются.
    Экономия API — отдельная задача, если понадобится.
    """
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