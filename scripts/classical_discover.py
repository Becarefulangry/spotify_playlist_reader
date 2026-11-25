#!/usr/bin/env python3
"""
Classical Discover — постепенное проникновение в классику.

Идея:
- Пользователь ищет композитора (Бетховен) ИЛИ исполнителя/дирижёра/оркестр.
- Скрипт берёт album-группу артиста (только 'album').
- Различает три статуса альбомов:
    * completed — все треки альбома есть в БД (прослушано);
    * in_progress — взяты в плейлист, но не все треки прослушаны;
    * new — ещё не брали.
- При каждом запуске перепроверяет in_progress через БД: если всё
  прослушалось — переводит в completed, если нет — оставляет в работе.
- Даёт выбор: продолжить с in_progress (напомнить) или взять новые.
- Плейлист "{Artist} — Classical Discover", дополняется.

Особенности классики:
- Live НЕ отсекаем (для классики норма).
- Дедупликация — стандартная (по имени+длительности).
- appears_on НЕ используем.
- Накопленные треки между сессиями НЕ хранятся.

v2 (2026-11-03):
- ask_batch_direction (с ранних / с поздних / чередование).
- prompt_for_playlist_id: inline-запрос URL.

v3 (2026-11-03):
- Разделены processed_album_ids (взято) и completed_album_ids (прослушано).
- evaluate_albums_state(): перепроверка in_progress через БД при каждом запуске.
- Меню "продолжить с in_progress" vs "взять новые".

v4 (2026-11-03):
- in_progress сортируется по году (было: порядок из set — рандом).
- Убран try_create_playlist: у приложения нет scope playlist-modify-private,
  API-вызов всё равно падал с 403. Теперь сразу prompt_for_playlist_id
  (как и было решено: пользователь всегда создаёт плейлист вручную).
  Экономит 1 API-запрос и не показывает заведомо провальную попытку.
"""
import sys
import os
import re
import time
import json
import logging
from typing import List, Dict, Optional, Set, Tuple

logging.getLogger('spotipy').setLevel(logging.CRITICAL)
logging.getLogger('urllib3').setLevel(logging.CRITICAL)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.progress_bar import Spinner, ProgressBar
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache
from utils.artist_utils import (
    parse_artist_url,
    search_artist_by_name,
    get_artist,
    extract_track_info,
    disable_auto_retry,
    format_rate_limit_message,
    RateLimitError,
    GeoBlockError,
    TransientNetworkError,
)


# ========== НАСТРОЙКИ ==========
MAX_SESSION_API_CALLS = 100
DEFAULT_BATCH_SIZE = 10
CHUNK_SIZE = 100
PAUSE_BETWEEN_CHUNKS = 1.5
MIN_TRACK_DURATION_MS = 31000

CLASSICAL_PROGRESS_DIR = 'cache/classical_progress'
# ==============================


# ========== УТИЛИТЫ ==========

def normalize_artist(s: str) -> str:
    s = re.sub(r'[^\w\s]', ' ', s)
    s = ' '.join(s.split())
    return s.lower().strip()


def truncate(s: str, length: int) -> str:
    if len(s) <= length:
        return s
    return s[:length - 1] + '…'


def format_duration(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def parse_album_release_year(release_date: str) -> int:
    if not release_date:
        return 0
    m = re.match(r'(\d{4})', release_date)
    return int(m.group(1)) if m else 0


def is_long_enough(track: Dict) -> bool:
    return track.get('duration_ms', 0) >= MIN_TRACK_DURATION_MS


def parse_playlist_url(text: str) -> Optional[str]:
    for pattern in (
        r'open\.spotify\.com/playlist/([a-zA-Z0-9]+)',
        r'spotify:playlist:([a-zA-Z0-9]+)',
    ):
        m = re.search(pattern, text)
        if m:
            return m.group(1)
    return None


# ========== ПРОГРЕСС ==========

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
                             direction: Optional[str] = None):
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


# ========== ПРОВЕРКА СТАТУСА АЛЬБОМОВ ==========

