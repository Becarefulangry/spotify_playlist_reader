#!/usr/bin/env python3
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.spotify_client import SpotifyPlaylistReader
from utils.db_cache import DBCache

reader = SpotifyPlaylistReader(quiet=True)
db_cache = DBCache()

# ===== 1. Проверка SQL-нормализации =====
print("=" * 70)
print("1. SQL: что видит REGEXP_REPLACE для Angus")
print("=" * 70)
cursor = reader.db_connection.cursor()
cursor.execute(r"""
    SELECT DISTINCT 
        artist,
        LOWER(artist) AS lower_artist,
        LOWER(REGEXP_REPLACE(artist, '[^\w\s]', ' ', 'g')) AS normalized
    FROM public.scrobbles
    WHERE LOWER(artist) LIKE 'angus%'
    LIMIT 5
""")
for r in cursor.fetchall():
    print(f"  artist:     {r[0]}")
    print(f"  lower:      {r[1]}")
    print(f"  normalized: {r[2]}")
    print()
cursor.close()

# ===== 2. Python-нормализация =====
print("=" * 70)
print("2. PYTHON: что даёт _normalize_string")
print("=" * 70)
for a in ['Angus & Julia Stone', 'Angus and Julia Stone', 'Angus Maude']:
    print(f"  {a!r} → {db_cache._normalize_string(a)!r}")

# ===== 3. Проверим, что реально выполняется в refresh_for_artists =====
print()
print("=" * 70)
print("3. RЕФРЕШ КЭША для Angus & Julia Stone")
print("=" * 70)
artists = ['Angus & Julia Stone']
artists_clean = [db_cache._normalize_string(a) for a in artists if a]
print(f"  Передаём в SQL: {artists_clean}")

db_cache.refresh_for_artists(reader.db_connection, artists)

print(f"  Всего треков в кэше: {db_cache.cache.get('total_tracks', 0)}")
print()
print("  Артисты с 'angus' в кэше:")
found = False
for artist_key in db_cache.cache.get('tracks_by_artist', {}).keys():
    if 'angus' in artist_key.lower():
        found = True
        print(f"    '{artist_key}'")
        for t in db_cache.cache['tracks_by_artist'][artist_key][:5]:
            print(f"       • {t}")
if not found:
    print("    ❌ НЕТ НИ ОДНОГО")

# ===== 4. Поиск реальных треков =====
print()
print("=" * 70)
print("4. ПОИСК ТРЕКОВ, КОТОРЫЕ ТОЧНО ЕСТЬ В БД")
print("=" * 70)
test_tracks = [
    ("Angus & Julia Stone", "Mexico City"),
    ("Angus & Julia Stone", "Chateau"),
    ("Angus & Julia Stone", "Grizzly Bear"),
    ("Angus & Julia Stone", "Snow"),
    ("Angus & Julia Stone", "Heart Beats Slow"),
]
for artist, track in test_tracks:
    result = db_cache.find_track(artist, track)
    status = f"✅ НАЙДЕН (IDs: {result.get('ids')})" if result else "❌ НЕ НАЙДЕН"
    print(f"  {artist} — {track}: {status}")