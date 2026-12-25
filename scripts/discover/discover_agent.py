#!/usr/bin/env python3
"""
Discover Agent — пакетный сбор непрослушанных треков в кэш и выгрузка в плейлисты.

Этап 1: чтение data/artists_to_discover.json, резолв имён новых артистов,
  превью текущего прогресса из кэша (с отметкой [✅] для завершённых и
  статусом выгрузки), опциональный ввод размера партии на лету, проход партии
  альбомов (по умолчанию 5 с начала дискографии), фильтрация коротких /
  ремиксов / прослушанных в БД, сохранение в cache/discover_agent/{artist_id}.json.
Этап 1.5: вывод списка названий "<artist_name> — Discover Artist" построчно
  с проверкой наличия в Spotify и яркой пометкой 🆕 СОЗДАТЬ В SPOTIFY.
Этап 2: выгрузка накопленных треков из cache/discover_agent/*.json в плейлисты
  (append с дедупом по URIs, обновление описания плейлиста, запись статуса
  выгрузки в кэш агента).
"""
import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

logging.getLogger('spotipy').setLevel(logging.CRITICAL)
logging.getLogger('urllib3').setLevel(logging.CRITICAL)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.progress_bar import Spinner
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache
from utils.artist_utils import (
    disable_auto_retry,
    parse_artist_url,
    get_artist,
    format_rate_limit_message,
    RateLimitError,
    GeoBlockError,
    TransientNetworkError,
)

from scripts.discover.discover_config import (
    MAX_SESSION_API_CALLS,
    DISCOGRAPHY_MODES,
    truncate,
    parse_album_release_year,
)
from scripts.discover.discover_filters import (
    filter_solo_tracks,
    prune_remixes,
    deduplicate_tracks,
    apply_batch_direction,
)
from scripts.discover.discover_playlist import (
    find_existing_playlist,
    append_tracks_to_playlist,
    prompt_for_playlist_id,
    update_playlist_description,
)


DEFAULT_BATCH_SIZE = 5
DEFAULT_CONFIG_PATH = os.path.join('data', 'artists_to_discover.json')
AGENT_CACHE_DIR = os.path.join('cache', 'discover_agent')
ARTIST_INFO_CACHE_DIR = os.path.join('cache', 'artist_info')

TEMPLATE_CONFIG = {
    "_comment": "Список артистов для discover_agent.py",
    "artists": [],
    "mode": "4",
    "filter_mode": "loose",
    "batch_direction": "oldest_first",
    "batch_size": DEFAULT_BATCH_SIZE,
}

_FILTER_LABELS = {
    'strict': '[1] Строгий',
    'loose': '[2] Мягкий',
}

_DIRECTION_LABELS = {
    'oldest_first': '[1] С начала',
    'newest_first': '[2] С конца',
    'interleave': '[3] Чередование',
}

# Поддерживает "[Имя](https://...)" и "[Имя](08yjRkGm8KNsShKjtbEmt6)"
_MD_ENTRY_RE = re.compile(r'^\[([^\]]*)\]\(([^)]+)\)$')
_BARE_ID_RE = re.compile(r'^[A-Za-z0-9]{22}$')


def _extract_artist_id(target: str) -> Optional[str]:
    cleaned = (target or '').strip()
    if not cleaned:
        return None
    parsed = parse_artist_url(cleaned)
    if parsed:
        return parsed
    if _BARE_ID_RE.match(cleaned):
        return cleaned
    return None


def parse_artist_entry(raw_entry) -> Tuple[Optional[str], Optional[str], str]:
    """
    Разбирает элемент списка artists в data/artists_to_discover.json.
    Поддерживает:
      - "[Artist Name](https://open.spotify.com/artist/...)"
      - "[](https://open.spotify.com/artist/...)"
      - "[](08yjRkGm8KNsShKjtbEmt6)"
      - "[Artist Name](08yjRkGm8KNsShKjtbEmt6)"
      - "https://open.spotify.com/artist/..."
      - "08yjRkGm8KNsShKjtbEmt6"
      - {"name": "Artist Name", "url": "..."}

    Возвращает: (artist_id, hint_name, clean_target_or_raw)
    """
    hint_name: Optional[str] = None
    target_part: str = ''

    if isinstance(raw_entry, dict):
        hint_name = str(raw_entry.get('name') or '').strip() or None
        target_part = str(raw_entry.get('url') or raw_entry.get('id') or '').strip()
    else:
        text = str(raw_entry or '').strip()
        m = _MD_ENTRY_RE.match(text)
        if m:
            hint_name = m.group(1).strip() or None
            target_part = m.group(2).strip()
        else:
            target_part = text

    artist_id = _extract_artist_id(target_part)
    return artist_id, hint_name, target_part


