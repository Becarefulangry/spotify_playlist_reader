#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
artist_album_list.py — точечное добавление альбомов (и fallback-треков) в плейлист.

v1.8 (сессия 33):
  - Снятие диакритики (_strip_diacritics) при сравнении артистов и приём
    точного совпадения названия альбома (фикс для "Kwame Ba — Rivaj" -> "Kwamé Ba").
  - Сохранение метаданных альбома в cache/album_list_lookup.json: повторный
    прогон с кэшем треков в ArtistCache тратит 0 API вместо 1.
  - Кэш промахов (kind='miss', TTL 24ч) в cache/album_list_lookup.json для
    защиты от повторного сжигания квоты на несуществующих позициях.
  - Пропуск тяжёлого поиска по дискографии, если в выдаче Search API вообще
    нет кандидатов с совпавшим артистом.

v1.7 (сессия 33):
  - Локальный кэш резолва позиций (cache/album_list_lookup.json).
  - Ранняя остановка find_album после первого запроса с кандидатами.

v1.6 (сессия 33):
  - Убран неэкранированный ' - ' из raw-запросов sp.search.
  - Резервный поиск по полной дискографии артиста через ArtistCache.

v1.4 (сессия 33):
  - Fallback-поиск по треку (type='track'), если альбом не найден.
  - ProgressBar из utils.progress_bar для общего хода обработки.

v1.1 (сессия 31): короткие треки (<31 сек) и ремиксы отбрасываются,
  как в discover_artist. Порядок: extract → drop short → prune_remixes →
  проверка по БД.
