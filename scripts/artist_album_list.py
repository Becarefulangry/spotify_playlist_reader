#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
artist_album_list.py — точечное добавление альбомов в плейлист.

v1.1 (сессия 31): короткие треки (<31 сек) и ремиксы отбрасываются,
  как в discover_artist. В v1.0 они включались — пользователь попросил
  вернуть фильтры. Порядок: extract → drop short → prune_remixes →
  проверка по БД.

v1.0: первый релиз.

Зачем: вручную добавить в плейлист конкретные альбомы, а не «самый
забытый у артиста» (это делает bands_reminder).

Вход: текстовый список «Артист: Альбом» (по одному на строку).
  * Можно вставлять с маркерами «*», «-», «1.» в начале строки.
  * Разделитель — первый «:». Fallback — « — » (тире), « | », табуляция.
  * Multi-artist: «CA7RIEL / Paco Amoroso: Free Spirits» — артист
    разбивается по «/», «,», «&», «feat.», «ft.», «with», « x ».
  * Первая строка может быть путём к .txt с тем же форматом.

Логика:
  1. Найти альбом в Spotify (search type=album, album_matches из
     bands_config, проверка артиста по токенам).
  2. Загрузить треки (ArtistCache — кэш cache/album_tracks без TTL).
  3. Отбросить короткие (< MIN_TRACK_DURATION_MS) и ремиксы.
  4. Проверить по БД: is_track_listened_soft_multi (мягкий поиск,
     ремастеры/fuzzy — как в discover).
  5. Оставить только непрослушанные.
  6. Дедуп по (artist, name) — deduplicate_tracks v3.11.
  7. Выгрузить в плейлист: owned по имени / ссылка / ручное создание
     (user_playlist_create = 403, поэтому prompt_for_playlist_id).
     Дополнить / Заменить / Отменить — как в discover.

