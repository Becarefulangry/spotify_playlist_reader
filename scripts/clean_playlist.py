#!/usr/bin/env python3
"""
Удаление прослушанных треков из плейлиста
С системой бэкапов (без проверки через API — tracks.total ненадёжен)

v1.4: обновление комментария (description) плейлиста через
  utils.playlist_description с актуальным числом треков после очистки.

v1.3: пакетный мягкий поиск (find_tracks_batch_soft) при проверке треков
  в БД для учёта ремастеров и fuzzy-совпадений.

v1.2 (сессия 29): поиск по всем словам (word-AND) с fuzzy per-word.
  Проблема v1.1: подстрочный поиск — `retro soul` не находил
  `Retro Sout — Discover Artists` (опечатка в имени). Теперь:
  1) все слова запроса должны присутствовать (точная подстрока
     или fuzzy по словам имени);
  2) fuzzy — SequenceMatcher, порог 0.75 для коротких (<7),
     0.85 для длинных.
  Пример: `retro soul` → `retro` (точное) + `soul` ≈ `sout` (fuzzy) →
  плейлист найден.

v1.1: столбец «Альбом» + исключение треков из удаления по номерам.
"""
import sys
import os
import re
import time
from datetime import datetime
from difflib import SequenceMatcher

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache
from utils.playlist_description import update_after_clean_description
from utils.db_cache import DBCache

# ========== НАСТРОЙКИ ==========
CHUNK_SIZE = 100
PAUSE_BETWEEN_CHUNKS = 1.5
TABLE_WIDTH = 169
# ==============================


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


# ========== ПОИСК (v1.2) ==========

def _is_fuzzy_word(word, candidates):
    """
    True если word близко к хотя бы одному candidates.
    Порог: 0.75 для слов <7 символов, 0.85 для 7+.
    Пропускает пары с разницей длины > 2.
    """
    if word in candidates:
        return True
    threshold = 0.85 if len(word) >= 7 else 0.75
    for cand in candidates:
        if abs(len(word) - len(cand)) > 2:
            continue
        if SequenceMatcher(None, word, cand).ratio() >= threshold:
            return True
    return False


def _search_playlists(playlists, query):
    """
    v1.2: поиск по всем словам (word-AND) с fuzzy per-word.

    Для каждого плейлиста:
      - все слова query (len >= 2) должны найтись в имени:
        либо как точная подстрока в полном имени,
        либо как fuzzy-совпадение с одним из слов имени.
    Возвращает список подходящих плейлистов.
    """
    query_words = [w for w in re.findall(r'\w+', query.lower()) if len(w) >= 2]
    if not query_words:
        return []

    found = []
    for p in playlists:
        name = (p.get('name', '') or '').lower()
        if not name:
            continue
        target_words = set(re.findall(r'\w+', name))
        ok = True
        for word in query_words:
            if word in name:
                continue  # точная подстрока в полном имени
            if _is_fuzzy_word(word, target_words):
                continue
            ok = False
            break
        if ok:
            found.append(p)
    return found

# ========== КОНЕЦ ПОИСКА ==========


def get_primary_artist(track):
    artists = track.get('artists', [])
    if artists and len(artists) > 0:
        return artists[0].strip()
    return ''


def get_unique_artists(tracks):
    artists = set()
    for track in tracks:
        primary_artist = get_primary_artist(track)
        if primary_artist:
            artists.add(primary_artist)
    return list(artists)


def truncate_string(s, length):
    if len(s) <= length:
        return s
    return s[:length-3] + '...'