"""
import json
import os
import re
import sys
import time
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.progress_bar import ProgressBar, Spinner
from utils.playlist_description import update_album_list_description
from utils.artist_cache import ArtistCache
from utils.db_cache import DBCache
from utils.playlist_cache import PlaylistCache
from utils.artist_utils import (
    disable_auto_retry,
    extract_track_info,
    format_rate_limit_message,
    to_api_exception,
    GeoBlockError,
    RateLimitError,
    TransientNetworkError,
)

from scripts.bands.bands_config import album_matches, normalize, _DELUXE_HINT
from scripts.discover.discover_config import (
    MAX_SESSION_API_CALLS,
    MIN_TRACK_DURATION_MS,
    is_long_enough,
    normalize_artist,
    parse_album_release_year,
    parse_playlist_url,
)
from scripts.discover.discover_filters import deduplicate_tracks, prune_remixes
from scripts.discover.discover_dialogs import print_tracks_table
from scripts.discover.discover_playlist import (
    add_tracks_to_playlist,
    append_tracks_to_playlist,
    clear_playlist,
    prompt_for_playlist_id,
)


SEARCH_LIMIT = 10          # Spotify Search API: максимум 10
LOOKUP_CACHE_PATH = os.path.join('cache', 'album_list_lookup.json')
MISS_CACHE_TTL_SEC = 24 * 3600

_TYPE_RANK = {'album': 3, 'compilation': 2, 'single': 1}

_BULLET_RE = re.compile(r'^\s*(?:[*•·+\-–—]|\d+[.)])\s+')

_SMART_QUOTES_TABLE = str.maketrans({
    '\u2018': "'",   # ‘
    '\u2019': "'",   # ’
    '\u02bc': "'",   # ʼ
    '\u201c': '"',   # “
    '\u201d': '"',   # ”
})


def _normalize_quotes(text: str) -> str:
    """Приводит типографские апострофы и кавычки ('’', '‘', '“', '”') к ASCII."""
    return (text or '').translate(_SMART_QUOTES_TABLE)


def _strip_diacritics(text: str) -> str:
    """Снимает диакритические знаки ('Kwamé Ba' -> 'Kwame Ba')."""
    norm = unicodedata.normalize('NFKD', _normalize_quotes(text or ''))
    return ''.join(ch for ch in norm if not unicodedata.combining(ch))


def _stop_spinner_clean(spinner: Spinner) -> None:
    """Останавливает спиннер без печати лишней строки времени."""
    spinner.running = False
    sys.stdout.write('\r\033[K')
    sys.stdout.flush()


# ========== КЭШ ПОИСКА ПОЗИЦИЙ ==========

def _lookup_key(artist_field: str, title: str) -> str:
    a = re.sub(
        r'\s+', ' ',
        _strip_diacritics(normalize_artist(_normalize_quotes(artist_field)))
    ).strip()
    t = re.sub(
        r'\s+', ' ',
        _strip_diacritics(normalize(_normalize_quotes(title)))
    ).strip()
    return f"{a}||{t}"


def _load_lookup_cache() -> Dict[str, Dict]:
    if not os.path.exists(LOOKUP_CACHE_PATH):
        return {}
    try:
        with open(LOOKUP_CACHE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_lookup_cache(cache: Dict[str, Dict]) -> None:
    try:
        parent = os.path.dirname(LOOKUP_CACHE_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(LOOKUP_CACHE_PATH, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _album_from_lookup_entry(entry: Dict) -> Optional[Dict]:
    """Восстанавливает объект альбома из кэша без API-запроса, если поля сохранены."""
    if not entry or entry.get('kind') != 'album' or not entry.get('id'):
        return None
    if 'name' not in entry or 'total_tracks' not in entry:
        return None
    artist_names = entry.get('artists') or []
    return {
        'id': entry['id'],
        'name': entry.get('name', '?'),
        'release_date': entry.get('release_date', ''),
        'album_type': entry.get('album_type', 'album'),
        'total_tracks': entry.get('total_tracks', 0),
        'artists': [{'name': n} for n in artist_names],
        '_artist_score': entry.get('artist_score', 1.0),
        '_from_lookup_cache': True,
    }


def _fetch_album_by_id(reader, album_id: str) -> Optional[Dict]:
    try:
        album = reader.sp.album(album_id)
        reader.api_calls += 1
        return album if isinstance(album, dict) and album.get('id') else None
    except Exception as e:
        converted = to_api_exception(e)
        if converted is not None:
            raise converted
        return None


def _fetch_track_by_id(reader, track_id: str) -> Optional[Dict]:
    try:
        track = reader.sp.track(track_id)
        reader.api_calls += 1
        return track if isinstance(track, dict) and track.get('id') else None
    except Exception as e:
        converted = to_api_exception(e)
        if converted is not None:
            raise converted
        return None


# ========== ПАРСИНГ СПИСКА ==========

def parse_entry(line: str) -> Optional[Tuple[str, str]]:
    """
    '* CA7RIEL / Paco Amoroso: Free Spirits' → ('CA7RIEL / Paco Amoroso', 'Free Spirits').
    Поддерживает ':' и ' - ' / ' — ' / ' – ' / ' | ' / табуляцию.
    """
    s = _normalize_quotes(line).strip()
    if not s or s.startswith('#'):
        return None

    s = _BULLET_RE.sub('', s).strip()
    if not s:
        return None

    if ':' in s:
        artist, album = s.split(':', 1)
    else:
        parts = re.split(r'\s+[-—–]\s+|\s+\|\s+|\t+', s, maxsplit=1)
        if len(parts) != 2:
            return None
        artist, album = parts

    artist = artist.strip()
    album = album.strip()
    if not artist or not album:
        return None
    return artist, album


def _read_list_file(path: str) -> Optional[List[str]]:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return [ln.rstrip('\n') for ln in f]
    except OSError as e:
        print(con.error(f"❌ Не удалось прочитать файл: {e}"))
        return None


def ask_for_list() -> List[Tuple[str, str]]:
    """Собирает строки со списком, парсит, печатает результат."""
    print()
    print(con.header("📋 СПИСОК АЛЬБОМОВ"))
    print(con.muted("   Формат: Артист: Альбом (или Артист - Альбом) — по одному на строку."))
    print(con.muted("   Если вместо альбома указан трек — попробуем найти его как трек."))
    print(con.muted("   Маркеры «*», «-», «1.» в начале строки — можно, снимаются."))
    print(con.muted("   Первая строка может быть путём к .txt с тем же форматом."))
    print(con.muted("   Пустая строка — конец списка, 'e' — отмена."))

    raw_lines: List[str] = []
    while True:
        try:
            line = input("   > ")
        except EOFError:
            break

        if line.strip() == '':
            break
        if line.strip().lower() in ('e', 'exit', 'quit', 'q'):
            return []

        if not raw_lines and os.path.isfile(line.strip()):
            content = _read_list_file(line.strip())
            if content is None:
                continue
            raw_lines = content
            print(con.ok(f"✅ Прочитано строк из файла: {len(content)}"))
            break

        raw_lines.append(line)

    entries: List[Tuple[str, str]] = []
    bad: List[str] = []
    seen = set()

    for line in raw_lines:
        if not line.strip():
            continue
        parsed = parse_entry(line)
        if parsed is None:
            bad.append(line.strip())
            continue
        key = (parsed[0].lower(), parsed[1].lower())
        if key in seen:
            print(con.muted(f"   ⚠️  дубль строки пропущен: {parsed[0]} — {parsed[1]}"))
            continue
        seen.add(key)
        entries.append(parsed)

    if bad:
        print()
        print(con.warn(f"⚠️  Не удалось распознать строк: {len(bad)}"))
        for b in bad[:5]:
            print(con.muted(f"   • {b[:80]}"))
        print(con.muted("   Нужен формат «Артист: Альбом» или «Артист - Альбом»."))

    if not entries:
        return []

    print()
    print(con.ok(f"✅ Распознано позиций: {len(entries)}"))
    for i, (artist, album) in enumerate(entries, 1):
        print(f"   [{i}] {con.accent(artist)} — {album}")
    return entries


# ========== ПОИСК АЛЬБОМА И ТРЕКА В SPOTIFY ==========

def _split_artist_field(artist_field: str) -> List[str]:
    """'CA7RIEL / Paco Amoroso' → ['CA7RIEL', 'Paco Amoroso']."""
    parts = re.split(
        r'\s*(?:/|,|;|&|\+|\bfeat\b\.?|\bft\b\.?|\bwith\b|\sx\s)\s*',
        artist_field,
        flags=re.IGNORECASE,
    )
    return [p.strip() for p in parts if p and p.strip()]


def _item_artist_names(item: Dict) -> List[str]:
    return [a.get('name', '') for a in (item.get('artists') or [])
            if isinstance(a, dict)]


def _artist_score(requested: List[str], item_artists: List[str]) -> float:
    """Доля запрошенных артистов, найденных среди артистов элемента (0..1)."""
    if not requested or not item_artists:
        return 0.0

    normed = [_strip_diacritics(normalize_artist(a)) for a in item_artists if a]
    matched = 0
    for token in requested:
        t = _strip_diacritics(normalize_artist(token))
        if not t:
            continue
        if any(
            t == a
            or (len(t) >= 5 and len(a) >= 5 and (t in a or a in t))
            or (len(t) >= 4 and len(a) >= 4 and SequenceMatcher(None, t, a).ratio() >= 0.85)
            for a in normed
        ):
            matched += 1
    return matched / len(requested)


def _search_albums(reader, query: str) -> List[Dict]:
    try:
        res = reader.sp.search(q=query, type='album', limit=SEARCH_LIMIT)
        reader.api_calls += 1
    except Exception as e:
        converted = to_api_exception(e)
        if converted is not None:
            raise converted
        print(con.warn(f"   ⚠️  search fail: {e}"))
        return []
    return ((res or {}).get('albums') or {}).get('items') or []


def _search_tracks(reader, query: str) -> List[Dict]:
    try:
        res = reader.sp.search(q=query, type='track', limit=SEARCH_LIMIT)
        reader.api_calls += 1
    except Exception as e:
        converted = to_api_exception(e)
        if converted is not None:
            raise converted
        print(con.warn(f"   ⚠️  track search fail: {e}"))
        return []
    return ((res or {}).get('tracks') or {}).get('items') or []


def _search_artists(reader, query: str) -> List[Dict]:
    try:
        res = reader.sp.search(q=query, type='artist', limit=5)
        reader.api_calls += 1
    except Exception as e:
        converted = to_api_exception(e)
        if converted is not None:
            raise converted
        return []
    return ((res or {}).get('artists') or {}).get('items') or []


def _album_words_match(requested_album: str, candidate_album: str) -> bool:
    """Мягкая проверка: все значимые слова названия альбома есть в кандидате."""
    req_tokens = [
        w for w in re.findall(
            r"[^\W_]+",
            _strip_diacritics(normalize(_normalize_quotes(requested_album))),
            flags=re.UNICODE,
        )
        if len(w) >= 3
    ]
    if not req_tokens:
        return False
    cand_norm = re.sub(
        r'\s+', ' ',
        _strip_diacritics(normalize(_normalize_quotes(candidate_album)))
    ).strip()
    return all(tok in cand_norm for tok in req_tokens)


def _safe_search_terms(album_name: str) -> List[str]:
    """
    Возвращает безопасные строки названия для Spotify Search:
    без неэкранированного ' - ' (который в Spotify Search означает NOT!).
    """
    base = re.sub(r'\s+', ' ', _normalize_quotes(album_name).replace('"', ' ')).strip()
    if not base:
        return []
    no_dash = re.sub(r'\s*[-–—]\s*', ' ', base)
    no_dash = re.sub(r'\s+', ' ', no_dash).strip()

    terms: List[str] = []
    if no_dash:
        terms.append(no_dash)
    if "'" in no_dash:
        no_apos = re.sub(r'\s+', ' ', no_dash.replace("'", " ")).strip()
        if no_apos and no_apos not in terms:
            terms.append(no_apos)
    return terms


def _pick_best(candidates: List[Dict], album_name: str) -> Dict:
    clean_album_name = _normalize_quotes(album_name)
    requested_deluxe = bool(_DELUXE_HINT.search(clean_album_name))
    req_raw = re.sub(r'\s*[-–—]\s*', ' ', clean_album_name).strip().lower()
    req_base = normalize(clean_album_name)

    def key(item: Dict):
        name = _normalize_quotes(item.get('name') or '')
        name_clean = re.sub(r'\s*[-–—]\s*', ' ', name).strip().lower()
        raw_exact = 1 if name_clean == req_raw else 0
        base_exact = 1 if normalize(name) == req_base else 0
        deluxe_match = 1 if bool(_DELUXE_HINT.search(name)) == requested_deluxe else 0
        return (
            round(item.get('_artist_score', 0.0), 3),
            raw_exact,
            base_exact,
            deluxe_match,
            _TYPE_RANK.get(item.get('album_type'), 0),
            item.get('total_tracks') or 0,
        )

    return max(candidates, key=key)


def _find_album_in_discography(reader, artist_cache: Optional[ArtistCache],
                                 tokens: List[str], clean_artist_field: str,
                                 clean_album_name: str) -> Optional[Dict]:
    """
    Резервный поиск: находим артиста в Spotify и просматриваем его дискографию
    через ArtistCache (спасает названия со спецсимволами вроде 'Brudna - Belizna').
    """
    if artist_cache is None:
        return None
    primary = (tokens[0] if tokens else clean_artist_field).replace('"', ' ').strip()
    if not primary:
        return None

    artists = _search_artists(reader, f'artist:"{primary}"')
    if not artists:
        artists = _search_artists(reader, primary)

    matched_artist_id: Optional[str] = None
    for a in artists:
        if not isinstance(a, dict) or not a.get('id'):
            continue
        if _artist_score(tokens or [clean_artist_field], [a.get('name', '')]) > 0:
            matched_artist_id = a['id']
            break

    if not matched_artist_id:
        return None

    albums, _ = artist_cache.get_artist_albums(
        matched_artist_id, include_groups='album,single,compilation'
    )
    hits: List[Dict] = []
    for item in albums or []:
        if not isinstance(item, dict) or not item.get('id'):
            continue
        item_name_norm = _normalize_quotes(item.get('name') or '')
        if album_matches(clean_album_name, item_name_norm) or _album_words_match(
            clean_album_name, item_name_norm
        ):
            enriched = dict(item)
            enriched['_artist_score'] = max(
                _artist_score(tokens, _item_artist_names(item)), 1.0
            )
            hits.append(enriched)

    if not hits:
        return None
    return _pick_best(hits, clean_album_name)


def find_album(reader, artist_field: str, album_name: str,
               artist_cache: Optional[ArtistCache] = None) -> Tuple[Optional[Dict], List[Dict]]:
    """
    Возвращает (лучший альбом | None, слабые кандидаты для диагностики).
    Экономит запросы: останавливается после первого запроса, если найдены
    кандидаты по названию; поход в дискографию делается только при признаках
    существования артиста в выдаче Search API.
    """
    clean_artist_field = _normalize_quotes(artist_field)
    clean_album_name = _normalize_quotes(album_name)

    tokens = _split_artist_field(clean_artist_field)
    safe_artist = (tokens[0] if tokens else clean_artist_field).replace('"', ' ').strip()
    artist_part = ' '.join(tokens or [clean_artist_field]).strip()
    terms = _safe_search_terms(clean_album_name)

    queries: List[str] = []
    if safe_artist and terms:
        queries.append(f'artist:"{safe_artist}" album:"{terms[0]}"')
    if terms:
        queries.append(f'album:"{terms[0]}"')
    if terms:
        q = f"{artist_part} {terms[0]}".strip()
        if q and q not in queries:
            queries.append(q)

    candidates: Dict[str, Dict] = {}
    soft_candidates: Dict[str, Dict] = {}
    saw_matching_artist = False

    for query in queries:
        items = _search_albums(reader, query)
        for item in items:
            album_id = item.get('id')
            if not album_id:
                continue
            item_name_norm = _normalize_quotes(item.get('name') or '')
            a_score = _artist_score(tokens, _item_artist_names(item))
            if a_score > 0:
                saw_matching_artist = True

            if album_matches(clean_album_name, item_name_norm):
                if album_id not in candidates:
                    enriched = dict(item)
                    enriched['_artist_score'] = a_score
                    candidates[album_id] = enriched
            elif a_score > 0 and _album_words_match(clean_album_name, item_name_norm):
                if album_id not in soft_candidates:
                    enriched = dict(item)
                    enriched['_artist_score'] = a_score
                    soft_candidates[album_id] = enriched

            if any(c['_artist_score'] > 0 for c in candidates.values()) or any(
                c['_artist_score'] > 0 for c in soft_candidates.values()
            ):
                break

    strong = [c for c in candidates.values() if c['_artist_score'] > 0]
    if strong:
        return _pick_best(strong, clean_album_name), []

    strong_soft = [c for c in soft_candidates.values() if c['_artist_score'] > 0]
    if strong_soft:
        return _pick_best(strong_soft, clean_album_name), []

    # Если название альбома совпало 1-в-1, но артист записан необычно — принимаем с пометкой
    req_base = _strip_diacritics(normalize(clean_album_name))
    exact_title_only = [
        c for c in candidates.values()
        if _strip_diacritics(normalize(c.get('name') or '')) == req_base
    ]
    if len(exact_title_only) == 1:
        only = dict(exact_title_only[0])
        only['_artist_score'] = 0.5
        return only, []

    # В дискографию идём только если Search API вообще знает этого артиста
    if saw_matching_artist:
        disco_hit = _find_album_in_discography(
            reader, artist_cache, tokens, clean_artist_field, clean_album_name
        )
        if disco_hit:
            return disco_hit, []

    weak_all = list(candidates.values()) + list(soft_candidates.values())
    return None, weak_all


def _track_title_similarity(requested_title: str, candidate_title: str) -> float:
    req = re.sub(
        r'\s+', ' ',
        _strip_diacritics(normalize(_normalize_quotes(requested_title)))
    ).strip()
    cand = re.sub(
        r'\s+', ' ',
        _strip_diacritics(normalize(_normalize_quotes(candidate_title)))
    ).strip()
    if not req or not cand:
        return 0.0
    if req == cand:
        return 1.0
    if req in cand or cand in req:
        return 0.85
    return SequenceMatcher(None, req, cand).ratio()


def find_track_fallback(reader, artist_field: str, track_title: str) -> Optional[Dict]:
    """
    Резервный поиск трека, если позиция в списке оказалась названием трека,
    а не альбома. Требует совпадения артиста и похожего названия трека.
    """
    clean_artist = _normalize_quotes(artist_field)
    clean_title = _normalize_quotes(track_title)
    tokens = _split_artist_field(clean_artist)
    artist_part = ' '.join(tokens or [clean_artist]).strip()
    safe_title = re.sub(r'\s*[-–—]\s*', ' ', clean_title).replace('"', ' ').strip()

    query = f"{artist_part} {safe_title}".strip()
    if not query:
        return None

    items = _search_tracks(reader, query)
    best_item: Optional[Dict] = None
    best_rank: Tuple[float, float] = (0.0, 0.0)

    for item in items:
        if not isinstance(item, dict) or not item.get('id'):
            continue
        a_score = _artist_score(tokens, _item_artist_names(item))
        if a_score <= 0.0:
            continue
        t_score = _track_title_similarity(clean_title, item.get('name') or '')
        if t_score < 0.72:
            continue
        rank = (round(a_score, 3), round(t_score, 3))
        if rank > best_rank:
            best_rank = rank
            best_item = dict(item)
            best_item['_artist_score'] = a_score
            best_item['_title_score'] = t_score

    return best_item


# ========== ТРЕКИ АЛЬБОМА / ТРЕК + БД ==========

def _check_and_filter_infos(reader, db_cache: DBCache, infos: List[Dict],
                            short: int, remix: int, from_cache: bool) -> Dict:
    if reader.db_connection and infos:
        missing = set()
        for info in infos:
            for artist in info.get('artists') or []:
                if artist and not db_cache.has_artist(artist):
                    missing.add(artist)
        if missing:
            if not db_cache.refresh_for_artists(reader.db_connection, sorted(missing)):
                print(con.warn(
                    "   ⚠️  БД недоступна — позиция пропущена, "
                    "чтобы не добавить прослушанное"
                ))
                return {
                    'tracks': [],
                    'total': len(infos) + short + remix,
                    'listened': 0,
                    'short': short,
                    'remix': remix,
                    'from_cache': from_cache,
                    'db_failed': True,
                }

    new_tracks: List[Dict] = []
    listened = 0
    for info in infos:
        artists = info.get('artists') or []
        found = db_cache.is_track_listened_soft_multi(info['name'], artists) if artists else None
        if found:
            listened += 1
        else:
            new_tracks.append(info)

    return {
        'tracks': new_tracks,
        'total': len(infos) + short + remix,
        'listened': listened,
        'short': short,
        'remix': remix,
        'from_cache': from_cache,
        'db_failed': False,
    }


def _process_album(reader, artist_cache: ArtistCache, db_cache: DBCache,
                   album: Dict) -> Dict:
    """
    v1.1: короткие и ремиксы отбрасываются до проверки по БД.
    """
    raw_tracks, from_cache = artist_cache.get_album_tracks(album['id'])

    short = 0
    infos: List[Dict] = []
    for track in raw_tracks or []:
        info = extract_track_info(track, album)
        if not info or not info.get('track_id'):
            continue
        if not is_long_enough(info):
            short += 1
            continue
        infos.append(info)

    infos, remix = prune_remixes(infos)
    return _check_and_filter_infos(reader, db_cache, infos, short, remix, from_cache)


def _process_single_track(reader, db_cache: DBCache, track_obj: Dict) -> Dict:
    """Обработка одиночного трека, найденного через fallback-поиск."""
    album_ctx = track_obj.get('album') if isinstance(track_obj.get('album'), dict) else {}
    info = extract_track_info(track_obj, album_ctx)
    if not info or not info.get('track_id'):
        return {
            'tracks': [],
            'total': 0,
            'listened': 0,
            'short': 0,
            'remix': 0,
            'from_cache': False,
            'db_failed': False,
        }

    short = 0
    infos: List[Dict] = []
    if not is_long_enough(info):
        short = 1
    else:
        infos.append(info)

    infos, remix = prune_remixes(infos)
    return _check_and_filter_infos(reader, db_cache, infos, short, remix, False)


# ========== ПЛЕЙЛИСТ ==========

def _find_owned_playlists(reader, query: str) -> List[Dict]:
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    q = query.strip().lower()
    if not q:
        return []
    exact = [p for p in playlists if (p.get('name') or '').strip().lower() == q]
    if exact:
        return exact
    return [p for p in playlists if q in (p.get('name') or '').lower()]


def _get_playlist_name(reader, playlist_id: str) -> Optional[str]:
    try:
        playlist = reader.sp.playlist(playlist_id)
        reader.api_calls += 1
        return (playlist or {}).get('name') or ''
    except Exception as e:
        print(con.error(f"❌ Не удалось получить плейлист: {e}"))
        return None


def _ask_action() -> str:
    print("   [1] Дополнить (добавить только новые, старое сохранить)")
    print("   [2] Заменить содержимое")
    print("   [3] Отменить")
    while True:
        action = input("\n👉 Выбор (Enter = 1): ").strip()
        if not action:
            action = '1'
        if action in ('1', '2', '3'):
            return action
        print(con.error("❌ Введите 1, 2 или 3"))


def choose_playlist(reader) -> Tuple[Optional[str], Optional[str]]:
    """Ссылка / ID / имя owned-плейлиста. Возвращает (playlist_id, name)."""
    print()
    print(con.header("📝 КУДА ДОБАВИТЬ ТРЕКИ?"))
    print(con.muted("   Вставь ссылку Spotify-плейлиста, ID или имя своего плейлиста."))
    print(con.muted("   Enter — плейлиста ещё нет (создашь в Spotify вручную)."))
    print(con.muted("   'e' — отмена."))

    while True:
        raw = input("\n🔗 Ссылка / имя плейлиста: ").strip()
        low = raw.lower()

        if low in ('e', 'exit', 'quit', 'q'):
            return None, None

        if not raw:
            name = input("   Имя нового плейлиста (Enter = 'Album list'): ").strip() \
                or 'Album list'
            playlist_id = prompt_for_playlist_id(reader, name)
            if not playlist_id:
                return None, None
            return playlist_id, _get_playlist_name(reader, playlist_id) or name

        playlist_id = parse_playlist_url(raw)
        if not playlist_id and re.fullmatch(r'[A-Za-z0-9]{22}', raw):
            playlist_id = raw
        if playlist_id:
            name = _get_playlist_name(reader, playlist_id)
            if name is None:
                print(con.error("❌ Плейлист не найден или нет доступа. Попробуй другую ссылку."))
                continue
            return playlist_id, name

        matches = _find_owned_playlists(reader, raw)
        if len(matches) == 1:
            return matches[0]['id'], matches[0].get('name', raw)

        if len(matches) > 1:
            print(con.warn(f"\n⚠️  Найдено несколько плейлистов по «{raw}»:"))
            for i, p in enumerate(matches[:10], 1):
                print(f"   [{i}] {p.get('name', '?')}")
            choice = input("   Номер (Enter — уточнить запрос): ").strip()
            if choice.isdigit() and 1 <= int(choice) <= min(10, len(matches)):
                chosen = matches[int(choice) - 1]
                return chosen['id'], chosen.get('name', raw)
            continue

        print(con.warn(f"⚠️  Среди твоих плейлистов нет «{raw}»."))
        print(con.muted("   user_playlist_create = 403 — создай пустой плейлист"))
        print(con.muted("   в Spotify вручную, затем вставь ссылку на него."))
        playlist_id = prompt_for_playlist_id(reader, raw)
        if not playlist_id:
            return None, None
        return playlist_id, _get_playlist_name(reader, playlist_id) or raw


def upload_to_playlist(reader, tracks: List[Dict], *,
                       albums_total: int, albums_found: int) -> bool:
    playlist_id, playlist_name = choose_playlist(reader)
    if not playlist_id:
        print(con.muted("\n❌ Отменено (плейлист не выбран)"))
        return False

    if not playlist_name:
        playlist_name = _get_playlist_name(reader, playlist_id) or 'Плейлист'

    existing = reader.get_playlist_tracks(playlist_id, force_refresh=True)
    if existing is None:
        print(con.error("❌ Не удалось прочитать треки плейлиста"))
        return False

    added = 0
    skipped = 0
    replaced = False
    tracks_for_cache = tracks

    if not existing:
        confirm = input(
            f"\nЗаполнить «{playlist_name}» {len(tracks)} треками? (y/n): "
        ).strip().lower()
        if confirm not in ('y', 'yes'):
            print(con.muted("\n❌ Отменено"))
            return False
        if not add_tracks_to_playlist(reader, playlist_id, tracks):
            return False
        added = len(tracks)
    else:
        print()
        print(con.warn(f"⚠️  В плейлисте «{playlist_name}» уже {len(existing)} треков."))
        action = _ask_action()

        if action == '1':
            added, skipped, tracks_for_cache = append_tracks_to_playlist(
                reader, playlist_id, tracks
            )
        elif action == '2':
            if not clear_playlist(reader, playlist_id):
                return False
            if not add_tracks_to_playlist(reader, playlist_id, tracks):
                return False
            added = len(tracks)
            replaced = True
            tracks_for_cache = tracks
        else:
            print(con.muted("\n❌ Отменено"))
            return False

    print()
    print(con.success_banner(" ✅ ГОТОВО "))
    print(f"   Плейлист: {playlist_name}")
    print(f"   URL: {con.highlight(f'https://open.spotify.com/playlist/{playlist_id}')}")
    print(f"   Добавлено треков: {con.highlight(str(added))}")
    if skipped:
        print(f"   Пропущено (уже были): {con.muted(str(skipped))}")
    if replaced:
        print("   Режим: замена содержимого")
    print(f"   Всего в плейлисте: {con.highlight(str(len(tracks_for_cache)))}")

    PlaylistCache().save_playlist_tracks(playlist_id, playlist_name, tracks_for_cache)
    update_album_list_description(
        reader,
        playlist_id,
        albums_total=albums_total,
        albums_found=albums_found,
        tracks_count=len(tracks_for_cache),
        added=added,
        skipped=skipped,
        replaced=replaced,
    )
    return True


# ========== MAIN ==========

def main():
    print("=" * 70)
    print(con.header("📋 ARTIST ALBUM LIST — АЛЬБОМЫ В ПЛЕЙЛИСТ"))
    print("=" * 70)
    print(con.muted("   Берём конкретные альбомы из списка «Артист: Альбом» или «Артист - Альбом»,"))
    print(con.muted("   если альбом не найден — пробуем найти как трек; фильтры и дедуп."))
    print(con.muted(f"   Короткие треки (<{MIN_TRACK_DURATION_MS // 1000} сек) отбрасываются."))
    print(con.muted("   Ремиксы (remix / mix / edit / rework / bootleg / mashup / refix)"))
    print(con.muted("   отбрасываются. Остальное — непрослушанные треки."))

    entries = ask_for_list()
    if not entries:
        print(con.muted("\n👋 Отменено (список пуст)"))
        return

    if input("\nПродолжить поиск и проверку по БД? (y/n): ").strip().lower() \
            not in ('y', 'yes'):
        print(con.muted("❌ Отменено"))
        return

    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)
    if not reader.db_connection:
        print(con.error("❌ Нет подключения к БД"))
        return

    artist_cache = ArtistCache(reader)
    db_cache = DBCache()
    lookup_cache = _load_lookup_cache()
    lookup_dirty = False
    now_ts = time.time()

    session_start_api = reader.api_calls
    collected: List[Dict] = []
    report = {
        'found': 0,
        'found_tracks': 0,
        'not_found': [],
        'tracks': 0,
        'listened': 0,
        'short': 0,
        'remix': 0,
        'network': 0,
        'db_failed': 0,
        'cache_hits': 0,
    }
    warned_80 = False
    warned_95 = False
    total_entries = len(entries)
    pbar = ProgressBar(total=total_entries, prefix="   Прогресс", length=24)

    for i, (artist_field, album_name) in enumerate(entries, 1):
        used = reader.api_calls - session_start_api
        if used >= MAX_SESSION_API_CALLS:
            print()
            print(con.api_error(
                f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"
            ))
            print(con.warn("   Обработай оставшиеся альбомы в следующем запуске."))
            break
        if used >= 80 and not warned_80:
            print()
            print(con.api_warn(
                f" ⚠️  API: {used}/{MAX_SESSION_API_CALLS} — осталось "
                f"{MAX_SESSION_API_CALLS - used} "
            ))
            warned_80 = True
        if used >= 95 and not warned_95:
            print()
            print(con.api_error(
                f" ⚠️  API: {used}/{MAX_SESSION_API_CALLS} — осталось "
                f"{MAX_SESSION_API_CALLS - used} "
            ))
            warned_95 = True

        print()
        print(
            f"{con.info(f'[{i}/{total_entries}]')} "
            f"{con.highlight(artist_field)} — {album_name} "
            f"{con.muted(f'· в копилке: {len(collected)} · API: {used}')}"
        )

        lkey = _lookup_key(artist_field, album_name)
        cached_hit = lookup_cache.get(lkey)

        if (
            cached_hit
            and cached_hit.get('kind') == 'miss'
            and (now_ts - float(cached_hit.get('ts', 0))) < MISS_CACHE_TTL_SEC
        ):
            print(con.muted("   ⏭️  пропущено (в кэше ненайденного за последние 24ч)"))
            report['not_found'].append(f"{artist_field} — {album_name}")
            pbar.update(i, suffix=f"· новых: {len(collected)}")
            continue

        spinner = Spinner("Поиск альбома и проверка...")
        spinner.start()

        try:
            if cached_hit and cached_hit.get('kind') == 'album' and cached_hit.get('id'):
                album = _album_from_lookup_entry(cached_hit)
                if album is None:
                    album = _fetch_album_by_id(reader, cached_hit['id'])
                    if album:
                        album['_artist_score'] = cached_hit.get('artist_score', 1.0)
                weak = []
                track_hit = None
            elif cached_hit and cached_hit.get('kind') == 'track' and cached_hit.get('id'):
                album = None
                weak = []
                track_hit = _fetch_track_by_id(reader, cached_hit['id'])
            else:
                album, weak = find_album(
                    reader, artist_field, album_name, artist_cache=artist_cache
                )
                track_hit = None
        except RateLimitError as e:
            _stop_spinner_clean(spinner)
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при поиске')))
            print(con.warn("   Продолжай в следующем запуске."))
            break
        except GeoBlockError:
            _stop_spinner_clean(spinner)
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            break
        except TransientNetworkError as e:
            _stop_spinner_clean(spinner)
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            report['network'] += 1
            pbar.update(i, suffix=f"· новых: {len(collected)}")
            continue

        if not album and not track_hit:
            try:
                track_hit = find_track_fallback(reader, artist_field, album_name)
            except RateLimitError as e:
                _stop_spinner_clean(spinner)
                print(con.api_error(format_rate_limit_message(
                    e.retry_after, context='при поиске трека')))
                print(con.warn("   Продолжай в следующем запуске."))
                break
            except GeoBlockError:
                _stop_spinner_clean(spinner)
                print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
                break
            except TransientNetworkError as e:
                _stop_spinner_clean(spinner)
                print(con.api_error(f"📡 Сетевой сбой: {e}"))
                report['network'] += 1
                pbar.update(i, suffix=f"· новых: {len(collected)}")
                continue

            if not track_hit:
                _stop_spinner_clean(spinner)
                message = "не найден ни альбом, ни трек в Spotify"
                if weak:
                    hints = []
                    for w in weak[:3]:
                        names = ', '.join(_item_artist_names(w)) or '?'
                        hints.append(f"{w.get('name', '?')} — {names}")
                    message += f" (похожие альбомы: {'; '.join(hints)})"
                print(con.error(f"   ❌ {message}"))
                report['not_found'].append(f"{artist_field} — {album_name}")
                lookup_cache[lkey] = {'kind': 'miss', 'ts': now_ts}
                lookup_dirty = True
                pbar.update(i, suffix=f"· новых: {len(collected)}")
                continue

        if track_hit:
            try:
                result = _process_single_track(reader, db_cache, track_hit)
            except RateLimitError as e:
                _stop_spinner_clean(spinner)
                print(con.api_error(format_rate_limit_message(
                    e.retry_after, context='при проверке трека')))
                print(con.warn("   Продолжай в следующем запуске."))
                break
            except GeoBlockError:
                _stop_spinner_clean(spinner)
                print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
                break
            except TransientNetworkError as e:
                _stop_spinner_clean(spinner)
                print(con.api_error(f"📡 Сетевой сбой: {e}"))
                report['network'] += 1
                pbar.update(i, suffix=f"· новых: {len(collected)}")
                continue
            finally:
                _stop_spinner_clean(spinner)

            lookup_cache[lkey] = {
                'kind': 'track',
                'id': track_hit['id'],
                'artist_score': track_hit.get('_artist_score', 1.0),
            }
            lookup_dirty = True

            report['found_tracks'] += 1
            t_artists = ', '.join(_item_artist_names(track_hit)) or '?'
            t_album = ((track_hit.get('album') or {}).get('name')) or '?'
            print(
                f"   🎵 найден как трек: {con.accent(track_hit.get('name', '?'))} · "
                f"{t_artists} · альбом «{t_album}»"
            )
        else:
            try:
                result = _process_album(reader, artist_cache, db_cache, album)
            except RateLimitError as e:
                _stop_spinner_clean(spinner)
                print(con.api_error(format_rate_limit_message(
                    e.retry_after, context='при загрузке треков')))
                print(con.warn("   Продолжай в следующем запуске."))
                break
            except GeoBlockError:
                _stop_spinner_clean(spinner)
                print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
                break
            except TransientNetworkError as e:
                _stop_spinner_clean(spinner)
                print(con.api_error(f"📡 Сетевой сбой: {e}"))
                report['network'] += 1
                pbar.update(i, suffix=f"· новых: {len(collected)}")
                continue
            finally:
                _stop_spinner_clean(spinner)

            lookup_cache[lkey] = {
                'kind': 'album',
                'id': album['id'],
                'name': album.get('name', '?'),
                'release_date': album.get('release_date', ''),
                'album_type': album.get('album_type', 'album'),
                'total_tracks': album.get('total_tracks', 0),
                'artists': _item_artist_names(album),
                'artist_score': album.get('_artist_score', 1.0),
            }
            lookup_dirty = True

            report['found'] += 1
            year = parse_album_release_year(album.get('release_date', ''))
            year_str = f" ({year})" if year else ""
            score = album.get('_artist_score', 0.0)
            score_note = "" if score >= 0.999 else f" ⚠️ артист совпал частично ({score:.0%})"
            print(
                f"   ✅ {con.accent(album.get('name', '?'))}{year_str} · "
                f"{album.get('album_type', '?')} · "
                f"{album.get('total_tracks', 0)} трек(ов){score_note}"
            )

        if result.get('db_failed'):
            report['db_failed'] += 1
            print(con.muted(f"   ⏭️  пропущен (БД): треков {result['total']}"))
            pbar.update(i, suffix=f"· новых: {len(collected)}")
            continue

        report['tracks'] += result['total']
        report['listened'] += result['listened']
        report['short'] += result['short']
        report['remix'] += result['remix']
        if result['from_cache']:
            report['cache_hits'] += 1

        source = con.muted('📦 кэш') if result['from_cache'] else con.muted('🌐 API')
        print(
            f"   {source}: треков {result['total']}, "
            f"коротких -{result['short']}, "
            f"ремиксов -{result['remix']}, "
            f"прослушано {result['listened']}, "
            f"новых {con.highlight(str(len(result['tracks'])))}"
        )
        collected.extend(result['tracks'])
        pbar.update(i, suffix=f"· новых: {len(collected)}")

    if lookup_dirty:
        _save_lookup_cache(lookup_cache)

    print()

    before = len(collected)
    collected = deduplicate_tracks(collected)
    duplicates = before - len(collected)

    print()
    print("=" * 70)
    print(con.success_banner(" ✅ СБОР ЗАВЕРШЁН "))
    print("=" * 70)
    print(f"   Позиций в списке:      {len(entries)}")
    print(f"   Найдено альбомов:      {con.highlight(str(report['found']))}")
    if report['found_tracks']:
        print(f"   🎵 Найдено как трек:   {con.highlight(str(report['found_tracks']))}")
    if report['not_found']:
        print(f"   ❌ Не найдено:          {len(report['not_found'])}")
        for line in report['not_found']:
            print(con.muted(f"      • {line}"))
    if report['network']:
        print(f"   📡 Пропущено из-за сети: {con.warn(str(report['network']))}")
    if report['db_failed']:
        print(f"   🗄️  Пропущено из-за БД:  {con.warn(str(report['db_failed']))}")
    print(f"   Треков проверено:      {report['tracks']}")
    if report['short']:
        print(f"   ⏱️  Отброшено коротких (<{MIN_TRACK_DURATION_MS // 1000}с): "
              f"{report['short']}")
    if report['remix']:
        print(f"   🎛️  Отброшено ремиксов:  {report['remix']}")
    print(f"   Прослушано (мимо):     {report['listened']}")
    if duplicates:
        print(f"   ♻️  Дублей схлопнуто:    {duplicates}")
    print(f"   К добавлению:          {con.highlight(str(len(collected)))}")
    if report['cache_hits']:
        print(con.muted(f"   (альбомов из кэша треков: {report['cache_hits']})"))
    print(f"   API-запросов сессии:   "
          f"{con.api_counter(f' {reader.api_calls - session_start_api}/{MAX_SESSION_API_CALLS} ')}")
    print("=" * 70)

    if not collected:
        print(con.warn("\n⚠️  Нет непрослушанных треков для добавления."))
        return

    print_tracks_table(collected, max_show=20)

    upload_to_playlist(
        reader, collected,
        albums_total=len(entries),
        albums_found=report['found'] + report['found_tracks'],
    )


if __name__ == "__main__":
    main()