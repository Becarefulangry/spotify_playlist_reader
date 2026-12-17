#!/usr/bin/env python3
"""
Поиск и удаление дубликатов треков в плейлисте
(жёсткое совпадение по артист+название, независимо от альбома)
ЗАМЕНЯЕТ ТРЕКИ В СУЩЕСТВУЮЩЕМ ПЛЕЙЛИСТЕ (удаляет все и добавляет уникальные)
С системой бэкапов (без проверки через API — tracks.total ненадёжен)
"""
import sys
import os
import re
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache
from utils.playlist_description import update_after_dedup_description

# ========== НАСТРОЙКИ ==========
CHUNK_SIZE = 100              # Размер пачки
PAUSE_BETWEEN_CHUNKS = 1.5    # Пауза между пачками (сек)
DURATION_TOLERANCE_MS = 2000  # Допуск по длительности (мс) при consider_duration=True
# ==============================


def get_primary_artist(track):
    artists = track.get('artists', [])
    if artists and len(artists) > 0:
        return artists[0].strip()
    return ''


def is_playlist_url(text):
    patterns = [
        r'open\.spotify\.com/playlist/([a-zA-Z0-9]+)',
        r'spotify:playlist:([a-zA-Z0-9]+)',
        r'playlist/([a-zA-Z0-9]+)',
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return None


def format_duration(ms):
    seconds = ms // 1000
    minutes = seconds // 60
    seconds = seconds % 60
    return f"{minutes}:{seconds:02d}"


def _is_same_track_occurrence(track, kept_track, consider_duration=False):
    if not consider_duration:
        return True
    d1 = track.get('duration_ms', 0) or 0
    d2 = kept_track.get('duration_ms', 0) or 0
    return abs(d1 - d2) <= DURATION_TOLERANCE_MS


def find_duplicates(tracks, consider_duration=False):
    """
    Группирует треки по (artist.lower(), name.lower()).
    Если consider_duration=True — трек считается дублем к уже сохранённому
    в этой же группе, если разница длительностей <= DURATION_TOLERANCE_MS.
    """
    kept_by_base_key = {}   # base_key -> list[tuple[idx, track]]
    duplicates = {}         # group_key -> list[idx]

    for idx, track in enumerate(tracks):
        artist = get_primary_artist(track)
        name = track.get('name', '').strip()

        if not artist or not name:
            continue

        base_key = f"{artist.lower()}|{name.lower()}"
        kept_list = kept_by_base_key.setdefault(base_key, [])

        matched_kept_idx = None
        for kept_idx, kept_track in kept_list:
            if _is_same_track_occurrence(track, kept_track, consider_duration=consider_duration):
                matched_kept_idx = kept_idx
                break

        if matched_kept_idx is not None:
            group_key = f"{base_key}#{matched_kept_idx}"
            if group_key not in duplicates:
                duplicates[group_key] = [matched_kept_idx]
            duplicates[group_key].append(idx)
        else:
            kept_list.append((idx, track))

    return duplicates


def collect_unique_tracks(tracks, consider_duration=False):
    """Возвращает список уникальных треков в исходном порядке."""
    kept_by_base_key = {}
    unique_tracks = []

    for track in tracks:
        artist = get_primary_artist(track)
        name = track.get('name', '').strip()

        if not artist or not name:
            unique_tracks.append(track)
            continue

        base_key = f"{artist.lower()}|{name.lower()}"
        kept_list = kept_by_base_key.setdefault(base_key, [])

        is_dup = any(
            _is_same_track_occurrence(track, kept_track, consider_duration=consider_duration)
            for _, kept_track in kept_list
        )

        if not is_dup:
            kept_list.append((len(unique_tracks), track))
            unique_tracks.append(track)

    return unique_tracks


def print_duplicates_list(original_tracks, duplicates, consider_duration=False, show_all=False):
    total_groups = len(duplicates)
    if total_groups == 0:
        return

    if consider_duration:
        line_width = 135
        print("\n📋 ДЕТАЛЬНЫЙ СПИСОК ДУБЛИКАТОВ:")
        print("-" * line_width)
        print(f"  {'№':<4} {'Название':<40} | {'Артист':<25} | {'Альбом':<30} | {'Длит.':<10} | {'Статус'}")
        print("-" * line_width)
    else:
        line_width = 120
        print("\n📋 ДЕТАЛЬНЫЙ СПИСОК ДУБЛИКАТОВ:")
        print("-" * line_width)
        print(f"  {'№':<4} {'Название':<40} | {'Артист':<25} | {'Альбом':<30} | {'Статус'}")
        print("-" * line_width)

    def print_group(group_idx, key, indices):
        sorted_indices = sorted(indices)
        print(f"\n  🔄 Группа #{group_idx} (всего {len(sorted_indices)} вхождений):")
        for i, idx in enumerate(sorted_indices):
            track = original_tracks[idx]
            artist = get_primary_artist(track)
            is_original = (i == 0)
            status = "✅ ОРИГИНАЛ (останется)" if is_original else "🗑️ ДУБЛИКАТ (будет удалён)"
            duration_str = format_duration(track.get('duration_ms', 0)) if consider_duration else ""
            if consider_duration:
                print(f"    [{idx + 1:3}] {track.get('name', 'Неизвестный трек')[:40]:40} | {artist[:25]:25} | {track.get('album', 'Неизвестный альбом')[:30]:30} | {duration_str:>10} | {status}")
            else:
                print(f"    [{idx + 1:3}] {track.get('name', 'Неизвестный трек')[:40]:40} | {artist[:25]:25} | {track.get('album', 'Неизвестный альбом')[:30]:30} | {status}")

    if total_groups <= 5 or show_all:
        for group_idx, (key, indices) in enumerate(duplicates.items(), 1):
            print_group(group_idx, key, indices)
        print("-" * line_width)
        return

    for group_idx, (key, indices) in enumerate(duplicates.items(), 1):
        if group_idx > 5:
            break
        print_group(group_idx, key, indices)

    print(f"\n  ... и еще {total_groups - 5} групп дубликатов (показаны первые 5)")
    print("\n💡 Хотите увидеть полный список всех групп?")
    show_all_input = input("   Показать все группы? (y/n): ").strip().lower()
    if show_all_input in ['y', 'yes']:
        print("\n" * 2)
        print_duplicates_list(original_tracks, duplicates, consider_duration, show_all=True)
    else:
        print("-" * line_width)


def replace_tracks_with_progress(reader, playlist_id, all_uris, unique_uris):
    """
    Удаляет все треки и добавляет уникальные с двумя компактными прогресс-барами.
    Возвращает True в случае успеха.
    """
    # ===== УДАЛЕНИЕ =====
    if all_uris:
        total_chunks = (len(all_uris) + CHUNK_SIZE - 1) // CHUNK_SIZE
        pb = ProgressBar(
            len(all_uris),
            prefix=f'🗑️  Удаление ({total_chunks} чанков)',
            suffix='треков'
        )
        for i in range(0, len(all_uris), CHUNK_SIZE):
            chunk = all_uris[i:i+CHUNK_SIZE]
            reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
            pb.update(i + len(chunk))
            if i + CHUNK_SIZE < len(all_uris):
                time.sleep(PAUSE_BETWEEN_CHUNKS)
        pb.finish(f"✅ Удалено {len(all_uris)} треков")
    else:
        print("   Плейлист пуст, удалять нечего.")

    # ===== ДОБАВЛЕНИЕ =====
    if unique_uris:
        total_chunks = (len(unique_uris) + CHUNK_SIZE - 1) // CHUNK_SIZE
        pb = ProgressBar(
            len(unique_uris),
            prefix=f'➕ Добавление ({total_chunks} чанков)',
            suffix='треков'
        )
        for i in range(0, len(unique_uris), CHUNK_SIZE):
            chunk = unique_uris[i:i+CHUNK_SIZE]
            reader.sp.playlist_add_items(playlist_id, chunk)
            pb.update(i + len(chunk))
            if i + CHUNK_SIZE < len(unique_uris):
                time.sleep(PAUSE_BETWEEN_CHUNKS)
        pb.finish(f"✅ Добавлено {len(unique_uris)} треков")
    else:
        print("   Нет треков для добавления.")

    return True


def dedup_playlist(playlist_input, dry_run=True, unique_tracks=None,
                   original_tracks=None, consider_duration=False,
                   current_description=None):
    if dry_run:
        print("\n" + "=" * 70)
        print("🔄 ПОИСК И УДАЛЕНИЕ ДУБЛИКАТОВ (DRY RUN)")
        print("=" * 70)
    else:
        print("\n" + "=" * 70)
        print("🔄 ПОИСК И УДАЛЕНИЕ ДУБЛИКАТОВ (ЗАМЕНА ТРЕКОВ В ПЛЕЙЛИСТЕ)")
        print("=" * 70)

    reader = SpotifyPlaylistReader(quiet=True)
    playlist_cache = PlaylistCache()

    playlist_id = is_playlist_url(playlist_input)
    if not playlist_id:
        print(f"\n🔍 Поиск плейлиста по названию: {playlist_input}")
        playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
        found = [p for p in playlists if playlist_input.lower() in p.get('name', '').lower()]
        if not found:
            print(f"❌ Плейлист '{playlist_input}' не найден")
            return False
        if len(found) > 1:
            for i, p in enumerate(found, 1):
                name = p.get('name', 'Без названия')
                owner = p.get('owner', {}).get('display_name', 'Неизвестно')
                track_count = p.get('tracks', {}).get('total', 0)
                print(f"  [{i}] {name} (владелец: {owner}, треков: {track_count})")
            choice = input("\n👉 Выберите номер плейлиста: ").strip()
            if not choice.isdigit() or int(choice) < 1 or int(choice) > len(found):
                print("❌ Неверный выбор")
                return False
            playlist = found[int(choice) - 1]
        else:
            playlist = found[0]
        playlist_id = playlist.get('id')
        playlist_name = playlist.get('name', 'Без названия')
        is_public = playlist.get('public', False)
        current_description = playlist.get('description')
        print(f"✅ Выбран плейлист: {playlist_name}")
    else:
        print(f"\n🔗 Используем ID плейлиста: {playlist_id}")
        try:
            playlist = reader.sp.playlist(playlist_id)
            reader.api_calls += 1
            playlist_name = playlist.get('name', 'Без названия')
            is_public = playlist.get('public', False)
            current_description = playlist.get('description')
            print(f"✅ Название плейлиста: {playlist_name}")
        except Exception as e:
            print(f"⚠️ Не удалось получить информацию: {e}")
            playlist_name = 'Неизвестный плейлист'
            is_public = False

    if original_tracks is None:
        print(f"\n📥 Загрузка треков из плейлиста...")
        spinner = Spinner("Загрузка треков...")
        spinner.start()
        original_tracks = reader.get_playlist_tracks(playlist_id, force_refresh=True)
        spinner.stop()
        if not original_tracks:
            print("❌ Не удалось загрузить треки")
            return False
        print(f"✅ Загружено {len(original_tracks)} треков")
    else:
        print(f"\n📦 Используем уже загруженные оригинальные треки ({len(original_tracks)} шт.)")

    if unique_tracks is None:
        if dry_run:
            consider_input = input("\n🔍 Учитывать длительность трека при поиске дубликатов? (y/n): ").strip().lower()
            consider_duration = consider_input in ['y', 'yes']

        duplicates = find_duplicates(original_tracks, consider_duration=consider_duration)
        if not duplicates:
            print("\n✅ Дубликатов не найдено! Все треки уникальны.")
            return True

        duplicate_count = sum(len(indices) - 1 for indices in duplicates.values())
        print(f"\n📊 Найдено {len(duplicates)} групп дубликатов, всего дублей: {duplicate_count}")

        unique_tracks = collect_unique_tracks(original_tracks, consider_duration=consider_duration)

        print(f"\n📊 Уникальных треков: {len(unique_tracks)} (было {len(original_tracks)})")

        if dry_run:
            print_duplicates_list(original_tracks, duplicates, consider_duration, show_all=False)

            print("\n📊 ИТОГ:")
            print(f"   Всего треков в плейлисте: {len(original_tracks)}")
            print(f"   Уникальных треков: {len(unique_tracks)}")
            print(f"   Будет удалено дубликатов: {duplicate_count}")

            print("\n✅ DRY RUN: будет заменено содержимое плейлиста на уникальные треки")
            print("   (оригиналы останутся, дубликаты исчезнут)")
            return {
                'unique_tracks': unique_tracks,
                'original_tracks': original_tracks,
                'playlist_id': playlist_id,
                'playlist_name': playlist_name,
                'is_public': is_public,
                'duplicate_count': duplicate_count,
                'duplicates': duplicates,
                'total_original': len(original_tracks),
                'total_unique': len(unique_tracks),
                'consider_duration': consider_duration,
                'current_description': current_description,
            }
    else:
        print(f"\n📦 Используем уже подготовленные уникальные треки ({len(unique_tracks)} шт.)")
        if dry_run:
            return True

    # ========== РЕАЛЬНАЯ ЗАМЕНА ТРЕКОВ ==========
    print(f"\n🔄 Замена треков в плейлисте '{playlist_name}'...")

    # БЭКАП
    print("   💾 Создание резервной копии плейлиста...")
    backup_path = playlist_cache.create_backup(
        playlist_id, playlist_name, original_tracks, operation='dedup'
    )
    print(f"   ✅ Бэкап сохранён: {os.path.basename(backup_path)}")
    print(f"      Треков в бэкапе: {len(original_tracks)}")

    try:
        all_uris = [f"spotify:track:{t['track_id']}" for t in original_tracks if t.get('track_id')]
        unique_uris = [f"spotify:track:{t['track_id']}" for t in unique_tracks if t.get('track_id')]

        print()
        replace_tracks_with_progress(reader, playlist_id, all_uris, unique_uris)

        # Обновляем кэш
        playlist_cache.save_playlist_tracks(playlist_id, playlist_name, unique_tracks)

        # Помечаем бэкап как success
        playlist_cache.confirm_backup(playlist_id)

        removed_count = len(original_tracks) - len(unique_tracks)
        update_after_dedup_description(
            reader,
            playlist_id,
            tracks_count=len(unique_tracks),
            removed_count=removed_count,
            current_description=current_description,
        )

        print(f"\n✅ Плейлист '{playlist_name}' обновлён! Дубликаты удалены.")
        print(f"   Было: {len(original_tracks)} треков")
        print(f"   Стало: {len(unique_tracks)} уникальных треков")
        print(f"   Удалено дубликатов: {removed_count}")
        print(f"💾 Бэкап помечен как 'success' (удалится при выходе)")
        return True

    except KeyboardInterrupt:
        print(f"\n\n⚠️ Прервано пользователем!")
        print(f"💾 БЭКАП СОХРАНЁН: {backup_path}")
        print(f"   Статус: pending (не удалён).")
        print(f"   Восстановить можно через меню (пункт 6).")
        return False

    except Exception as e:
        print(f"\n❌ ОШИБКА при замене треков: {e}")
        print(f"\n💾 БЭКАП СОХРАНЁН: {backup_path}")
        print(f"   Статус: pending (не удалён).")
        print(f"   Восстановить можно через меню (пункт 6).")
        return False


def main():
    print("=" * 70)
    print("🔄 ПОИСК И УДАЛЕНИЕ ДУБЛИКАТОВ")
    print("=" * 70)
    print("\n💡 Введите ссылку, ID или название плейлиста")
    print("   (Плейлист будет полностью заменён на уникальные треки)")
    print("   Перед заменой автоматически создаётся бэкап.")
    print("-" * 70)

    reader = SpotifyPlaylistReader(quiet=True)
    print("\n📁 Загрузка списка плейлистов...")
    spinner = Spinner("Загрузка...")
    spinner.start()
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    spinner.stop(f"✅ Загружено {len(playlists)} плейлистов")
    print("-" * 70)

    while True:
        try:
            query = input("\n🔍 Поиск (или 'e' для выхода): ").strip()
            if query.lower() in ['exit', 'quit', 'q', 'e']:
                print("👋 До свидания!")
                break
            if not query:
                continue

            result = dedup_playlist(query, dry_run=True)
            if result and isinstance(result, dict):
                print("\n" + "-" * 70)
                response = input("Заменить содержимое плейлиста на уникальные треки? (y/n): ").strip().lower()
                if response in ['y', 'yes']:
                    dedup_playlist(
                        query,
                        dry_run=False,
                        unique_tracks=result['unique_tracks'],
                        original_tracks=result['original_tracks'],
                        consider_duration=result.get('consider_duration', False),
                        current_description=result.get('current_description'),
                    )

        except KeyboardInterrupt:
            print("\n👋 До свидания!")
            break
        except Exception as e:
            print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    main()