def format_track_for_display(idx, track, db_data=None):
    json_name = track.get('name', 'Неизвестный трек')
    json_name_display = truncate_string(json_name, 35)

    primary_artist = get_primary_artist(track)
    artist_display = truncate_string(primary_artist, 25) if primary_artist else 'Неизвестный артист'

    album = track.get('album', '') or ''
    album_display = truncate_string(album, 28) if album else '—'

    if db_data and db_data.get('ids'):
        ids = db_data.get('ids', [])
        if ids:
            if len(ids) == 1:
                db_id = str(ids[0])
            else:
                db_id = f"{ids[0]} (+{len(ids)-1})"
        else:
            db_id = 'НЕ НАЙДЕН'

        db_track_name = db_data.get('original_track', '')
        db_track_display = truncate_string(db_track_name, 35)

        last_played = db_data.get('last_played', '')
        if last_played:
            try:
                last_played_dt = datetime.fromisoformat(last_played)
                date_str = last_played_dt.strftime('%d.%m.%Y')
            except Exception:
                date_str = 'дата неизвестна'
        else:
            date_str = 'дата неизвестна'
    else:
        db_id = 'НЕ НАЙДЕН'
        db_track_display = 'НЕТ ДАННЫХ'
        date_str = 'НЕТ ДАННЫХ'

    return (
        f"  [{idx + 1:4}] {json_name_display:35} | {db_track_display:35} | "
        f"{artist_display:25} | {album_display:28} | {str(db_id):>12} | {date_str}"
    )


def confirm_action(playlist_name, tracks_to_delete, total_count):
    """
    v1.1: показывает список, спрашивает номера для исключения, подтверждение.
    Возвращает list[tuple] (финальные к удалению) или None (отмена).
    """
    print(f"\n⚠️  Будет удалено {len(tracks_to_delete)} прослушанных треков из {total_count}")
    print(f"   Плейлист: {playlist_name}")

    if not tracks_to_delete:
        return []

    print("\n📋 СПИСОК УДАЛЯЕМЫХ ТРЕКОВ:")
    print("-" * TABLE_WIDTH)
    print(
        f"  {'№':<4} {'Название (JSON)':<35} | {'Название (БД)':<35} | "
        f"{'Артист':<25} | {'Альбом':<28} | {'ID':>12} | {'Дата'}"
    )
    print("-" * TABLE_WIDTH)

    for idx, track, db_data in tracks_to_delete:
        print(format_track_for_display(idx, track, db_data))

    print("-" * TABLE_WIDTH)

    print(f"\n💡 Введите номера треков через запятую, которые НЕ удалять.")
    print(f"   Enter = удалить все.")
    exclude_input = input("   Не удалять: ").strip()

    exclude_set = set()
    if exclude_input:
        try:
            exclude_set = {int(x.strip()) for x in exclude_input.split(',') if x.strip()}
        except ValueError:
            print("⚠️  Некорректный ввод (нужны числа через запятую) — будут удалены все")
            exclude_set = set()

    final_tracks = [t for t in tracks_to_delete if (t[0] + 1) not in exclude_set]

    if exclude_set:
        excluded_count = len(tracks_to_delete) - len(final_tracks)
        if excluded_count:
            excluded_numbers = sorted([t[0] + 1 for t in tracks_to_delete if (t[0] + 1) in exclude_set])
            preview = ', '.join(str(n) for n in excluded_numbers[:15])
            if len(excluded_numbers) > 15:
                preview += f" ... +{len(excluded_numbers) - 15}"
            print(f"\n   ✅ Исключено из удаления: {excluded_count} треков ({preview})")
            print(f"   → Будет удалено {len(final_tracks)} треков")
        else:
            print(f"\n   ⚠️  Номера {sorted(exclude_set)} не найдены в списке — будут удалены все")

    if not final_tracks:
        print("\n✅ Ничего не будет удалено (все исключены)")
        return []

    while True:
        response = input(f"\nУдалить {len(final_tracks)} треков? (y/n): ").strip().lower()
        if response in ['y', 'yes']:
            return final_tracks
        elif response in ['n', 'no']:
            return None
        print("Пожалуйста, ответьте 'y' или 'n'")


