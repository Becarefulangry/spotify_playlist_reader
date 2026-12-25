#!/usr/bin/env python3
"""
Classical Storage — JSON-состояние прогресса и оценка статуса альбомов.

v5.0 (сессия 23): вынесено из classical_discover.py v4. Логика не менялась.

Содержит:
- _ensure_dir, load_classical_progress, save_classical_progress — работа
  с cache/classical_progress/{artist_id}.json.
- evaluate_albums_state — перепроверка processed_ids через artist_cache и
  db_cache: что стало completed, что осталось in_progress.
"""
import json
import os
import time
from typing import Dict, List, Set, Tuple

from utils.artist_utils import extract_track_info

from .classical_config import CLASSICAL_PROGRESS_DIR


def _ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def load_classical_progress(artist_id: str) -> Dict:
    path = f"{CLASSICAL_PROGRESS_DIR}/{artist_id}.json"
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_classical_progress(artist_id: str, artist_name: str, role: str,
                             processed_ids: Set[str], completed_ids: Set[str],
                             direction: str = None):
    _ensure_dir(CLASSICAL_PROGRESS_DIR)
    path = f"{CLASSICAL_PROGRESS_DIR}/{artist_id}.json"
    existing = load_classical_progress(artist_id)
    data = {
        'artist_id': artist_id,
        'artist_name': artist_name,
        'role': role,
        'processed_album_ids': sorted(processed_ids),
        'completed_album_ids': sorted(completed_ids),
        'batch_direction': direction or existing.get('batch_direction', 'oldest_first'),
        'last_run': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def evaluate_albums_state(artist_name: str,
                           processed_ids: Set[str],
                           completed_ids: Set[str],
                           all_albums: List[Dict],
                           artist_cache,
                           db_cache) -> Tuple[Set[str], List[Tuple[Dict, int, int]]]:
    """
    Проходит по processed_ids и определяет статус каждого:
    - все треки прослушаны → в new_completed
    - иначе → в in_progress как (album_dict, listened, total)

    Возвращает (new_completed, in_progress_list).
    Уже completed_ids не проверяются повторно.

    artist_cache: ArtistCache (инстанс)
    db_cache: DBCache (инстанс)
    """
    albums_by_id = {a['id']: a for a in all_albums}
    new_completed: Set[str] = set()
    in_progress: List[Tuple[Dict, int, int]] = []

    for album_id in processed_ids:
        if album_id in completed_ids:
            continue
        album = albums_by_id.get(album_id)
        if not album:
            new_completed.add(album_id)
            continue

        try:
            raw_tracks, _ = artist_cache.get_album_tracks(album_id)
        except Exception:
            new_completed.add(album_id)
            continue

        if not raw_tracks:
            new_completed.add(album_id)
            continue

        track_infos = [extract_track_info(t, album) for t in raw_tracks]
        track_infos = [ti for ti in track_infos if ti]

        if not track_infos:
            new_completed.add(album_id)
            continue

        listened = sum(
            1 for ti in track_infos
            if db_cache.is_track_listened_soft_multi(
                ti['name'], ti.get('artists') or [artist_name]
            )
        )

        if listened == len(track_infos):
            new_completed.add(album_id)
        else:
            in_progress.append((album, listened, len(track_infos)))

    return new_completed, in_progress