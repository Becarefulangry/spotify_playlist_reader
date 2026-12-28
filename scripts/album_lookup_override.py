#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
album_lookup_override.py — ручная подстановка album_id в cache/album_list_lookup.json.

Примеры:
  python3 scripts/album_lookup_override.py \
    --artist "Linda Sikhakhane" \
    --album "Linda" \
    --url "https://open.spotify.com/album/7x2JzSfNmUlyePxPt7aiKQ" \
    --name "L I N D A" \
    --release-date "2026-09-04" \
    --album-type "album" \
    --total-tracks 9

  # Или дотянуть метаданные из Spotify API (1 запрос):
  python3 scripts/album_lookup_override.py \
    --artist "Linda Sikhakhane" \
    --album "Linda" \
    --id "7x2JzSfNmUlyePxPt7aiKQ" \
    --fetch
"""
import argparse
import json
import os
import re
import sys
import unicodedata
from typing import Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT_DIR, SCRIPTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from bands.bands_config import normalize
from discover.discover_config import normalize_artist

LOOKUP_CACHE_PATH = os.path.join("cache", "album_list_lookup.json")

_SMART_QUOTES = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u02bc": "'",
    "\u201c": '"',
    "\u201d": '"',
})


def _strip_diacritics(text: str) -> str:
    norm = unicodedata.normalize("NFKD", (text or "").translate(_SMART_QUOTES))
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def make_lookup_key(artist: str, album: str) -> str:
    a = re.sub(r"\s+", " ", _strip_diacritics(normalize_artist(artist))).strip()
    t = re.sub(r"\s+", " ", _strip_diacritics(normalize(album))).strip()
    return f"{a}||{t}"


def parse_album_id(value: str) -> Optional[str]:
    v = (value or "").strip()
    if re.fullmatch(r"[A-Za-z0-9]{22}", v):
        return v
    m = re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?album/([A-Za-z0-9]{22})", v)
    if m:
        return m.group(1)
    m = re.match(r"^spotify:album:([A-Za-z0-9]{22})$", v)
    if m:
        return m.group(1)
    return None


def load_cache(path: str = LOOKUP_CACHE_PATH) -> Dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def save_cache(data: Dict, path: str = LOOKUP_CACHE_PATH) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def fetch_album_meta(album_id: str) -> Dict:
    from core.spotify_client import SpotifyPlaylistReader

    reader = SpotifyPlaylistReader(quiet=True)
    album = reader.sp.album(album_id) or {}
    return {
        "name": album.get("name") or "?",
        "release_date": album.get("release_date") or "",
        "album_type": album.get("album_type") or "album",
        "total_tracks": album.get("total_tracks") or 0,
        "artists": [
            a.get("name", "")
            for a in (album.get("artists") or [])
            if isinstance(a, dict) and a.get("name")
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Override album lookup cache entry.")
    parser.add_argument("--artist", required=True, help="Артист из списка")
    parser.add_argument("--album", required=True, help="Название альбома из списка")
    parser.add_argument("--url", default="", help="Ссылка Spotify на альбом")
    parser.add_argument("--id", dest="album_id", default="", help="Spotify album ID (22 chars)")
    parser.add_argument("--name", default="", help="Реальное название альбома в Spotify")
    parser.add_argument("--release-date", default="", help="Дата релиза (YYYY-MM-DD)")
    parser.add_argument("--album-type", default="album", help="album / single / compilation")
    parser.add_argument("--total-tracks", type=int, default=0, help="Количество треков")
    parser.add_argument("--artists", nargs="*", default=None, help="Список артистов альбома")
    parser.add_argument("--artist-score", type=float, default=1.0, help="Оценка совпадения артиста")
    parser.add_argument("--fetch", action="store_true", help="Дозапросить метаданные через Spotify API")
    parser.add_argument("--cache-path", default=LOOKUP_CACHE_PATH, help="Путь к lookup кэшу")
    args = parser.parse_args()

    album_id = parse_album_id(args.album_id or args.url)
    if not album_id:
        print("❌ Не удалось распознать Spotify album ID (нужен URL или 22 символа).", file=sys.stderr)
        sys.exit(1)

    if args.fetch:
        meta = fetch_album_meta(album_id)
    else:
        meta = {
            "name": args.name or args.album,
            "release_date": args.release_date,
            "album_type": args.album_type,
            "total_tracks": args.total_tracks,
            "artists": args.artists if args.artists is not None else [args.artist],
        }

    key = make_lookup_key(args.artist, args.album)
    cache = load_cache(args.cache_path)
    cache[key] = {
        "kind": "album",
        "id": album_id,
        "name": meta["name"],
        "release_date": meta["release_date"],
        "album_type": meta["album_type"],
        "total_tracks": meta["total_tracks"],
        "artists": meta["artists"],
        "artist_score": args.artist_score,
    }
    save_cache(cache, args.cache_path)
    print(f"✅ Записано в {args.cache_path}: [{key}] -> {meta['name']} ({album_id})")


if __name__ == "__main__":
    main()