def evaluate_albums_state(artist_name: str,
                           processed_ids: Set[str],
                           completed_ids: Set[str],
                           all_albums: List[Dict],
                           artist_cache: ArtistCache,
                           db_cache: DBCache) -> Tuple[Set[str], List[Tuple[Dict, int, int]]]:
    """
    Проходит по processed_ids (что уже брали) и определяет статус каждого:
    - все треки прослушаны → добавляется в new_completed
    - иначе → попадает в in_progress как (album_dict, listened, total)

    Возвращает (new_completed, in_progress_list).
    Уже completed_ids не проверяются повторно.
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


# ========== ДЕДУПЛИКАЦИЯ ==========

def deduplicate_tracks(tracks: List[Dict]) -> List[Dict]:
    seen = set()
    result = []
    for t in tracks:
        artist = t.get('artists', [''])[0] if t.get('artists') else ''
        name = t.get('name', '').strip()
        duration = t.get('duration_ms', 0)
        if not artist or not name:
            continue
        rounded = round(duration / 3000) * 3000
        key = (normalize_artist(artist), normalize_artist(name), rounded)
        if key in seen:
            continue
        seen.add(key)
        result.append(t)
    return result


# ========== ПОИСК АРТИСТА ==========

def find_artist(reader) -> Optional[Dict]:
    print()
    print(con.header("🎨 ПОИСК АРТИСТА"))
    print("-" * 70)
    print("💡 Введите имя артиста ИЛИ ссылку Spotify (open.spotify.com/artist/...)")
    print()

    while True:
        user_input = input("🔍 Поиск (или 'e' для выхода): ").strip()
        if user_input.lower() in ['exit', 'quit', 'q', 'e']:
            return None
        if not user_input:
            continue

        artist_id = parse_artist_url(user_input)
        if artist_id:
            print(f"\n🔗 Ссылка распознана. Загрузка артиста...")
            spinner = Spinner("Загрузка...")
            spinner.start()
            try:
                artist = get_artist(reader, artist_id)
                spinner.stop()
                if artist:
                    print(f"{con.ok('✅')} {artist.get('name')}")
                    return artist
                return None
            except RateLimitError as e:
                spinner.stop()
                print(con.api_error(format_rate_limit_message(
                    e.retry_after, context='при загрузке артиста')))
                return None
            except GeoBlockError:
                spinner.stop()
                print(con.api_error("🌍 Spotify недоступен в вашей стране."))
                return None
            except TransientNetworkError as e:
                spinner.stop()
                print(con.api_error(f"📡 Сетевой сбой: {e}"))
                return None

        print(f"\n🔍 Поиск '{user_input}'...")
        spinner = Spinner("Поиск...")
        spinner.start()
        try:
            matches = search_artist_by_name(reader, user_input)
        except RateLimitError as e:
            spinner.stop()
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при поиске артиста')))
            return None
        except GeoBlockError:
            spinner.stop()
            print(con.api_error("🌍 Spotify недоступен в вашей стране."))
            return None
        except TransientNetworkError as e:
            spinner.stop()
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            return None
        spinner.stop()

        if len(matches) == 0:
            print(con.warn(f"❌ Артист '{user_input}' не найден."))
            continue

        if len(matches) == 1:
            artist = matches[0]
            print(f"{con.ok('✅ Найден:')} {artist.get('name')}")
            return artist

        print(f"\n{con.warn('⚠️  Найдено несколько артистов:')}")
        for i, a in enumerate(matches, 1):
            print(f"   [{i}] {a.get('name')} (id: {a.get('id')})")
        print(f"\n💡 Вставьте ссылку на нужного артиста в Spotify.")


# ========== ДИАЛОГИ ==========

def ask_artist_role(previous_role: Optional[str] = None) -> str:
    print()
    print(con.header("🎭 Кто это?"))
    print("   [1] Композитор (Бетховен, Бах, Моцарт)")
    print("   [2] Исполнитель / дирижёр / оркестр")
    print(con.muted("\n💡 Механика одинаковая: album-группа, мягкий фильтр, live не отсекаем."))

    default = '1'
    if previous_role == 'performer':
        default = '2'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('исполнитель')}")
    elif previous_role == 'composer':
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('композитор')}")

    while True:
        choice = input(f"\n👉 Выбор (Enter = {default}): ").strip()
        if not choice:
            choice = default
        if choice == '1':
            return 'composer'
        if choice == '2':
            return 'performer'
        print(con.error("❌ Введите 1 или 2"))


def ask_batch_direction(previous_direction: Optional[str],
                        earliest_year: int, latest_year: int) -> str:
    print()
    print(con.header("📦 Откуда брать партию?"))
    print(f"   [1] От самых ранних ({earliest_year or '????'} → {latest_year or '????'})")
    print("       — исторические записи, часто моно")
    print(f"   [2] От самых поздних ({latest_year or '????'} → {earliest_year or '????'})")
    print("       — зрелые записи, часто стерео/цифра")
    print("   [3] Чередование (пополам старых и новых)")

    default = '1'
    if previous_direction == 'newest_first':
        default = '2'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('с конца')}")
    elif previous_direction == 'interleave':
        default = '3'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('чередование')}")
    elif previous_direction == 'oldest_first':
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('с начала')}")

    while True:
        choice = input(f"\n👉 Выбор (Enter = {default}): ").strip()
        if not choice:
            choice = default
        if choice == '1':
            return 'oldest_first'
        if choice == '2':
            return 'newest_first'
        if choice == '3':
            return 'interleave'
        print(con.error("❌ Введите 1, 2 или 3"))


def apply_direction(sorted_albums: List[Dict], direction: str,
                    batch_size: int) -> List[Dict]:
    if not sorted_albums:
        return []

    if direction == 'oldest_first':
        return sorted_albums[:batch_size]

    if direction == 'newest_first':
        return list(reversed(sorted_albums))[:batch_size]

    half = batch_size // 2
    oldest = sorted_albums[:half]
    newest = list(reversed(sorted_albums))[:half]
    seen_ids = set()
    result = []
    for a in oldest + newest:
        aid = a.get('id')
        if aid and aid not in seen_ids:
            seen_ids.add(aid)
            result.append(a)
    if len(result) < batch_size:
        for a in sorted_albums:
            aid = a.get('id')
            if aid and aid not in seen_ids:
                seen_ids.add(aid)
                result.append(a)
                if len(result) >= batch_size:
                    break
    return result[:batch_size]


# ========== ФИЛЬТРАЦИЯ ==========

def filter_tracks_loose(raw_tracks: List[Dict], album: Dict,
                        artist_name: str) -> Tuple[List[Dict], int]:
    target_norm = normalize_artist(artist_name)
    result = []
    short_skipped = 0

    for t in raw_tracks:
        info = extract_track_info(t, album)
        if not info:
            continue
        if not is_long_enough(info):
            short_skipped += 1
            continue
        track_artists = info.get('artists', [])
        if not track_artists:
            continue
        if not any(normalize_artist(a) == target_norm for a in track_artists):
            continue
        result.append(info)

    return result, short_skipped


# ========== РАБОТА С ПЛЕЙЛИСТОМ ==========

def find_existing_playlist(reader, playlist_name: str) -> Optional[Dict]:
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    for p in playlists:
        if p.get('name', '') == playlist_name:
            return p
    return None


def get_playlist_track_ids(reader, playlist_id: str) -> Set[str]:
    try:
        tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False)
    except Exception:
        return set()
    return {t.get('track_id') for t in tracks if t.get('track_id')}


def add_tracks_to_playlist(reader, playlist_id: str, tracks: List[Dict]) -> int:
    existing_ids = get_playlist_track_ids(reader, playlist_id)
    new_tracks = [t for t in tracks if t.get('track_id') and t['track_id'] not in existing_ids]
    skipped = len(tracks) - len(new_tracks)
    if skipped:
        print(con.muted(f"   (пропущено уже в плейлисте: {skipped})"))

    if not new_tracks:
        print(con.warn("⚠️ Все треки уже в плейлисте."))
        return 0

    uris = [f"spotify:track:{t['track_id']}" for t in new_tracks]
    print(f"\n{con.header('📤 Добавление')} {len(uris)} треков в плейлист...")
    total_chunks = (len(uris) + CHUNK_SIZE - 1) // CHUNK_SIZE
    pb = ProgressBar(len(uris),
                     prefix=f'➕ Добавление ({total_chunks} чанков)',
                     suffix='треков')

    added = 0
    try:
        for i in range(0, len(uris), CHUNK_SIZE):
            chunk = uris[i:i + CHUNK_SIZE]
            reader.sp.playlist_add_items(playlist_id, chunk)
            reader.api_calls += 1
            pb.update(i + len(chunk))
            added += len(chunk)
            if i + CHUNK_SIZE < len(uris):
                time.sleep(PAUSE_BETWEEN_CHUNKS)
        pb.finish(con.ok(f"✅ Добавлено {added} треков"))
        return added
    except Exception as e:
        pb.finish(con.error("❌ Ошибка"))
        print(con.error(f"❌ {e}"))
        return added


def prompt_for_playlist_id(reader, playlist_name: str) -> Optional[str]:
    print(f"\n{con.header('📝 Создайте в Spotify пустой плейлист:')}")
    print(f"   ⤷ {con.accent(playlist_name)}")
    print(f"   Затем скопируйте ссылку на него и вставьте сюда.\n")

    while True:
        user_input = input("🔗 Ссылка/ID плейлиста (или 'e' для отмены): ").strip()
        if user_input.lower() in ['exit', 'quit', 'q', 'e']:
            return None
        if not user_input:
            continue

        playlist_id = parse_playlist_url(user_input)
        if not playlist_id:
            print(con.warn("⚠️  Не похоже на ссылку плейлиста. Попробуйте снова."))
            continue

        try:
            playlist = reader.sp.playlist(playlist_id)
            reader.api_calls += 1
            actual_name = playlist.get('name', '')
            print(f"{con.ok('✅ Найден плейлист:')} {actual_name}")

            if actual_name.strip() != playlist_name.strip():
                print(con.warn("⚠️  Название не совпадает с ожидаемым:"))
                print(con.muted(f"     ожидалось:  {playlist_name}"))
                print(con.muted(f"     фактически: {actual_name}"))
                if input("   Это тот плейлист? (y/n): ").strip().lower() not in ['y', 'yes']:
                    continue

            return playlist_id
        except Exception as e:
            print(con.error(f"❌ Не удалось получить плейлист: {e}"))


def create_or_update_playlist(reader, artist_name: str, tracks: List[Dict]):
    if not tracks:
        print(con.warn("⚠️ Нет треков для плейлиста."))
        return

    playlist_name = f"{artist_name} — Classical Discover"
    existing = find_existing_playlist(reader, playlist_name)

    if existing:
        print()
        print(con.warn(f"⚠️  Плейлист '{playlist_name}' уже существует."))
        print("   [1] Дополнить (добавить новые треки в конец)")
        print("   [2] Заменить (очистить и заполнить заново)")
        print("   [3] Отменить")

        action = input("\n👉 Выбор (Enter = 1): ").strip()
        if not action:
            action = '1'

        if action == '3':
            return
        if action == '2':
            spinner = Spinner("Получение текущего состояния...")
            spinner.start()
            current = reader.get_playlist_tracks(existing['id'], force_refresh=True)
            spinner.stop()
            if current:
                uris = [f"spotify:track:{t['track_id']}" for t in current if t.get('track_id')]
                print(f"   Удаление {len(uris)} существующих треков...")
                for i in range(0, len(uris), CHUNK_SIZE):
                    chunk = uris[i:i + CHUNK_SIZE]
                    try:
                        reader.sp.playlist_remove_all_occurrences_of_items(existing['id'], chunk)
                        reader.api_calls += 1
                    except Exception as e:
                        print(con.error(f"⚠️ Ошибка удаления: {e}"))
                        return
                    if i + CHUNK_SIZE < len(uris):
                        time.sleep(PAUSE_BETWEEN_CHUNKS)

        add_tracks_to_playlist(reader, existing['id'], tracks)
        playlist_id = existing['id']
    else:
        # Не пробуем API (нет scope playlist-modify-private, всегда 403) —
        # сразу просим ссылку на вручную созданный плейлист.
        playlist_id = prompt_for_playlist_id(reader, playlist_name)
        if not playlist_id:
            print(con.muted("\n❌ Отменено (плейлист не указан)"))
            return

        existing_tracks = reader.get_playlist_tracks(playlist_id, force_refresh=True)
        if existing_tracks:
            print(con.warn(f"\n⚠️  В плейлисте уже {len(existing_tracks)} треков."))
            if input("Очистить его? (y/n): ").strip().lower() not in ['y', 'yes']:
                return
            uris = [f"spotify:track:{t['track_id']}" for t in existing_tracks if t.get('track_id')]
            for i in range(0, len(uris), CHUNK_SIZE):
                chunk = uris[i:i + CHUNK_SIZE]
                try:
                    reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
                    reader.api_calls += 1
                except Exception as e:
                    print(con.error(f"⚠️ Ошибка удаления: {e}"))
                    return
                if i + CHUNK_SIZE < len(uris):
                    time.sleep(PAUSE_BETWEEN_CHUNKS)
        add_tracks_to_playlist(reader, playlist_id, tracks)

    print()
    print(con.success_banner(" ✅ ГОТОВО "))
    print(f"   Плейлист: {playlist_name}")
    print(f"   URL: {con.highlight(f'https://open.spotify.com/playlist/{playlist_id}')}")


# ========== ОБРАБОТКА ПАРТИИ ==========

def process_batch(reader, artist_name: str, batch: List[Dict],
                  artist_cache: ArtistCache, db_cache: DBCache) -> List[Dict]:
    collected: List[Dict] = []
    session_start_api = reader.api_calls
    short_skipped_total = 0
    new_tracks_total = 0
    albums_skipped_network = 0
    processed_ok = 0

    for i, album in enumerate(batch, 1):
        session_used = reader.api_calls - session_start_api
        if session_used >= MAX_SESSION_API_CALLS:
            print()
            print(con.api_error(f"🛑 Достигнут лимит API за сессию: {session_used}/{MAX_SESSION_API_CALLS}"))
            break

        album_name = truncate(album.get('name', '?'), 60)
        year = parse_album_release_year(album.get('release_date', ''))
        print()
        print(f"{con.info(f'[{i}/{len(batch)}]')} {album_name} ({year})")

        try:
            raw_tracks, from_cache = artist_cache.get_album_tracks(album['id'])
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при загрузке треков')))
            break
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен."))
            break
        except TransientNetworkError as e:
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            print(con.warn("   Альбом пропущен, попадёт в следующий запуск."))
            albums_skipped_network += 1
            continue

        if from_cache:
            print(f"   {con.muted('📦 из кэша:')} {len(raw_tracks)}")
        else:
            print(f"   {con.info('🌐 загружено:')} {len(raw_tracks)}")

        kept, short_skipped = filter_tracks_loose(raw_tracks, album, artist_name)
        short_skipped_total += short_skipped
        print(f"   🎼 треков артиста: {len(kept)}")
        if short_skipped:
            print(f"   {con.warn('⏱️  коротких')}: {short_skipped}")

        if kept:
            artists_to_load = set()
            for t in kept:
                for a in t.get('artists', []):
                    if a and not db_cache.has_artist(a):
                        artists_to_load.add(a)
            if artists_to_load:
                print(f"   {con.info('📚 догрузка артистов в БД:')} {len(artists_to_load)}")
                db_cache.refresh_for_artists(reader.db_connection, list(artists_to_load))

        new_unlistened = []
        for t in kept:
            artists = t.get('artists') or [artist_name]
            if not db_cache.is_track_listened_soft_multi(t['name'], artists):
                new_unlistened.append(t)

        if new_unlistened:
            print(f"   {con.ok('🆕 непрослушанных:')} {con.highlight(str(len(new_unlistened)))}")
            new_tracks_total += len(new_unlistened)
        else:
            print(f"   {con.muted('🆕 непрослушанных: 0')}")

        collected.extend(new_unlistened)
        collected = deduplicate_tracks(collected)
        processed_ok += 1

    print()
    print("=" * 70)
    print(con.success_banner(" ✅ СЕССИЯ ЗАВЕРШЕНА "))
    print("=" * 70)
    print(f"   Обработано альбомов:    {con.ok(f'{processed_ok}/{len(batch)}')}")
    if new_tracks_total:
        print(f"   Найдено непрослушанных: {con.highlight(str(new_tracks_total))}")
    print(f"   Копилка (в сессии):     {con.highlight(str(len(collected)))}")
    if short_skipped_total:
        print(f"   ⏱️  Пропущено коротких:  {short_skipped_total}")
    if albums_skipped_network:
        print(f"   📡 Пропущено из-за сети: {con.warn(str(albums_skipped_network))}")
    print(f"   API-запросов сессии:    {con.api_counter(f' {reader.api_calls - session_start_api}/{MAX_SESSION_API_CALLS} ')}")
    print("=" * 70)

    return collected


# ========== MAIN ==========

def main():
    print("=" * 70)
    print(con.header("🎻 CLASSICAL DISCOVER — ПОСТЕПЕННОЕ ПРОНИКНОВЕНИЕ В КЛАССИКУ"))
    print("=" * 70)
    print(con.muted(f"ℹ️  Короткие треки (<{MIN_TRACK_DURATION_MS // 1000} сек) исключаются:"))
    print(con.muted("   Last.fm не скробблит их, они не могут быть найдены в БД."))
    print(con.muted("ℹ️  Live НЕ отсекаем — для классики это норма."))
    print(con.muted("ℹ️  Только album-группа (без single/compilation/appears_on)."))

    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)
    artist_cache = ArtistCache(reader)
    db_cache = DBCache()

    artist = find_artist(reader)
    if not artist:
        print(con.muted("\n👋 Отменено"))
        return

    artist_id = artist['id']
    artist_name = artist.get('name', 'Unknown')

    if not reader.db_connection:
        print(con.error("❌ Нет подключения к БД"))
        return

    print()
    print(con.header(f"📊 Загрузка данных из БД для '{artist_name}'..."))
    spinner = Spinner("Загрузка...")
    spinner.start()
    db_cache.refresh_for_artists(reader.db_connection, [artist_name])
    spinner.stop()
    artist_db_count = db_cache.count_tracks_for_artist(artist_name)
    print(f"   Прослушанных треков '{artist_name}' в БД: {con.highlight(str(artist_db_count))}")

    print()
    try:
        all_albums, from_cache = artist_cache.get_artist_albums(
            artist_id, include_groups='album',
        )
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке альбомов')))
        return
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране."))
        return
    except TransientNetworkError as e:
        print(con.api_error(f"📡 Сетевой сбой: {e}"))
        return

    if from_cache:
        print(f"📦 Список альбомов из кэша: {con.highlight(str(len(all_albums)))}")
    else:
        print(f"{con.ok('✅ Загружено и закэшировано:')} {con.highlight(str(len(all_albums)))} альбомов")

    if not all_albums:
        print(con.error("❌ Нет альбомов."))
        return

    all_albums.sort(key=lambda a: parse_album_release_year(a.get('release_date', '')))

    progress = load_classical_progress(artist_id)
    processed_ids = set(progress.get('processed_album_ids', []))
    completed_ids = set(progress.get('completed_album_ids', []))
    previous_role = progress.get('role')
    previous_direction = progress.get('batch_direction')

    in_progress = []
    if processed_ids and (processed_ids - completed_ids):
        print()
        print(con.muted("🔍 Проверка статуса ранее взятых альбомов..."))
        new_completed, in_progress = evaluate_albums_state(
            artist_name, processed_ids, completed_ids, all_albums,
            artist_cache, db_cache,
        )
        if new_completed:
            completed_ids.update(new_completed)
            save_classical_progress(
                artist_id, artist_name,
                previous_role or 'performer',
                processed_ids, completed_ids,
                direction=previous_direction,
            )
            print(f"   ✅ полностью прослушано с прошлого раза: {len(new_completed)}")

    # Сортировка in_progress по году (иначе — порядок из set, рандом)
    in_progress.sort(key=lambda x: parse_album_release_year(x[0].get('release_date', '')))

    n_completed = len(completed_ids)
    n_new = len(all_albums) - len(processed_ids)

    print()
    print(con.header(f"📊 Прогресс по '{artist_name}':"))
    print(f"   Всего альбомов:        {len(all_albums)}")
    print(f"   Полностью прослушано:  {con.ok(str(n_completed))}")
    print(f"   В работе (взяты):      {con.warn(str(len(in_progress)))}")
    print(f"   Ещё не брали:          {con.highlight(str(n_new))}")

    if not in_progress and n_new == 0:
        print(con.ok("\n✅ Все альбомы прослушаны!"))
        return

    mode = 'new'
    if in_progress:
        print()
        print(con.header(f"📌 В работе: {len(in_progress)} альбомов"))
        print(con.muted("   Взяты в плейлист, но не все треки прослушаны:"))
        for i, (album, listened, total) in enumerate(in_progress[:10], 1):
            year = parse_album_release_year(album.get('release_date', ''))
            print(f"   [{i:2}] {year} {truncate(album.get('name', '?'), 55)} ({listened}/{total})")
        if len(in_progress) > 10:
            print(con.muted(f"   ... и ещё {len(in_progress) - 10}"))

        print()
        print(con.header("   Что делаем?"))
        print("   [1] Продолжить с ними (проверить и показать не прослушанное)")
        if n_new > 0:
            print("   [2] Взять новые")
        print("   [3] Отменить")
        choice = input("\n👉 Выбор (Enter = 1): ").strip() or '1'

        if choice == '3':
            print(con.muted("❌ Отменено"))
            return
        elif choice == '1':
            mode = 'in_progress'
        elif choice == '2':
            mode = 'new'

    if mode == 'in_progress':
        batch = [a for a, _, _ in in_progress]
        role = previous_role or 'performer'
        direction = previous_direction or 'oldest_first'
    else:
        if n_new == 0:
            print(con.warn("⚠️  Новых альбомов нет — все уже брались."))
            return

        role = ask_artist_role(previous_role)

        candidates = [a for a in all_albums if a['id'] not in processed_ids]

        earliest_year = parse_album_release_year(candidates[0].get('release_date', '')) if candidates else 0
        latest_year = parse_album_release_year(candidates[-1].get('release_date', '')) if candidates else 0
        direction = ask_batch_direction(previous_direction, earliest_year, latest_year)

        batch_input = input(f"\nСколько взять? (Enter = {DEFAULT_BATCH_SIZE}): ").strip()
        try:
            batch_size = int(batch_input) if batch_input else DEFAULT_BATCH_SIZE
        except ValueError:
            batch_size = DEFAULT_BATCH_SIZE
        if batch_size <= 0:
            print(con.muted("❌ Отменено (введено 0)"))
            return

        batch = apply_direction(candidates, direction, batch_size)

    dir_label = {
        'oldest_first': 'от самых ранних',
        'newest_first': 'от самых поздних',
        'interleave': 'чередование',
    }[direction]

    print()
    print(con.header(f"📦 Партия: {len(batch)} альбомов"))
    print(con.muted(f"   Режим: {'в работе' if mode == 'in_progress' else 'новые'}, {dir_label}"))
    for i, a in enumerate(batch, 1):
        year = parse_album_release_year(a.get('release_date', ''))
        year_str = str(year) if year else "????"
        print(f"   [{i:2}] {year_str}  {truncate(a.get('name', '?'), 60)}")

    if input("\nПродолжить? (y/n): ").strip().lower() not in ['y', 'yes']:
        print(con.muted("❌ Отменено"))
        return

    print()
    print(con.header("🎻 Обработка партии..."))

    collected = process_batch(reader, artist_name, batch, artist_cache, db_cache)

    for a in batch:
        processed_ids.add(a['id'])

    new_completed2, _ = evaluate_albums_state(
        artist_name, processed_ids, completed_ids, all_albums,
        artist_cache, db_cache,
    )
    if new_completed2:
        completed_ids.update(new_completed2)

    save_classical_progress(
        artist_id, artist_name, role,
        processed_ids, completed_ids,
        direction=direction,
    )

    n_completed = len(completed_ids)
    n_in_progress = len(processed_ids) - n_completed
    n_new = len(all_albums) - len(processed_ids)
    print()
    print(con.header("📊 Итог:"))
    print(f"   Полностью прослушано:  {con.ok(str(n_completed))}")
    print(f"   В работе (взяты):      {con.warn(str(n_in_progress))}")
    print(f"   Ещё не брали:          {con.highlight(str(n_new))}")

    if collected:
        print()
        print(con.header(f"📋 НЕПРОСЛУШАННЫЕ ТРЕКИ (первые {min(20, len(collected))}):"))
        for i, t in enumerate(collected[:20], 1):
            name = truncate(t.get('name', ''), 70)
            print(f"   [{i:2}] {name}")
        if len(collected) > 20:
            print(con.muted(f"   ... и ещё {len(collected) - 20}"))

        if input("\nСоздать/дополнить плейлист? (y/n): ").strip().lower() in ['y', 'yes']:
            create_or_update_playlist(reader, artist_name, collected)
    else:
        print(con.muted("\n⚠️  Нет накопленных непрослушанных треков."))


if __name__ == "__main__":
    main()