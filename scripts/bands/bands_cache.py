#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_cache.py — кэш album_lookup.json и artist_albums_cache.json для bands_reminder.

Вынесено из bands_reminder.py v2.1.1 при рефакторинге (сессия 16, шаг 3).
Логика album_lookup НЕ менялась — только дополнено кэшированием каталога
artist_albums (v1.1) для снижения нагрузки на /v1/search.

Зависимости:
  - stdlib: json, datetime
  - utils.console_colors: cc (warn/error в load/clear)
  - bands_config: ALBUM_LOOKUP_JSON, CACHE_DIR, CACHE_VERSION,
    CACHE_TTL_DAYS, normalize

Экспортирует:
  - load_cache(no_cache=False)                  -> dict | None
  - save_cache(cache)                            -> None (атомарная запись)
  - clear_cache_file()                           -> None
  - make_cache_key(artist, album)                -> str
  - cache_lookup(cache, a, al)                   -> entry | None (просроченные удаляет)
  - cache_store_skip(...)                        -> None
  - cache_store_no_match(cache, a, al)           -> None
  - cache_store_match(...)                       -> None
  - load_artist_albums_cache(no_cache=False)     -> dict | None
  - save_artist_albums_cache(cache)              -> None (атомарная запись)
  - clear_artist_albums_cache()                  -> None
  - get_cached_artist_albums(cache, artist_id)   -> list[dict] | None
  - store_artist_albums_cache(cache, artist_id, albums) -> None

Приватные:
  - _now_iso()
  - _empty_cache()
  - _empty_artist_albums_cache()
  - cache_is_expired(entry, ttl_days=CACHE_TTL_DAYS)
