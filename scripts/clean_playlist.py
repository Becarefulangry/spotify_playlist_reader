#!/usr/bin/env python3
"""
Удаление прослушанных треков из плейлиста
С системой бэкапов и единым кэшем (snapshot_id + сверка total + мягкий fallback на чтение).
"""
import json
import os
import re
import sys
import time
from datetime import datetime
from difflib import SequenceMatcher

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils.progress_bar import Spinner, ProgressBar
from utils.playlist_cache import PlaylistCache
from utils.playlist_description import update_after_clean_description
from utils.db_cache import DBCache

CHUNK_SIZE = 100
PAUSE_BETWEEN_CHUNKS = 1.5
TABLE_WIDTH = 169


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


def _normalize_search_text(text):
    cleaned = re.sub(r'\s+', ' ', (text or '').strip().lower())
    return cleaned


def _is_fuzzy_word(word, candidates):
    if word in candidates:
        return True
    threshold = 0.85 if len(word) >= 7 else 0.75
    for cand in candidates:
        if abs(len(word) - len(cand)) > 2:
            continue
        if SequenceMatcher(None, word, cand).ratio() >= threshold:
            return True
    return False


def _best_word_ratio(word, target_words):
    if word in target_words:
        return 1.0
    best = 0.0
    for cand in target_words:
        if abs(len(word) - len(cand)) > 2:
            continue
        ratio = SequenceMatcher(None, word, cand).ratio()
        if ratio > best:
            best = ratio
    return best


def _playlist_relevance_key(playlist, query_norm, query_words):
    raw_name = playlist.get('name', '') or ''
    name_norm = _normalize_search_text(raw_name)
    target_words = set(re.findall(r'\w+', name_norm))

    if name_norm == query_norm:
        tier = 0
    elif re.match(rf'^{re.escape(query_norm)}(?:\s|[-–—:/|°]|$)', name_norm):
        tier = 1
    elif query_words and all(w in target_words for w in query_words):
        tier = 2
    elif query_norm and query_norm in name_norm:
        tier = 3
    else:
        tier = 4

    avg_ratio = (
        sum(_best_word_ratio(w, target_words) for w in query_words) / len(query_words)
        if query_words else 0.0
    )
    return (tier, -avg_ratio, len(name_norm), name_norm)


def _search_playlists(playlists, query):
    query_norm = _normalize_search_text(query)
    query_words = [w for w in re.findall(r'\w+', query_norm) if len(w) >= 2]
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
            if word in name or _is_fuzzy_word(word, target_words):
                continue
            ok = False
            break
        if ok:
            found.append(p)

    found.sort(key=lambda p: _playlist_relevance_key(p, query_norm, query_words))
    return found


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
    return s[:length - 3] + '...'


def format_track_for_display(idx, track, db_data=None):
    json_name = truncate_string(track.get('name', 'Неизвестный трек'), 35)
    primary_artist = get_primary_artist(track)
    artist_display = truncate_string(primary_artist, 25) if primary_artist else 'Неизвестный артист'
    album = track.get('album', '') or ''
    album_display = truncate_string(album, 28) if album else '—'

    if db_data and db_data.get('ids'):
        ids = db_data.get('ids', [])
        db_id = str(ids[0]) if len(ids) == 1 else f"{ids[0]} (+{len(ids) - 1})"
        db_track_display = truncate_string(db_data.get('original_track', ''), 35)
        last_played = db_data.get('last_played', '')
        try:
            date_str = datetime.fromisoformat(last_played).strftime('%d.%m.%Y') if last_played else 'дата неизвестна'
        except Exception:
            date_str = 'дата неизвестна'
    else:
        db_id = 'НЕ НАЙДЕН'
        db_track_display = 'НЕТ ДАННЫХ'
        date_str = 'НЕТ ДАННЫХ'

    return (
        f"  [{idx + 1:4}] {json_name:35} | {db_track_display:35} | "
        f"{artist_display:25} | {album_display:28} | {str(db_id):>12} | {date_str}"
    )


