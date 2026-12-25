#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_db.py — запросы к Last.fm БД (scrobbles) для bands_reminder.

v1.1 (сессия 26): query_db_for_artist возвращает release_year в cand.
  SQL уже содержит MAX(release_year) AS release_year (bands_config.py
  v2.4.2). release_year = None, если в БД не заполнено.

v1.0 (сессия 16, шаг 2): вынесено из bands_reminder.py v2.1.0. Логика 1:1.

Зависимости:
  - stdlib: нет
  - psycopg2 (внешняя)
  - bands_config: DB_DSN, SQL_ALBUMS_FOR_ARTIST

Экспортирует:
  - query_db_for_artist(artist_name) -> list[{'album', 'last_play', 'plays',
                                              'release_year'}]
"""

import psycopg2

from .bands_config import DB_DSN, SQL_ALBUMS_FOR_ARTIST


def query_db_for_artist(artist_name):
    """
    Возвращает альбомы артиста из scrobbles, отсортированные по last_play.
    v1.1: добавлен release_year (int или None).
    """
    with psycopg2.connect(DB_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(SQL_ALBUMS_FOR_ARTIST, (artist_name,))
            rows = cur.fetchall()
    return [
        {
            'album': r[0],
            'last_play': str(r[1]),
            'plays': int(r[2]),
            'release_year': int(r[3]) if r[3] is not None else None,
        }
        for r in rows
    ]