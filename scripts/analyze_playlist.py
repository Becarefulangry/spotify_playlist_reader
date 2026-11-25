#!/usr/bin/env python3
"""
Анализ плейлиста: поиск прослушанных треков по БД
"""
import sys
import os
import json
from datetime import datetime

# Добавляем путь к корневой папке проекта
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache
from utils.db_cache import DBCache

def load_cached_tracks(playlist_id, playlist_name):
    """Загружает закэшированные треки плейлиста"""
    cache = PlaylistCache()
    tracks = cache.load_playlist_tracks(playlist_id, playlist_name)
    
    if tracks is None:
        # Если нет в кэше, пробуем загрузить из основного кэша
        reader = SpotifyPlaylistReader(quiet=True)
        tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False)
        
        if tracks:
            # Сохраняем в кэш плейлистов
            cache.save_playlist_tracks(playlist_id, playlist_name, tracks)
    
    return tracks

def format_track_status(idx, track, db_data):
    """Форматирует статус трека для вывода"""
    name = track.get('name', 'Неизвестный трек')[:40]
    artist = track.get('artists', ['Неизвестный артист'])[0][:30]
    
    if db_data:
        plays = db_data.get('plays', 0)
        last_played = db_data.get('last_played', '')
        if last_played:
            last_played = datetime.fromisoformat(last_played).strftime('%d.%m.%Y')
        else:
            last_played = 'дата неизвестна'
        status = f"✅ Прослушан ({plays} раз, {last_played})"
    else:
        status = "❌ НЕ прослушан"
    
    return f"[{idx:4}] {name:40} | {artist:30} | {status}"

def main():
    print("=" * 70)
    print("🎵 АНАЛИЗ ПЛЕЙЛИСТА - ПОИСК ПРОСЛУШАННЫХ ТРЕКОВ")
    print("=" * 70)
    
    # Инициализация
    reader = SpotifyPlaylistReader(quiet=True)
    playlist_cache = PlaylistCache()
    db_cache = DBCache()
    
    # Проверяем кэш БД
    print("\n📊 Проверка кэша БД...")
    if db_cache.is_valid():
        stats = db_cache.get_stats()
        print(f"✅ Кэш актуален ({stats['total_tracks']} треков, обновлен {stats['cached_at'][:16]})")
    else:
        print("🔄 Кэш устарел или отсутствует, обновление...")
        if reader.db_connection:
            if db_cache.refresh(reader.db_connection):
                stats = db_cache.get_stats()
                print(f"✅ Кэш обновлен ({stats['total_tracks']} треков)")
            else:
                print("❌ Не удалось обновить кэш БД")
                return
    
    # Загружаем список плейлистов
    print("\n📁 Загрузка списка плейлистов...")
    spinner = Spinner("Загрузка...")
    spinner.start()
    
    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True)
    
    spinner.stop(f"✅ Загружено {len(playlists)} плейлистов")
    print("-" * 70)
    
    while True:
        try:
            query = input("\n🔍 Поиск плейлиста: ").strip()
            
            if query.lower() in ['exit', 'quit', 'q']:
                print("👋 До свидания!")
                break
            
            if not query:
                continue
            
            # Поиск
            query_lower = query.lower()
            found = [p for p in playlists if query_lower in p.get('name', '').lower()]
            
            if not found:
                print("❌ Не найдено")
                continue
            
            # Вывод результатов
            print(f"\n📊 Найдено {len(found)}:")
            print("-" * 70)
            
            for i, p in enumerate(found, 1):
                name = p.get('name', 'Без названия')[:55]
                status = "🔓" if p.get('public', False) else "🔒"
                print(f"[{i:3}] {name:55} {status}")
            
            print("-" * 70)
            
            # Выбор плейлиста
            choice = input("\n👉 Номер плейлиста: ").strip()
            
            if not choice:
                continue
            
            if choice.isdigit():
                idx = int(choice) - 1
                if 0 <= idx < len(found):
                    playlist = found[idx]
                    playlist_id = playlist.get('id')
                    playlist_name = playlist.get('name', 'Без названия')
                    
                    print(f"\n📥 Загрузка треков из '{playlist_name}'...")
                    
                    # Загружаем треки
                    tracks = load_cached_tracks(playlist_id, playlist_name)
                    
                    if not tracks:
                        print("❌ Не удалось загрузить треки")
                        continue
                    
                    print(f"✅ Загружено {len(tracks)} треков")
                    
                    # Проверяем в БД
                    print(f"\n🔍 Проверка в БД (может занять некоторое время)...")
                    
                    # Используем прогресс-бар для проверки
                    result = db_cache.find_tracks_batch(tracks)
                    
                    found_count = len(result['found'])
                    not_found_count = len(result['not_found'])
                    
                    print(f"\n📊 РЕЗУЛЬТАТЫ АНАЛИЗА:")
                    print("-" * 70)
                    print(f"  ✅ Прослушано: {found_count} треков")
                    print(f"  ❌ Не прослушано: {not_found_count} треков")
                    print(f"  📊 Всего: {len(tracks)} треков")
                    
                    if found_count > 0:
                        print(f"\n🎵 ПРОСЛУШАННЫЕ ТРЕКИ:")
                        print("-" * 70)
                        for idx in result['found'][:20]:  # Показываем первые 20
                            track = tracks[idx]
                            db_data = result['details'][idx]
                            print(format_track_status(idx, track, db_data))
                        
                        if len(result['found']) > 20:
                            print(f"... и еще {len(result['found']) - 20} треков")
                    
                    if not_found_count > 0:
                        print(f"\n🆕 НЕПРОСЛУШАННЫЕ ТРЕКИ (первые 20):")
                        print("-" * 70)
                        for idx in result['not_found'][:20]:
                            track = tracks[idx]
                            print(f"[{idx:4}] {track.get('name', '')[:40]:40} | {track.get('artists', [''])[0][:30]}")
                        
                        if len(result['not_found']) > 20:
                            print(f"... и еще {len(result['not_found']) - 20} треков")
                    
                    # Сохраняем результат в файл
                    output_file = f"analysis_{playlist_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                    
                    analysis_data = {
                        'playlist_id': playlist_id,
                        'playlist_name': playlist_name,
                        'analyzed_at': datetime.now().isoformat(),
                        'total_tracks': len(tracks),
                        'listened_count': found_count,
                        'not_listened_count': not_found_count,
                        'listened_tracks': [
                            {
                                'index': idx,
                                'track': tracks[idx],
                                'db_data': result['details'][idx]
                            }
                            for idx in result['found']
                        ],
                        'not_listened_tracks': [
                            {
                                'index': idx,
                                'track': tracks[idx]
                            }
                            for idx in result['not_found']
                        ]
                    }
                    
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(analysis_data, f, ensure_ascii=False, indent=2)
                    
                    print(f"\n💾 Результат сохранен в: {output_file}")
                    
                else:
                    print("❌ Неверный номер")
        
        except KeyboardInterrupt:
            print("\n👋 До свидания!")
            break
        except Exception as e:
            print(f"❌ Ошибка: {e}")

if __name__ == "__main__":
    main()