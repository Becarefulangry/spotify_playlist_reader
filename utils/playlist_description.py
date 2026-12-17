#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Единое управление строкой описания (description) плейлиста Spotify.
"""
import re
from datetime import datetime
from typing import Dict, Optional

from utils import console as con

try:
    from discover_playlist import DESCRIPTION_MAX_LEN
except Exception:
    DESCRIPTION_MAX_LEN = 300

_ALBUMS_RE = re.compile(r"Альбомов:\s*([^\s·]+)")
_UPLOAD_RE = re.compile(r"Заливка:\s*([^·]+)")


def parse_existing_description(description: Optional[str]) -> Dict[str, Optional[str]]:
    """
    Извлекает метаданные из существующего описания плейлиста (если оно было
    сформировано в стиле Album list), чтобы не потерять их при очистке.
    """
    text = (description or "").strip()
    if not text or not text.startswith("📋 Album list"):
        return {
            "is_album_list": False,
            "albums_ratio": None,
            "upload_info": None,
        }

    albums_match = _ALBUMS_RE.search(text)
    upload_match = _UPLOAD_RE.search(text)

    return {
        "is_album_list": True,
        "albums_ratio": albums_match.group(1).strip() if albums_match else None,
        "upload_info": upload_match.group(1).strip() if upload_match else None,
    }


def _fit_description(description: str, max_len: int = DESCRIPTION_MAX_LEN) -> str:
    """Spotify не принимает переносы строк и ограничивает длину описания."""
    cleaned = re.sub(r"[\r\n]+", " ", description or "").strip()
    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 3:
        return cleaned[:max_len]
    return cleaned[: max_len - 3] + "..."


def _push_description(reader, playlist_id: str, description: str) -> bool:
    final_desc = _fit_description(description, DESCRIPTION_MAX_LEN)
    try:
        reader.sp.playlist_change_details(playlist_id, description=final_desc)
        reader.api_calls = getattr(reader, "api_calls", 0) + 1
        print(con.muted(
            f"   📝 Описание плейлиста обновлено ({len(final_desc)}/{DESCRIPTION_MAX_LEN})"
        ))
        return True
    except Exception as e:
        print(con.warn(f"   ⚠️  Не удалось обновить описание: {e}"))
        return False


def update_album_list_description(
    reader,
    playlist_id: str,
    *,
    albums_total: int,
    albums_found: int,
    tracks_count: int,
    added: int,
    skipped: int = 0,
    replaced: bool = False,
) -> bool:
    """Обновляет описание плейлиста после работы artist_album_list."""
    if replaced:
        upload_part = "Заливка: Заменить"
    elif skipped:
        upload_part = f"Заливка: +{added} (проп. {skipped})"
    else:
        upload_part = f"Заливка: +{added}"

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    parts = [
        "📋 Album list",
        f"Альбомов: {albums_found}/{albums_total}",
        f"Треков: {tracks_count}",
        upload_part,
        f"🔄 {stamp}",
    ]
    return _push_description(reader, playlist_id, " · ".join(parts))


def update_after_clean_description(
    reader,
    playlist_id: str,
    *,
    tracks_count: int,
    removed_count: int,
    current_description: Optional[str] = None,
) -> bool:
    """
    Обновляет количество треков в описании плейлиста после удаления
    прослушанных треков в clean_playlist.
    """
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    meta = parse_existing_description(current_description)

    if meta["is_album_list"]:
        parts = ["📋 Album list"]
        if meta["albums_ratio"]:
            parts.append(f"Альбомов: {meta['albums_ratio']}")
        parts.append(f"Треков: {tracks_count}")
        if meta["upload_info"]:
            parts.append(f"Заливка: {meta['upload_info']}")
        parts.append(f"Очистка: -{removed_count}")
        parts.append(f"🔄 {stamp}")
    else:
        parts = [
            f"Треков: {tracks_count}",
            f"Очистка: -{removed_count}",
            f"🔄 {stamp}",
        ]

    return _push_description(reader, playlist_id, " · ".join(parts))

def update_after_dedup_description(
    reader,
    playlist_id: str,
    *,
    tracks_count: int,
    removed_count: int,
    current_description: Optional[str] = None,
) -> bool:
    """
    Обновляет количество треков в описании плейлиста после удаления дублей
    в dedup_playlist.
    """
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    meta = parse_existing_description(current_description)

    if meta["is_album_list"]:
        parts = ["📋 Album list"]
        if meta["albums_ratio"]:
            parts.append(f"Альбомов: {meta['albums_ratio']}")
        parts.append(f"Треков: {tracks_count}")
        if meta["upload_info"]:
            parts.append(f"Заливка: {meta['upload_info']}")
        parts.append(f"Дубли: -{removed_count}")
        parts.append(f"🔄 {stamp}")
    else:
        parts = [
            f"Треков: {tracks_count}",
            f"Дубли: -{removed_count}",
            f"🔄 {stamp}",
        ]

    return _push_description(reader, playlist_id, " · ".join(parts))
