#!/usr/bin/env python3
"""
Classical Discover — постепенное проникновение в классику.

Идея:
- Пользователь ищет композитора (Бетховен) ИЛИ исполнителя/дирижёра/оркестр.
- Скрипт берёт album-группу артиста (только 'album').
- Различает три статуса альбомов:
    * completed — все треки альбома есть в БД (прослушано);
    * in_progress — взяты в плейлист, но не все треки прослушаны;
    * new — ещё не брали.
- При каждом запуске перепроверяет in_progress через БД: если всё
  прослушалось — переводит в completed, если нет — оставляет в работе.
- Даёт выбор: продолжить с in_progress (напомнить) или взять новые.
- Плейлист "{Artist} — Classical Discover", дополняется.

Особенности классики:
- Live НЕ отсекаем (для классики норма).
- Дедупликация — стандартная (по имени+длительности).
- appears_on НЕ используем.
- Накопленные треки между сессиями НЕ хранятся.

v2 (2026-11-03):
- ask_batch_direction (с ранних / с поздних / чередование).
- prompt_for_playlist_id: inline-запрос URL.

v3 (2026-11-03):
- Разделены processed_album_ids (взято) и completed_album_ids (прослушано).
- evaluate_albums_state(): перепроверка in_progress через БД при каждом запуске.
- Меню "продолжить с in_progress" vs "взять новые".

v4 (2026-11-03):
- in_progress сортируется по году (было: порядок из set — рандом).
- Убран try_create_playlist: у приложения нет scope playlist-modify-private,
  API-вызов всё равно падал с 403. Теперь сразу prompt_for_playlist_id.

v5 (сессия 23, 2026-11-27):
- Рефакторинг на плоские модули (по аналогии с discover_artist v3.8):
    * classical_config  — константы, pure-утилиты, filter_tracks_loose,
                          deduplicate_tracks, apply_direction.
    * classical_storage — progress JSON + evaluate_albums_state.
    * classical_playlist — Spotify: find/add/clear/prompt/create_or_update.
    * classical_dialogs — ask_artist_role, ask_batch_direction,
                          print_in_progress_list, print_tracks_list.
- classical_discover.py оставлен как точка входа:
  find_artist + process_batch + main. Логика не менялась.
- Inline-блоки "В работе" и "НЕПРОСЛУШАННЫЕ ТРЕКИ" вынесены в диалоги.

v5.1 (сессия 25, 2026-11-30):
- find_artist вынесен в artist_search.py (общий с discover_artist).
  Логика 1:1. Из импортов убраны parse_artist_url / search_artist_by_name /
  get_artist — использовались только в find_artist.
"""
import sys
import os
import logging
from typing import List, Dict

logging.getLogger('spotipy').setLevel(logging.CRITICAL)
logging.getLogger('urllib3').setLevel(logging.CRITICAL)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.progress_bar import Spinner
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache
from utils.artist_utils import (
    disable_auto_retry,
    format_rate_limit_message,
    RateLimitError,
    GeoBlockError,
    TransientNetworkError,
)

from artist_search import find_artist

from .classical_config import (
    MAX_SESSION_API_CALLS,
    DEFAULT_BATCH_SIZE,
    MIN_TRACK_DURATION_MS,
    truncate,
    parse_album_release_year,
    apply_direction,
    filter_tracks_loose,
    deduplicate_tracks,
)
from .classical_storage import (
    load_classical_progress,
    save_classical_progress,
    evaluate_albums_state,
)
from .classical_playlist import create_or_update_playlist
from .classical_dialogs import (
    ask_artist_role,
    ask_batch_direction,
    print_in_progress_list,
    print_tracks_list,
)


# ========== ОБРАБОТКА ПАРТИИ ==========

