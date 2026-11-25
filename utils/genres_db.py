#!/usr/bin/env python3
"""
SQLite-кэш жанров артистов (полученных через Last.fm API)
"""
import os
import sqlite3
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional


class GenresDB:
    """Локальный SQLite-кэш жанров по артистам"""

    # TTL для жанров: 30 дней. Жанры артиста меняются медленно.
    DEFAULT_TTL_DAYS = 90

    def __init__(self, db_path='cache/genres.db', ttl_days=DEFAULT_TTL_DAYS):
        self.db_path = db_path
        self.ttl = timedelta(days=ttl_days)
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_schema()

    def _init_schema(self):
        """Создаёт таблицы, если их нет"""
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS artist_genres (
                    artist_norm     TEXT PRIMARY KEY,
                    artist_original TEXT NOT NULL,
                    tags_json       TEXT NOT NULL DEFAULT '[]',
                    updated_at      TEXT NOT NULL,
                    source          TEXT NOT NULL DEFAULT 'lastfm'
                );

                CREATE TABLE IF NOT EXISTS artist_failures (
                    artist_norm   TEXT PRIMARY KEY,
                    attempted_at  TEXT NOT NULL,
                    reason        TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_updated_at
                    ON artist_genres(updated_at);
            """)

    # ========== ЧТЕНИЕ ==========

    def get(self, artist_norm: str) -> Optional[Dict]:
        """
        Возвращает данные артиста из кэша, если они есть и не устарели.
        Если устарели или нет — возвращает None.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("""
                SELECT artist_norm, artist_original, tags_json, updated_at
                FROM artist_genres
                WHERE artist_norm = ?
            """, (artist_norm,))
            row = cur.fetchone()

        if not row:
            return None

        updated_at = datetime.fromisoformat(row[3])
        if datetime.now() - updated_at > self.ttl:
            return None

        return {
            'artist_norm': row[0],
            'artist_original': row[1],
            'tags': json.loads(row[2]),
            'updated_at': row[3]
        }

    def bulk_get(self, artists_norm: List[str]) -> Dict[str, Dict]:
        """
        Получает данные сразу для списка нормализованных артистов.
        Возвращает {artist_norm: data} — только для тех, кто есть и не устарел.
        """
        if not artists_norm:
            return {}

        placeholders = ','.join(['?'] * len(artists_norm))
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(f"""
                SELECT artist_norm, artist_original, tags_json, updated_at
                FROM artist_genres
                WHERE artist_norm IN ({placeholders})
            """, artists_norm)
            rows = cur.fetchall()

        result = {}
        now = datetime.now()
        for row in rows:
            updated_at = datetime.fromisoformat(row[3])
            if now - updated_at > self.ttl:
                continue
            result[row[0]] = {
                'artist_norm': row[0],
                'artist_original': row[1],
                'tags': json.loads(row[2]),
                'updated_at': row[3]
            }
        return result

    def has_failure(self, artist_norm: str, retry_after_days: int = 7) -> bool:
        """Проверяет, пытались ли недавно и обломались"""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("""
                SELECT attempted_at FROM artist_failures
                WHERE artist_norm = ?
            """, (artist_norm,))
            row = cur.fetchone()

        if not row:
            return False

        attempted = datetime.fromisoformat(row[0])
        return (datetime.now() - attempted) < timedelta(days=retry_after_days)

    # ========== ЗАПИСЬ ==========

    def save(self, artist_norm: str, artist_original: str, tags: List[str],
             source: str = 'lastfm'):
        """Сохраняет/обновляет жанры артиста"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO artist_genres
                    (artist_norm, artist_original, tags_json, updated_at, source)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(artist_norm) DO UPDATE SET
                    artist_original = excluded.artist_original,
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at,
                    source = excluded.source
            """, (
                artist_norm,
                artist_original,
                json.dumps(tags, ensure_ascii=False),
                datetime.now().isoformat(),
                source
            ))

    def save_failure(self, artist_norm: str, reason: str = ''):
        """Сохраняет факт неудачи — чтобы не долбить API повторно"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO artist_failures (artist_norm, attempted_at, reason)
                VALUES (?, ?, ?)
                ON CONFLICT(artist_norm) DO UPDATE SET
                    attempted_at = excluded.attempted_at,
                    reason = excluded.reason
            """, (artist_norm, datetime.now().isoformat(), reason))

    # ========== СТАТИСТИКА ==========

    def stats(self) -> Dict:
        """Общая статистика базы"""
        with sqlite3.connect(self.db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM artist_genres").fetchone()[0]
            failures = conn.execute("SELECT COUNT(*) FROM artist_failures").fetchone()[0]
        return {
            'total_artists': total,
            'failures': failures,
            'db_path': self.db_path
        }

    def cleanup_old(self, days: int = 90):
        """Удаляет очень старые записи (по желанию)"""
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM artist_genres WHERE updated_at < ?", (cutoff,))
            conn.execute("DELETE FROM artist_failures WHERE attempted_at < ?", (cutoff,))