def format_artist_md_link(artist_name: str, target_or_id: str) -> str:
    """Форматирует запись артиста в виде '[Artist Name](https://open.spotify.com/artist/<id>)'."""
    clean_target = (target_or_id or '').strip()
    artist_id = _extract_artist_id(clean_target)
    if clean_target.startswith('http'):
        return f"[{artist_name}]({clean_target})"
    if artist_id:
        return f"[{artist_name}](https://open.spotify.com/artist/{artist_id})"
    return f"[{artist_name}]({clean_target})"


def _normalize_filter_mode(raw_mode: Optional[str]) -> str:
    if raw_mode in ('strict', 'loose'):
        return raw_mode
    if raw_mode == '1':
        return 'strict'
    return 'loose'


def _normalize_direction(raw_dir: Optional[str]) -> str:
    if raw_dir in ('oldest_first', 'newest_first', 'interleave'):
        return raw_dir
    if raw_dir == '2':
        return 'newest_first'
    if raw_dir == '3':
        return 'interleave'
    return 'oldest_first'


def load_or_create_config(config_path: str = DEFAULT_CONFIG_PATH) -> Optional[Dict]:
    """
    Загружает data/artists_to_discover.json.
    Если файл отсутствует — создаёт шаблон и возвращает None.
    """
    if not os.path.exists(config_path):
        parent = os.path.dirname(config_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(TEMPLATE_CONFIG, f, ensure_ascii=False, indent=2)
        print(con.warn(f"⚠️  Файл конфига не найден. Создан шаблон: {config_path}"))
        print(con.muted("   Добавьте ссылки на артистов в 'artists' и запустите снова."))
        return None

    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        print(con.error(f"❌ Ошибка чтения {config_path}: {e}"))
        return None

    if not isinstance(data, dict):
        print(con.error(f"❌ Неверный формат {config_path}: ожидается JSON-объект."))
        return None

    raw_artists = [a for a in (data.get('artists') or []) if a]

    mode_key = str(data.get('mode', '4')).strip()
    if mode_key not in DISCOGRAPHY_MODES:
        print(con.warn(f"⚠️  Неизвестный mode '{mode_key}', используем '4'."))
        mode_key = '4'

    filter_mode = _normalize_filter_mode(str(data.get('filter_mode', 'loose')).strip())
    batch_direction = _normalize_direction(str(data.get('batch_direction', 'oldest_first')).strip())

    try:
        batch_size = int(data.get('batch_size', DEFAULT_BATCH_SIZE))
    except (ValueError, TypeError):
        batch_size = DEFAULT_BATCH_SIZE
    if batch_size <= 0:
        batch_size = DEFAULT_BATCH_SIZE

    return {
        'raw_data': data,
        'artists': raw_artists,
        'mode': mode_key,
        'filter_mode': filter_mode,
        'batch_direction': batch_direction,
        'batch_size': batch_size,
    }


def _update_config_artist_label(config_path: str, index: int,
                                artist_name: str, target_or_id: str) -> None:
    """
    Обновляет запись в data/artists_to_discover.json на '[Artist Name](url)',
    чтобы в конфиге всегда было видно имя артиста.
    """
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return
        artists = data.get('artists')
        if not isinstance(artists, list) or index < 0 or index >= len(artists):
            return
        formatted = format_artist_md_link(artist_name, target_or_id)
        if artists[index] != formatted:
            artists[index] = formatted
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _load_artist_info_cache_name(artist_id: str) -> Optional[str]:
    if not artist_id:
        return None
    path = os.path.join(ARTIST_INFO_CACHE_DIR, f"{artist_id}.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            payload = json.load(f)
        if isinstance(payload, dict):
            d = payload.get('data')
            if isinstance(d, dict) and d.get('name'):
                return str(d['name']).strip()
    except Exception:
        pass
    return None


def _agent_cache_path(artist_id: str) -> str:
    os.makedirs(AGENT_CACHE_DIR, exist_ok=True)
    return os.path.join(AGENT_CACHE_DIR, f"{artist_id}.json")


def load_agent_cache(artist_id: str) -> Dict:
    if not artist_id:
        return {}
    path = _agent_cache_path(artist_id)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_all_agent_caches() -> List[Dict]:
    if not os.path.exists(AGENT_CACHE_DIR):
        return []
    entries: List[Dict] = []
    for fname in sorted(os.listdir(AGENT_CACHE_DIR)):
        if not fname.endswith('.json'):
            continue
        fpath = os.path.join(AGENT_CACHE_DIR, fname)
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict) and data.get('artist_name'):
                    entries.append(data)
        except Exception:
            continue
    return entries


def save_agent_cache(
    artist_id: str,
    artist_name: str,
    mode: str,
    filter_mode: str,
    batch_direction: str,
    total_albums: int,
    processed_album_ids: Set[str],
    tracks: List[Dict],
    exported_tracks_count: Optional[int] = None,
    last_exported_at: Optional[str] = None,
) -> None:
    path = _agent_cache_path(artist_id)
    existing = load_agent_cache(artist_id)
    payload = {
        'artist_id': artist_id,
        'artist_name': artist_name,
        'collected_at': datetime.now().isoformat(),
        'mode': mode,
        'filter_mode': filter_mode,
        'batch_direction': batch_direction,
        'total_albums': total_albums,
        'processed_albums': len(processed_album_ids),
        'processed_album_ids': sorted(processed_album_ids),
        'tracks': tracks,
        'exported_tracks_count': (
            existing.get('exported_tracks_count', 0)
            if exported_tracks_count is None
            else exported_tracks_count
        ),
        'last_exported_at': (
            existing.get('last_exported_at')
            if last_exported_at is None
            else last_exported_at
        ),
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def mark_agent_cache_exported(entry: Dict, total_tracks_in_cache: int) -> None:
    artist_id = entry.get('artist_id')
    if not artist_id:
        return
    save_agent_cache(
        artist_id=artist_id,
        artist_name=entry.get('artist_name', 'Unknown'),
        mode=str(entry.get('mode') or '4'),
        filter_mode=str(entry.get('filter_mode') or 'loose'),
        batch_direction=str(entry.get('batch_direction') or 'oldest_first'),
        total_albums=int(entry.get('total_albums') or 0),
        processed_album_ids=set(entry.get('processed_album_ids') or []),
        tracks=list(entry.get('tracks') or []),
        exported_tracks_count=total_tracks_in_cache,
        last_exported_at=datetime.now().isoformat(),
    )


def _format_export_status(cached: Dict, tracks_cnt: int) -> str:
    if not cached:
        return ""
    if 'exported_tracks_count' not in cached and not cached.get('last_exported_at'):
        return con.muted("не выгружалось") if tracks_cnt > 0 else ""
    exp_cnt = int(cached.get('exported_tracks_count') or 0)
    pending = max(0, tracks_cnt - exp_cnt)
    if pending > 0:
        return con.warn(f"не выгружено: +{pending} (выгружено {exp_cnt})")
    if tracks_cnt > 0:
        return con.ok(f"выгружено ({exp_cnt})")
    return con.muted("выгружено (0)")


def prefetch_missing_artist_names(cfg: Dict, config_path: str) -> None:
    """
    Предварительный шаг для новых артистов: если имя артиста ещё не известно
    (нет в кэше агента, не задано в [Имя](...) и нет в artist_info),
    один раз запрашивает get_artist и сохраняет [Имя](url) в конфиге.
    """
    raw_artists = cfg.get('artists') or []
    missing_indices: List[Tuple[int, str, str]] = []

    for idx, raw_entry in enumerate(raw_artists):
        artist_id, hint_name, target_part = parse_artist_entry(raw_entry)
        if not artist_id:
            continue
        cached = load_agent_cache(artist_id)
        info_name = _load_artist_info_cache_name(artist_id)
        known_name = cached.get('artist_name') or hint_name or info_name
        if not known_name:
            missing_indices.append((idx, artist_id, target_part))
        elif not hint_name:
            _update_config_artist_label(config_path, idx, known_name, target_part or artist_id)

    if not missing_indices:
        return

    print(con.info(f"\n🔎 Обнаружено новых артистов без имени: {len(missing_indices)} — получаем имена..."))
    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)

    for idx, artist_id, target_part in missing_indices:
        try:
            artist = get_artist(reader, artist_id)
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при получении имени артиста')))
            break
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            break
        except TransientNetworkError as e:
            print(con.warn(f"   📡 Сетевой сбой при получении имени ({artist_id}): {e}"))
            continue

        if artist and artist.get('name'):
            name = str(artist['name']).strip()
            _update_config_artist_label(config_path, idx, name, target_part or artist_id)
            print(f"   ✅ {artist_id} → {con.highlight(name)}")


def print_agent_preview(cfg: Dict, config_path: str,
                        effective_batch_size: Optional[int] = None) -> None:
    """
    Показывает состояние конфига и кэша агента.
    """
    mode_key = cfg['mode']
    filter_mode = cfg['filter_mode']
    batch_direction = cfg['batch_direction']
    batch_size = effective_batch_size if effective_batch_size is not None else cfg['batch_size']
    raw_artists = cfg['artists']

    print(f"📄 Конфиг: {con.highlight(config_path)}")
    print(f"   Режим: [{mode_key}] {DISCOGRAPHY_MODES[mode_key]['name']}")
    print(f"   Фильтр: {filter_mode} | Направление: {batch_direction} | Партия: {batch_size}")
    print(f"   Лимит API сессии: {MAX_SESSION_API_CALLS}")
    print("-" * 70)
    print(con.header("📊 ТЕКУЩЕЕ СОСТОЯНИЕ ПО АРТИСТАМ (из локального кэша):"))

    if not raw_artists:
        print(con.warn("   ⚠️  Список 'artists' в конфиге пуст."))
        print("-" * 70)
        return

    total_cached_tracks = 0
    total_next_albums = 0
    total_unexported = 0

    for idx, raw_entry in enumerate(raw_artists, 1):
        artist_id, hint_name, _ = parse_artist_entry(raw_entry)
        cached = load_agent_cache(artist_id) if artist_id else {}
        info_name = _load_artist_info_cache_name(artist_id) if artist_id else None

        display_name = (
            cached.get('artist_name')
            or hint_name
            or info_name
            or artist_id
            or truncate(str(raw_entry), 40)
        )

        if cached:
            tracks_cnt = len(cached.get('tracks') or [])
            proc_cnt = int(cached.get('processed_albums') or len(cached.get('processed_album_ids') or []))
            tot_cnt = int(cached.get('total_albums') or 0)
            total_cached_tracks += tracks_cnt

            exp_cnt = int(cached.get('exported_tracks_count') or 0)
            if 'exported_tracks_count' in cached or cached.get('last_exported_at'):
                total_unexported += max(0, tracks_cnt - exp_cnt)
            else:
                total_unexported += tracks_cnt

            exp_status = _format_export_status(cached, tracks_cnt)
            exp_part = f" · {exp_status}" if exp_status else ""

            if tot_cnt > 0 and proc_cnt >= tot_cnt:
                print(
                    f"  {idx}. [✅] {con.highlight(display_name)} — "
                    f"{tracks_cnt} треков · {proc_cnt}/{tot_cnt} альбомов "
                    f"({con.ok('пройдено полностью')}, след. партия: 0){exp_part}"
                )
            elif tot_cnt > 0:
                rem_cnt = max(0, tot_cnt - proc_cnt)
                next_take = min(batch_size, rem_cnt)
                total_next_albums += next_take
                print(
                    f"  {idx}. {con.highlight(display_name)} — "
                    f"{tracks_cnt} треков · {proc_cnt}/{tot_cnt} альбомов "
                    f"(осталось {rem_cnt}, след. партия: {con.accent(str(next_take))}){exp_part}"
                )
            else:
                total_next_albums += batch_size
                print(
                    f"  {idx}. {con.highlight(display_name)} — "
                    f"{tracks_cnt} треков · обработано {proc_cnt} альбомов{exp_part}"
                )
        else:
            total_next_albums += batch_size
            print(
                f"  {idx}. {con.highlight(display_name)} — "
                f"{con.muted('новый (в кэше ещё нет)')} · след. партия: {con.accent(str(batch_size))} альбомов"
            )

    print("-" * 70)
    print(
        f"   Итого в кэше: {con.highlight(str(total_cached_tracks))} треков "
        f"(не выгружено: {con.accent(str(total_unexported))}) | "
        f"К обработке: до {con.accent(str(total_next_albums))} альбомов"
    )
    print("-" * 70)


def parse_artist_selection(selection_str: str, total_count: int) -> Optional[List[int]]:
    """
    Разбирает ввод пользователя для выбора артистов:
      - пустая строка / 'all' / '*' -> все индексы [0..total_count-1]
      - номера через запятую или пробел, например '1, 3' или '2' -> [0, 2] / [1]
    Возвращает None при некорректном вводе.
    """
    cleaned = selection_str.strip().lower()
    if not cleaned or cleaned in ('all', '*', 'все'):
        return list(range(total_count))

    tokens = [t for t in re.split(r'[\s,;]+', cleaned) if t]
    if not tokens:
        return list(range(total_count))

    chosen: List[int] = []
    seen: Set[int] = set()
    for tok in tokens:
        if not tok.isdigit():
            return None
        num = int(tok)
        if num < 1 or num > total_count:
            return None
        idx = num - 1
        if idx not in seen:
            seen.add(idx)
            chosen.append(idx)
    return chosen


def _resolve_artist(reader, raw_entry) -> Optional[Dict]:
    artist_id, _, target_part = parse_artist_entry(raw_entry)
    if artist_id:
        return get_artist(reader, artist_id)
    print(con.warn(f"   ⚠️  Не распознана ссылка/ID артиста: {target_part}"))
    return None


def _process_single_artist(
    reader,
    artist_cache: ArtistCache,
    db_cache: DBCache,
    raw_entry,
    entry_index: int,
    config_path: str,
    mode_key: str,
    filter_mode: str,
    batch_direction: str,
    batch_size: int,
    session_start_api: int,
) -> Tuple[str, int]:
    """
    Обрабатывает одного артиста для Этапа 1.
    Возвращает статус ('ok', 'stop_api', 'fatal_stop', 'skipped') и число новых треков.
    """
    _, hint_name, target_part = parse_artist_entry(raw_entry)

    try:
        artist = _resolve_artist(reader, raw_entry)
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке артиста')))
        return 'fatal_stop', 0
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
        return 'fatal_stop', 0
    except TransientNetworkError as e:
        print(con.api_error(f"   📡 Сетевой сбой при загрузке артиста: {e}"))
        return 'skipped', 0

    if not artist:
        return 'skipped', 0

    artist_id = artist['id']
    artist_name = artist.get('name') or hint_name or 'Unknown'

    _update_config_artist_label(config_path, entry_index, artist_name, target_part or artist_id)

    mode_cfg = DISCOGRAPHY_MODES[mode_key]
    include_groups = mode_cfg['include_groups']
    include_types = mode_cfg['types']
    include_remixes = mode_cfg.get('include_remixes', False)

    if reader.db_connection:
        db_cache.refresh_for_artists(reader.db_connection, [artist_name])

    try:
        all_albums, _ = artist_cache.get_artist_albums(
            artist_id, include_groups=include_groups
        )
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке альбомов')))
        return 'fatal_stop', 0
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
        return 'fatal_stop', 0
    except TransientNetworkError as e:
        print(con.api_error(f"   📡 Сетевой сбой при загрузке альбомов: {e}"))
        return 'skipped', 0

    albums = [a for a in (all_albums or []) if a.get('album_type') in include_types]
    albums.sort(key=lambda a: parse_album_release_year(a.get('release_date', '')))

    cached_agent = load_agent_cache(artist_id)
    processed_ids: Set[str] = set(cached_agent.get('processed_album_ids') or [])
    collected_tracks: List[Dict] = list(cached_agent.get('tracks') or [])
    initial_tracks_count = len(collected_tracks)

    remaining = [a for a in albums if a.get('id') and a['id'] not in processed_ids]
    if not remaining:
        print(f"   [✅] {artist_name} — все альбомы ({len(albums)}) уже обработаны, "
              f"треков в кэше: {len(collected_tracks)}")
        save_agent_cache(
            artist_id, artist_name, mode_key, filter_mode, batch_direction,
            len(albums), processed_ids, collected_tracks,
        )
        return 'ok', 0

    batch = apply_batch_direction(remaining, batch_direction, batch_size)

    for album in batch:
        if (reader.api_calls - session_start_api) >= MAX_SESSION_API_CALLS:
            return 'stop_api', len(collected_tracks) - initial_tracks_count

        try:
            raw_tracks, _ = artist_cache.get_album_tracks(album['id'])
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при загрузке треков')))
            save_agent_cache(
                artist_id, artist_name, mode_key, filter_mode, batch_direction,
                len(albums), processed_ids, collected_tracks,
            )
            return 'fatal_stop', len(collected_tracks) - initial_tracks_count
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            save_agent_cache(
                artist_id, artist_name, mode_key, filter_mode, batch_direction,
                len(albums), processed_ids, collected_tracks,
            )
            return 'fatal_stop', len(collected_tracks) - initial_tracks_count
        except TransientNetworkError as e:
            print(con.warn(f"   📡 Сетевой сбой на альбоме '{truncate(album.get('name', '?'), 40)}': {e} — пропуск альбома"))
            continue

        solo, _ = filter_solo_tracks(raw_tracks, album, artist_name, mode=filter_mode)
        if not include_remixes:
            solo, _ = prune_remixes(solo)

        if filter_mode == 'loose' and solo and reader.db_connection:
            artists_to_load = set()
            for t in solo:
                for a in t.get('artists', []):
                    if a and not db_cache.has_artist(a):
                        artists_to_load.add(a)
            if artists_to_load:
                db_cache.refresh_for_artists(reader.db_connection, list(artists_to_load))

        new_unlistened = []
        for t in solo:
            artists = t.get('artists') or [artist_name]
            if filter_mode == 'loose':
                found = db_cache.is_track_listened_soft_multi(t['name'], artists)
            else:
                found = db_cache.is_track_listened_soft(artist_name, t['name'])
            if not found:
                new_unlistened.append(t)

        collected_tracks.extend(new_unlistened)
        collected_tracks = deduplicate_tracks(collected_tracks)
        processed_ids.add(album['id'])

        save_agent_cache(
            artist_id, artist_name, mode_key, filter_mode, batch_direction,
            len(albums), processed_ids, collected_tracks,
        )

    added_now = len(collected_tracks) - initial_tracks_count
    done_mark = "[✅] " if len(albums) > 0 and len(processed_ids) >= len(albums) else ""
    print(f"   {done_mark}{artist_name} — {len(batch)} альбомов (прогресс {len(processed_ids)}/{len(albums)}), "
          f"всего треков: {len(collected_tracks)} (+{added_now})")
    return 'ok', added_now


def _fetch_existing_playlist_names(reader) -> Optional[Set[str]]:
    """
    Возвращает множество названий плейлистов пользователя (в нижнем регистре)
    для подсветки недостающих плейлистов на Этапе 1.5.
    При ошибке возвращает None (тогда Этап 1.5 печатается без статуса).
    """
    if reader is None:
        return None
    try:
        names: Set[str] = set()
        sp = getattr(reader, 'sp', None)
        if sp is None:
            return None
        offset = 0
        while True:
            page = sp.current_user_playlists(limit=50, offset=offset)
            items = (page or {}).get('items') or []
            for pl in items:
                pl_name = str((pl or {}).get('name') or '').strip()
                if pl_name:
                    names.add(pl_name.lower())
            if not page or not page.get('next') or not items:
                break
            offset += len(items)
        return names
    except Exception:
        return None


def print_playlist_names(entries: List[Dict], reader=None) -> None:
    """
    Этап 1.5: печать списка имён '<artist> — Discover Artist' построчно.
    Если передан reader — проверяет, какие плейлисты уже есть в Spotify,
    и выделяет недостающие яркой меткой 🆕 СОЗДАТЬ В SPOTIFY.
    """
    print()
    print("=" * 70)
    print(con.header("📝 ЭТАП 1.5 — СПИСОК НАЗВАНИЙ ПЛЕЙЛИСТОВ ДЛЯ SPOTIFY"))
    print("=" * 70)
    if not entries:
        print(con.warn("⚠️  В кэше агента нет записей с артистами."))
        return

    existing_names = _fetch_existing_playlist_names(reader)

    # Если знаем, какие плейлисты уже есть — поднимаем отсутствующие наверх
    if existing_names is not None:
        ordered = sorted(
            entries,
            key=lambda e: (
                f"{e.get('artist_name', 'Unknown')} — Discover Artist".lower()
                in existing_names
            ),
        )
    else:
        ordered = entries

    to_create_count = 0
    for entry in ordered:
        artist_name = entry.get('artist_name', 'Unknown')
        tracks_count = len(entry.get('tracks') or [])
        playlist_name = f"{artist_name} — Discover Artist"

        if existing_names is None:
            print(playlist_name)
            print(f"- {tracks_count} треков")
        elif playlist_name.lower() in existing_names:
            print(playlist_name)
            print(f"- {tracks_count} треков · {con.ok('✅ уже есть в Spotify')}")
        else:
            to_create_count += 1
            print(con.accent(playlist_name))
            print(f"- {tracks_count} треков · {con.warn('🆕 СОЗДАТЬ В SPOTIFY')}")

    print("=" * 70)
    if existing_names is not None:
        if to_create_count > 0:
            print(con.warn(f"   Нужно создать в Spotify: {to_create_count} плейлист(ов)"))
        else:
            print(con.ok("   ✅ Все плейлисты из списка уже существуют в Spotify!"))
        print("=" * 70)


def _build_export_metadata(entry: Dict) -> Dict:
    mode_key = str(entry.get('mode') or '4')
    mode_cfg = DISCOGRAPHY_MODES.get(mode_key) or DISCOGRAPHY_MODES['4']
    mode_short = mode_cfg['name'].split('(')[0].strip()
    filter_mode = str(entry.get('filter_mode') or 'loose')
    batch_direction = str(entry.get('batch_direction') or 'oldest_first')
    proc_cnt = int(entry.get('processed_albums') or len(entry.get('processed_album_ids') or []))
    tot_cnt = int(entry.get('total_albums') or proc_cnt)
    return {
        'mode_key': mode_key,
        'mode_short': mode_short,
        'filter_label': _FILTER_LABELS.get(filter_mode, filter_mode),
        'direction_label': _DIRECTION_LABELS.get(batch_direction, batch_direction),
        'batch_size': proc_cnt,
        'total_albums': tot_cnt,
        'processed_in_session': proc_cnt,
    }


def export_cached_to_playlists(reader, entries: List[Dict],
                               session_start_api: int) -> None:
    """Этап 2: выгрузка треков из кэша агента в плейлисты + обновление описания."""
    print()
    print("=" * 70)
    print(con.header("📤 ЭТАП 2 — ВЫГРУЗКА В ПЛЕЙЛИСТЫ"))
    print("=" * 70)

    if not entries:
        print(con.warn("⚠️  Нет данных в кэше агента для выгрузки."))
        return

    for entry in entries:
        if (reader.api_calls - session_start_api) >= MAX_SESSION_API_CALLS:
            used = reader.api_calls - session_start_api
            print(con.api_error(f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"))
            break

        artist_name = entry.get('artist_name', 'Unknown')
        tracks = entry.get('tracks') or []
        playlist_name = f"{artist_name} — Discover Artist"

        if not tracks:
            print(f"\n{artist_name} — 0 треков в кэше, пропуск.")
            mark_agent_cache_exported(entry, 0)
            continue

        print(f"\n🎵 {con.accent(playlist_name)} ({len(tracks)} треков в кэше)")
        existing = find_existing_playlist(reader, playlist_name)
        playlist_id: Optional[str] = None

        if existing:
            playlist_id = existing['id']
            print(f"   Найден существующий плейлист: {playlist_name}")
        else:
            ans = input("   Плейлист не найден. Указать ссылку/ID или пропустить? (y/n): ").strip().lower()
            if ans in ('y', 'yes'):
                playlist_id = prompt_for_playlist_id(reader, playlist_name)
            if not playlist_id:
                print(con.muted(f"   ⏭️  Пропущено: {playlist_name}"))
                continue

        added, skipped, combined = append_tracks_to_playlist(reader, playlist_id, tracks)
        total_in_playlist = len(combined) if combined else len(tracks)
        mark_agent_cache_exported(entry, len(tracks))
        update_playlist_description(
            reader,
            playlist_id,
            _build_export_metadata(entry),
            tracks_count=total_in_playlist,
            append_stats=(added, skipped),
        )
        print(f"   {artist_name} — {len(tracks)} треков (добавлено {added}, пропущено {skipped})")


def _filter_entries_by_indices(all_entries: List[Dict], raw_artists: List,
                               selected_indices: List[int]) -> List[Dict]:
    if len(selected_indices) == len(raw_artists):
        return all_entries
    selected_ids: Set[str] = set()
    selected_names: Set[str] = set()
    for idx in selected_indices:
        aid, hname, _ = parse_artist_entry(raw_artists[idx])
        if aid:
            selected_ids.add(aid)
        if hname:
            selected_names.add(hname.lower())
        cached = load_agent_cache(aid) if aid else {}
        if cached.get('artist_name'):
            selected_names.add(str(cached['artist_name']).lower())

    filtered: List[Dict] = []
    for e in all_entries:
        eid = str(e.get('artist_id') or '')
        ename = str(e.get('artist_name') or '').lower()
        if (eid and eid in selected_ids) or (ename and ename in selected_names):
            filtered.append(e)
    return filtered


def clear_agent_cache() -> int:
    if not os.path.exists(AGENT_CACHE_DIR):
        return 0
    removed = 0
    for fname in os.listdir(AGENT_CACHE_DIR):
        if fname.endswith('.json'):
            os.remove(os.path.join(AGENT_CACHE_DIR, fname))
            removed += 1
    return removed


def main(argv: Optional[List[str]] = None):
    parser = argparse.ArgumentParser(
        description="Discover Agent — сбор в кэш, список имён и выгрузка в плейлисты"
    )
    parser.add_argument(
        '--config',
        default=DEFAULT_CONFIG_PATH,
        help=f"Путь к JSON конфигу (по умолчанию {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        '--clear-cache',
        action='store_true',
        help="Очистить кэш cache/discover_agent/*.json перед запуском",
    )
    parser.add_argument(
        '--names-only',
        action='store_true',
        help="Только вывести список названий плейлистов из кэша (Этап 1.5)",
    )
    parser.add_argument(
        '--export-only',
        action='store_true',
        help="Только выгрузить накопленный кэш в плейлисты (Этап 2)",
    )
    parser.add_argument(
        '--yes', '-y',
        action='store_true',
        help="Запустить Этап 1 сразу без интерактивного подтверждения",
    )
    args, _ = parser.parse_known_args(argv)

    print("=" * 70)
    print(con.header("🤖 DISCOVER AGENT — ПАКЕТНЫЙ DISCOVER"))
    print("=" * 70)

    if args.clear_cache:
        removed = clear_agent_cache()
        print(con.ok(f"🗑️  Очищено файлов кэша агента: {removed}"))

    if args.names_only:
        reader = SpotifyPlaylistReader(quiet=True)
        disable_auto_retry(reader)
        print_playlist_names(load_all_agent_caches(), reader=reader)
        return

    cfg = load_or_create_config(args.config)
    if not cfg:
        return

    prefetch_missing_artist_names(cfg, args.config)
    cfg = load_or_create_config(args.config) or cfg
    print_agent_preview(cfg, args.config)

    raw_artists = cfg['artists']
    selected_indices: Optional[List[int]] = None
    effective_batch_size: int = cfg['batch_size']

    run_stage_1 = not args.export_only
    run_stage_2 = args.export_only

    if not args.export_only and not args.yes:
        print(con.header("Что делаем?"))
        print("   [1] Запустить Этап 1 (добрать следующую партию в кэш)")
        print("   [2] Этап 1.5 — вывести список названий плейлистов (с проверкой Spotify)")
        print("   [3] Этап 2 — выгрузить накопленный кэш в плейлисты")
        print("   [e] Выход")
        action = input("\n👉 Выбор (Enter = 1): ").strip().lower()
        if not action:
            action = '1'
        if action in ('e', 'exit', 'quit', 'q'):
            print(con.muted("👋 Отменено"))
            return
        elif action == '2':
            reader = SpotifyPlaylistReader(quiet=True)
            disable_auto_retry(reader)
            print_playlist_names(load_all_agent_caches(), reader=reader)
            return
        elif action == '3':
            run_stage_1 = False
            run_stage_2 = True
        elif action != '1':
            print(con.error("❌ Неверный выбор."))
            return

        if raw_artists and (run_stage_1 or run_stage_2):
            while True:
                sel_input = input(
                    f"Кого грузим? (Enter = все 1-{len(raw_artists)}, "
                    f"или номера через запятую, напр. 1, 3): "
                ).strip()
                parsed = parse_artist_selection(sel_input, len(raw_artists))
                if parsed is not None:
                    selected_indices = parsed
                    break
                print(con.error(f"❌ Введите номера от 1 до {len(raw_artists)} или нажмите Enter для всех."))

        if run_stage_1 and raw_artists:
            batch_override = input(
                f"Размер партии на этот запуск (Enter = {cfg['batch_size']} из конфига): "
            ).strip()
            if batch_override:
                try:
                    val = int(batch_override)
                    if val > 0:
                        effective_batch_size = val
                    else:
                        print(con.warn(f"   ⚠️  Число должно быть > 0, оставляем {cfg['batch_size']}."))
                except ValueError:
                    print(con.warn(f"   ⚠️  Некорректное число, оставляем {cfg['batch_size']}."))

    if selected_indices is None:
        selected_indices = list(range(len(raw_artists)))

    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)
    session_start_api = reader.api_calls

    if run_stage_1:
        if not raw_artists:
            print(con.warn(f"⚠️  В {args.config} список 'artists' пуст."))
            return

        if not reader.db_connection:
            print(con.error("❌ Нет подключения к БД"))
            return

        artist_cache = ArtistCache(reader)
        db_cache = DBCache()

        mode_key = cfg['mode']
        filter_mode = cfg['filter_mode']
        batch_direction = cfg['batch_direction']

        total_selected = len(selected_indices)
        total_added = 0

        for step_num, idx in enumerate(selected_indices, 1):
            raw_entry = raw_artists[idx]
            used = reader.api_calls - session_start_api
            if used >= MAX_SESSION_API_CALLS:
                print()
                print(con.api_error(f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"))
                break

            artist_id, hint_name, target_part = parse_artist_entry(raw_entry)
            cached = load_agent_cache(artist_id) if artist_id else {}
            info_name = _load_artist_info_cache_name(artist_id) if artist_id else None
            label = cached.get('artist_name') or hint_name or info_name or truncate(target_part, 55)

            print(f"\n[{step_num}/{total_selected}] (#{idx + 1}) Обработка: {label}")
            spinner = Spinner("Сбор...")
            spinner.start()
            status, added = _process_single_artist(
                reader,
                artist_cache,
                db_cache,
                raw_entry,
                idx,
                args.config,
                mode_key,
                filter_mode,
                batch_direction,
                effective_batch_size,
                session_start_api,
            )
            spinner.stop()
            total_added += added

            if status == 'stop_api':
                used = reader.api_calls - session_start_api
                print()
                print(con.api_error(f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"))
                break
            if status == 'fatal_stop':
                break

        used_total = reader.api_calls - session_start_api
        print()
        print("=" * 70)
        print(con.success_banner(" ✅ ЭТАП 1 ЗАВЕРШЁН "))
        print("=" * 70)
        print(f"   Новых треков добавлено: {con.highlight(str(total_added))}")
        print(f"   Кэш агента:            {AGENT_CACHE_DIR}/")
        print(f"   API-запросов сессии:    {con.api_counter(f' {used_total}/{MAX_SESSION_API_CALLS} ')}")
        print("=" * 70)

    all_entries = load_all_agent_caches()
    entries = _filter_entries_by_indices(all_entries, raw_artists, selected_indices)

    if run_stage_1:
        print_playlist_names(entries, reader=reader)

    if run_stage_2:
        export_cached_to_playlists(reader, entries, session_start_api)
    elif entries:
        ans = input("\nВыгрузить накопленные треки в плейлисты сейчас? (y/n): ").strip().lower()
        if ans in ('y', 'yes'):
            export_cached_to_playlists(reader, entries, session_start_api)


if __name__ == "__main__":
    main()