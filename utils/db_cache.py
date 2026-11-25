#!/usr/bin/env python3
"""
Кэширование данных из БД для быстрого сравнения
"""
import os
import json
import re
import difflib
import psycopg2
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Set, Tuple
from dotenv import load_dotenv

load_dotenv()


# ========== FUZZY-ПОРОГИ ==========
FUZZY_MIN_LEN = 5              # Не fuzzy для треков короче 5 символов
FUZZY_THRESHOLD = 0.85         # Минимальная схожесть для матча
CONTAINS_LEN_RATIO = 0.75      # "Одна содержит другую" + длины сопоставимы
CONTAINS_BOOST = 0.9           # Boost скора при contains + len_ratio
# ================================


def _levenshtein(a: str, b: str) -> int:
    """Расстояние Левенштейна между строками."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (ca != cb),
            ))
        prev = cur
    return prev[-1]


def _lev_similarity(a: str, b: str) -> float:
    """Схожесть по Левенштейну: 1 - distance/max_len."""
    max_len = max(len(a), len(b))
    if max_len == 0:
        return 1.0
    return 1.0 - _levenshtein(a, b) / max_len


class DBCache:
    def __init__(self, cache_file='cache/db_cache.json', ttl=3600):
        self.cache_file = cache_file
        self.ttl = ttl
        self.cache = self._load_cache()

        # Внутренний кэш нормализованных названий (не сохраняется на диск)
        self._normalized_tracks: Dict[str, List[Tuple[str, str]]] = {}

        self.db_host = os.getenv('DB_HOST', 'localhost')
        self.db_port = os.getenv('DB_PORT', '5432')
        self.db_name = os.getenv('DB_NAME', 'lastfm')
        self.db_user = os.getenv('DB_USER', 'artemrostokin')
        self.db_password = os.getenv('DB_PASSWORD', '')

    # ========== ФАЙЛ КЭША ==========

    def _load_cache(self) -> dict:
        try:
            with open(self.cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save_cache(self):
        os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)

    def is_valid(self) -> bool:
        if 'cached_at' not in self.cache:
            return False
        try:
            cache_time = datetime.fromisoformat(self.cache['cached_at'])
            return (datetime.now() - cache_time).total_seconds() < self.ttl
        except (ValueError, KeyError):
            return False

    # ========== НОРМАЛИЗАЦИЯ ==========

    def _normalize_string(self, s: str) -> str:
        s = re.sub(r'[^\w\s]', ' ', s)
        s = ' '.join(s.split())
        return s.lower().strip()

    def _strip_leading_the(self, s: str) -> str:
        return re.sub(r'^the\s+', '', s).strip()

    # ========== ПРОВЕРКА НАЛИЧИЯ АРТИСТА В КЭШЕ ==========

    def has_artist(self, artist: str) -> bool:
        """
        True, если треки артиста уже загружены в кэш (даже пустой список).

        Используется для оптимизации: не грузить повторно артистов,
        для которых БД уже дала ответ (даже если он пустой).
        """
        if not self.is_valid():
            return False
        if not artist:
            return False
        artist_norm = self._normalize_string(artist)
        return artist_norm in self.cache.get('tracks_by_artist', {})

    # ========== ОБНОВЛЕНИЕ КЭША ==========

    def refresh(self, db_connection) -> bool:
        try:
            cursor = db_connection.cursor()

            query = r"""
                SELECT 
                    ARRAY_AGG(DISTINCT id) as ids,
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(artist, '[^\w\s]', ' ', 'g'), '\s+', ' ', 'g')) as artist_norm,
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(track,  '[^\w\s]', ' ', 'g'), '\s+', ' ', 'g')) as track_norm,
                    MAX(artist) as original_artist,
                    MAX(track) as original_track,
                    COUNT(*) as play_count,
                    MAX(play_date) as last_played
                FROM public.scrobbles 
                WHERE artist IS NOT NULL AND track IS NOT NULL
                GROUP BY 
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(artist, '[^\w\s]', ' ', 'g'), '\s+', ' ', 'g')),
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(track,  '[^\w\s]', ' ', 'g'), '\s+', ' ', 'g'))
            """

            cursor.execute(query)
            results = cursor.fetchall()
            cursor.close()

            tracks_by_key = {}
            tracks_by_artist = {}

            for row in results:
                ids = row[0]
                artist_norm = row[1].strip()
                track_norm = row[2].strip()
                original_artist = row[3]
                original_track = row[4]
                play_count = row[5]
                last_played = row[6].isoformat() if row[6] else None

                key = f"{artist_norm}|{track_norm}"

                tracks_by_key[key] = {
                    'ids': ids,
                    'artist': artist_norm,
                    'track': track_norm,
                    'original_artist': original_artist,
                    'original_track': original_track,
                    'plays': play_count,
                    'last_played': last_played
                }

                if artist_norm not in tracks_by_artist:
                    tracks_by_artist[artist_norm] = []
                tracks_by_artist[artist_norm].append(track_norm)

            self.cache = {
                'cached_at': datetime.now().isoformat(),
                'total_tracks': len(tracks_by_key),
                'tracks_by_key': tracks_by_key,
                'tracks_by_artist': tracks_by_artist
            }
            self._normalized_tracks.clear()

            self._save_cache()
            return True

        except Exception as e:
            print(f"❌ Ошибка обновления кэша БД: {e}")
            return False

    def refresh_for_artists(self, db_connection, artists: List[str]) -> bool:
        if not artists:
            return True

        try:
            cursor = db_connection.cursor()

            artists_clean = list({self._normalize_string(a) for a in artists if a})
            if not artists_clean:
                return True

            placeholders = ','.join(['%s'] * len(artists_clean))

            query = f"""
                SELECT 
                    ARRAY_AGG(DISTINCT id) as ids,
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(artist, '[^\\w\\s]', ' ', 'g'), '\\s+', ' ', 'g')) as artist_norm,
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(track,  '[^\\w\\s]', ' ', 'g'), '\\s+', ' ', 'g')) as track_norm,
                    MAX(artist) as original_artist,
                    MAX(track) as original_track,
                    COUNT(*) as play_count,
                    MAX(play_date) as last_played
                FROM public.scrobbles 
                WHERE artist IS NOT NULL AND track IS NOT NULL
                  AND LOWER(REGEXP_REPLACE(REGEXP_REPLACE(artist, '[^\\w\\s]', ' ', 'g'), '\\s+', ' ', 'g')) IN ({placeholders})
                GROUP BY 
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(artist, '[^\\w\\s]', ' ', 'g'), '\\s+', ' ', 'g')),
                    LOWER(REGEXP_REPLACE(REGEXP_REPLACE(track,  '[^\\w\\s]', ' ', 'g'), '\\s+', ' ', 'g'))
            """

            cursor.execute(query, artists_clean)
            results = cursor.fetchall()
            cursor.close()

            tracks_by_key = {}
            tracks_by_artist = {}

            for row in results:
                ids = row[0]
                artist_norm = row[1].strip()
                track_norm = row[2].strip()
                original_artist = row[3]
                original_track = row[4]
                play_count = row[5]
                last_played = row[6].isoformat() if row[6] else None

                key = f"{artist_norm}|{track_norm}"

                tracks_by_key[key] = {
                    'ids': ids,
                    'artist': artist_norm,
                    'track': track_norm,
                    'original_artist': original_artist,
                    'original_track': original_track,
                    'plays': play_count,
                    'last_played': last_played
                }

                if artist_norm not in tracks_by_artist:
                    tracks_by_artist[artist_norm] = []
                tracks_by_artist[artist_norm].append(track_norm)

            existing_cache = self.cache if self.is_valid() else {}

            if 'tracks_by_key' not in existing_cache:
                existing_cache['tracks_by_key'] = {}
            if 'tracks_by_artist' not in existing_cache:
                existing_cache['tracks_by_artist'] = {}

            for artist in artists_clean:
                if artist in existing_cache['tracks_by_artist']:
                    for track in existing_cache['tracks_by_artist'][artist]:
                        key = f"{artist}|{track}"
                        if key in existing_cache['tracks_by_key']:
                            del existing_cache['tracks_by_key'][key]
                    del existing_cache['tracks_by_artist'][artist]

            for key, data in tracks_by_key.items():
                existing_cache['tracks_by_key'][key] = data

            for artist, tracks in tracks_by_artist.items():
                existing_cache['tracks_by_artist'][artist] = tracks

            # Отмечаем пустым списком артистов, которых нет в БД.
            # Иначе has_artist() будет возвращать False и заставлять
            # перезапрашивать их при каждом альбоме в сессии.
            for artist in artists_clean:
                if artist not in existing_cache['tracks_by_artist']:
                    existing_cache['tracks_by_artist'][artist] = []

            existing_cache['cached_at'] = datetime.now().isoformat()
            existing_cache['total_tracks'] = len(existing_cache['tracks_by_key'])

            self.cache = existing_cache
            self._normalized_tracks.clear()
            self._save_cache()

            return True

        except Exception as e:
            print(f"❌ Ошибка обновления кэша для артистов: {e}")
            return False

    # ========== ПОИСК: СТРОГИЙ ==========

    def find_track(self, artist: str, track: str) -> Optional[Dict]:
        if not self.is_valid():
            return None
        if not artist or not track:
            return None

        artist_clean = self._normalize_string(artist)
        track_clean = self._normalize_string(track)

        if artist_clean not in self.cache.get('tracks_by_artist', {}):
            return None

        for cached_track in self.cache['tracks_by_artist'][artist_clean]:
            if track_clean == cached_track:
                key = f"{artist_clean}|{cached_track}"
                return self.cache['tracks_by_key'][key]

        return None

    def find_tracks_batch(self, tracks: List[Dict]) -> Dict:
        if not self.is_valid():
            return {
                'found': [],
                'not_found': list(range(len(tracks))),
                'details': {i: None for i in range(len(tracks))}
            }

        found = []
        not_found = []
        details = {}

        for idx, track in enumerate(tracks):
            artists = track.get('artists', [])
            artist = artists[0] if artists else ''
            track_name = track.get('name', '')

            if not artist or not track_name:
                not_found.append(idx)
                details[idx] = None
                continue

            found_data = self.find_track(artist, track_name)

            if found_data:
                found.append(idx)
                details[idx] = found_data
            else:
                not_found.append(idx)
                details[idx] = None

        return {
            'found': found,
            'not_found': not_found,
            'details': details
        }

    # ========== SOFT-ПОИСК (с ремастерами и fuzzy) ==========

    def _clean_remaster_suffixes(self, track: str) -> str:
        patterns = [
            r'\([^)]*remaster[^)]*\)',
            r'\b(?:'
            r'remaster(?:ed)?(?:\s+(?:version|edition))?\s*\d{0,4}'
            r'|'
            r'\d{4}\s+remaster(?:ed)?(?:\s+(?:version|edition))?'
            r')\b',
            r'\bremaster(?:ed)?(?:\s+(?:version|edition))?\b',
        ]
        cleaned = track
        for pattern in patterns:
            cleaned = re.sub(pattern, ' ', cleaned, flags=re.IGNORECASE)

        cleaned = re.sub(r'[-–—]\s*$', '', cleaned)
        cleaned = re.sub(r'\s+[-–—]\s+', ' ', cleaned)
        cleaned = ' '.join(cleaned.split()).strip()
        return cleaned

    def _get_normalized_tracks(self, artist_norm: str) -> List[Tuple[str, str]]:
        if artist_norm in self._normalized_tracks:
            return self._normalized_tracks[artist_norm]

        tracks = self.cache.get('tracks_by_artist', {}).get(artist_norm, [])
        result = []
        for t in tracks:
            stripped = self._strip_leading_the(t)
            result.append((stripped, t))

        self._normalized_tracks[artist_norm] = result
        return result

    def _has_digit_mismatch(self, a: str, b: str) -> bool:
        """
        True, если оба трека содержат цифры, и множества цифр РАЗНЫЕ.
        Пример: 'interlude 1' vs 'interlude 2' — разные треки.
                'militant' vs 'militant 2' — не mismatch (только один с цифрой).
        """
        digits_a = set(re.findall(r'\d+', a))
        digits_b = set(re.findall(r'\d+', b))
        return bool(digits_a and digits_b and digits_a != digits_b)

    def _find_track_fuzzy(self, artist: str, track: str) -> Optional[Dict]:
        """
        Fuzzy-fallback с difflib + Levenshtein.

        Требования для матча:
        - Оба трека ≥ FUZZY_MIN_LEN
        - Нет digit-mismatch
        - max(difflib, lev) ≥ FUZZY_THRESHOLD
          ИЛИ contains + len_ratio ≥ CONTAINS_LEN_RATIO
        """
        if not self.is_valid():
            return None

        artist_clean = self._normalize_string(artist)
        track_clean = self._normalize_string(track)
        track_stripped = self._strip_leading_the(track_clean)

        if len(track_stripped) < FUZZY_MIN_LEN:
            return None

        if artist_clean not in self.cache.get('tracks_by_artist', {}):
            return None

        normalized = self._get_normalized_tracks(artist_clean)

        best_match = None
        best_score = 0.0

        for cached_stripped, cached_original in normalized:
            # Exact after strip
            if track_stripped == cached_stripped:
                key = f"{artist_clean}|{cached_original}"
                return self.cache['tracks_by_key'][key]

            if len(cached_stripped) < FUZZY_MIN_LEN:
                continue

            # Защита от ложных матчей с цифрами
            if self._has_digit_mismatch(track_stripped, cached_stripped):
                continue

            difflib_score = difflib.SequenceMatcher(
                None, track_stripped, cached_stripped
            ).ratio()
            lev_score = _lev_similarity(track_stripped, cached_stripped)
            score = max(difflib_score, lev_score)

            # Contains-boost
            if track_stripped in cached_stripped or cached_stripped in track_stripped:
                len_ratio = (
                    min(len(track_stripped), len(cached_stripped))
                    / max(len(track_stripped), len(cached_stripped))
                )
                if len_ratio >= CONTAINS_LEN_RATIO:
                    score = max(score, CONTAINS_BOOST)

            if score > best_score:
                best_score = score
                best_match = cached_original

        if best_match and best_score >= FUZZY_THRESHOLD:
            key = f"{artist_clean}|{best_match}"
            return self.cache['tracks_by_key'][key]

        return None

    def is_track_listened_soft(self, artist: str, track: str) -> Optional[Dict]:
        """
        Три уровня проверки:
        1. Точное совпадение.
        2. Без remaster-суффиксов (exact + fuzzy).
        3. Fuzzy с дистанцией.
        """
        if not self.is_valid():
            return None

        # 1. Точное
        found = self.find_track(artist, track)
        if found:
            return found

        # 2. Remaster
        cleaned = self._clean_remaster_suffixes(track)
        if cleaned and cleaned.lower() != track.lower():
            found = self.find_track(artist, cleaned)
            if found:
                return found
            found = self._find_track_fuzzy(artist, cleaned)
            if found:
                return found

        # 3. Fuzzy
        return self._find_track_fuzzy(artist, track)

    def is_track_listened_soft_multi(self, track_name: str,
                                     artists: List[str]) -> Optional[Dict]:
        """
        Проверяет трек по СПИСКУ артистов (loose-режим Discover).

        Возвращает первое найденное совпадение, если хотя бы у одного
        артиста трека в БД есть трек с таким именем (с учётом remaster/fuzzy).

        Это "осторожный" вариант:
        - Ложное срабатывание исключено: match ищется как (artist, track),
          а не просто по имени. «Intro» у чужого артиста не засчитается,
          пока у нашего артиста в БД нет своего «Intro».
        - Все артисты из списка должны быть предварительно загружены
          в кэш (см. has_artist), иначе они будут считаться «пустыми»
          и трек останется непрослушанным.
        """
        if not self.is_valid():
            return None
        if not track_name or not artists:
            return None

        for artist in artists:
            if not artist:
                continue
            found = self.is_track_listened_soft(artist, track_name)
            if found:
                return found

        return None

    # ========== СТАТИСТИКА ==========

    def count_tracks_for_artist(self, artist_name: str) -> int:
        if not self.is_valid():
            return 0
        artist_norm = self._normalize_string(artist_name)
        return len(self.cache.get('tracks_by_artist', {}).get(artist_norm, []))

    def get_stats(self) -> Dict:
        if not self.is_valid():
            return {'status': 'invalid', 'message': 'Кэш устарел или отсутствует'}

        tracks_by_key = self.cache.get('tracks_by_key', {})
        return {
            'status': 'valid',
            'cached_at': self.cache.get('cached_at', 'неизвестно'),
            'total_tracks': len(tracks_by_key),
            'unique_artists': len(self.cache.get('tracks_by_artist', {}))
        }

    def find_by_id(self, scrobble_id: int) -> Optional[Dict]:
        for key, data in self.cache.get('tracks_by_key', {}).items():
            ids = data.get('ids', [])
            if scrobble_id in ids:
                return data
        return None