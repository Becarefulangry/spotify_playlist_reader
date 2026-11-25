#!/usr/bin/env python3
"""
Восстановление плейлиста из бэкапа
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.playlist_cache import PlaylistCache
from utils.progress_bar import Spinner


def main():
    print("=" * 70)
    print("💾 ВОССТАНОВЛЕНИЕ ПЛЕЙЛИСТА ИЗ БЭКАПА")
    print("=" * 70)

    reader = SpotifyPlaylistReader(quiet=True)
    cache = PlaylistCache()

    backups = cache.list_backups()
    if not backups:
        print("\n📭 Бэкапов нет.")
        return

    # Сортируем: pending наверху, потом success
    pending = [b for b in backups if b['status'] == 'pending']
    success = [b for b in backups if b['status'] == 'success']

    print(f"\n💾 Найдено бэкапов: {len(backups)}")
    print(f"   ⚠️  Ожидают подтверждения (pending): {len(pending)}")
    print(f"   ✅ Подтверждены (success): {len(success)}")

    print("\n📋 СПИСОК БЭКАПОВ:")
    print("-" * 110)
    print(f"  {'№':<4} {'Плейлист':<40} | {'Дата':<20} | {'Треков':<8} | {'Статус'}")
    print("-" * 110)

    for i, b in enumerate(backups, 1):
        status = "⚠️ pending" if b['status'] == 'pending' else "✅ success"
        date = b['backup_at'][:19].replace('T', ' ')
        name = b['playlist_name'][:40]
        print(f"  [{i:3}] {name:40} | {date:20} | {b['total_tracks']:>6}   | {status}")

    print("-" * 110)

    choice = input("\n👉 Введите номер бэкапа для восстановления (или Enter для отмены): ").strip()
    if not choice:
        return

    if not choice.isdigit() or int(choice) < 1 or int(choice) > len(backups):
        print("❌ Неверный выбор")
        return

    backup = backups[int(choice) - 1]
    playlist_id = backup['playlist_id']
    playlist_name = backup['playlist_name']

    print(f"\n⚠️  ВНИМАНИЕ! Восстановление перезапишет текущее содержимое плейлиста")
    print(f"   '{playlist_name}' содержимым из бэкапа от {backup['backup_at'][:19]}")
    print(f"   Треков будет восстановлено: {backup['total_tracks']}")

    confirm = input("\nПродолжить? (y/n): ").strip().lower()
    if confirm not in ['y', 'yes']:
        print("❌ Отменено")
        return

    # Загружаем треки из бэкапа
    backup_tracks = cache.get_backup_tracks(playlist_id)
    if not backup_tracks:
        print("❌ Не удалось загрузить бэкап")
        return

    print(f"\n📥 Загрузка треков из бэкапа ({len(backup_tracks)} шт.)...")

    try:
        # 1. Удаляем все текущие треки из плейлиста
        print("   Удаление текущих треков...")
        spinner = Spinner("Получение текущего состояния...")
        spinner.start()
        current_tracks = reader.get_playlist_tracks(playlist_id, force_refresh=True)
        spinner.stop()

        if current_tracks:
            all_uris = [f"spotify:track:{t['track_id']}" for t in current_tracks if t.get('track_id')]
            for i in range(0, len(all_uris), 100):
                chunk = all_uris[i:i+100]
                reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
                print(f"     Удалено {len(chunk)} треков")
        else:
            print("   Плейлист пуст")

        # 2. Добавляем треки из бэкапа
        print("   Добавление треков из бэкапа...")
        backup_uris = [f"spotify:track:{t['track_id']}" for t in backup_tracks if t.get('track_id')]
        for i in range(0, len(backup_uris), 100):
            chunk = backup_uris[i:i+100]
            reader.sp.playlist_add_items(playlist_id, chunk)
            print(f"     Добавлено {len(chunk)} треков")

        # 3. Обновляем кэш
        cache.save_playlist_tracks(playlist_id, playlist_name, backup_tracks)
        cache.confirm_backup(playlist_id)

        print(f"\n✅ Плейлист '{playlist_name}' восстановлен из бэкапа!")
        print(f"   Треков восстановлено: {len(backup_tracks)}")
        print(f"   Бэкап помечен как 'success' (удалится при выходе).")
        return True

    except Exception as e:
        print(f"\n❌ ОШИБКА при восстановлении: {e}")
        print(f"   Бэкап сохранён, попробуйте ещё раз.")
        return False


if __name__ == "__main__":
    main()