def confirm_action(playlist_name, tracks_to_delete, total_count):
    """
    Показывает таблицу, спрашивает номера для исключения и подтверждение.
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

    print("\n💡 Введите номера треков через запятую, которые НЕ удалять.")
    print("   Enter = удалить все.")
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
        if response in ['n', 'no']:
            return None
        print("Пожалуйста, ответьте 'y' или 'n'")


def clean_playlist_by_id(
    reader,
    playlist_cache,
    db_cache,
    playlist_id,
    *,
    dry_run=False,
    confirm_delete=False,
    json_output=False,
):
    """Очищает плейлист по ID (поддерживает dry-run и неинтерактивный --confirm-delete)."""
    current_description = None
    playlist_name = 'Неизвестный плейлист'
    entry = playlist_cache.load_playlist_entry(playlist_id)
    if entry:
        playlist_name = entry.get('playlist_name', playlist_name)

    probe = reader._fetch_remote_playlist_probe(playlist_id)
    if probe:
        playlist_name = probe.get('name') or playlist_name
        current_description = probe.get('description')
        if not json_output:
            print(f"\n📝 Плейлист: {playlist_name}")
    elif not json_output:
        print(f"\n📝 Плейлист: {playlist_name}")

    if not json_output:
        print("\n📥 Загрузка треков из плейлиста (с проверкой кэша, total и snapshot_id)...")
        spinner = Spinner("Загрузка треков...")
        spinner.start()
        tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False, probe=probe)
        spinner.stop()
    else:
        tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False, probe=probe)

    if not tracks:
        if not json_output:
            print("❌ Не удалось загрузить треки")
        return {"ok": False, "error": "tracks_load_failed", "playlist_id": playlist_id}

    if not json_output:
        print(f"✅ Загружено {len(tracks)} треков")
        print("\n📊 Загрузка данных из БД для артистов...")

    if not reader.db_connection:
        if not json_output:
            print("❌ Нет подключения к БД")
        return {"ok": False, "error": "db_not_connected", "playlist_id": playlist_id}

    artists = get_unique_artists(tracks)
    if not json_output:
        print(f"   Найдено {len(artists)} уникальных артистов")
        print(f"   🔄 Обновление кэша БД для {len(artists)} артистов...")
        spinner = Spinner("Загрузка данных из БД...")
        spinner.start()
        ok_db = db_cache.refresh_for_artists(reader.db_connection, artists)
        spinner.stop(f"✅ Загружено {db_cache.cache.get('total_tracks', 0)} треков" if ok_db else "❌ Ошибка загрузки данных из БД")
    else:
        ok_db = db_cache.refresh_for_artists(reader.db_connection, artists)

    if not ok_db:
        return {"ok": False, "error": "db_refresh_failed", "playlist_id": playlist_id}

    if not json_output:
        print("\n🔍 Проверка треков в БД...")
        spinner = Spinner("Анализ треков...")
        spinner.start()
        result = db_cache.find_tracks_batch_soft(tracks)
        spinner.stop()
    else:
        result = db_cache.find_tracks_batch_soft(tracks)

    found_in_db = result['found']
    not_found_in_db = result['not_found']
    details = result['details']

    confirmed_listened = [
        idx for idx in found_in_db
        if (details.get(idx) or {}).get('ids')
    ]

    total = len(tracks)
    listened_count = len(confirmed_listened)

    if not json_output:
        print("\n📊 РЕЗУЛЬТАТЫ:")
        print("-" * 70)
        print(f"  ✅ Прослушано (подтверждено в БД): {listened_count} треков")
        print(f"  ❓ Не найдено в БД: {len(not_found_in_db)} треков")
        print(f"  📊 Всего: {total} треков")

    if dry_run:
        return {
            "ok": True,
            "mode": "dry-run",
            "playlist_id": playlist_id,
            "playlist_name": playlist_name,
            "total_tracks": total,
            "unique_artists": len(artists),
            "candidate_listened": listened_count,
        }

    if listened_count == 0:
        if not json_output:
            print("\n✅ Нет треков для удаления")
        return {
            "ok": True,
            "mode": "noop",
            "playlist_id": playlist_id,
            "playlist_name": playlist_name,
            "total_tracks": total,
            "unique_artists": len(artists),
            "candidate_listened": 0,
            "removed_tracks": 0,
        }

    tracks_to_delete = [(idx, tracks[idx], details[idx]) for idx in confirmed_listened]

    if confirm_delete:
        final_tracks = tracks_to_delete
    else:
        if not sys.stdin.isatty():
            return {
                "ok": False,
                "error": "confirmation_required",
                "playlist_id": playlist_id,
                "playlist_name": playlist_name,
                "candidate_listened": listened_count,
            }
        final_tracks = confirm_action(playlist_name, tracks_to_delete, total)
        if final_tracks is None:
            print("❌ Операция отменена")
            return {"ok": False, "mode": "cancelled", "playlist_id": playlist_id}
        if not final_tracks:
            print("✅ Ничего не удаляем")
            return {"ok": True, "mode": "noop", "playlist_id": playlist_id, "removed_tracks": 0}

    if not json_output:
        print("\n💾 Создание резервной копии плейлиста...")
    backup_path = playlist_cache.create_backup(playlist_id, playlist_name, tracks, operation='clean')
    if not json_output:
        print(f"   ✅ Бэкап сохранён: {os.path.basename(backup_path)}")
        print(f"      Треков в бэкапе: {len(tracks)}")

    uris_to_remove = [
        f"spotify:track:{tracks[idx]['track_id']}"
        for idx, _, _ in final_tracks
        if tracks[idx].get('track_id')
    ]
    if not uris_to_remove:
        if not json_output:
            print("❌ Нет валидных URI для удаления")
            print(f"💾 Бэкап сохранён: {backup_path} (status: pending)")
        return {"ok": False, "error": "no_valid_uris", "backup_file": backup_path}

    total_chunks = (len(uris_to_remove) + CHUNK_SIZE - 1) // CHUNK_SIZE
    pb = None if json_output else ProgressBar(
        len(uris_to_remove), prefix=f'🗑️  Удаление ({total_chunks} чанков)', suffix='треков'
    )
    new_snapshot_id = ''

    try:
        for i in range(0, len(uris_to_remove), CHUNK_SIZE):
            chunk = uris_to_remove[i:i + CHUNK_SIZE]
            resp = reader.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
            reader.api_calls += 1
            if isinstance(resp, dict) and resp.get('snapshot_id'):
                new_snapshot_id = resp['snapshot_id']
            if pb:
                pb.update(i + len(chunk))
            if i + CHUNK_SIZE < len(uris_to_remove):
                time.sleep(PAUSE_BETWEEN_CHUNKS)

        if pb:
            pb.finish(f"✅ Удалено {len(uris_to_remove)} треков")

        deleted_indices = {idx for idx, _, _ in final_tracks}
        remaining_tracks = [tracks[i] for i in range(len(tracks)) if i not in deleted_indices]
        playlist_cache.save_playlist_tracks(
            playlist_id=playlist_id,
            playlist_name=playlist_name,
            tracks=remaining_tracks,
            snapshot_id=new_snapshot_id,
            remote_total=len(remaining_tracks),
            updated_after_removal=True,
        )
        playlist_cache.confirm_backup(playlist_id)

        update_after_clean_description(
            reader,
            playlist_id,
            tracks_count=len(remaining_tracks),
            removed_count=len(uris_to_remove),
            current_description=current_description,
        )

        if not json_output:
            print(f"📊 В плейлисте должно быть {len(remaining_tracks)} треков")
            print("💾 Бэкап помечен как 'success' (удалится при выходе)")

        return {
            "ok": True,
            "mode": "applied",
            "playlist_id": playlist_id,
            "playlist_name": playlist_name,
            "total_tracks_before": total,
            "total_tracks_after": len(remaining_tracks),
            "removed_tracks": len(uris_to_remove),
            "backup_file": backup_path,
        }

    except KeyboardInterrupt:
        if pb:
            pb.finish("⚠️ Прервано пользователем")
        print(f"\n💾 БЭКАП СОХРАНЁН: {backup_path}")
        print("   Статус: pending (НЕ удалён).")
        print("   Восстановить можно через меню (пункт 6).")
        return {"ok": False, "error": "interrupted", "backup_file": backup_path}
    except Exception as e:
        if pb:
            pb.finish("❌ Остановлено")
        print(f"\n❌ Ошибка при удалении (запись заблокирована, бэкап остаётся pending): {e}")
        print(f"💾 Бэкап: {backup_path}")
        return {"ok": False, "error": str(e), "backup_file": backup_path}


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

            found = _search_playlists(playlists, query)
            if not found:
                print("❌ Не найдено (поиск по всем словам с fuzzy)")
                continue

            print(f"\n📊 Найдено {len(found)}:")
            print("-" * 70)
            for i, p in enumerate(found, 1):
                name = p.get('name', 'Без названия')[:55]
                status = "🔓" if p.get('public', False) else "🔒"
                track_count = (p.get('items') or p.get('tracks') or {}).get('total', 0)
                print(f"[{i:3}] {name:55} {status} ({track_count} треков)")
            print("-" * 70)

            choice = input("\n👉 Номер плейлиста (или Enter для нового поиска): ").strip()
            if not choice:
                continue
            if choice.isdigit():
                idx = int(choice) - 1
                if 0 <= idx < len(found):
                    clean_playlist_by_id(reader, playlist_cache, db_cache, found[idx].get('id'))
                else:
                    print("❌ Неверный номер")
        except KeyboardInterrupt:
            print("\n👋 До свидания!")
            break
        except Exception as e:
            print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    main()
