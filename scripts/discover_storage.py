#!/usr/bin/env python3
"""
Discover Storage — чтение/запись JSON-состояния discover.

Два файла состояния (по artist_id):
- cache/study_progress/<artist_id>.json    — какие альбомы уже обработаны,
                                              режим фильтра, направление партий.
- cache/discover_results/<artist_id>.json  — накопленные непрослушанные треки.

Модуль листовой: импортирует только stdlib (os, json, time, typing).
"""
import os
import json
import time
from typing import Dict, List, Optional, Set


STUDY_PROGRESS_DIR = 'cache/study_progress'
DISCOVER_RESULTS_DIR = 'cache/discover_results'


def _ensure_dir(path: str) -> None:
    """Создать директорию, если её нет (рекурсивно)."""
    os.makedirs(path, exist_ok=True)


# ========== STUDY PROGRESS ==========

def load_study_progress(artist_id: str) -> Dict:
    """Прочитать progress-файл артиста. Нет файла / битый JSON → {}."""
    path = f"{STUDY_PROGRESS_DIR}/{artist_id}.json"
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_study_progress(artist_id: str, artist_name: str, processed_ids: Set[str],
                        filter_mode: Optional[str] = None,
                        batch_direction: Optional[str] = None) -> None:
    """
    Сохранить progress артиста.

    filter_mode / batch_direction: если None — берётся значение из
    существующего файла (или дефолт 'strict' / 'oldest_first').
    """
    _ensure_dir(STUDY_PROGRESS_DIR)
    path = f"{STUDY_PROGRESS_DIR}/{artist_id}.json"

    existing = load_study_progress(artist_id)

    data = {
        'artist_id': artist_id,
        'artist_name': artist_name,
        'processed_album_ids': sorted(processed_ids),
        'artist_filter_mode': filter_mode or existing.get('artist_filter_mode', 'strict'),
        'batch_direction': batch_direction or existing.get('batch_direction', 'oldest_first'),
        'last_run': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ========== DISCOVER RESULTS ==========

def load_discover_results(artist_id: str) -> Dict:
    """Прочитать накопленные треки артиста. Нет файла / битый JSON → {}."""
    path = f"{DISCOVER_RESULTS_DIR}/{artist_id}.json"
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_discover_results(artist_id: str, artist_name: str, tracks: List[Dict]) -> None:
    """Перезаписать файл накопленных треков артиста."""
    _ensure_dir(DISCOVER_RESULTS_DIR)
    path = f"{DISCOVER_RESULTS_DIR}/{artist_id}.json"
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({
            'artist_id': artist_id,
            'artist_name': artist_name,
            'tracks': tracks,
        }, f, ensure_ascii=False, indent=2)