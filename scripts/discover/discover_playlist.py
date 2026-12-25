#!/usr/bin/env python3
"""
Discover Playlist — работа с плейлистом Spotify.

v3.12: find_existing_playlist — нормализация имени (пробелы/регистр/тире)
  и повторный поиск с force_refresh=True, если плейлист не найден в кэше.

v3.11 (сессия 28): фикс Enter=200 (DEFAULT_TRACK_LIMIT применяется, если пусто),
  описание одной строкой через " · " (Spotify не принимает \n — 400 Bad Request),
  компактные метки (укладываемся в 300 символов лимита Spotify).

v3.10: update_playlist_description + параметр metadata.
v3.9: append с дедупом по URIs.
"""
import re
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from utils import console as con
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache

from scripts.discover.discover_config import (
    DEFAULT_TRACK_LIMIT,
    CHUNK_SIZE,
    PAUSE_BETWEEN_CHUNKS,
    parse_playlist_url,
)
from scripts.discover.discover_filters import prune_short_tracks
from scripts.discover.discover_dialogs import print_tracks_table


DESCRIPTION_MAX_LEN = 300  # лимит Spotify


def _normalize_playlist_name(name: str) -> str:
    """Нормализует название плейлиста для надёжного сравнения."""
    text = (name or "").strip().lower()
    text = re.sub(r"[—–\-]+", "-", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _match_playlist(playlists: List[Dict], playlist_name: str) -> Optional[Dict]:
    # Сначала точное совпадение
    for p in playlists:
        if p.get('name', '') == playlist_name:
            return p
    # Затем нормализованное (регистр, пробелы, тип тире)
    target = _normalize_playlist_name(playlist_name)
    for p in playlists:
        if _normalize_playlist_name(p.get('name', '')) == target:
            return p
    return None


def find_existing_playlist(reader, playlist_name: str) -> Optional[Dict]:
    # 1. Быстрый поиск по кэшу
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    found = _match_playlist(playlists, playlist_name)
    if found:
        return found

    # 2. Если в кэше нет — обновляем список плейлистов из Spotify один раз
    try:
        print(con.muted(f"🔄 Плейлист '{playlist_name}' не найден в кэше — обновляю список из Spotify..."))
        playlists = reader.get_user_playlists(force_refresh=True, owned_only=True)
        return _match_playlist(playlists, playlist_name)
    except Exception as e:
        print(con.warn(f"⚠️  Не удалось обновить список плейлистов: {e}"))
        return None


def _upload_track_uris(reader, playlist_id: str, uris: List[str]) -> bool:
    if not uris:
        return False

    print(f"\n{con.header('📤 Добавление')} {len(uris)} треков в плейлист...")
    total_chunks = (len(uris) + CHUNK_SIZE - 1) // CHUNK_SIZE
    pb = ProgressBar(len(uris),
                     prefix=f'➕ Добавление ({total_chunks} чанков)',
                     suffix='треков')

    try:
        for i in range(0, len(uris), CHUNK_SIZE):
            chunk = uris[i:i + CHUNK_SIZE]
            reader.sp.playlist_add_items(playlist_id, chunk)
            reader.api_calls += 1
            pb.update(i + len(chunk))
            if i + CHUNK_SIZE < len(uris):
                time.sleep(PAUSE_BETWEEN_CHUNKS)
        pb.finish(con.ok(f"✅ Добавлено {len(uris)} треков"))
        return True
    except Exception as e:
        pb.finish(con.error("❌ Ошибка"))
        print(con.error(f"❌ {e}"))
        return False


def add_tracks_to_playlist(reader, playlist_id: str, tracks: List[Dict]) -> bool:
    uris = [f"spotify:track:{t['track_id']}" for t in tracks if t.get('track_id')]
    if not uris:
        print(con.warn("⚠️ Нет треков для добавления"))
        return False
    return _upload_track_uris(reader, playlist_id, uris)


def append_tracks_to_playlist(reader, playlist_id: str,
                              tracks: List[Dict]) -> Tuple[int, int, List[Dict]]:
    try:
        existing = reader.get_playlist_tracks(playlist_id, force_refresh=True)
    except Exception as e:
        print(con.error(f"❌ Не удалось получить существующие треки: {e}"))
        return 0, 0, tracks

    existing_uris = set()
    for t in existing:
        tid = t.get('track_id') if isinstance(t, dict) else None
        if tid:
            existing_uris.add(f"spotify:track:{tid}")

    new_tracks: List[Dict] = []
    skipped = 0
    for t in tracks:
        tid = t.get('track_id')
        if not tid:
            continue
        uri = f"spotify:track:{tid}"
        if uri in existing_uris:
            skipped += 1
        else:
            new_tracks.append(t)
            existing_uris.add(uri)

    if skipped:
        print(con.muted(f"ℹ️  Уже есть в плейлисте: {skipped}"))
    if not new_tracks:
        print(con.warn("⚠️  Новых треков нет — плейлист не изменён."))
        return 0, skipped, list(existing)

    uris_to_add = [f"spotify:track:{t['track_id']}" for t in new_tracks]
    _upload_track_uris(reader, playlist_id, uris_to_add)

    combined = list(existing) + new_tracks
    return len(new_tracks), skipped, combined


def clear_playlist(reader, playlist_id: str) -> bool:
    spinner = Spinner("Получение текущего состояния...")
    spinner.start()
    current = reader.get_playlist_tracks(playlist_id, force_refresh=True)
    spinner.stop()

    if not current:
        return True

    uris = [f"spotify:track:{t['track_id']}" for t in current if t.get('track_id')]
    print(f"   Удаление {len(uris)} существующих треков...")

    for i in range(0, len(uris), CHUNK_SIZE):
        chunk = uris[i:i + CHUNK_SIZE]
        try:
            reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
            reader.api_calls += 1
        except Exception as e:
            print(con.error(f"⚠️ Ошибка удаления: {e}"))
            return False
        if i + CHUNK_SIZE < len(uris):
            time.sleep(PAUSE_BETWEEN_CHUNKS)
    return True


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

            if _normalize_playlist_name(actual_name) != _normalize_playlist_name(playlist_name):
                print(con.warn("⚠️  Название не совпадает с ожидаемым:"))
                print(con.muted(f"     ожидалось:  {playlist_name}"))
                print(con.muted(f"     фактически: {actual_name}"))
                if input("   Это тот плейлист? (y/n): ").strip().lower() not in ['y', 'yes']:
                    continue

            return playlist_id
        except Exception as e:
            print(con.error(f"❌ Не удалось получить плейлист: {e}"))


def _ask_playlist_action() -> str:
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


def update_playlist_description(reader, playlist_id: str,
                                metadata: Dict,
                                tracks_count: int,
                                append_stats: Optional[Tuple[int, int]] = None) -> bool:
    """
    v3.11: описание одной строкой, метки компактные, ≤300 символов.

    metadata: mode_key, mode_short, filter_label, direction_label,
              batch_size, total_albums, processed_in_session.
    """
    updated_at = datetime.now().strftime('%Y-%m-%d %H:%M')

    parts = []
    parts.append(f"[{metadata['mode_key']}] {metadata['mode_short']}")
    parts.append(f"Фильтр: {metadata['filter_label']}")
    parts.append(f"Порядок: {metadata['direction_label']}")
    parts.append(f"Партия: {metadata['processed_in_session']}/{metadata['total_albums']}")
    if append_stats is not None:
        added, skipped = append_stats
        if skipped:
            parts.append(f"Заливка: +{added} (проп. {skipped})")
        else:
            parts.append(f"Заливка: +{added}")
    else:
        parts.append("Заливка: Заменить")
    parts.append(f"Треков: {tracks_count}")
    parts.append(f"🔄 {updated_at}")

    description = " · ".join(parts)
    if len(description) > DESCRIPTION_MAX_LEN:
        description = description[:DESCRIPTION_MAX_LEN - 3] + "..."

    try:
        reader.sp.playlist_change_details(playlist_id, description=description)
        reader.api_calls += 1
        print(con.muted(f"   📝 Описание плейлиста обновлено ({len(description)}/{DESCRIPTION_MAX_LEN})"))
        return True
    except Exception as e:
        print(con.warn(f"   ⚠️  Не удалось обновить описание: {e}"))
        return False


def create_or_update_playlist(reader, artist_name: str, tracks: List[Dict],
                              metadata: Optional[Dict] = None):
    tracks, short_removed = prune_short_tracks(tracks)
    if short_removed:
        print(con.warn(f"⏱️  Отфильтровано коротких треков: {short_removed}"))

    if not tracks:
        print(con.warn("⚠️ Нет треков для плейлиста."))
        return None

    print_tracks_table(tracks, max_show=20)

    if len(tracks) > DEFAULT_TRACK_LIMIT:
        print(f"\n{con.warn(f'⚠️  Треков больше {DEFAULT_TRACK_LIMIT}')}")
        limit_input = input(
            f"Сколько взять? (Enter = {DEFAULT_TRACK_LIMIT}, "
            f"или 1-{len(tracks)}): "
        ).strip()
        # v3.11: пустой Enter → DEFAULT_TRACK_LIMIT (было — ничего не делалось)
        if not limit_input:
            tracks = tracks[:DEFAULT_TRACK_LIMIT]
            print(con.ok(f"✅ Отобрано {len(tracks)} (по умолчанию)"))
        else:
            try:
                limit = max(1, min(int(limit_input), len(tracks)))
                tracks = tracks[:limit]
                print(con.ok(f"✅ Отобрано {len(tracks)}"))
            except ValueError:
                tracks = tracks[:DEFAULT_TRACK_LIMIT]
                print(con.ok(f"✅ Отобрано {len(tracks)} (по умолчанию, ввод не распознан)"))

    playlist_name = f"{artist_name} — Discover Artist"
    existing = find_existing_playlist(reader, playlist_name)
    playlist_id: Optional[str] = None
    tracks_for_cache = tracks
    append_stats: Optional[Tuple[int, int]] = None

    if existing:
        playlist_id = existing['id']
        existing_count = 0
        if isinstance(existing.get('tracks'), dict):
            existing_count = existing['tracks'].get('total', 0) or 0
        count_str = f" ({existing_count} треков)" if existing_count else ""

        print()
        print(con.warn(f"⚠️  Плейлист '{playlist_name}' уже существует.{count_str}"))
        action = _ask_playlist_action()

        if action == '1':
            added, skipped, tracks_for_cache = append_tracks_to_playlist(
                reader, playlist_id, tracks
            )
            append_stats = (added, skipped)
        elif action == '2':
            if not clear_playlist(reader, playlist_id):
                return None
            add_tracks_to_playlist(reader, playlist_id, tracks)
            tracks_for_cache = tracks
        else:
            return None
    else:
        playlist_id = prompt_for_playlist_id(reader, playlist_name)
        if not playlist_id:
            print(con.muted("\n❌ Отменено (плейлист не указан)"))
            return None

        existing_tracks = reader.get_playlist_tracks(playlist_id, force_refresh=True)
        if existing_tracks:
            print(con.warn(f"\n⚠️  В плейлисте уже {len(existing_tracks)} треков."))
            action = _ask_playlist_action()

            if action == '1':
                added, skipped, tracks_for_cache = append_tracks_to_playlist(
                    reader, playlist_id, tracks
                )
                append_stats = (added, skipped)
            elif action == '2':
                if not clear_playlist(reader, playlist_id):
                    return None
                add_tracks_to_playlist(reader, playlist_id, tracks)
                tracks_for_cache = tracks
            else:
                return None
        else:
            confirm = input(f"\nЗаполнить его {len(tracks)} треками? (y/n): ").strip().lower()
            if confirm not in ['y', 'yes']:
                return None
            add_tracks_to_playlist(reader, playlist_id, tracks)
            tracks_for_cache = tracks

    if playlist_id:
        print()
        print(con.success_banner(" ✅ ГОТОВО "))
        print(f"   Плейлист: {playlist_name}")
        print(f"   URL: {con.highlight(f'https://open.spotify.com/playlist/{playlist_id}')}")
        if append_stats is not None:
            added, skipped = append_stats
            print(f"   Добавлено треков: {con.highlight(str(added))}")
            if skipped:
                print(f"   Пропущено (уже были): {con.muted(str(skipped))}")
        else:
            print(f"   Треков: {con.highlight(str(len(tracks)))}")

        PlaylistCache().save_playlist_tracks(playlist_id, playlist_name, tracks_for_cache)

        if metadata is not None:
            update_playlist_description(
                reader, playlist_id, metadata,
                tracks_count=len(tracks_for_cache),
                append_stats=append_stats,
            )
    return playlist_id
