#!/usr/bin/env python3
"""
Кэш Spotify-данных для discover_artist / classical_discover.

Структура:
  cache/artist_info/{artist_id}.json                     — инфо (TTL 30 дней)
  cache/artist_albums/{artist_id}_{groups_key}.json      — альбомы (TTL 30 дней)
  cache/artist_albums/{artist_id}_{groups_key}.partial.json — частичный кэш
  cache/album_tracks/{album_id}.json                     — треки (без TTL)

v3.3 (Вариант B):
- Постраничное кэширование: get_artist_albums сохраняет partial.json
  после каждой страницы через callback on_page из artist_utils.
- При прерывании (Ctrl+C, 429) partial.json остаётся.
- При следующем запуске (в течение 24 часов) — продолжение с offset,
  а не с 0.
- После успешной загрузки — partial.json удаляется, пишется полный кэш.
"""
import os
import json
import hashlib
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple

from utils.artist_utils import (
    get_artist,
    get_artist_albums,
    get_album_tracks,
)


CACHE_DIR = 'cache'
ARTIST_INFO_DIR = f'{CACHE_DIR}/artist_info'
ARTIST_ALBUMS_DIR = f'{CACHE_DIR}/artist_albums'
ALBUM_TRACKS_DIR = f'{CACHE_DIR}/album_tracks'

DEFAULT_TTL_DAYS = 30
PARTIAL_TTL_HOURS = 24          # partial старше 24 часов — игнорировать


def _groups_key(include_groups: str) -> str:
    safe = ''.join(c if c.isalnum() or c == ',' else '_' for c in include_groups)
    safe = safe.replace(',', '_')
    if len(safe) > 60:
        safe = hashlib.md5(include_groups.encode()).hexdigest()[:16]
    return safe


