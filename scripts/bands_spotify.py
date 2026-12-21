#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_spotify.py — Spotify-обёртки и счётчик API для bands_reminder.

v2.4.0:
  - get_playlist_track_uris: получение всех URI плейлиста с пагинацией
    (для режима «Дополнить» с дедупликацией).
  - update_playlist_description: компактное описание одной строкой
    через " · " (≤ 300 символов) с условиями отбора и режимом заливки.

v2.3.0 (сессия 19): поддержка include_singles в find_album_on_spotify.
  Preference при include_singles=True:
    1) обычный album без deluxe
    2) compilation без deluxe
    3) single без deluxe  ← НОВЫЙ уровень (только при флаге)
    4) любой non_deluxe (страховка)
    5) deluxe fallback
  При include_singles=False поведение 1:1 с v2.2.1.
"""

import re
import time
from datetime import datetime

from utils.artist_utils import get_album_tracks
from utils import console_colors as cc

from bands_config import (
    RETRY_MAX_ATTEMPTS, RETRY_MAX_WAIT, RETRY_FALLBACK,
    DESCRIPTION_MAX_LEN,
    album_matches, _DELUXE_HINT,
)

try:
    from utils.api_counter import get_today as _get_api_today
except ImportError:
    _get_api_today = None

RETRY_FAST_FAIL_THRESHOLD = 300

_session_api_calls = 0


def _api_tick(n=1):
    global _session_api_calls
    _session_api_calls += n
    return _session_api_calls


def _reset_api_counter():
    global _session_api_calls
    _session_api_calls = 0


def get_session_api_calls():
    return _session_api_calls


def _format_api_line(prefix="   "):
    parts = [f"📊 API: {_session_api_calls} (сессия)"]
    if _get_api_today is not None:
        try:
            s = _get_api_today()
            pct = int(s['total'] / s['limit'] * 100) if s['limit'] else 0
            parts.append(f"| {s['total']}/{s['limit']} ({pct}%)")
        except Exception:
            pass
    return cc.c_api(prefix + " ".join(parts))


def _extract_retry_after(e):
    headers = getattr(e, 'headers', None)
    if headers:
        ra = headers.get('Retry-After') or headers.get('retry-after')
        if ra:
            try:
                return int(ra)
            except (ValueError, TypeError):
                pass
    m = re.search(r'[Rr]etry[\s_-]?[Aa]fter[^0-9]*(\d+)', str(e))
    if m:
        return int(m.group(1))
    return None


def _call_with_429_retry(func, *args, max_attempts=RETRY_MAX_ATTEMPTS,
                         context='API', **kwargs):
    for attempt in range(1, max_attempts + 1):
        _api_tick()
        try:
            return func(*args, **kwargs)
        except Exception as e:
            if '429' not in str(e):
                raise
            if attempt == max_attempts:
                print(cc.c_warn(
                    f"      ⚠️  {context}: 429 после {max_attempts} попыток — сдаёмся"
                ))
                raise
            retry_after = _extract_retry_after(e)
            if retry_after is not None and retry_after > RETRY_FAST_FAIL_THRESHOLD:
                print(cc.c_warn(
                    f"      🛑 {context}: 429 Retry-After={retry_after}s "
                    f"(> {RETRY_FAST_FAIL_THRESHOLD}) — fast-fail, не ждём"
                ))
                raise
            wait = retry_after if retry_after is not None else (RETRY_FALLBACK * attempt)
            wait = min(wait, RETRY_MAX_WAIT)
            print(cc.c_warn(
                f"      ⏸  {context}: 429 (попытка {attempt}/{max_attempts}), "
                f"ждём {wait} сек..."
            ))
            time.sleep(wait)


def find_album_on_spotify(sp, artist_name, album_name, include_singles=False):
    """
    v2.3.0: при include_singles=True single без deluxe получает
    отдельный (третий) уровень preference — после album и compilation,
    перед любым non_deluxe и deluxe-fallback.

    limit=10 — Spotify Search API принимает только 0-10.
    """
    q = f'artist:"{artist_name}" album:"{album_name}"'
    try:
        res = _call_with_429_retry(
            sp.search, q=q, type='album', limit=10,
            context='search',
        )
    except Exception as e:
        print(cc.c_warn(f"      ⚠️  search fail: {e}"))
        return None, False
    items = ((res or {}).get('albums') or {}).get('items') or []
    matches = [item for item in items
               if album_matches(album_name, item.get('name', ''))]
    if not matches:
        return None, False

    non_deluxe = [m for m in matches
                  if not _DELUXE_HINT.search(m.get('name', '') or '')]

    # 1) обычный album без deluxe
    preferred = [m for m in non_deluxe if m.get('album_type') == 'album']
    if preferred:
        return preferred[0], False

    # 2) при include_singles=True — compilation без deluxe
    if include_singles:
        compilations = [m for m in non_deluxe if m.get('album_type') == 'compilation']
        if compilations:
            return compilations[0], False

        # 3) при include_singles=True — single без deluxe
        singles = [m for m in non_deluxe if m.get('album_type') == 'single']
        if singles:
            return singles[0], False

    # 4) любой non_deluxe (страховка — сохраняет старое поведение)
    if non_deluxe:
        return non_deluxe[0], False

    # 5) deluxe fallback
    return matches[0], True


def get_track_info(reader, album_id):
    _api_tick()
    tracks = get_album_tracks(reader, album_id) or []
    uris, names = [], []
    for t in tracks:
        uri = t.get('uri')
        if not uri and t.get('id'):
            uri = f"spotify:track:{t['id']}"
        if uri:
            uris.append(uri)
            names.append(t.get('name', ''))
    return uris, names


def get_playlist_track_uris(sp, playlist_id, reader=None):
    """
    Получить все URI треков из плейлиста с полной пагинацией.
    Без жёсткого fields/additional_types, чтобы не ловить пустые ответы.
    Возвращает set[str] вида {'spotify:track:...', ...}.
    """
    uris = set()
    try:
        page = _call_with_429_retry(
            sp.playlist_items,
            playlist_id,
            limit=100,
            context='playlist_items',
        )
        while page:
            for item in (page.get('items') or []):
                if not isinstance(item, dict):
                    continue
                track = item.get('track')
                if not isinstance(track, dict):
                    track = item.get('item')
                if not isinstance(track, dict):
                    continue
                uri = track.get('uri')
                if not uri and track.get('id'):
                    uri = f"spotify:track:{track['id']}"
                if uri:
                    uris.add(uri)
            if page.get('next'):
                page = _call_with_429_retry(
                    sp.next, page,
                    context='playlist_items_next',
                )
            else:
                break
    except Exception as e:
        print(cc.c_warn(f"   ⚠️  playlist_items fail: {e}"))

    if not uris and reader is not None and hasattr(reader, 'get_playlist_tracks'):
        try:
            existing = reader.get_playlist_tracks(playlist_id, force_refresh=True) or []
            for t in existing:
                if isinstance(t, dict):
                    uri = t.get('uri')
                    if not uri and t.get('track_id'):
                        uri = f"spotify:track:{t['track_id']}"
                    if uri:
                        uris.add(uri)
        except Exception as e:
            print(cc.c_warn(f"   ⚠️  get_playlist_tracks fallback fail: {e}"))

    return uris


def _build_playlist_description(track_count, filters_meta=None, action=None,
                                append_stats=None):
    """
    v2.4.0: компактное описание одной строкой через " · " (≤ 300 символов).
    Spotify не принимает переносы строк (\n) — 400 Bad Request.
    """
    updated_at = datetime.now().strftime('%Y-%m-%d %H:%M')
    parts = []

    if filters_meta:
        groups = filters_meta.get('group')
        priorities = filters_meta.get('priority')
        max_artists = filters_meta.get('max_artists')
        processed = filters_meta.get('processed')
        total_enabled = filters_meta.get('total_enabled_in_json')

        if groups:
            parts.append(f"Группы: {','.join(groups)}")
        elif priorities:
            p_str = ','.join(f"P{p}" for p in priorities)
            parts.append(f"Приоритет: {p_str}")
        else:
            parts.append("Отбор: все enabled")

        if processed is not None and total_enabled is not None:
            parts.append(f"Слоты: {processed}/{total_enabled}")
        elif max_artists is not None and max_artists > 0:
            parts.append(f"Лимит: {max_artists}")

    if action == 'append' and append_stats is not None:
        added, skipped = append_stats
        if skipped:
            parts.append(f"Заливка: +{added} (проп. {skipped})")
        else:
            parts.append(f"Заливка: +{added}")
    elif action == 'replace':
        parts.append("Заливка: замена")

    parts.append(f"Треков: {track_count}")
    parts.append(f"🔄 {updated_at}")

    desc = " · ".join(parts)
    if len(desc) > DESCRIPTION_MAX_LEN:
        desc = desc[:DESCRIPTION_MAX_LEN - 3] + "..."
    return desc


def update_playlist_description(sp, playlist_id, track_count,
                                filters_meta=None, action=None,
                                append_stats=None):
    desc = _build_playlist_description(
        track_count,
        filters_meta=filters_meta,
        action=action,
        append_stats=append_stats,
    )
    try:
        _call_with_429_retry(
            sp.playlist_change_details, playlist_id, description=desc,
            context='playlist_details',
        )
        print(f"📝 Описание плейлиста обновлено ({len(desc)}/{DESCRIPTION_MAX_LEN}): «{desc}»")
        return True, desc
    except Exception as e:
        s = str(e)
        if '403' in s:
            print(cc.c_warn(
                "⚠️  Не удалось обновить описание плейлиста (403 — нет scope "
                "playlist-modify-*). Треки залиты, описание не изменено."
            ))
        else:
            print(cc.c_warn(f"⚠️  Не удалось обновить описание плейлиста: {e}"))
        return False, desc
