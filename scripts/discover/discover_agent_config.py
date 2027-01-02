#!/usr/bin/env python3
"""Конфигурация, парсинг и кэширование для Discover Agent."""
import json
import os
import re
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

from utils import console as con
from utils.artist_utils import parse_artist_url
from scripts.discover.discover_config import DISCOGRAPHY_MODES, truncate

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

_MD_ENTRY_RE = re.compile(r'^\[([^\]]*)\]\(([^)]+)\)$')
_BARE_ID_RE = re.compile(r'^[A-Za-z0-9]{22}$')
_RANGE_TOKEN_RE = re.compile(r'^(\d+)\s*(?:-|–|—|\.\.)\s*(\d+)$')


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
    """Разбирает элемент списка artists в data/artists_to_discover.json."""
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
    """Загружает data/artists_to_discover.json или создаёт шаблон."""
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


def update_config_artist_label(config_path: str, index: int,
                               artist_name: str, target_or_id: str) -> None:
    """Обновляет запись в data/artists_to_discover.json на '[Artist Name](url)'."""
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


def load_artist_info_cache_name(artist_id: str) -> Optional[str]:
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


def clear_agent_cache() -> int:
    if not os.path.exists(AGENT_CACHE_DIR):
        return 0
    removed = 0
    for fname in os.listdir(AGENT_CACHE_DIR):
        if fname.endswith('.json'):
            os.remove(os.path.join(AGENT_CACHE_DIR, fname))
            removed += 1
    return removed


def parse_artist_selection(selection_str: str, total_count: int) -> Optional[List[int]]:
    """
    Разбирает ввод пользователя для выбора артистов:
      - пустая строка / 'all' / '*' / 'все' -> все индексы [0..total_count-1]
      - номера и интервалы через запятую, точку с запятой или пробел:
        '1, 3', '24-48', '24..48', '1, 5-8, 24-48'
    """
    cleaned = selection_str.strip().lower()
    if not cleaned or cleaned in ('all', '*', 'все'):
        return list(range(total_count))

    raw_parts = re.split(r'[,;]+', cleaned)
    tokens: List[str] = []
    for part in raw_parts:
        p = part.strip()
        if not p:
            continue
        p = re.sub(r'\s*(-|–|—|\.\.)\s*', r'\1', p)
        tokens.extend([t for t in re.split(r'\s+', p) if t])

    if not tokens:
        return list(range(total_count))

    chosen: List[int] = []
    seen: Set[int] = set()
    for tok in tokens:
        range_match = _RANGE_TOKEN_RE.match(tok)
        if range_match:
            start_num = int(range_match.group(1))
            end_num = int(range_match.group(2))
            if start_num < 1 or end_num > total_count or start_num > end_num:
                return None
            for num in range(start_num, end_num + 1):
                idx = num - 1
                if idx not in seen:
                    seen.add(idx)
                    chosen.append(idx)
            continue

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


def filter_entries_by_indices(all_entries: List[Dict], raw_artists: List,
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


def build_export_metadata(entry: Dict) -> Dict:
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


def format_label_fallback(raw_entry, cached: Dict, info_name: Optional[str]) -> str:
    _, hint_name, target_part = parse_artist_entry(raw_entry)
    return cached.get('artist_name') or hint_name or info_name or truncate(target_part, 55)
