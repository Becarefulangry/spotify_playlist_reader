#!/usr/bin/env python3
"""
Discover Artist — сборка плейлиста непрочитанных треков артиста.

Ключевые решения:
- Идём по альбомам партиями (30 по умолчанию).
- 4 режима дискографии:
    [1] Студийные альбомы (без live)
    [2] Всё остальное (синглы, EP, компиляции — без live)
    [3] Только live
    [4] Всё сразу (студийное + live)
- Live определяется по названию (см. discover_filters.looks_like_live).
- Deluxe/Anniversary/Expanded версии в режимах [1]-[3] схлопываются до базовой
  (см. discover_filters.group_albums).
- Строгий/мягкий режим фильтра артистов (для классики — мягкий).
- Кэш: artist_info, artist_albums (раздельно по include_groups), album_tracks.
- Прогресс и накопленные треки — на диске (см. discover_storage).
- Лимит API за сессию — 100.
- Короткие треки (<31 сек) исключаются.
- discover_results перепроверяется через БД при каждом запуске.
- Auto-retry отключён; 429 и геоблок обрабатываются явно.
- Цветной вывод: заголовки, API, ошибки, успех.
- Итоговый отчёт показывает: найдено непрочитанных, из них дублей, копилка.
- Ввод "0" в размере партии = отмена (раньше превращалось в 1).
- При вводе ID плейлиста проверяется совпадение имени с ожидаемым.
- v3.8: рефакторинг, шаг 5. Вынесены discover_config (шаг 1),
  discover_storage (шаг 2), discover_filters (шаг 3), discover_dialogs (шаг 4),
  discover_playlist (шаг 5). Логика не менялась. Остался финал: discover_artist
  (шаг 6) — только оркестрация.
"""
import sys
import os
import logging
from typing import List, Dict, Optional, Tuple

logging.getLogger('spotipy').setLevel(logging.CRITICAL)
logging.getLogger('urllib3').setLevel(logging.CRITICAL)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.progress_bar import Spinner
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache
from utils.artist_utils import (
    parse_artist_url,
    search_artist_by_name,
    get_artist,
    disable_auto_retry,
    format_rate_limit_message,
    RateLimitError,
    GeoBlockError,
    TransientNetworkError,
)

from discover_config import (
    MAX_SESSION_API_CALLS,
    DEFAULT_BATCH_SIZE,
    MIN_TRACK_DURATION_MS,
    DISCOGRAPHY_MODES,
    truncate,
    parse_album_release_year,
)
from discover_storage import (
    load_study_progress,
    save_study_progress,
    load_discover_results,
    save_discover_results,
)
from discover_filters import (
    split_live_albums,
    group_albums,
    filter_solo_tracks,
    deduplicate_tracks,
    prune_short_tracks,
    apply_batch_direction,
)
from discover_dialogs import (
    ask_live_filter,
    print_grouping_report,
    ask_filter_mode,
    ask_batch_direction,
    print_discover_refresh_report,
)
from discover_playlist import create_or_update_playlist


# ========== ПОИСК АРТИСТА ==========

def find_artist(reader) -> Optional[Dict]:
    print()
    print(con.header("🎨 ПОИСК АРТИСТА"))
    print("-" * 70)
    print("💡 Введите имя артиста ИЛИ ссылку Spotify (open.spotify.com/artist/...)")
    print()

    while True:
        user_input = input("🔍 Поиск (или 'e' для выхода): ").strip()
        if user_input.lower() in ['exit', 'quit', 'q', 'e']:
            return None
        if not user_input:
            continue

        artist_id = parse_artist_url(user_input)
        if artist_id:
            print(f"\n🔗 Ссылка распознана. Загрузка артиста...")
            spinner = Spinner("Загрузка...")
            spinner.start()
            try:
                artist = get_artist(reader, artist_id)
                spinner.stop()
                if artist:
                    print(f"{con.ok('✅')} {artist.get('name')}")
                    return artist
                return None
            except RateLimitError as e:
                spinner.stop()
                print(con.api_error(format_rate_limit_message(
                    e.retry_after, context='при загрузке артиста')))
                return None
            except GeoBlockError:
                spinner.stop()
                print(con.api_error("🌍 Spotify недоступен в вашей стране."))
                return None
            except TransientNetworkError as e:
                spinner.stop()
                print(con.api_error(f"📡 Сетевой сбой: {e}"))
                return None

        print(f"\n🔍 Поиск '{user_input}'...")
        spinner = Spinner("Поиск...")
        spinner.start()
        try:
            matches = search_artist_by_name(reader, user_input)
        except RateLimitError as e:
            spinner.stop()
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при поиске артиста')))
            return None
        except GeoBlockError:
            spinner.stop()
            print(con.api_error("🌍 Spotify недоступен в вашей стране."))
            return None
        except TransientNetworkError as e:
            spinner.stop()
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            return None
        spinner.stop()

        if len(matches) == 0:
            print(con.warn(f"❌ Артист '{user_input}' не найден."))
            continue

        if len(matches) == 1:
            artist = matches[0]
            print(f"{con.ok('✅ Найден:')} {artist.get('name')}")
            return artist

        print(f"\n{con.warn('⚠️  Найдено несколько артистов:')}")
        for i, a in enumerate(matches, 1):
            print(f"   [{i}] {a.get('name')} (id: {a.get('id')})")
        print(f"\n💡 Вставьте ссылку на нужного артиста в Spotify.")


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


