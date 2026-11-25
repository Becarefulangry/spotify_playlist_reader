#!/usr/bin/env python3
"""
Жанровый анализ плейлиста через Last.fm API
Выводит список уникальных пар (артист, альбом) с их жанрами
"""
import sys
import os
import re
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache
from utils.genres_db import GenresDB
from utils.lastfm_client import LastFMClient


# ========== ANSI-ЦВЕТА ==========
# Отключаем цвета, если вывод идёт не в терминал (например, в файл)
if sys.stdout.isatty():
    YELLOW = '\033[93m'
    BOLD = '\033[1m'
    RESET = '\033[0m'
else:
    YELLOW = BOLD = RESET = ''
# ================================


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


def get_primary_artist(track):
    artists = track.get('artists', [])
    if artists and len(artists) > 0:
        return artists[0].strip()
    return ''


def normalize_artist(s: str) -> str:
    """Та же нормализация, что и в db_cache"""
    s = re.sub(r'[^\w\s]', ' ', s)
    s = ' '.join(s.split())
    return s.lower().strip()


def truncate(s, length):
    if len(s) <= length:
        return s
    return s[:length-1] + '…'


def extract_album_artist_pairs(tracks):
    """
    Возвращает OrderedDict:
       {(artist_norm, album): {'artist_original': ..., 'album': ..., 'count': N}}
    Сохраняет порядок первого появления.
    """
    pairs = OrderedDict()
    for track in tracks:
        artist = get_primary_artist(track)
        album = track.get('album', '').strip()
        if not artist or not album:
            continue
        artist_norm = normalize_artist(artist)
        key = (artist_norm, album)
        if key not in pairs:
            pairs[key] = {
                'artist_norm': artist_norm,
                'artist_original': artist,
                'album': album,
                'count': 0
            }
        pairs[key]['count'] += 1
    return pairs


def fetch_missing_genres(artist_norm_list, artist_display_map, genres_db, lastfm):
    """
    Добирает жанры для артистов, которых нет в кэше.
    artist_display_map: {artist_norm: artist_original}
    """
    missing = []
    for norm in artist_norm_list:
        if genres_db.get(norm):
            continue
        if genres_db.has_failure(norm):
            continue
        missing.append(norm)

    if not missing:
        return

    print(f"\n🌐 Запрос жанров у Last.fm для {len(missing)} артистов...")
    print(f"   (пауза 1 сек между запросами, может занять время)")

    pb = ProgressBar(len(missing), prefix='Загрузка', suffix='артистов')

    for i, norm in enumerate(missing, 1):
        original = artist_display_map.get(norm, norm)
        tags = lastfm.get_artist_top_tags(original, limit=30)

        if tags is None:
            genres_db.save_failure(norm, 'api_error')
        elif not tags:
            genres_db.save(norm, original, [])
        else:
            genres_db.save(norm, original, tags)

        pb.update(i)

    pb.finish(f"✅ Обработано {len(missing)} артистов")


def print_album_genres(pairs, genres_db, filter_genre=None, max_tags=3):
    """
    Печатает список (артист, альбом) + жанры в компактном формате:
        [  N] Жанры: jazz, smooth jazz
              Scott Hamilton
              In the Still of the Night   ← жёлтым

    Если filter_genre задан — показывает только те пары, где встречается этот жанр,
    и только те теги, которые содержат этот жанр.
    """
    printed = 0

    for (artist_norm, album), info in pairs.items():
        cached = genres_db.get(artist_norm)
        if not cached:
            continue

        tags = cached['tags']
        if not tags:
            continue

        # Фильтр по подстроке
        if filter_genre:
            f = filter_genre.lower()
            if not any(f in t for t in tags):
                continue
            # Показываем только совпадающие теги
            display_tags = [t for t in tags if f in t][:max_tags]
        else:
            display_tags = tags[:max_tags]

        if not display_tags:
            continue

        printed += 1
        artist_display = truncate(info['artist_original'], 60)
        album_display = truncate(info['album'], 70)
        tags_str = ', '.join(display_tags)

        print()
        print(f"{BOLD}[{printed:3}]{RESET} Жанры: {tags_str}")
        print(f"      {artist_display}")
        print(f"      {YELLOW}{album_display}{RESET}")

    return printed


