#!/usr/bin/env python3
"""
Discover Playlist — работа с плейлистом Spotify.

Содержит:
- find_existing_playlist: поиск плейлиста по имени среди owned.
- add_tracks_to_playlist: заливка чанками с паузой.
- clear_playlist: очистка существующего плейлиста.
- prompt_for_playlist_id: ввод ссылки на вручную созданный плейлист
  (нет scope playlist-modify-private, user_playlist_create = 403).
- create_or_update_playlist: главный сценарий «создать/обновить/добавить».

Перенесено из discover_artist.py v3.5 без изменения логики.
"""
import time
from typing import Dict, List, Optional

from utils import console as con
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache

from discover_config import (
    DEFAULT_TRACK_LIMIT,
    CHUNK_SIZE,
    PAUSE_BETWEEN_CHUNKS,
    parse_playlist_url,
)
from discover_filters import prune_short_tracks
from discover_dialogs import print_tracks_table


def find_existing_playlist(reader, playlist_name: str) -> Optional[Dict]:
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    for p in playlists:
        if p.get('name', '') == playlist_name:
            return p
    return None


def add_tracks_to_playlist(reader, playlist_id: str, tracks: List[Dict]) -> bool:
    uris = [f"spotify:track:{t['track_id']}" for t in tracks if t.get('track_id')]
    if not uris:
        print(con.warn("⚠️ Нет треков для добавления"))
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
    tracks, short_removed = prune_short_tracks(tracks)
    if short_removed:
        print(con.warn(f"⏱️  Отфильтровано коротких треков: {short_removed}"))

    if not tracks:
        print(con.warn("⚠️ Нет треков для плейлиста."))
        return None

    print_tracks_table(tracks, max_show=20)

    if len(tracks) > DEFAULT_TRACK_LIMIT:
        print(f"\n{con.warn(f'⚠️  Треков больше {DEFAULT_TRACK_LIMIT}')}")
        limit_input = input(f"Сколько взять? (Enter = {DEFAULT_TRACK_LIMIT}, или 1-{len(tracks)}): ").strip()
        if limit_input:
            try:
                limit = max(1, min(int(limit_input), len(tracks)))
                tracks = tracks[:limit]
                print(con.ok(f"✅ Отобрано {len(tracks)}"))
            except ValueError:
                tracks = tracks[:DEFAULT_TRACK_LIMIT]

    playlist_name = f"{artist_name} — Discover Artist"
    existing = find_existing_playlist(reader, playlist_name)

    if existing:
        print()
        print(con.warn(f"⚠️  Плейлист '{playlist_name}' уже существует."))
        print("   [1] Добавить треки в существующий")
        print("   [2] Заменить содержимое")
        print("   [3] Отменить")

        action = input("\n👉 Выбор: ").strip()
        if action == '1':
            add_tracks_to_playlist(reader, existing['id'], tracks)
            playlist_id = existing['id']
        elif action == '2':
            if not clear_playlist(reader, existing['id']):
                return None
            add_tracks_to_playlist(reader, existing['id'], tracks)
            playlist_id = existing['id']
        else:
            return None
    else:
        # Не пробуем API (нет scope playlist-modify-private, всегда 403) —
        # сразу просим ссылку на вручную созданный плейлист.
        playlist_id = prompt_for_playlist_id(reader, playlist_name)
        if not playlist_id:
            print(con.muted("\n❌ Отменено (плейлист не указан)"))
            return None
        existing_tracks = reader.get_playlist_tracks(playlist_id, force_refresh=True)
        if existing_tracks:
            print(con.warn(f"\n⚠️  В плейлисте уже {len(existing_tracks)} треков."))
            if input("Очистить его? (y/n): ").strip().lower() not in ['y', 'yes']:
                return None
            if not clear_playlist(reader, playlist_id):
                return None
        confirm = input(f"\nЗаполнить его {len(tracks)} треками? (y/n): ").strip().lower()
        if confirm not in ['y', 'yes']:
            return None
        add_tracks_to_playlist(reader, playlist_id, tracks)

    if playlist_id:
        print()
        print(con.success_banner(" ✅ ГОТОВО "))
        print(f"   Плейлист: {playlist_name}")
        print(f"   URL: {con.highlight(f'https://open.spotify.com/playlist/{playlist_id}')}")
        print(f"   Треков: {con.highlight(str(len(tracks)))}")

        PlaylistCache().save_playlist_tracks(playlist_id, playlist_name, tracks)
    return playlist_id