# ========== MAIN ==========

def main():
    print("=" * 70)
    print(con.header("🎨 DISCOVER ARTIST — НЕПРОСЛУШАННЫЕ ТРЕКИ"))
    print("=" * 70)
    print(con.muted(f"ℹ️  Короткие треки (<{MIN_TRACK_DURATION_MS // 1000} сек) исключаются:"))
    print(con.muted("   Last.fm не скробблит их, они не могут быть найдены в БД."))

    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)
    artist_cache = ArtistCache(reader)
    db_cache = DBCache()

    artist = find_artist(reader)
    if not artist:
        print(con.muted("\n👋 Отменено"))
        return

    artist_id = artist['id']
    artist_name = artist.get('name', 'Unknown')

    print()
    print(con.header(f"🎼 Дискография для '{artist_name}':"))
    for k, mode in DISCOGRAPHY_MODES.items():
        print(f"   [{k}] {mode['name']}")

    while True:
        choice = input("\n👉 Выбор: ").strip()
        if choice in DISCOGRAPHY_MODES:
            mode = DISCOGRAPHY_MODES[choice]
            include_groups = mode['include_groups']
            include_types = mode['types']
            mode_name = mode['name']
            live_filter_mode = mode.get('live_filter', 'all')
            group_versions = mode.get('group_versions', False)
            break
        print(con.error("❌ Введите 1, 2, 3 или 4"))

    session_start_api = reader.api_calls

    if not reader.db_connection:
        print(con.error("❌ Нет подключения к БД"))
        return

    print()
    print(con.header(f"📊 Загрузка данных из БД для '{artist_name}'..."))
    spinner = Spinner("Загрузка...")
    spinner.start()
    db_cache.refresh_for_artists(reader.db_connection, [artist_name])
    spinner.stop()
    artist_db_count = db_cache.count_tracks_for_artist(artist_name)
    print(f"   Прослушанных треков '{artist_name}' в БД: {con.highlight(str(artist_db_count))}")
    print(con.muted("   (в мягком режиме будут также догружаться другие артисты треков)"))

    print()
    try:
        all_albums, from_cache = artist_cache.get_artist_albums(
            artist_id, include_groups=include_groups,
        )
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке альбомов')))
        return
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
        return
    except TransientNetworkError as e:
        print(con.api_error(f"📡 Сетевой сбой при загрузке альбомов: {e}"))
        print(con.warn("   Попробуйте позже."))
        return

    if from_cache:
        print(f"📦 Список альбомов из кэша: {con.highlight(str(len(all_albums)))}")
    else:
        print(f"{con.ok('✅ Загружено и закэшировано:')} {con.highlight(str(len(all_albums)))} альбомов")

    if not all_albums:
        print(con.error("❌ Нет альбомов."))
        return

    albums = [a for a in all_albums if a.get('album_type') in include_types]

    # Применяем live-фильтр согласно режиму
    if live_filter_mode == 'exclude':
        kept, excluded_live = split_live_albums(albums)
        if excluded_live:
            if ask_live_filter(excluded_live):
                albums = kept
                print(con.ok(f"✅ Исключено live: {len(excluded_live)}"))
            else:
                print(con.muted("   Live-альбомы оставлены в выборке."))
    elif live_filter_mode == 'only':
        _, albums = split_live_albums(albums)
        if not albums:
            print(con.warn("⚠️  Live-альбомов не найдено."))
            print(con.muted("   Попробуйте режим [4] Всё сразу или [1] Студийные."))
            return
        print(con.ok(f"✅ Отобрано live-альбомов: {len(albums)}"))
    # 'all' — без фильтра

    # Группировка Deluxe/Anniversary версий (только для режимов 1-3)
    if group_versions:
        albums, grouped_details = group_albums(albums)
        print_grouping_report(grouped_details)

    # Сортировка по году — ПОСЛЕ всех фильтров
    albums.sort(key=lambda a: parse_album_release_year(a.get('release_date', '')))

    if not albums:
        print(con.error(f"❌ Нет альбомов для режима '{mode_name}'"))
        return

    progress = load_study_progress(artist_id)
    processed_ids = set(progress.get('processed_album_ids', []))
    previous_filter = progress.get('artist_filter_mode')
    previous_direction = progress.get('batch_direction')

    collected_tracks, refresh_report = refresh_discover_results(
        artist_id, artist_name, db_cache, reader.db_connection
    )
    print_discover_refresh_report(refresh_report)

    remaining = [a for a in albums if a['id'] not in processed_ids]

    if not remaining:
        filter_mode = previous_filter or 'strict'
        batch_direction = previous_direction or 'oldest_first'
        status = handle_all_processed(
            reader, artist_cache, artist_id, artist_name,
            collected_tracks, db_cache, filter_mode, batch_direction
        )
        if status != 'continue':
            return
        processed_ids = set()
        collected_tracks.clear()
        remaining = list(albums)

    filter_mode = ask_filter_mode(previous_filter)
    batch_direction = ask_batch_direction(previous_direction, len(albums))

    processed_in_mode = sum(1 for a in albums if a['id'] in processed_ids)
    session_api_used = reader.api_calls - session_start_api

    print()
    print(con.header(f"📊 Прогресс по режиму '{mode_name}':"))
    print(f"   Всего альбомов:      {len(albums)}")
    print(f"   Уже обработано:      {processed_in_mode}")
    print(f"   Накоплено треков:    {con.highlight(str(len(collected_tracks)))}")
    print(f"   API-запросов сессии: {con.api_counter(f' {session_api_used}/{MAX_SESSION_API_CALLS} ')}")
    print(f"   Фильтр артистов:     {con.accent('мягкий' if filter_mode == 'loose' else 'строгий')}")
    dir_label = {'oldest_first': 'с начала', 'newest_first': 'с конца', 'interleave': 'чередование'}[batch_direction]
    print(f"   Направление:         {con.accent(dir_label)}")

    batch_input = input(f"\nСколько альбомов обрабатывать за этот запуск? (Enter = {DEFAULT_BATCH_SIZE}): ").strip()
    try:
        batch_size = int(batch_input) if batch_input else DEFAULT_BATCH_SIZE
    except ValueError:
        batch_size = DEFAULT_BATCH_SIZE
    if batch_size <= 0:
        print(con.muted("❌ Отменено (введено 0)"))
        return

    batch = apply_batch_direction(remaining, batch_direction, batch_size)

    print()
    print(con.header(f"📦 Партия: {len(batch)} альбомов (из {len(remaining)} оставшихся)"))
    if batch:
        years = [parse_album_release_year(a.get('release_date', '')) for a in batch]
        years = [y for y in years if y > 0]
        if years:
            print(f"   Диапазон годов: {min(years)}–{max(years)}")
    print(f"   Лимит API за сессию: {MAX_SESSION_API_CALLS}")
    print(f"   Уже потрачено: {session_api_used}")
    print(f"   Пауза между запросами: 2 сек")

    if input("\nПродолжить? (y/n): ").strip().lower() not in ['y', 'yes']:
        print(con.muted("❌ Отменено"))
        return

    initial_collected_count = len(collected_tracks)
    processed_in_session = 0
    short_skipped_total = 0
    new_tracks_in_session = 0
    albums_skipped_network = 0
    last_reported_api = session_api_used
    warned_80 = session_api_used >= 80
    warned_95 = session_api_used >= 95

    for i, album in enumerate(batch, 1):
        session_used = reader.api_calls - session_start_api
        if session_used >= MAX_SESSION_API_CALLS:
            print()
            print(con.api_error(f"🛑 Достигнут лимит API за сессию: {session_used}/{MAX_SESSION_API_CALLS}"))
            break

        if session_used - last_reported_api >= 10:
            print()
            print(con.api_counter(f" 📊 API: {session_used}/{MAX_SESSION_API_CALLS} "))
            last_reported_api = session_used
        if session_used >= 80 and not warned_80:
            print()
            print(con.api_warn(f" ⚠️  API: {session_used}/{MAX_SESSION_API_CALLS} — осталось {MAX_SESSION_API_CALLS - session_used} "))
            warned_80 = True
        if session_used >= 95 and not warned_95:
            print()
            print(con.api_error(f" ⚠️  API: {session_used}/{MAX_SESSION_API_CALLS} — осталось {MAX_SESSION_API_CALLS - session_used} "))
            warned_95 = True

        album_name = truncate(album.get('name', '?'), 60)
        year = parse_album_release_year(album.get('release_date', ''))
        print()
        print(f"{con.info(f'[{i}/{len(batch)}]')} {album_name} ({year})")

        try:
            raw_tracks, from_cache = artist_cache.get_album_tracks(album['id'])
        except RateLimitError as e:
            print()
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при загрузке треков')))
            print(con.warn("   Прогресс сохранён. Запустите позже."))
            break
        except GeoBlockError:
            print()
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            print(con.warn("   Прогресс сохранён."))
            break
        except TransientNetworkError as e:
            print()
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            print(con.warn("   Альбом пропущен, не помечен обработанным — попадёт в следующий запуск."))
            albums_skipped_network += 1
            continue

        if from_cache:
            print(f"   {con.muted('📦 из кэша:')} {len(raw_tracks)}")
        else:
            print(f"   {con.info('🌐 загружено:')} {len(raw_tracks)}")

        solo, short_skipped = filter_solo_tracks(raw_tracks, album, artist_name, mode=filter_mode)
        short_skipped_total += short_skipped
        print(f"   🎤 сольных: {len(solo)}")
        if short_skipped:
            print(f"   {con.warn('⏱️  коротких')} (<{MIN_TRACK_DURATION_MS // 1000}с) пропущено: {short_skipped}")

        # Мягкий режим: догружаем в БД всех артистов треков, которых ещё нет в кэше
        if filter_mode == 'loose' and solo:
            artists_to_load = set()
            for t in solo:
                for a in t.get('artists', []):
                    if a and not db_cache.has_artist(a):
                        artists_to_load.add(a)
            if artists_to_load:
                print(f"   {con.info('📚 догрузка артистов в БД:')} {len(artists_to_load)}")
                db_cache.refresh_for_artists(reader.db_connection, list(artists_to_load))

        new_unlistened = []
        for t in solo:
            artists = t.get('artists') or [artist_name]
            if filter_mode == 'loose':
                found = db_cache.is_track_listened_soft_multi(t['name'], artists)
            else:
                found = db_cache.is_track_listened_soft(artist_name, t['name'])
            if not found:
                new_unlistened.append(t)

        if new_unlistened:
            print(f"   {con.ok('🆕 непрослушанных:')} {con.highlight(str(len(new_unlistened)))}")
            new_tracks_in_session += len(new_unlistened)
        else:
            print(f"   {con.muted('🆕 непрослушанных: 0')}")

        collected_tracks.extend(new_unlistened)
        collected_tracks = deduplicate_tracks(collected_tracks)

        processed_ids.add(album['id'])
        save_study_progress(artist_id, artist_name, processed_ids,
                            filter_mode=filter_mode,
                            batch_direction=batch_direction)
        save_discover_results(artist_id, artist_name, collected_tracks)

        processed_in_session += 1

    print()
    print("=" * 70)
    print(con.success_banner(" ✅ СЕССИЯ ЗАВЕРШЕНА "))
    print("=" * 70)
    print(f"   Обработано альбомов:    {con.ok(f'{processed_in_session}/{len(batch)}')}")
    print(f"   Всего прогресс:         {len([a for a in albums if a['id'] in processed_ids])}/{len(albums)}")

    # Итоговый отчёт: найдено / дубли / копилка
    if new_tracks_in_session:
        print(f"   Найдено непрослушанных: {con.highlight(str(new_tracks_in_session))}")
        duplicates = new_tracks_in_session - (len(collected_tracks) - initial_collected_count)
        if duplicates > 0:
            print(f"      из них дублей:        {duplicates}")
    print(f"   Копилка (итого):        {con.highlight(str(len(collected_tracks)))}")

    if short_skipped_total:
        print(f"   ⏱️  Пропущено коротких:  {short_skipped_total}")
    if albums_skipped_network:
        print(f"   📡 Пропущено из-за сети: {con.warn(str(albums_skipped_network))}")
        print(con.muted("      Эти альбомы не помечены обработанными — попадут в следующий запуск."))
    print(f"   API-запросов сессии:    {con.api_counter(f' {reader.api_calls - session_start_api}/{MAX_SESSION_API_CALLS} ')}")
    print("=" * 70)

    if collected_tracks:
        if input("\nСоздать/обновить плейлист из накопленного? (y/n): ").strip().lower() in ['y', 'yes']:
            create_or_update_playlist(reader, artist_name, collected_tracks)
    else:
        print(con.muted("\n⚠️  Нет накопленных непрослушанных треков."))


if __name__ == "__main__":
    main()