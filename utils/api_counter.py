"""
Счётчик обращений к внешним API за сутки.
Хранит данные в cache/api_usage.json.
DAILY_SOFT_LIMIT — только для визуального предупреждения, счётчик не ограничен.
"""
import json
import os
from datetime import date
from threading import Lock

_CACHE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'cache'
)
_FILE = os.path.join(_CACHE_DIR, 'api_usage.json')

DAILY_SOFT_LIMIT = 500  # мягкий порог; счётчик может быть больше
_lock = Lock()


def _today() -> str:
    return date.today().isoformat()


def _empty() -> dict:
    return {"date": _today(), "spotify": 0, "lastfm": 0}


def _load() -> dict:
    if not os.path.exists(_FILE):
        return _empty()
    try:
        with open(_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if data.get("date") != _today():
            return _empty()
        data.setdefault("spotify", 0)
        data.setdefault("lastfm", 0)
        return data
    except Exception:
        return _empty()


def _save(data: dict) -> None:
    os.makedirs(_CACHE_DIR, exist_ok=True)
    tmp = _FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(tmp, _FILE)


def increment(source: str = 'spotify') -> None:
    """source: 'spotify' | 'lastfm'. При смене даты — автосброс."""
    if source not in ('spotify', 'lastfm'):
        source = 'spotify'
    with _lock:
        data = _load()
        data[source] = data.get(source, 0) + 1
        _save(data)


def get_today() -> dict:
    with _lock:
        data = _load()
    total = data.get('spotify', 0) + data.get('lastfm', 0)
    return {
        'date':   data['date'],
        'spotify': data.get('spotify', 0),
        'lastfm':  data.get('lastfm', 0),
        'total':   total,
        'limit':   DAILY_SOFT_LIMIT,
        'ratio':   (total / DAILY_SOFT_LIMIT) if DAILY_SOFT_LIMIT else 0,
    }


def on_spotify_response(response, *args, **kwargs):
    """Хук для requests.Session.hooks['response'] — вручную не вызывать."""
    try:
        increment('spotify')
    except Exception:
        pass
    return response