def process_batch(reader, artist_name: str, batch: List[Dict],
                  artist_cache: ArtistCache, db_cache: DBCache) -> List[Dict]:
    collected: List[Dict] = []
    session_start_api = reader.api_calls
    short_skipped_total = 0
    new_tracks_total = 0
    albums_skipped_network = 0
    processed_ok = 0

    for i, album in enumerate(batch, 1):
        session_used = reader.api_calls - session_start_api
        if session_used >= MAX_SESSION_API_CALLS:
            print()
            print(con.api_error(f"🛑 Достигнут лимит API за сессию: {session_used}/{MAX_SESSION_API_CALLS}"))
            break

        album_name = truncate(album.get('name', '?'), 60)
        year = parse_album_release_year(album.get('release_date', ''))
        print()
        print(f"{con.info(f'[{i}/{len(batch)}]')} {album_name} ({year})")

        try:
            raw_tracks, from_cache = artist_cache.get_album_tracks(album['id'])
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при загрузке треков')))
            break
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен."))
            break
        except TransientNetworkError as e:
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            print(con.warn("   Альбом пропущен, попадёт в следующий запуск."))
            albums_skipped_network += 1
            continue

        if from_cache:
            print(f"   {con.muted('📦 из кэша:')} {len(raw_tracks)}")
        else:
            print(f"   {con.info('🌐 загружено:')} {len(raw_tracks)}")

        kept, short_skipped = filter_tracks_loose(raw_tracks, album, artist_name)
        short_skipped_total += short_skipped
        print(f"   🎼 треков артиста: {len(kept)}")
        if short_skipped:
            print(f"   {con.warn('⏱️  коротких')}: {short_skipped}")

        if kept:
            artists_to_load = set()
            for t in kept:
                for a in t.get('artists', []):
                    if a and not db_cache.has_artist(a):
                        artists_to_load.add(a)
            if artists_to_load:
                print(f"   {con.info('📚 догрузка артистов в БД:')} {len(artists_to_load)}")
                db_cache.refresh_for_artists(reader.db_connection, list(artists_to_load))

        new_unlistened = []
        for t in kept:
            artists = t.get('artists') or [artist_name]
            if not db_cache.is_track_listened_soft_multi(t['name'], artists):
                new_unlistened.append(t)

        if new_unlistened:
            print(f"   {con.ok('🆕 непрослушанных:')} {con.highlight(str(len(new_unlistened)))}")
            new_tracks_total += len(new_unlistened)
        else:
            print(f"   {con.muted('🆕 непрослушанных: 0')}")

        collected.extend(new_unlistened)
        collected = deduplicate_tracks(collected)
        processed_ok += 1

    print()
    print("=" * 70)
    print(con.success_banner(" ✅ СЕССИЯ ЗАВЕРШЕНА "))
    print("=" * 70)
    print(f"   Обработано альбомов:    {con.ok(f'{processed_ok}/{len(batch)}')}")
    if new_tracks_total:
        print(f"   Найдено непрослушанных: {con.highlight(str(new_tracks_total))}")
    print(f"   Копилка (в сессии):     {con.highlight(str(len(collected)))}")
    if short_skipped_total:
        print(f"   ⏱️  Пропущено коротких:  {short_skipped_total}")
    if albums_skipped_network:
        print(f"   📡 Пропущено из-за сети: {con.warn(str(albums_skipped_network))}")
    print(f"   API-запросов сессии:    {con.api_counter(f' {reader.api_calls - session_start_api}/{MAX_SESSION_API_CALLS} ')}")
    print("=" * 70)

    return collected


# ========== MAIN ==========

