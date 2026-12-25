#!/usr/bin/env python3
"""
Discover Flow — перепроверка накопленных и меню 100% прогресса.

v1.0 (сессия 25): вынесено из discover_artist.py v3.9. Логика 1:1.

Содержит:
  - refresh_discover_results: перепроверка накопленных треков через БД
    (is_track_listened_soft_multi), prune_short_tracks, deduplicate_tracks,
    догрузка артистов в кэш.
  - handle_all_processed: меню «все альбомы уже обработаны» — создать
    плейлист / сбросить прогресс / обновить альбомы / отменить.

Точка входа остаётся scripts/discover_artist.py::main().
"""
from typing import Dict, List, Tuple

from utils import console as con
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache

from scripts.discover.discover_storage import (
    load_discover_results,
    save_discover_results,
    save_study_progress,
)
from scripts.discover.discover_filters import (
    prune_short_tracks,
    deduplicate_tracks,
)
from scripts.discover.discover_playlist import create_or_update_playlist


# ========== ПЕРЕПРОВЕРКА JSON ==========

def refresh_discover_results(artist_id: str, artist_name: str,
                              db_cache: DBCache,
                              db_connection=None) -> Tuple[List[Dict], Dict]:
    """
    Перепроверяет накопленные треки через БД.

    ВАЖНО: проверка всегда идёт по всем артистам каждого трека
    (is_track_listened_soft_multi). Для strict это не даёт ложных
    удалений, потому что в strict-коллекции только сольные треки
    целевого артиста. Для loose — это как раз то, что нужно:
    трек, сохранённый ранее как «непрослушанный», но найденный
    сейчас у любого артиста из его состава, будет удалён.
    """
    discover = load_discover_results(artist_id)
    raw = discover.get('tracks', [])

    report = {
        'initial': len(raw),
        'short_removed': 0,
        'now_listened': 0,
        'remaining': 0,
        'artists_loaded': 0,
    }

    if not raw:
        return [], report

    cleaned, short_removed = prune_short_tracks(raw)
    report['short_removed'] = short_removed
    cleaned = deduplicate_tracks(cleaned)

    # Догружаем в кэш всех артистов сохранённых треков, которых там ещё нет
    if db_connection and cleaned:
        artists_to_load = set()
        for t in cleaned:
            for a in t.get('artists', []):
                if a and not db_cache.has_artist(a):
                    artists_to_load.add(a)
        if artists_to_load:
            report['artists_loaded'] = len(artists_to_load)
            db_cache.refresh_for_artists(db_connection, list(artists_to_load))

    still_unlistened = []
    now_listened = 0
    for t in cleaned:
        name = t.get('name', '')
        if not name:
            continue
        artists = t.get('artists') or [artist_name]
        found = db_cache.is_track_listened_soft_multi(name, artists)
        if found:
            now_listened += 1
        else:
            still_unlistened.append(t)

    report['now_listened'] = now_listened
    report['remaining'] = len(still_unlistened)

    changed = (short_removed > 0 or now_listened > 0
               or len(still_unlistened) != len(raw))
    if changed:
        save_discover_results(artist_id, artist_name, still_unlistened)

    return still_unlistened, report


# ========== МЕНЮ 100% ПРОГРЕССА ==========

def handle_all_processed(reader, artist_cache: ArtistCache,
                        artist_id: str, artist_name: str,
                        collected_tracks: List[Dict],
                        db_cache: DBCache,
                        filter_mode: str,
                        batch_direction: str) -> str:
    print()
    print(con.ok(f"✅ У артиста {artist_name} все альбомы уже обработаны."))
    print(f"   Накоплено непрослушанных: {con.highlight(str(len(collected_tracks)))}")
    print()
    print(con.header("   Что делаем?"))
    if collected_tracks:
        print("   [1] Создать плейлист из накопленного")
    else:
        print(con.muted("   [1] (нет накопленных треков)"))
    print("   [2] Сбросить прогресс и пройти заново")
    print("   [3] Обновить список альбомов (если вышли новые релизы)")
    print("   [4] Отменить")

    choice = input("\n👉 Выбор: ").strip()

    if choice == '1':
        if collected_tracks:
            create_or_update_playlist(reader, artist_name, collected_tracks)
        else:
            print(con.warn("❌ Нет накопленных треков."))
        return 'exit'

    elif choice == '2':
        print()
        print(con.warn("⚠️  Все альбомы будут обработаны заново."))
        print(con.warn("   Накопленные треки будут очищены и найдены снова при проходе."))
        confirm = input("   Продолжить? (y/n): ").strip().lower()
        if confirm not in ['y', 'yes']:
            return 'exit'

        save_study_progress(artist_id, artist_name, set(),
                            filter_mode=filter_mode,
                            batch_direction=batch_direction)
        save_discover_results(artist_id, artist_name, [])
        print(con.ok("✅ Прогресс сброшен. Продолжаем в этой же сессии..."))
        return 'continue'

    elif choice == '3':
        artist_cache.invalidate_artist(artist_id)
        print(con.ok("✅ Кэш альбомов сброшен."))
        print("   Запустите discover снова — увидите новые релизы.")
        return 'exit'

    else:
        return 'exit'