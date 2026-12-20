#!/usr/bin/env python3
"""
Поиск и удаление дубликатов треков в плейлисте
С системой бэкапов и единым кэшем (snapshot_id + сверка total + мягкий fallback на чтение).
"""
import sys
import os
import re
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache
from utils.playlist_description import update_after_dedup_description

CHUNK_SIZE = 100
PAUSE_BETWEEN_CHUNKS = 1.5
DURATION_TOLERANCE_MS = 2000


def get_primary_artist(track):
    artists = track.get('artists', [])
    return artists[0].strip() if artists else ''


def is_playlist_url(text):
    patterns = [
        r'open\.spotify\.com/playlist/([a-zA-Z0-9]+)',
        r'spotify:playlist:([a-zA-Z0-9]+)',
        r'playlist/([a-zA-Z0-9]+)',
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            return m.group(1)
    return None


def format_duration(ms):
    seconds = (ms or 0) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def _is_same_track_occurrence(track, kept_track, consider_duration=False):
    if not consider_duration:
        return True
    d1 = track.get('duration_ms', 0) or 0
    d2 = kept_track.get('duration_ms', 0) or 0
    return abs(d1 - d2) <= DURATION_TOLERANCE_MS


def find_duplicates(tracks, consider_duration=False):
    kept_by_base_key = {}
    duplicates = {}
    for idx, track in enumerate(tracks):
        artist = get_primary_artist(track)
        name = track.get('name', '').strip()
        if not artist or not name:
            continue
        base_key = f"{artist.lower()}|{name.lower()}"
        kept_list = kept_by_base_key.setdefault(base_key, [])
        matched_kept_idx = next(
            (k_idx for k_idx, k_tr in kept_list if _is_same_track_occurrence(track, k_tr, consider_duration)),
            None,
        )
        if matched_kept_idx is not None:
            group_key = f"{base_key}#{matched_kept_idx}"
            duplicates.setdefault(group_key, [matched_kept_idx]).append(idx)
        else:
            kept_list.append((idx, track))
    return duplicates


def collect_unique_tracks(tracks, consider_duration=False):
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
        if not any(_is_same_track_occurrence(track, k_tr, consider_duration) for _, k_tr in kept_list):
            kept_list.append((len(unique_tracks), track))
            unique_tracks.append(track)
    return unique_tracks


def print_duplicates_list(original_tracks, duplicates, consider_duration=False, show_all=False):
    total_groups = len(duplicates)
    if total_groups == 0:
        return

    line_width = 135 if consider_duration else 120
    print("\n📋 ДЕТАЛЬНЫЙ СПИСОК ДУБЛИКАТОВ:")
    print("-" * line_width)
    if consider_duration:
        print(f"  {'№':<4} {'Название':<40} | {'Артист':<25} | {'Альбом':<30} | {'Длит.':<10} | {'Статус'}")
    else:
        print(f"  {'№':<4} {'Название':<40} | {'Артист':<25} | {'Альбом':<30} | {'Статус'}")
    print("-" * line_width)

    def print_group(group_idx, indices):
        sorted_indices = sorted(indices)
        print(f"\n  🔄 Группа #{group_idx} (всего {len(sorted_indices)} вхождений):")
        for i, idx in enumerate(sorted_indices):
            t = original_tracks[idx]
            artist = get_primary_artist(t)
            album = t.get('album', 'Неизвестный альбом')
            status = "✅ ОРИГИНАЛ (останется)" if i == 0 else "🗑️ ДУБЛИКАТ (будет удалён)"
            if consider_duration:
                dur = format_duration(t.get('duration_ms', 0))
                print(
                    f"    [{idx + 1:3}] {t.get('name', 'Неизвестный трек')[:40]:40} | "
                    f"{artist[:25]:25} | {album[:30]:30} | {dur:>10} | {status}"
                )
            else:
                print(
                    f"    [{idx + 1:3}] {t.get('name', 'Неизвестный трек')[:40]:40} | "
                    f"{artist[:25]:25} | {album[:30]:30} | {status}"
                )

    if total_groups <= 5 or show_all:
        for group_idx, indices in enumerate(duplicates.values(), 1):
            print_group(group_idx, indices)
        print("-" * line_width)
        return

    for group_idx, indices in enumerate(list(duplicates.values())[:5], 1):
        print_group(group_idx, indices)

    print(f"\n  ... и еще {total_groups - 5} групп дубликатов (показаны первые 5)")
    print("\n💡 Хотите увидеть полный список всех групп?")
    if input("   Показать все группы? (y/n): ").strip().lower() in ['y', 'yes']:
        print("\n" * 2)
        print_duplicates_list(original_tracks, duplicates, consider_duration, show_all=True)
    else:
        print("-" * line_width)


def replace_tracks_with_progress(reader, playlist_id, all_uris, unique_uris):
    new_snapshot_id = ''
    if all_uris:
        total_chunks = (len(all_uris) + CHUNK_SIZE - 1) // CHUNK_SIZE
        pb = ProgressBar(len(all_uris), prefix=f'🗑️  Удаление ({total_chunks} чанков)', suffix='треков')
        for i in range(0, len(all_uris), CHUNK_SIZE):
            resp = reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, all_uris[i:i + CHUNK_SIZE])
            reader.api_calls += 1
            if isinstance(resp, dict) and resp.get('snapshot_id'):
                new_snapshot_id = resp['snapshot_id']
            pb.update(min(i + CHUNK_SIZE, len(all_uris)))
            if i + CHUNK_SIZE < len(all_uris):
                time.sleep(PAUSE_BETWEEN_CHUNKS)
        pb.finish(f"✅ Удалено {len(all_uris)} треков")
    else:
        print("   Плейлист пуст, удалять нечего.")

    if unique_uris:
        total_chunks = (len(unique_uris) + CHUNK_SIZE - 1) // CHUNK_SIZE
        pb = ProgressBar(len(unique_uris), prefix=f'➕ Добавление ({total_chunks} чанков)', suffix='треков')
        for i in range(0, len(unique_uris), CHUNK_SIZE):
            resp = reader.sp.playlist_add_items(playlist_id, unique_uris[i:i + CHUNK_SIZE])
            reader.api_calls += 1
            if isinstance(resp, dict) and resp.get('snapshot_id'):
                new_snapshot_id = resp['snapshot_id']
            pb.update(min(i + CHUNK_SIZE, len(unique_uris)))
            if i + CHUNK_SIZE < len(unique_uris):
                time.sleep(PAUSE_BETWEEN_CHUNKS)
        pb.finish(f"✅ Добавлено {len(unique_uris)} треков")
    else:
        print("   Нет треков для добавления.")

    return new_snapshot_id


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
    is_public = False
    playlist_name = 'Без названия'
    probe = None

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
                track_count = (p.get('items') or p.get('tracks') or {}).get('total', 0)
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
        probe = {
            'name': playlist_name,
            'description': current_description,
            'snapshot_id': playlist.get('snapshot_id', ''),
            'total': (playlist.get('items') or playlist.get('tracks') or {}).get('total'),
        }
        print(f"✅ Выбран плейлист: {playlist_name}")
    else:
        print(f"\n🔗 Используем ID плейлиста: {playlist_id}")
        entry = playlist_cache.load_playlist_entry(playlist_id)
        if entry:
            playlist_name = entry.get('playlist_name', playlist_name)
        probe = reader._fetch_remote_playlist_probe(playlist_id)
        if probe:
            playlist_name = probe.get('name') or playlist_name
            current_description = probe.get('description')
            print(f"✅ Название плейлиста: {playlist_name}")

    if original_tracks is None:
        print("\n📥 Загрузка треков из плейлиста (с проверкой кэша, total и snapshot_id)...")
        spinner = Spinner("Загрузка треков...")
        spinner.start()
        original_tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False, probe=probe)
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

    print(f"\n🔄 Замена треков в плейлисте '{playlist_name}'...")
    print("   💾 Создание резервной копии плейлиста...")
    backup_path = playlist_cache.create_backup(playlist_id, playlist_name, original_tracks, operation='dedup')
    print(f"   ✅ Бэкап сохранён: {os.path.basename(backup_path)}")
    print(f"      Треков в бэкапе: {len(original_tracks)}")

    try:
        all_uris = [f"spotify:track:{t['track_id']}" for t in original_tracks if t.get('track_id')]
        unique_uris = [f"spotify:track:{t['track_id']}" for t in unique_tracks if t.get('track_id')]

        print()
        new_snapshot_id = replace_tracks_with_progress(reader, playlist_id, all_uris, unique_uris)

        playlist_cache.save_playlist_tracks(
            playlist_id=playlist_id,
            playlist_name=playlist_name,
            tracks=unique_tracks,
            snapshot_id=new_snapshot_id,
            remote_total=len(unique_tracks),
            updated_after_removal=True,
        )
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
        print("💾 Бэкап помечен как 'success' (удалится при выходе)")
        return True

    except KeyboardInterrupt:
        print("\n\n⚠️ Прервано пользователем!")
        print(f"💾 БЭКАП СОХРАНЁН: {backup_path}")
        print("   Статус: pending (не удалён).")
        print("   Восстановить можно через меню (пункт 6).")
        return False
    except Exception as e:
        print(f"\n❌ ОШИБКА при замене треков: {e}")
        print(f"\n💾 БЭКАП СОХРАНЁН: {backup_path}")
        print("   Статус: pending (не удалён).")
        print("   Восстановить можно через меню (пункт 6).")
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