API: ~2 запроса на альбом (search + album_tracks; треки кэшируются).
Лимит сессии — MAX_SESSION_API_CALLS (как в discover_artist).
"""
import os
import re
import sys
from datetime import datetime
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.artist_cache import ArtistCache
from utils.db_cache import DBCache
from utils.playlist_cache import PlaylistCache
from utils.artist_utils import (
    disable_auto_retry,
    extract_track_info,
    format_rate_limit_message,
    to_api_exception,
    GeoBlockError,
    RateLimitError,
    TransientNetworkError,
)

from bands_config import album_matches, normalize, _DELUXE_HINT
from discover_config import (
    MAX_SESSION_API_CALLS,
    MIN_TRACK_DURATION_MS,
    is_long_enough,
    normalize_artist,
    parse_album_release_year,
    parse_playlist_url,
)
from discover_filters import deduplicate_tracks, prune_remixes
from discover_dialogs import print_tracks_table
from discover_playlist import (
    DESCRIPTION_MAX_LEN,
    add_tracks_to_playlist,
    append_tracks_to_playlist,
    clear_playlist,
    prompt_for_playlist_id,
)


SEARCH_LIMIT = 10          # Spotify Search API: максимум 10

_TYPE_RANK = {'album': 3, 'compilation': 2, 'single': 1}

_BULLET_RE = re.compile(r'^\s*(?:[*•·+\-–—]|\d+[.)])\s+')


# ========== ПАРСИНГ СПИСКА ==========

def parse_entry(line: str) -> Optional[Tuple[str, str]]:
    """'* CA7RIEL / Paco Amoroso: Free Spirits' → ('CA7RIEL / Paco Amoroso', 'Free Spirits')."""
    s = (line or '').strip()
    if not s or s.startswith('#'):
        return None

    s = _BULLET_RE.sub('', s).strip()
    if not s:
        return None

    if ':' in s:
        artist, album = s.split(':', 1)
    else:
        parts = re.split(r'\s+[—–]\s+|\s+\|\s+|\t+', s, maxsplit=1)
        if len(parts) != 2:
            return None
        artist, album = parts

    artist = artist.strip()
    album = album.strip()
    if not artist or not album:
        return None
    return artist, album


def _read_list_file(path: str) -> Optional[List[str]]:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return [ln.rstrip('\n') for ln in f]
    except OSError as e:
        print(con.error(f"❌ Не удалось прочитать файл: {e}"))
        return None


def ask_for_list() -> List[Tuple[str, str]]:
    """Собирает строки со списком, парсит, печатает результат."""
    print()
    print(con.header("📋 СПИСОК АЛЬБОМОВ"))
    print(con.muted("   Формат: Артист: Альбом — по одному на строку."))
    print(con.muted("   Маркеры «*», «-», «1.» в начале строки — можно, снимаются."))
    print(con.muted("   Первая строка может быть путём к .txt с тем же форматом."))
    print(con.muted("   Пустая строка — конец списка, 'e' — отмена."))

    raw_lines: List[str] = []
    while True:
        try:
            line = input("   > ")
        except EOFError:
            break

        if line.strip() == '':
            break
        if line.strip().lower() in ('e', 'exit', 'quit', 'q'):
            return []

        if not raw_lines and os.path.isfile(line.strip()):
            content = _read_list_file(line.strip())
            if content is None:
                continue
            raw_lines = content
            print(con.ok(f"✅ Прочитано строк из файла: {len(content)}"))
            break

        raw_lines.append(line)

    entries: List[Tuple[str, str]] = []
    bad: List[str] = []
    seen = set()

    for line in raw_lines:
        if not line.strip():
            continue
        parsed = parse_entry(line)
        if parsed is None:
            bad.append(line.strip())
            continue
        key = (parsed[0].lower(), parsed[1].lower())
        if key in seen:
            print(con.muted(f"   ⚠️  дубль строки пропущен: {parsed[0]} — {parsed[1]}"))
            continue
        seen.add(key)
        entries.append(parsed)

    if bad:
        print()
        print(con.warn(f"⚠️  Не удалось распознать строк: {len(bad)}"))
        for b in bad[:5]:
            print(con.muted(f"   • {b[:80]}"))
        print(con.muted("   Нужен формат «Артист: Альбом»."))

    if not entries:
        return []

    print()
    print(con.ok(f"✅ Распознано альбомов: {len(entries)}"))
    for i, (artist, album) in enumerate(entries, 1):
        print(f"   [{i}] {con.accent(artist)} — {album}")
    return entries


# ========== ПОИСК АЛЬБОМА В SPOTIFY ==========

def _split_artist_field(artist_field: str) -> List[str]:
    """'CA7RIEL / Paco Amoroso' → ['CA7RIEL', 'Paco Amoroso']."""
    parts = re.split(
        r'\s*(?:/|,|;|&|\+|\bfeat\b\.?|\bft\b\.?|\bwith\b|\sx\s)\s*',
        artist_field,
        flags=re.IGNORECASE,
    )
    return [p.strip() for p in parts if p and p.strip()]


def _album_artist_names(album: Dict) -> List[str]:
    return [a.get('name', '') for a in (album.get('artists') or [])
            if isinstance(a, dict)]


def _artist_score(requested: List[str], album_artists: List[str]) -> float:
    """Доля запрошенных артистов, найденных среди артистов альбома (0..1)."""
    if not requested or not album_artists:
        return 0.0

    normed = [normalize_artist(a) for a in album_artists if a]
    matched = 0
    for token in requested:
        t = normalize_artist(token)
        if not t:
            continue
        if any(
            t == a or (len(t) >= 5 and len(a) >= 5 and (t in a or a in t))
            for a in normed
        ):
            matched += 1
    return matched / len(requested)


def _search_albums(reader, query: str) -> List[Dict]:
    try:
        res = reader.sp.search(q=query, type='album', limit=SEARCH_LIMIT)
        reader.api_calls += 1
    except Exception as e:
        converted = to_api_exception(e)
        if converted is not None:
            raise converted
        print(con.warn(f"   ⚠️  search fail: {e}"))
        return []
    return ((res or {}).get('albums') or {}).get('items') or []


def _pick_best(candidates: List[Dict], album_name: str) -> Dict:
    requested_deluxe = bool(_DELUXE_HINT.search(album_name))
    req_raw = album_name.strip().lower()
    req_base = normalize(album_name)

    def key(item: Dict):
        name = item.get('name') or ''
        raw_exact = 1 if name.strip().lower() == req_raw else 0
        base_exact = 1 if normalize(name) == req_base else 0
        deluxe_match = 1 if bool(_DELUXE_HINT.search(name)) == requested_deluxe else 0
        return (
            round(item.get('_artist_score', 0.0), 3),
            raw_exact,
            base_exact,
            deluxe_match,
            _TYPE_RANK.get(item.get('album_type'), 0),
            item.get('total_tracks') or 0,
        )

    return max(candidates, key=key)


def find_album(reader, artist_field: str, album_name: str) -> Tuple[Optional[Dict], List[Dict]]:
    """
    Возвращает (лучший альбом | None, слабые кандидаты для диагностики).

    Запросы идут от точного к мягкому:
      1) artist:"X" album:"Y"
      2) album:"Y"
      3) 'X Y' (обычный поиск — спасает при спецсимволах в названии)
    Останавливаемся на первом запросе, где есть кандидат с совпавшим артистом.
    """
    tokens = _split_artist_field(artist_field)
    safe_album = album_name.replace('"', ' ').strip()
    safe_artist = (tokens[0] if tokens else artist_field).replace('"', ' ').strip()

    queries: List[str] = []
    if safe_artist and safe_album:
        queries.append(f'artist:"{safe_artist}" album:"{safe_album}"')
    if safe_album:
        queries.append(f'album:"{safe_album}"')
    fallback = ' '.join([p for p in (tokens or [artist_field])] + [safe_album]).strip()
    if fallback:
        queries.append(fallback)

    candidates: Dict[str, Dict] = {}
    for query in queries:
        items = _search_albums(reader, query)
        for item in items:
            album_id = item.get('id')
            if not album_id or album_id in candidates:
                continue
            if not album_matches(album_name, item.get('name') or ''):
                continue
            item = dict(item)
            item['_artist_score'] = _artist_score(tokens, _album_artist_names(item))
            candidates[album_id] = item
        if any(c['_artist_score'] > 0 for c in candidates.values()):
            break

    if not candidates:
        return None, []

    strong = [c for c in candidates.values() if c['_artist_score'] > 0]
    if not strong:
        return None, list(candidates.values())
    return _pick_best(strong, album_name), []


# ========== ТРЕКИ АЛЬБОМА + БД ==========

def _process_album(reader, artist_cache: ArtistCache, db_cache: DBCache,
                   album: Dict) -> Dict:
    """
    v1.1: короткие и ремиксы отбрасываются до проверки по БД.
    """
    raw_tracks, from_cache = artist_cache.get_album_tracks(album['id'])

    short = 0
    infos: List[Dict] = []
    for track in raw_tracks or []:
        info = extract_track_info(track, album)
        if not info or not info.get('track_id'):
            continue
        if not is_long_enough(info):
            short += 1
            continue
        infos.append(info)

    # v1.1: ремиксы отбрасываем (remix/mix/edit/rework/bootleg/mashup/refix)
    infos, remix = prune_remixes(infos)

    if reader.db_connection and infos:
        missing = set()
        for info in infos:
            for artist in info.get('artists') or []:
                if artist and not db_cache.has_artist(artist):
                    missing.add(artist)
        if missing:
            if not db_cache.refresh_for_artists(reader.db_connection, sorted(missing)):
                print(con.warn(
                    "   ⚠️  БД недоступна — альбом пропущен, "
                    "чтобы не добавить прослушанное"
                ))
                return {
                    'tracks': [],
                    'total': len(infos) + short + remix,
                    'listened': 0,
                    'short': short,
                    'remix': remix,
                    'from_cache': from_cache,
                    'db_failed': True,
                }

    new_tracks: List[Dict] = []
    listened = 0
    for info in infos:
        artists = info.get('artists') or []
        found = db_cache.is_track_listened_soft_multi(info['name'], artists) if artists else None
        if found:
            listened += 1
        else:
            new_tracks.append(info)

    return {
        'tracks': new_tracks,
        'total': len(infos) + short + remix,
        'listened': listened,
        'short': short,
        'remix': remix,
        'from_cache': from_cache,
        'db_failed': False,
    }


# ========== ПЛЕЙЛИСТ ==========

def _find_owned_playlists(reader, query: str) -> List[Dict]:
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    q = query.strip().lower()
    if not q:
        return []
    exact = [p for p in playlists if (p.get('name') or '').strip().lower() == q]
    if exact:
        return exact
    return [p for p in playlists if q in (p.get('name') or '').lower()]


def _get_playlist_name(reader, playlist_id: str) -> Optional[str]:
    try:
        playlist = reader.sp.playlist(playlist_id)
        reader.api_calls += 1
        return (playlist or {}).get('name') or ''
    except Exception as e:
        print(con.error(f"❌ Не удалось получить плейлист: {e}"))
        return None


def _ask_action() -> str:
    print("   [1] Дополнить (добавить только новые, старое сохранить)")
    print("   [2] Заменить содержимое")
    print("   [3] Отменить")
    while True:
        action = input("\n👉 Выбор (Enter = 1): ").strip()
        if not action:
            action = '1'
        if action in ('1', '2', '3'):
            return action
        print(con.error("❌ Введите 1, 2 или 3"))


def choose_playlist(reader) -> Tuple[Optional[str], Optional[str]]:
    """Ссылка / ID / имя owned-плейлиста. Возвращает (playlist_id, name)."""
    print()
    print(con.header("📝 КУДА ДОБАВИТЬ ТРЕКИ?"))
    print(con.muted("   Вставь ссылку Spotify-плейлиста, ID или имя своего плейлиста."))
    print(con.muted("   Enter — плейлиста ещё нет (создашь в Spotify вручную)."))
    print(con.muted("   'e' — отмена."))

    while True:
        raw = input("\n🔗 Ссылка / имя плейлиста: ").strip()
        low = raw.lower()

        if low in ('e', 'exit', 'quit', 'q'):
            return None, None

        if not raw:
            name = input("   Имя нового плейлиста (Enter = 'Album list'): ").strip() \
                or 'Album list'
            playlist_id = prompt_for_playlist_id(reader, name)
            if not playlist_id:
                return None, None
            return playlist_id, _get_playlist_name(reader, playlist_id) or name

        playlist_id = parse_playlist_url(raw)
        if not playlist_id and re.fullmatch(r'[A-Za-z0-9]{22}', raw):
            playlist_id = raw
        if playlist_id:
            name = _get_playlist_name(reader, playlist_id)
            if name is None:
                print(con.error("❌ Плейлист не найден или нет доступа. Попробуй другую ссылку."))
                continue
            return playlist_id, name

        matches = _find_owned_playlists(reader, raw)
        if len(matches) == 1:
            return matches[0]['id'], matches[0].get('name', raw)

        if len(matches) > 1:
            print(con.warn(f"\n⚠️  Найдено несколько плейлистов по «{raw}»:"))
            for i, p in enumerate(matches[:10], 1):
                print(f"   [{i}] {p.get('name', '?')}")
            choice = input("   Номер (Enter — уточнить запрос): ").strip()
            if choice.isdigit() and 1 <= int(choice) <= min(10, len(matches)):
                chosen = matches[int(choice) - 1]
                return chosen['id'], chosen.get('name', raw)
            continue

        print(con.warn(f"⚠️  Среди твоих плейлистов нет «{raw}»."))
        print(con.muted("   user_playlist_create = 403 — создай пустой плейлист"))
        print(con.muted("   в Spotify вручную, затем вставь ссылку на него."))
        playlist_id = prompt_for_playlist_id(reader, raw)
        if not playlist_id:
            return None, None
        return playlist_id, _get_playlist_name(reader, playlist_id) or raw


def _update_description(reader, playlist_id: str, *, albums_total: int,
                        albums_found: int, tracks_count: int,
                        added: int, skipped: int, replaced: bool) -> bool:
    """Одна строка через ' · ', ≤300 символов (Spotify не принимает \\n)."""
    parts = [
        "📋 Album list",
        f"Альбомов: {albums_found}/{albums_total}",
        f"Треков: {tracks_count}",
    ]
    if replaced:
        parts.append("Заливка: Заменить")
    elif skipped:
        parts.append(f"Заливка: +{added} (проп. {skipped})")
    else:
        parts.append(f"Заливка: +{added}")
    parts.append(f"🔄 {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    description = " · ".join(parts)
    if len(description) > DESCRIPTION_MAX_LEN:
        description = description[:DESCRIPTION_MAX_LEN - 3] + "..."

    try:
        reader.sp.playlist_change_details(playlist_id, description=description)
        reader.api_calls += 1
        print(con.muted(
            f"   📝 Описание плейлиста обновлено ({len(description)}/{DESCRIPTION_MAX_LEN})"
        ))
        return True
    except Exception as e:
        print(con.warn(f"   ⚠️  Не удалось обновить описание: {e}"))
        return False


def upload_to_playlist(reader, tracks: List[Dict], *,
                       albums_total: int, albums_found: int) -> bool:
    playlist_id, playlist_name = choose_playlist(reader)
    if not playlist_id:
        print(con.muted("\n❌ Отменено (плейлист не выбран)"))
        return False

    if not playlist_name:
        playlist_name = _get_playlist_name(reader, playlist_id) or 'Плейлист'

    existing = reader.get_playlist_tracks(playlist_id, force_refresh=True)
    if existing is None:
        print(con.error("❌ Не удалось прочитать треки плейлиста"))
        return False

    added = 0
    skipped = 0
    replaced = False
    tracks_for_cache = tracks

    if not existing:
        confirm = input(
            f"\nЗаполнить «{playlist_name}» {len(tracks)} треками? (y/n): "
        ).strip().lower()
        if confirm not in ('y', 'yes'):
            print(con.muted("\n❌ Отменено"))
            return False
        if not add_tracks_to_playlist(reader, playlist_id, tracks):
            return False
        added = len(tracks)
    else:
        print()
        print(con.warn(f"⚠️  В плейлисте «{playlist_name}» уже {len(existing)} треков."))
        action = _ask_action()

        if action == '1':
            added, skipped, tracks_for_cache = append_tracks_to_playlist(
                reader, playlist_id, tracks
            )
        elif action == '2':
            if not clear_playlist(reader, playlist_id):
                return False
            if not add_tracks_to_playlist(reader, playlist_id, tracks):
                return False
            added = len(tracks)
            replaced = True
            tracks_for_cache = tracks
        else:
            print(con.muted("\n❌ Отменено"))
            return False

    print()
    print(con.success_banner(" ✅ ГОТОВО "))
    print(f"   Плейлист: {playlist_name}")
    print(f"   URL: {con.highlight(f'https://open.spotify.com/playlist/{playlist_id}')}")
    print(f"   Добавлено треков: {con.highlight(str(added))}")
    if skipped:
        print(f"   Пропущено (уже были): {con.muted(str(skipped))}")
    if replaced:
        print("   Режим: замена содержимого")
    print(f"   Всего в плейлисте: {con.highlight(str(len(tracks_for_cache)))}")

    PlaylistCache().save_playlist_tracks(playlist_id, playlist_name, tracks_for_cache)
    _update_description(
        reader, playlist_id,
        albums_total=albums_total,
        albums_found=albums_found,
        tracks_count=len(tracks_for_cache),
        added=added,
        skipped=skipped,
        replaced=replaced,
    )
    return True


# ========== MAIN ==========

def main():
    print("=" * 70)
    print(con.header("📋 ARTIST ALBUM LIST — АЛЬБОМЫ В ПЛЕЙЛИСТ"))
    print("=" * 70)
    print(con.muted("   Берём конкретные альбомы из списка «Артист: Альбом»,"))
    print(con.muted("   оставляем непрослушанные треки, дедуп, выгрузка в плейлист."))
    print(con.muted(f"   Короткие треки (<{MIN_TRACK_DURATION_MS // 1000} сек) отбрасываются."))
    print(con.muted("   Ремиксы (remix / mix / edit / rework / bootleg / mashup / refix)"))
    print(con.muted("   отбрасываются. Остальное — непрослушанные треки."))

    entries = ask_for_list()
    if not entries:
        print(con.muted("\n👋 Отменено (список пуст)"))
        return

    if input("\nПродолжить поиск и проверку по БД? (y/n): ").strip().lower() \
            not in ('y', 'yes'):
        print(con.muted("❌ Отменено"))
        return

    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)
    if not reader.db_connection:
        print(con.error("❌ Нет подключения к БД"))
        return

    artist_cache = ArtistCache(reader)
    db_cache = DBCache()

    session_start_api = reader.api_calls
    collected: List[Dict] = []
    report = {
        'found': 0,
        'not_found': [],
        'tracks': 0,
        'listened': 0,
        'short': 0,
        'remix': 0,
        'network': 0,
        'db_failed': 0,
        'cache_hits': 0,
    }
    warned_80 = False
    warned_95 = False

    for i, (artist_field, album_name) in enumerate(entries, 1):
        used = reader.api_calls - session_start_api
        if used >= MAX_SESSION_API_CALLS:
            print()
            print(con.api_error(
                f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"
            ))
            print(con.warn("   Обработай оставшиеся альбомы в следующем запуске."))
            break
        if used >= 80 and not warned_80:
            print(con.api_warn(
                f" ⚠️  API: {used}/{MAX_SESSION_API_CALLS} — осталось "
                f"{MAX_SESSION_API_CALLS - used} "
            ))
            warned_80 = True
        if used >= 95 and not warned_95:
            print(con.api_error(
                f" ⚠️  API: {used}/{MAX_SESSION_API_CALLS} — осталось "
                f"{MAX_SESSION_API_CALLS - used} "
            ))
            warned_95 = True

        print()
        print(f"{con.info(f'[{i}/{len(entries)}]')} {artist_field} — {album_name}")

        try:
            album, weak = find_album(reader, artist_field, album_name)
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при поиске альбома')))
            print(con.warn("   Продолжай в следующем запуске."))
            break
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            break
        except TransientNetworkError as e:
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            report['network'] += 1
            continue

        if not album:
            message = "не найден в Spotify"
            if weak:
                hints = []
                for w in weak[:3]:
                    names = ', '.join(_album_artist_names(w)) or '?'
                    hints.append(f"{w.get('name', '?')} — {names}")
                message += f" (похожие: {'; '.join(hints)})"
            print(con.error(f"   ❌ {message}"))
            report['not_found'].append(f"{artist_field} — {album_name}")
            continue

        report['found'] += 1
        year = parse_album_release_year(album.get('release_date', ''))
        year_str = f" ({year})" if year else ""
        score = album.get('_artist_score', 0.0)
        score_note = "" if score >= 0.999 else f" ⚠️ артист совпал частично ({score:.0%})"
        print(
            f"   ✅ {con.accent(album.get('name', '?'))}{year_str} · "
            f"{album.get('album_type', '?')} · "
            f"{album.get('total_tracks', 0)} трек(ов){score_note}"
        )

        try:
            result = _process_album(reader, artist_cache, db_cache, album)
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при загрузке треков')))
            print(con.warn("   Продолжай в следующем запуске."))
            break
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            break
        except TransientNetworkError as e:
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            report['network'] += 1
            continue

        if result.get('db_failed'):
            report['db_failed'] += 1
            print(con.muted(f"   ⏭️  пропущен (БД): треков {result['total']}"))
            continue

        report['tracks'] += result['total']
        report['listened'] += result['listened']
        report['short'] += result['short']
        report['remix'] += result['remix']
        if result['from_cache']:
            report['cache_hits'] += 1

        source = con.muted('📦 кэш') if result['from_cache'] else con.muted('🌐 API')
        print(
            f"   {source}: треков {result['total']}, "
            f"коротких -{result['short']}, "
            f"ремиксов -{result['remix']}, "
            f"прослушано {result['listened']}, "
            f"новых {con.highlight(str(len(result['tracks'])))}"
        )
        collected.extend(result['tracks'])

    before = len(collected)
    collected = deduplicate_tracks(collected)
    duplicates = before - len(collected)

    print()
    print("=" * 70)
    print(con.success_banner(" ✅ СБОР ЗАВЕРШЁН "))
    print("=" * 70)
    print(f"   Альбомов в списке:     {len(entries)}")
    print(f"   Найдено в Spotify:     {con.highlight(str(report['found']))}")
    if report['not_found']:
        print(f"   ❌ Не найдено:          {len(report['not_found'])}")
        for line in report['not_found']:
            print(con.muted(f"      • {line}"))
    if report['network']:
        print(f"   📡 Пропущено из-за сети: {con.warn(str(report['network']))}")
    if report['db_failed']:
        print(f"   🗄️  Пропущено из-за БД:  {con.warn(str(report['db_failed']))}")
    print(f"   Треков в альбомах:     {report['tracks']}")
    if report['short']:
        print(f"   ⏱️  Отброшено коротких (<{MIN_TRACK_DURATION_MS // 1000}с): "
              f"{report['short']}")
    if report['remix']:
        print(f"   🎛️  Отброшено ремиксов:  {report['remix']}")
    print(f"   Прослушано (мимо):     {report['listened']}")
    if duplicates:
        print(f"   ♻️  Дублей схлопнуто:    {duplicates}")
    print(f"   К добавлению:          {con.highlight(str(len(collected)))}")
    if report['cache_hits']:
        print(con.muted(f"   (альбомов из кэша треков: {report['cache_hits']})"))
    print(f"   API-запросов сессии:   "
          f"{con.api_counter(f' {reader.api_calls - session_start_api}/{MAX_SESSION_API_CALLS} ')}")
    print("=" * 70)

    if not collected:
        print(con.warn("\n⚠️  Нет непрослушанных треков для добавления."))
        return

    print_tracks_table(collected, max_show=20)

    upload_to_playlist(
        reader, collected,
        albums_total=len(entries),
        albums_found=report['found'],
    )


if __name__ == "__main__":
    main()