def clean_playlist_by_id(reader, playlist_cache, db_cache, playlist_id):
    """Очищает плейлист по ID"""
    current_description = None
    try:
        playlist = reader.sp.playlist(playlist_id)
        reader.api_calls += 1
        playlist_name = playlist.get('name', 'Без названия')
        current_description = playlist.get('description')
        print(f"\n📝 Плейлист: {playlist_name}")
    except Exception as e:
        print(f"⚠️ Не удалось получить информацию: {e}")
        playlist_name = 'Неизвестный плейлист'

    print(f"\n📥 Загрузка треков из плейлиста...")
    spinner = Spinner("Загрузка треков...")
    spinner.start()
    tracks = reader.get_playlist_tracks(playlist_id, force_refresh=True)
    spinner.stop()

    if not tracks:
        print("❌ Не удалось загрузить треки")
        return False

    print(f"✅ Загружено {len(tracks)} треков")

    print(f"\n📊 Загрузка данных из БД для артистов...")
    if not reader.db_connection:
        print("❌ Нет подключения к БД")
        return False

    artists = get_unique_artists(tracks)
    print(f"   Найдено {len(artists)} уникальных артистов")

    print(f"   🔄 Обновление кэша БД для {len(artists)} артистов...")
    spinner = Spinner("Загрузка данных из БД...")
    spinner.start()

    if db_cache.refresh_for_artists(reader.db_connection, artists):
        spinner.stop(f"✅ Загружено {db_cache.cache.get('total_tracks', 0)} треков")
    else:
        spinner.stop("❌ Ошибка загрузки данных из БД")
        return False

    print(f"\n🔍 Проверка треков в БД...")
    spinner = Spinner("Анализ треков...")
    spinner.start()
    result = db_cache.find_tracks_batch_soft(tracks)
    spinner.stop()

    found_in_db = result['found']
    not_found_in_db = result['not_found']
    details = result['details']

    confirmed_listened = []
    for idx in found_in_db:
        db_data = details[idx]
        if db_data and db_data.get('ids'):
            confirmed_listened.append(idx)

    total = len(tracks)
    listened_count = len(confirmed_listened)

    print(f"\n📊 РЕЗУЛЬТАТЫ:")
    print("-" * 70)
    print(f"  ✅ Прослушано (подтверждено в БД): {listened_count} треков")
    print(f"  ❓ Не найдено в БД: {len(not_found_in_db)} треков")
    print(f"  📊 Всего: {total} треков")

    if listened_count == 0:
        print("\n✅ Нет треков для удаления")
        return True

    tracks_to_delete = []
    for track_idx in confirmed_listened:
        track = tracks[track_idx]
        db_data = details[track_idx]
        tracks_to_delete.append((track_idx, track, db_data))

    final_tracks = confirm_action(playlist_name, tracks_to_delete, total)

    if final_tracks is None:
        print("❌ Операция отменена")
        return False

    if not final_tracks:
        print("✅ Ничего не удаляем")
        return True

    tracks_to_delete = final_tracks

    print(f"\n💾 Создание резервной копии плейлиста...")
    backup_path = playlist_cache.create_backup(
        playlist_id, playlist_name, tracks, operation='clean'
    )
    print(f"   ✅ Бэкап сохранён: {os.path.basename(backup_path)}")
    print(f"      Треков в бэкапе: {len(tracks)}")

    uris_to_remove = []
    for track_idx, _, _ in tracks_to_delete:
        track = tracks[track_idx]
        if track.get('track_id'):
            uris_to_remove.append(f"spotify:track:{track['track_id']}")

    if not uris_to_remove:
        print("❌ Нет валидных URI для удаления")
        print(f"💾 Бэкап сохранён: {backup_path} (status: pending)")
        return False

    print()
    total_chunks = (len(uris_to_remove) + CHUNK_SIZE - 1) // CHUNK_SIZE
    pb = ProgressBar(
        len(uris_to_remove),
        prefix=f'🗑️  Удаление ({total_chunks} чанков)',
        suffix='треков'
    )

    try:
        for i in range(0, len(uris_to_remove), CHUNK_SIZE):
            chunk = uris_to_remove[i:i+CHUNK_SIZE]
            try:
                reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
                pb.update(i + len(chunk))
            except Exception as e:
                pb.finish("❌ Прервано")
                print(f"\n❌ Ошибка при удалении: {e}")
                print(f"\n💾 БЭКАП СОХРАНЁН: {backup_path}")
                print(f"   Статус: pending (НЕ удалён).")
                print(f"   Восстановить можно через меню (пункт 6).")
                return False

            if i + CHUNK_SIZE < len(uris_to_remove):
                time.sleep(PAUSE_BETWEEN_CHUNKS)

        pb.finish(f"✅ Удалено {len(uris_to_remove)} треков")

        deleted_indices = set([idx for idx, _, _ in tracks_to_delete])
        remaining_tracks = [tracks[i] for i in range(len(tracks)) if i not in deleted_indices]
        playlist_cache.save_playlist_tracks(playlist_id, playlist_name, remaining_tracks)

        playlist_cache.confirm_backup(playlist_id)

        if current_description is None:
            try:
                pl_info = reader.sp.playlist(playlist_id)
                reader.api_calls += 1
                current_description = (pl_info or {}).get('description')
            except Exception:
                current_description = None

        update_after_clean_description(
            reader,
            playlist_id,
            tracks_count=len(remaining_tracks),
            removed_count=len(uris_to_remove),
            current_description=current_description,
        )

        print(f"📊 В плейлисте должно быть {len(remaining_tracks)} треков")
        print(f"💾 Бэкап помечен как 'success' (удалится при выходе)")
        return True

    except KeyboardInterrupt:
        pb.finish("⚠️ Прервано пользователем")
        print(f"\n💾 БЭКАП СОХРАНЁН: {backup_path}")
        print(f"   Статус: pending (НЕ удалён).")
        print(f"   Восстановить можно через меню (пункт 6).")
        return False


