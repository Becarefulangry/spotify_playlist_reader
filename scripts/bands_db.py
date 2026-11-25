#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_db.py — запросы к Last.fm БД (scrobbles) для bands_reminder.

Вынесено из bands_reminder.py v2.1.0 при рефакторинге (сессия 16, шаг 2).
Логика НЕ менялась — только перенос.

Зависимости:
  - stdlib: нет
  - psycopg2 (внешняя)
  - bands_config: DB_DSN, SQL_ALBUMS_FOR_ARTIST

Экспортирует:
  - query_db_for_artist(artist_name) -> list[{'album', 'last_play', 'plays'}]
"""

import psycopg2

from bands_config import DB_DSN, SQL_ALBUMS_FOR_ARTIST


def query_db_for_artist(artist_name):
    """Возвращает альбомы артиста из scrobbles, отсортированные по last_play."""
    with psycopg2.connect(DB_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(SQL_ALBUMS_FOR_ARTIST, (artist_name,))
            rows = cur.fetchall()
    return [
        {'album': r[0], 'last_play': str(r[1]), 'plays': int(r[2])}
        for r in rows
    ]