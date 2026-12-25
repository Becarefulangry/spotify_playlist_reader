#!/usr/bin/env python3
"""
Classical Playlist — работа с Spotify-плейлистом.

v5.1 (сессия 23): фикс [2] Заменить.

Проблема v5.0:
  create_or_update_playlist вызывал add_tracks_to_playlist для всех путей,
  а add_tracks_to_playlist дедупал через get_playlist_track_ids. После
  _clear_playlist кэш get_playlist_tracks не инвалидируется → все треки
  считаются «уже в плейлисте» → 0 added. Пользователь видел «✅ ГОТОВО»,
  плейлист оставался пустым.

Решение (по образцу discover_playlist v3.9):
  - _upload_track_uris: общая заливка чанками, без дедупа.
  - add_tracks_to_playlist: БЕЗ дедупа. Для replace-after-clear и пустых.
  - append_tracks_to_playlist: С дедупом. Для [1] Дополнить.
  - _clear_playlist: вынесено в helper.
  - create_or_update_playlist: 3-way [1] Дополнить / [2] Заменить /
    [3] Отмена в ОБОИХ путях (owned и ручной ввод ссылки).
"""
import time
from typing import Dict, List, Optional, Set

from utils import console as con
from utils.progress_bar import Spinner, ProgressBar

from .classical_config import (
    CHUNK_SIZE,
    PAUSE_BETWEEN_CHUNKS,
    parse_playlist_url,
)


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


def _upload_track_uris(reader, playlist_id: str, uris: List[str]) -> int:
    """Общая заливка URIs чанками с паузой. Без дедупа. Возвращает added."""
    if not uris:
        return 0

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


def add_tracks_to_playlist(reader, playlist_id: str, tracks: List[Dict]) -> int:
    """
    БЕЗ дедупа. Используется после _clear_playlist (replace)
    и для заполнения пустого плейлиста.
    """
    uris = [f"spotify:track:{t['track_id']}" for t in tracks if t.get('track_id')]
    if not uris:
        print(con.warn("⚠️ Нет треков для добавления"))
        return 0
    return _upload_track_uris(reader, playlist_id, uris)


def append_tracks_to_playlist(reader, playlist_id: str, tracks: List[Dict]) -> int:
    """
    С дедупом по track_id. Используется для [1] Дополнить.
    Возвращает число реально добавленных.
    """
    existing_ids = get_playlist_track_ids(reader, playlist_id)
    new_tracks = [t for t in tracks if t.get('track_id') and t['track_id'] not in existing_ids]
    skipped = len(tracks) - len(new_tracks)
    if skipped:
        print(con.muted(f"   (пропущено уже в плейлисте: {skipped})"))

    if not new_tracks:
        print(con.warn("⚠️ Все треки уже в плейлисте."))
        return 0

    uris = [f"spotify:track:{t['track_id']}" for t in new_tracks]
    return _upload_track_uris(reader, playlist_id, uris)


def _clear_playlist(reader, playlist_id: str) -> bool:
    """Удаляет все треки. Возвращает True при успехе."""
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


def _ask_playlist_action() -> str:
    """3-way выбор для непустого плейлиста. Enter = '1' (безопасно, не стирает)."""
    print("   [1] Дополнить (добавить только новые треки в конец)")
    print("   [2] Заменить (очистить и заполнить заново)")
    print("   [3] Отменить")
    while True:
        action = input("\n👉 Выбор (Enter = 1): ").strip()
        if not action:
            action = '1'
        if action in ('1', '2', '3'):
            return action
        print(con.error("❌ Введите 1, 2 или 3"))


def create_or_update_playlist(reader, artist_name: str, tracks: List[Dict]):
    if not tracks:
        print(con.warn("⚠️ Нет треков для плейлиста."))
        return

    playlist_name = f"{artist_name} — Classical Discover"
    existing = find_existing_playlist(reader, playlist_name)
    playlist_id: Optional[str] = None
    added = 0

    if existing:
        playlist_id = existing['id']
        existing_count = 0
        if isinstance(existing.get('tracks'), dict):
            existing_count = existing['tracks'].get('total', 0) or 0
        count_str = f" ({existing_count} треков)" if existing_count else ""

        print()
        print(con.warn(f"⚠️  Плейлист '{playlist_name}' уже существует.{count_str}"))
        action = _ask_playlist_action()

        if action == '3':
            return
        if action == '1':
            added = append_tracks_to_playlist(reader, playlist_id, tracks)
        else:  # '2'
            if not _clear_playlist(reader, playlist_id):
                return
            added = add_tracks_to_playlist(reader, playlist_id, tracks)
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
            action = _ask_playlist_action()

            if action == '3':
                return
            if action == '1':
                added = append_tracks_to_playlist(reader, playlist_id, tracks)
            else:  # '2'
                if not _clear_playlist(reader, playlist_id):
                    return
                added = add_tracks_to_playlist(reader, playlist_id, tracks)
        else:
            # Пустой — просто добавляем без дедупа
            added = add_tracks_to_playlist(reader, playlist_id, tracks)

    print()
    print(con.success_banner(" ✅ ГОТОВО "))
    print(f"   Плейлист: {playlist_name}")
    print(f"   URL: {con.highlight(f'https://open.spotify.com/playlist/{playlist_id}')}")
    print(f"   Добавлено треков: {con.highlight(str(added))}")