def main():
    print("\n" + "=" * 70)
    print("🧹 ОЧИСТКА ПЛЕЙЛИСТА - УДАЛЕНИЕ ПРОСЛУШАННЫХ ТРЕКОВ")
    print("=" * 70)
    print("\n💡 Вы можете ввести:")
    print("   - Название плейлиста (поиск по словам, с fuzzy)")
    print("   - Ссылку на плейлист")
    print("   - ID плейлиста")
    print("   Перед удалением автоматически создаётся бэкап.")
    print("-" * 70)

    reader = SpotifyPlaylistReader(quiet=True)
    playlist_cache = PlaylistCache()
    db_cache = DBCache()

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

            playlist_id = is_playlist_url(query)

            if playlist_id:
                clean_playlist_by_id(reader, playlist_cache, db_cache, playlist_id)
                continue

            # v1.2: word-AND с fuzzy
            found = _search_playlists(playlists, query)

            if not found:
                print("❌ Не найдено (поиск по всем словам с fuzzy)")
                continue

            print(f"\n📊 Найдено {len(found)}:")
            print("-" * 70)

            for i, p in enumerate(found, 1):
                name = p.get('name', 'Без названия')[:55]
                status = "🔓" if p.get('public', False) else "🔒"
                track_count = p.get('tracks', {}).get('total', 0)
                print(f"[{i:3}] {name:55} {status} ({track_count} треков)")

            print("-" * 70)

            choice = input("\n👉 Номер плейлиста (или Enter для нового поиска): ").strip()

            if not choice:
                continue

            if choice.isdigit():
                idx = int(choice) - 1
                if 0 <= idx < len(found):
                    playlist = found[idx]
                    playlist_id = playlist.get('id')
                    clean_playlist_by_id(reader, playlist_cache, db_cache, playlist_id)
                else:
                    print("❌ Неверный номер")

        except KeyboardInterrupt:
            print("\n👋 До свидания!")
            break
        except Exception as e:
            print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    main()