class ArtistCache:
    def __init__(self, reader):
        self.reader = reader
        for d in (ARTIST_INFO_DIR, ARTIST_ALBUMS_DIR, ALBUM_TRACKS_DIR):
            os.makedirs(d, exist_ok=True)

    def _load_json(self, path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def _save_json(self, path, data):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _is_fresh(self, fetched_at_str, ttl_days):
        try:
            fetched_at = datetime.fromisoformat(fetched_at_str)
            return datetime.now() - fetched_at < timedelta(days=ttl_days)
        except (ValueError, TypeError):
            return False

    # ========== PARTIAL (постраничный кэш) ==========

    def _partial_path(self, artist_id: str, groups_key: str) -> str:
        return f"{ARTIST_ALBUMS_DIR}/{artist_id}_{groups_key}.partial.json"

    def _load_partial(self, artist_id: str, groups_key: str,
                      expected_groups: str) -> Optional[Dict]:
        """Загрузить partial, если свежий и совпадает include_groups."""
        path = self._partial_path(artist_id, groups_key)
        data = self._load_json(path)
        if not data:
            return None
        if data.get('include_groups') != expected_groups:
            return None
        started_at = data.get('started_at', '')
        try:
            started = datetime.fromisoformat(started_at)
            if datetime.now() - started > timedelta(hours=PARTIAL_TTL_HOURS):
                return None
        except (ValueError, TypeError):
            return None
        return data

    def _save_partial(self, artist_id: str, groups_key: str,
                      include_groups: str, offset: int,
                      albums: List[Dict], started_at: str):
        path = self._partial_path(artist_id, groups_key)
        self._save_json(path, {
            'artist_id': artist_id,
            'include_groups': include_groups,
            'offset': offset,
            'albums': albums,
            'started_at': started_at,
            'updated_at': datetime.now().isoformat(),
        })

    def _delete_partial(self, artist_id: str, groups_key: str):
        path = self._partial_path(artist_id, groups_key)
        if os.path.exists(path):
            os.remove(path)

    # ========== PUBLIC ==========

    def get_artist_info(self, artist_id: str,
                        ttl_days: int = DEFAULT_TTL_DAYS,
                        force_refresh: bool = False) -> Tuple[Optional[Dict], bool]:
        path = f"{ARTIST_INFO_DIR}/{artist_id}.json"
        if not force_refresh:
            cached = self._load_json(path)
            if cached and self._is_fresh(cached.get('fetched_at'), ttl_days):
                cached_albums = cached.get('albums') or []
                if cached_albums:
                    return cached_albums, True
                # пустой кэш — игнорируем, идём в API заново
                print("⚠️  В кэше пустой список альбомов — перезагружаем с API.")

        print(f"🌐 Загрузка инфо об артисте...")
        artist = get_artist(self.reader, artist_id)
        if not artist:
            return None, False

        self._save_json(path, {
            'artist_id': artist_id,
            'data': artist,
            'fetched_at': datetime.now().isoformat()
        })
        return artist, False

    def get_artist_albums(self, artist_id: str,
                          include_groups: str,
                          ttl_days: int = DEFAULT_TTL_DAYS,
                          force_refresh: bool = False) -> Tuple[List[Dict], bool]:
        """
        Кэш альбомов РАЗДЕЛЬНЫЙ по include_groups.
        Постраничное кэширование: partial.json сохраняется после каждой страницы.
        """
        groups_key = _groups_key(include_groups)
        path = f"{ARTIST_ALBUMS_DIR}/{artist_id}_{groups_key}.json"

        if not force_refresh:
            cached = self._load_json(path)
            if cached and self._is_fresh(cached.get('fetched_at'), ttl_days):
                return cached['albums'], True

        # Проверка partial
        partial = self._load_partial(artist_id, groups_key, include_groups)
        if partial:
            start_offset = partial.get('offset', 0)
            initial_albums = partial.get('albums', [])
            started_at = partial.get('started_at') or datetime.now().isoformat()
            print(f"📦 Продолжаем загрузку с {start_offset} альбомов (partial)...")
        else:
            start_offset = 0
            initial_albums = []
            started_at = datetime.now().isoformat()

        def on_page(offset, albums_so_far):
            self._save_partial(
                artist_id, groups_key, include_groups,
                offset, albums_so_far, started_at,
            )

        print(f"🌐 Загрузка списка альбомов (include_groups='{include_groups}')...")
        albums = get_artist_albums(
            self.reader,
            artist_id,
            include_groups=include_groups,
            verbose=True,
            start_offset=start_offset,
            initial_albums=initial_albums,
            on_page=on_page,
        )
        if albums is None:
            return [], False

        # Не кэшировать пустой результат: скорее всего ошибка API,
        # а не «у артиста 0 альбомов». Иначе закэшируем баг на 30 дней.
        if not albums:
            print("⚠️  Пустой список альбомов — не кэшируем (возможна ошибка API).")
            return [], False

        # Успех — удаляем partial, сохраняем полный кэш
        self._delete_partial(artist_id, groups_key)
        self._save_json(path, {
            'artist_id': artist_id,
            'include_groups': include_groups,
            'albums': albums,
            'fetched_at': datetime.now().isoformat()
        })
        return albums, False

    def get_album_tracks(self, album_id: str) -> Tuple[List[Dict], bool]:
        path = f"{ALBUM_TRACKS_DIR}/{album_id}.json"
        cached = self._load_json(path)
        if cached:
            return cached['tracks'], True

        tracks = get_album_tracks(self.reader, album_id)
        if tracks is None:
            return [], False

        self._save_json(path, {
            'album_id': album_id,
            'tracks': tracks,
            'fetched_at': datetime.now().isoformat()
        })
        return tracks, False

    def invalidate_artist(self, artist_id: str):
        """
        Сбрасывает ВСЕ кэши для артиста:
        - artist_info
        - все artist_albums (все группы) + все partial
        - album_tracks — НЕ трогаем (они глобальные).
        """
        info_path = f"{ARTIST_INFO_DIR}/{artist_id}.json"
        if os.path.exists(info_path):
            os.remove(info_path)

        for fname in os.listdir(ARTIST_ALBUMS_DIR):
            if fname.startswith(f"{artist_id}_") and (
                fname.endswith('.json') or fname.endswith('.partial.json')
            ):
                os.remove(os.path.join(ARTIST_ALBUMS_DIR, fname))