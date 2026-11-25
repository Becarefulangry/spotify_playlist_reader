#!/usr/bin/env python3
"""
Утилиты для работы с артистами через Spotify API.

Ключевые решения:
- Пауза 2 сек между запросами (адаптивная: растёт при 429, снижается при успехе).
- Auto-retry urllib3 ОТКЛЮЧЁН — чтобы не «зависать» на 24 часа при 429.
- 429/403(геоблок) преобразуются в RateLimitError / GeoBlockError.
- Retry на временные сетевые сбои (3 попытки × 3 сек → TransientNetworkError).

v3.3 (Вариант B):
- ALBUMS_MAX_LIMIT = 10 (artist_albums: реальный max для этого приложения —
  документация врёт про 50; 20 и 50 возвращают 400 Invalid limit).- Адаптивная пауза: _pause_current, _on_429(), _on_success().
  При 429 — пауза ×2 (до 30 сек). При 5 успехов подряд — возврат к базовой.
- get_artist_albums(..., start_offset, initial_albums, on_page) — для
  постраничного кэширования: ArtistCache передаёт on_page, который сохраняет
  partial.json после каждой страницы.
- format_rate_limit_message(retry_after, context) — понятное сообщение
  для длинных 429 (> 1 часа).
"""
import re
import time
from typing import List, Dict, Optional, Set, Callable


# ========== НАСТРОЙКИ ==========
REQUEST_PAUSE = 2.0             # Базовая пауза
PAUSE_BACKOFF = 2.0             # Множитель при 429
PAUSE_MAX = 30.0                # Максимум паузы при 429
PAUSE_RECOVERY_AFTER = 5        # После N успехов подряд — вернуть базовую

SEARCH_MAX_LIMIT = 10
ALBUMS_MAX_LIMIT = 10           # artist_albums: реальный max 20 (не 50 — Spotify возвращает 400)
ALBUM_TRACKS_MAX_LIMIT = 20

NETWORK_RETRY_ATTEMPTS = 3
NETWORK_RETRY_PAUSE = 3.0
# ==============================


# ========== ИСКЛЮЧЕНИЯ ==========

class RateLimitError(Exception):
    """Rate limit Spotify (429)."""
    def __init__(self, retry_after: int, message: str = ''):
        self.retry_after = retry_after
        super().__init__(message or f"Rate limit, retry after {retry_after}s")


class GeoBlockError(Exception):
    """Spotify недоступен в текущей стране."""
    pass


class TransientNetworkError(Exception):
    """Временный сетевой сбой, все retry-попытки исчерпаны."""
    pass


# ========== АДАПТИВНАЯ ПАУЗА ==========

_pause_current = REQUEST_PAUSE
_consecutive_ok = 0


def _pause():
    time.sleep(_pause_current)


def _on_429():
    """429 получен — увеличить паузу (с потолком PAUSE_MAX)."""
    global _pause_current, _consecutive_ok
    _consecutive_ok = 0
    _pause_current = min(_pause_current * PAUSE_BACKOFF, PAUSE_MAX)


def _on_success():
    """Успешный запрос — после PAUSE_RECOVERY_AFTER подряд вернуть базовую паузу."""
    global _pause_current, _consecutive_ok
    _consecutive_ok += 1
    if _consecutive_ok >= PAUSE_RECOVERY_AFTER and _pause_current > REQUEST_PAUSE:
        _pause_current = REQUEST_PAUSE
        _consecutive_ok = 0


def reset_pause():
    """Сбросить адаптивную паузу (для тестов)."""
    global _pause_current, _consecutive_ok
    _pause_current = REQUEST_PAUSE
    _consecutive_ok = 0


# ========== AUTO-RETRY ==========

def disable_auto_retry(reader):
    """Отключает auto-retry urllib3 (иначе при 429 с Retry-After=86400 — 24 часа сна)."""
    try:
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        adapter = HTTPAdapter(max_retries=Retry(
            total=0, connect=0, read=0, redirect=0, status=0,
            backoff_factor=0,
        ))
        reader.sp._session.mount('https://', adapter)
        reader.sp._session.mount('http://', adapter)
    except Exception as e:
        print(f"⚠️ Не удалось отключить auto-retry: {e}")