def main():
    print("=" * 70)
    print("🎵 ЖАНРОВЫЙ АНАЛИЗ ПЛЕЙЛИСТА (Last.fm)")
    print("=" * 70)
    print("\n💡 Введите ссылку, ID или название плейлиста")
    print("   Показываются пары (артист, альбом) и их жанры.")
    print("-" * 70)

    reader = SpotifyPlaylistReader(quiet=True)
    playlist_cache = PlaylistCache()
    genres_db = GenresDB()

    try:
        lastfm = LastFMClient()
    except ValueError as e:
        print(f"\n{e}")
        return

    # Статистика базы жанров
    gstats = genres_db.stats()
    print(f"\n💾 Кэш жанров: {gstats['total_artists']} артистов")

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

            # Определяем playlist_id
            playlist_id = is_playlist_url(query)
            if not playlist_id:
                query_lower = query.lower()
                found = [p for p in playlists if query_lower in p.get('name', '').lower()]
                if not found:
                    print("❌ Не найдено")
                    continue
                if len(found) > 1:
                    for i, p in enumerate(found, 1):
                        name = p.get('name', 'Без названия')[:55]
                        status = "🔓" if p.get('public', False) else "🔒"
                        print(f"[{i:3}] {name:55} {status}")
                    choice = input("\n👉 Номер плейлиста: ").strip()
                    if not choice.isdigit() or int(choice) < 1 or int(choice) > len(found):
                        print("❌ Неверный выбор")
                        continue
                    playlist_id = found[int(choice) - 1].get('id')
                else:
                    playlist_id = found[0].get('id')

            # Загружаем треки
            print(f"\n📥 Загрузка треков из плейлиста...")
            spinner = Spinner("Загрузка...")
            spinner.start()
            tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False)
            spinner.stop()

            if not tracks:
                print("❌ Не удалось загрузить треки")
                continue

            print(f"✅ Загружено {len(tracks)} треков")

            # Собираем пары (артист, альбом)
            pairs = extract_album_artist_pairs(tracks)
            print(f"📊 Уникальных пар (артист, альбом): {len(pairs)}")

            # Собираем уникальных артистов
            artist_norms = list({info['artist_norm'] for info in pairs.values()})
            artist_display_map = {
                info['artist_norm']: info['artist_original']
                for info in pairs.values()
            }
            print(f"👤 Уникальных артистов: {len(artist_norms)}")

            # Догружаем жанры из Last.fm
            fetch_missing_genres(artist_norms, artist_display_map, genres_db, lastfm)

            # Считаем покрытие
            with_genre = sum(
                1 for a in artist_norms
                if (genres_db.get(a) or {}).get('tags')
            )
            coverage = with_genre / len(artist_norms) * 100 if artist_norms else 0
            print(f"\n✅ Артистов с жанрами: {with_genre}/{len(artist_norms)} ({coverage:.0f}%)")

            # Показываем без фильтра
            print(f"\n📋 ПАРЫ (АРТИСТ, АЛЬБОМ) С ЖАНРАМИ:")
            print("=" * 70)
            total_shown = print_album_genres(pairs, genres_db, filter_genre=None, max_tags=3)
            print()
            print("=" * 70)
            print(f"Всего: {total_shown} пар")

            # Предлагаем фильтр
            while True:
                f = input("\n🔍 Показать только определённый жанр? (Enter = пропустить): ").strip()
                if not f:
                    break
                print(f"\n📋 ФИЛЬТР: '{f}'")
                print("=" * 70)
                shown = print_album_genres(pairs, genres_db, filter_genre=f, max_tags=5)
                print()
                print("=" * 70)
                print(f"Найдено: {shown} пар с жанром '{f}'")

        except KeyboardInterrupt:
            print("\n👋 До свидания!")
            break
        except Exception as e:
            print(f"❌ Ошибка: {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()