def main():
    print("=" * 70)
    print(con.header("🎻 CLASSICAL DISCOVER — ПОСТЕПЕННОЕ ПРОНИКНОВЕНИЕ В КЛАССИКУ"))
    print("=" * 70)
    print(con.muted(f"ℹ️  Короткие треки (<{MIN_TRACK_DURATION_MS // 1000} сек) исключаются:"))
    print(con.muted("   Last.fm не скробблит их, они не могут быть найдены в БД."))
    print(con.muted("ℹ️  Live НЕ отсекаем — для классики это норма."))
    print(con.muted("ℹ️  Только album-группа (без single/compilation/appears_on)."))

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

    print()
    try:
        all_albums, from_cache = artist_cache.get_artist_albums(
            artist_id, include_groups='album',
        )
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке альбомов')))
        return
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране."))
        return
    except TransientNetworkError as e:
        print(con.api_error(f"📡 Сетевой сбой: {e}"))
        return

    if from_cache:
        print(f"📦 Список альбомов из кэша: {con.highlight(str(len(all_albums)))}")
    else:
        print(f"{con.ok('✅ Загружено и закэшировано:')} {con.highlight(str(len(all_albums)))} альбомов")

    if not all_albums:
        print(con.error("❌ Нет альбомов."))
        return

    all_albums.sort(key=lambda a: parse_album_release_year(a.get('release_date', '')))

    progress = load_classical_progress(artist_id)
    processed_ids = set(progress.get('processed_album_ids', []))
    completed_ids = set(progress.get('completed_album_ids', []))
    previous_role = progress.get('role')
    previous_direction = progress.get('batch_direction')

    in_progress = []
    if processed_ids and (processed_ids - completed_ids):
        print()
        print(con.muted("🔍 Проверка статуса ранее взятых альбомов..."))
        new_completed, in_progress = evaluate_albums_state(
            artist_name, processed_ids, completed_ids, all_albums,
            artist_cache, db_cache,
        )
        if new_completed:
            completed_ids.update(new_completed)
            save_classical_progress(
                artist_id, artist_name,
                previous_role or 'performer',
                processed_ids, completed_ids,
                direction=previous_direction,
            )
            print(f"   ✅ полностью прослушано с прошлого раза: {len(new_completed)}")

    in_progress.sort(key=lambda x: parse_album_release_year(x[0].get('release_date', '')))

    n_completed = len(completed_ids)
    n_new = len(all_albums) - len(processed_ids)

    print()
    print(con.header(f"📊 Прогресс по '{artist_name}':"))
    print(f"   Всего альбомов:        {len(all_albums)}")
    print(f"   Полностью прослушано:  {con.ok(str(n_completed))}")
    print(f"   В работе (взяты):      {con.warn(str(len(in_progress)))}")
    print(f"   Ещё не брали:          {con.highlight(str(n_new))}")

    if not in_progress and n_new == 0:
        print(con.ok("\n✅ Все альбомы прослушаны!"))
        return

    mode = 'new'
    if in_progress:
        print_in_progress_list(in_progress)

        print()
        print(con.header("   Что делаем?"))
        print("   [1] Продолжить с ними (проверить и показать не прослушанное)")
        if n_new > 0:
            print("   [2] Взять новые")
        print("   [3] Отменить")
        choice = input("\n👉 Выбор (Enter = 1): ").strip() or '1'

        if choice == '3':
            print(con.muted("❌ Отменено"))
            return
        elif choice == '1':
            mode = 'in_progress'
        elif choice == '2':
            mode = 'new'

    if mode == 'in_progress':
        batch = [a for a, _, _ in in_progress]
        role = previous_role or 'performer'
        direction = previous_direction or 'oldest_first'
    else:
        if n_new == 0:
            print(con.warn("⚠️  Новых альбомов нет — все уже брались."))
            return

        role = ask_artist_role(previous_role)

        candidates = [a for a in all_albums if a['id'] not in processed_ids]

        earliest_year = parse_album_release_year(candidates[0].get('release_date', '')) if candidates else 0
        latest_year = parse_album_release_year(candidates[-1].get('release_date', '')) if candidates else 0
        direction = ask_batch_direction(previous_direction, earliest_year, latest_year)

        batch_input = input(f"\nСколько взять? (Enter = {DEFAULT_BATCH_SIZE}): ").strip()
        try:
            batch_size = int(batch_input) if batch_input else DEFAULT_BATCH_SIZE
        except ValueError:
            batch_size = DEFAULT_BATCH_SIZE
        if batch_size <= 0:
            print(con.muted("❌ Отменено (введено 0)"))
            return

        batch = apply_direction(candidates, direction, batch_size)

    dir_label = {
        'oldest_first': 'от самых ранних',
        'newest_first': 'от самых поздних',
        'interleave': 'чередование',
    }[direction]

    print()
    print(con.header(f"📦 Партия: {len(batch)} альбомов"))
    print(con.muted(f"   Режим: {'в работе' if mode == 'in_progress' else 'новые'}, {dir_label}"))
    for i, a in enumerate(batch, 1):
        year = parse_album_release_year(a.get('release_date', ''))
        year_str = str(year) if year else "????"
        print(f"   [{i:2}] {year_str}  {truncate(a.get('name', '?'), 60)}")

    if input("\nПродолжить? (y/n): ").strip().lower() not in ['y', 'yes']:
        print(con.muted("❌ Отменено"))
        return

    print()
    print(con.header("🎻 Обработка партии..."))

    collected = process_batch(reader, artist_name, batch, artist_cache, db_cache)

    for a in batch:
        processed_ids.add(a['id'])

    new_completed2, _ = evaluate_albums_state(
        artist_name, processed_ids, completed_ids, all_albums,
        artist_cache, db_cache,
    )
    if new_completed2:
        completed_ids.update(new_completed2)

    save_classical_progress(
        artist_id, artist_name, role,
        processed_ids, completed_ids,
        direction=direction,
    )

    n_completed = len(completed_ids)
    n_in_progress = len(processed_ids) - n_completed
    n_new = len(all_albums) - len(processed_ids)
    print()
    print(con.header("📊 Итог:"))
    print(f"   Полностью прослушано:  {con.ok(str(n_completed))}")
    print(f"   В работе (взяты):      {con.warn(str(n_in_progress))}")
    print(f"   Ещё не брали:          {con.highlight(str(n_new))}")

    if collected:
        print_tracks_list(collected, max_show=20)

        if input("\nСоздать/дополнить плейлист? (y/n): ").strip().lower() in ['y', 'yes']:
            create_or_update_playlist(reader, artist_name, collected)
    else:
        print(con.muted("\n⚠️  Нет накопленных непрослушанных треков."))


if __name__ == "__main__":
    main()