"""

import json
from datetime import datetime

from utils import console_colors as cc

from .bands_config import (
    ALBUM_LOOKUP_JSON, CACHE_DIR, CACHE_VERSION, CACHE_TTL_DAYS,
    normalize,
)

ARTIST_ALBUMS_CACHE_JSON = CACHE_DIR / 'artist_albums_cache.json'
ARTIST_ALBUMS_CACHE_TTL_DAYS = 14


def _now_iso():
    return datetime.now().isoformat(timespec='seconds')


def _empty_cache():
    return {
        'version': CACHE_VERSION,
        'updated_at': _now_iso(),
        'albums': {},
    }


def _empty_artist_albums_cache():
    return {
        'version': CACHE_VERSION,
        'updated_at': _now_iso(),
        'artists': {},
    }


def load_cache(no_cache=False):
    """Возвращает dict кэша или None (если --no-cache)."""
    if no_cache:
        return None
    if not ALBUM_LOOKUP_JSON.exists():
        return _empty_cache()
    try:
        with open(ALBUM_LOOKUP_JSON, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(cc.c_warn(f"⚠️  Кэш повреждён ({e}) — создаю новый"))
        return _empty_cache()
    if data.get('version') != CACHE_VERSION:
        print(cc.c_warn(
            f"⚠️  Версия кэша {data.get('version')} != {CACHE_VERSION} — сброс"
        ))
        return _empty_cache()
    data.setdefault('albums', {})
    return data


def save_cache(cache):
    """Атомарная запись кэша (tmp + replace)."""
    if cache is None:
        return
    cache['updated_at'] = _now_iso()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = ALBUM_LOOKUP_JSON.with_suffix('.json.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    tmp.replace(ALBUM_LOOKUP_JSON)


def clear_cache_file():
    if ALBUM_LOOKUP_JSON.exists():
        try:
            ALBUM_LOOKUP_JSON.unlink()
            print(f"🧹 Кэш очищен: {ALBUM_LOOKUP_JSON}")
        except OSError as e:
            print(cc.c_error(f"❌ Не удалось удалить кэш: {e}"))
    else:
        print(f"ℹ️  Кэш уже пуст: {ALBUM_LOOKUP_JSON}")


def make_cache_key(artist_name, album_name):
    return f"{normalize(artist_name)}||{normalize(album_name)}"


def cache_is_expired(entry, ttl_days=CACHE_TTL_DAYS):
    checked = entry.get('checked_at')
    if not checked:
        return True
    try:
        dt = datetime.fromisoformat(checked)
    except ValueError:
        return True
    return (datetime.now() - dt).days > ttl_days


def cache_lookup(cache, artist_name, album_name):
    """Возвращает entry или None. Просроченные — удаляет."""
    if cache is None:
        return None
    key = make_cache_key(artist_name, album_name)
    entry = cache['albums'].get(key)
    if not entry:
        return None
    if cache_is_expired(entry):
        del cache['albums'][key]
        return None
    return entry


def cache_store_skip(cache, artist_name, album_name, sp_album, reason, track_count,
                     deluxe_fallback=False):
    if cache is None:
        return
    key = make_cache_key(artist_name, album_name)
    cache['albums'][key] = {
        'spotify_album_id': sp_album.get('id'),
        'spotify_album_name': sp_album.get('name'),
        'album_type': sp_album.get('album_type'),
        'total_tracks': track_count or sp_album.get('total_tracks'),
        'skip_reason': reason,
        'deluxe_fallback': deluxe_fallback,
        'checked_at': _now_iso(),
    }


def cache_store_no_match(cache, artist_name, album_name):
    if cache is None:
        return
    key = make_cache_key(artist_name, album_name)
    cache['albums'][key] = {
        'spotify_album_id': None,
        'spotify_album_name': None,
        'album_type': None,
        'total_tracks': None,
        'skip_reason': 'no_spotify_match',
        'deluxe_fallback': False,
        'checked_at': _now_iso(),
    }


def cache_store_match(cache, artist_name, album_name, sp_album, deluxe_fallback=False):
    if cache is None:
        return
    key = make_cache_key(artist_name, album_name)
    cache['albums'][key] = {
        'spotify_album_id': sp_album.get('id'),
        'spotify_album_name': sp_album.get('name'),
        'album_type': sp_album.get('album_type'),
        'total_tracks': sp_album.get('total_tracks'),
        'skip_reason': None,
        'deluxe_fallback': deluxe_fallback,
        'checked_at': _now_iso(),
    }


# ---------- кэш каталога artist_albums ----------

def load_artist_albums_cache(no_cache=False):
    """Возвращает dict кэша каталога артистов или None (если --no-cache)."""
    if no_cache:
        return None
    if not ARTIST_ALBUMS_CACHE_JSON.exists():
        return _empty_artist_albums_cache()
    try:
        with open(ARTIST_ALBUMS_CACHE_JSON, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(cc.c_warn(f"⚠️  Кэш artist_albums повреждён ({e}) — создаю новый"))
        return _empty_artist_albums_cache()
    if data.get('version') != CACHE_VERSION:
        return _empty_artist_albums_cache()
    data.setdefault('artists', {})
    return data


def save_artist_albums_cache(cache):
    """Атомарная запись кэша каталога артистов."""
    if cache is None:
        return
    cache['updated_at'] = _now_iso()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = ARTIST_ALBUMS_CACHE_JSON.with_suffix('.json.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    tmp.replace(ARTIST_ALBUMS_CACHE_JSON)


def clear_artist_albums_cache():
    if ARTIST_ALBUMS_CACHE_JSON.exists():
        try:
            ARTIST_ALBUMS_CACHE_JSON.unlink()
            print(f"🧹 Кэш artist_albums очищен: {ARTIST_ALBUMS_CACHE_JSON}")
        except OSError as e:
            print(cc.c_error(f"❌ Не удалось удалить кэш artist_albums: {e}"))


def get_cached_artist_albums(cache, artist_id):
    """Возвращает список альбомов артиста из кэша или None при промахе/TTL."""
    if cache is None or not artist_id:
        return None
    entry = cache.get('artists', {}).get(artist_id)
    if not entry:
        return None
    if cache_is_expired(entry, ttl_days=ARTIST_ALBUMS_CACHE_TTL_DAYS):
        del cache['artists'][artist_id]
        return None
    albums = entry.get('albums')
    return albums if isinstance(albums, list) else None


def store_artist_albums_cache(cache, artist_id, albums):
    """Сохраняет компактный список альбомов артиста в кэш."""
    if cache is None or not artist_id:
        return
    compact = []
    for a in (albums or []):
        if not isinstance(a, dict) or not a.get('id'):
            continue
        compact.append({
            'id': a.get('id'),
            'name': a.get('name') or '',
            'album_type': a.get('album_type') or 'album',
            'album_group': a.get('album_group') or a.get('album_type') or 'album',
            'release_date': a.get('release_date'),
            'total_tracks': a.get('total_tracks') or 0,
            'artists': [
                {'name': ar.get('name')}
                for ar in (a.get('artists') or [])
                if isinstance(ar, dict)
            ],
        })
    cache.setdefault('artists', {})[artist_id] = {
        'checked_at': _now_iso(),
        'albums': compact,
    }