def to_api_exception(e):
    """
    Преобразует SpotifyException в RateLimitError / GeoBlockError
    или возвращает None для прочих ошибок.
    """
    import spotipy
    if isinstance(e, spotipy.exceptions.SpotifyException):
        if e.http_status == 429:
            retry_after = 60
            if hasattr(e, 'headers') and e.headers:
                try:
                    retry_after = int(e.headers.get('Retry-After', 60))
                except (ValueError, TypeError):
                    pass
            return RateLimitError(retry_after)

        if e.http_status == 403:
            msg = str(e)
            if 'unavailable in this country' in msg.lower():
                return GeoBlockError(msg)

    return None


def format_rate_limit_message(retry_after: int, context: str = '') -> str:
    """
    Человеческое сообщение для RateLimitError.
    Если retry_after > 1 часа — объясняем, что это «наказание» Spotify,
    и что делать. Иначе — короткое.
    """
    ctx = f" {context}" if context else ""
    if retry_after >= 3600:
        hours = retry_after / 3600
        return (
            f"🛑 Spotify притормозил{ctx} на {hours:.1f} часа (retry after {retry_after} сек).\n"
            f"   Это «наказание» за слишком частые запросы к artist_albums.\n"
            f"   Что делать:\n"
            f"   • Сегодня artist_albums больше не дёргать\n"
            f"   • Завтра запустить снова — кэш продолжит с последней страницы (partial)\n"
            f"   • ALBUMS_MAX_LIMIT=10 применён — пауза адаптивная, partial сохраняется"        )
    minutes = max(1, retry_after // 60)
    return f"🛑 Rate limit{ctx}: подождать ~{minutes} мин (retry after {retry_after} сек)."


# ========== RETRY НА ВРЕМЕННЫЕ СЕТЕВЫЕ СБОИ ==========

def _is_transient_error(e) -> bool:
    """True, если ошибка похожа на временный сетевой сбой."""
    try:
        from http.client import RemoteDisconnected
        if isinstance(e, RemoteDisconnected):
            return True
    except ImportError:
        pass

    try:
        from requests.exceptions import (
            ConnectionError as ReqConnectionError,
            Timeout as ReqTimeout,
            ChunkedEncodingError,
        )
        if isinstance(e, (ReqConnectionError, ReqTimeout, ChunkedEncodingError)):
            return True
    except ImportError:
        pass

    try:
        from urllib3.exceptions import (
            ProtocolError, NewConnectionError,
            ConnectTimeoutError, ReadTimeoutError,
        )
        if isinstance(e, (ProtocolError, NewConnectionError,
                          ConnectTimeoutError, ReadTimeoutError)):
            return True
    except ImportError:
        pass

    if isinstance(e, (ConnectionError, TimeoutError, BrokenPipeError)):
        return True

    return False


def _call_with_retry(func, *args, **kwargs):
    """
    Вызывает func(*args, **kwargs) с retry на временные сетевые сбои.
    При 429 — увеличивает адаптивную паузу и пробрасывает RateLimitError.
    При успехе — сигнализирует _on_success().
    """
    last_exc = None
    for attempt in range(1, NETWORK_RETRY_ATTEMPTS + 1):
        try:
            result = func(*args, **kwargs)
            _on_success()
            return result
        except Exception as e:
            converted = to_api_exception(e)
            if converted is not None:
                if isinstance(converted, RateLimitError):
                    _on_429()
                raise converted
            if not _is_transient_error(e):
                raise
            last_exc = e
            if attempt < NETWORK_RETRY_ATTEMPTS:
                time.sleep(NETWORK_RETRY_PAUSE)

    raise TransientNetworkError(
        f"Сеть недоступна после {NETWORK_RETRY_ATTEMPTS} попыток: {last_exc}"
    )


# ========== УТИЛИТЫ ==========

def parse_artist_url(text: str) -> Optional[str]:
    for pattern in (
        r'open\.spotify\.com/artist/([a-zA-Z0-9]+)',
        r'spotify:artist:([a-zA-Z0-9]+)',
    ):
        m = re.search(pattern, text)
        if m:
            return m.group(1)
    return None


def search_artist_by_name(reader, name: str,
                          limit: int = SEARCH_MAX_LIMIT) -> List[Dict]:
    query = name.strip()
    if not query:
        return []

    limit = min(limit, SEARCH_MAX_LIMIT)
    _pause()

    try:
        results = _call_with_retry(
            reader.sp.search, q=query, type='artist', limit=limit,
        )
        reader.api_calls += 1
    except (RateLimitError, GeoBlockError, TransientNetworkError):
        raise
    except Exception as e:
        print(f"⚠️ Ошибка поиска артиста: {e}")
        return []

    items = results.get('artists', {}).get('items', [])
    target = query.lower().strip()
    return [a for a in items if (a.get('name') or '').lower().strip() == target]


def get_artist(reader, artist_id: str) -> Optional[Dict]:
    _pause()
    try:
        artist = _call_with_retry(reader.sp.artist, artist_id)
        reader.api_calls += 1
        return artist
    except (RateLimitError, GeoBlockError, TransientNetworkError):
        raise
    except Exception as e:
        print(f"⚠️ Ошибка получения артиста: {e}")
        return None


def get_artist_albums(reader, artist_id: str,
                      include_groups: str = 'album,single,compilation,appears_on',
                      include_types: Optional[Set[str]] = None,
                      verbose: bool = True,
                      start_offset: int = 0,
                      initial_albums: Optional[List[Dict]] = None,
                      on_page: Optional[Callable[[int, List[Dict]], None]] = None) -> List[Dict]:
    """
    Загружает альбомы артиста с пагинацией.

    start_offset / initial_albums — продолжение после прерывания
    (передаются из ArtistCache при наличии partial.json).

    on_page(offset, all_albums_so_far) вызывается после каждой успешной
    страницы — для постраничного кэширования.
    """
    albums = list(initial_albums or [])
    offset = start_offset
    limit = ALBUMS_MAX_LIMIT

    while True:
        _pause()
        try:
            results = _call_with_retry(
                reader.sp.artist_albums,
                artist_id,
                include_groups=include_groups,
                limit=limit,
                offset=offset,
            )
            reader.api_calls += 1
        except (RateLimitError, GeoBlockError, TransientNetworkError):
            # Partial уже сохранён после предыдущей страницы — пробрасываем
            raise
        except Exception as e:
            print(f"\n⚠️ Ошибка загрузки альбомов: {e}")
            break

        items = results.get('items', [])
        if not items:
            break

        albums.extend(items)
        offset += limit

        # Callback после каждой успешной страницы — partial сохраняется
        if on_page is not None:
            on_page(offset, albums)

        if verbose:
            print(f"\r   Получено альбомов: {len(albums)}...", end='', flush=True)

        if results.get('next') is None:
            break

    if verbose:
        print(f"\r   Всего альбомов: {len(albums)}             ")

    if include_types:
        albums = [a for a in albums if a.get('album_type') in include_types]

    seen = set()
    unique = []
    for a in albums:
        aid = a.get('id')
        if aid and aid not in seen:
            seen.add(aid)
            unique.append(a)

    return unique


def get_album_tracks(reader, album_id: str) -> List[Dict]:
    tracks = []
    offset = 0
    limit = ALBUM_TRACKS_MAX_LIMIT

    while True:
        _pause()
        try:
            results = _call_with_retry(
                reader.sp.album_tracks,
                album_id, limit=limit, offset=offset,
            )
            reader.api_calls += 1
        except (RateLimitError, GeoBlockError, TransientNetworkError):
            raise
        except Exception as e:
            print(f"⚠️ Ошибка загрузки треков альбома {album_id}: {e}")
            break

        items = results.get('items', [])
        if not items:
            break

        tracks.extend(items)

        if results.get('next') is None:
            break

        offset += limit

    return tracks


def extract_track_info(track: Dict, album: Dict) -> Optional[Dict]:
    if not track or not track.get('id'):
        return None

    artists = [a.get('name', '') for a in track.get('artists', []) if a]

    return {
        'name': track.get('name', ''),
        'artists': artists,
        'album': album.get('name', ''),
        'album_id': album.get('id', ''),
        'album_type': album.get('album_type', ''),
        'release_date': album.get('release_date', ''),
        'track_id': track.get('id', ''),
        'duration_ms': track.get('duration_ms', 0),
        'track_number': track.get('track_number', 0),
        'disc_number': track.get('disc_number', 0),
        'explicit': track.get('explicit', False),
        'is_local': track.get('is_local', False),
    }