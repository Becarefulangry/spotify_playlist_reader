#!/usr/bin/env python3
"""Discover Agent — пакетный сбор непрослушанных треков в кэш и выгрузка в плейлисты."""
import argparse
import logging
import os
import sys
from typing import List, Optional

logging.getLogger('spotipy').setLevel(logging.CRITICAL)
logging.getLogger('urllib3').setLevel(logging.CRITICAL)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.progress_bar import Spinner
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache
from utils.artist_utils import disable_auto_retry

from scripts.discover.discover_config import MAX_SESSION_API_CALLS
from scripts.discover.discover_agent_config import (
    AGENT_CACHE_DIR,
    DEFAULT_CONFIG_PATH,
    clear_agent_cache,
    filter_entries_by_indices,
    format_label_fallback,
    load_agent_cache,
    load_all_agent_caches,
    load_artist_info_cache_name,
    load_or_create_config,
    parse_artist_entry,
    parse_artist_selection,
)
from scripts.discover.discover_agent_flow import (
    export_cached_to_playlists,
    prefetch_missing_artist_names,
    print_agent_preview,
    print_playlist_names,
    process_single_artist,
)


def main(argv: Optional[List[str]] = None):
    parser = argparse.ArgumentParser(
        description="Discover Agent — сбор в кэш, список имён и выгрузка в плейлисты"
    )
    parser.add_argument('--config', default=DEFAULT_CONFIG_PATH,
                        help=f"Путь к JSON конфигу (по умолчанию {DEFAULT_CONFIG_PATH})")
    parser.add_argument('--clear-cache', action='store_true',
                        help="Очистить кэш cache/discover_agent/*.json перед запуском")
    parser.add_argument('--names-only', action='store_true',
                        help="Только вывести список названий плейлистов из кэша (Этап 1.5)")
    parser.add_argument('--export-only', action='store_true',
                        help="Только выгрузить накопленный кэш в плейлисты (Этап 2)")
    parser.add_argument('--yes', '-y', action='store_true',
                        help="Запустить Этап 1 сразу без интерактивного подтверждения")
    args, _ = parser.parse_known_args(argv)

    print("=" * 70)
    print(con.header("🤖 DISCOVER AGENT — ПАКЕТНЫЙ DISCOVER"))
    print("=" * 70)

    if args.clear_cache:
        removed = clear_agent_cache()
        print(con.ok(f"🗑️  Очищено файлов кэша агента: {removed}"))

    if args.names_only:
        reader = SpotifyPlaylistReader(quiet=True)
        disable_auto_retry(reader)
        print_playlist_names(load_all_agent_caches(), reader=reader)
        return

    cfg = load_or_create_config(args.config)
    if not cfg:
        return

    prefetch_missing_artist_names(cfg, args.config)
    cfg = load_or_create_config(args.config) or cfg
    print_agent_preview(cfg, args.config)

    raw_artists = cfg['artists']
    selected_indices: Optional[List[int]] = None
    effective_batch_size: int = cfg['batch_size']

    run_stage_1 = not args.export_only
    run_stage_2 = args.export_only

    if not args.export_only and not args.yes:
        print(con.header("Что делаем?"))
        print("   [1] Запустить Этап 1 (добрать следующую партию в кэш)")
        print("   [2] Этап 1.5 — вывести список названий плейлистов (с проверкой Spotify)")
        print("   [3] Этап 2 — выгрузить накопленный кэш в плейлисты")
        print("   [e] Выход")
        action = input("\n👉 Выбор (Enter = 1): ").strip().lower() or '1'
        if action in ('e', 'exit', 'quit', 'q'):
            print(con.muted("👋 Отменено"))
            return
        if action == '2':
            reader = SpotifyPlaylistReader(quiet=True)
            disable_auto_retry(reader)
            print_playlist_names(load_all_agent_caches(), reader=reader)
            return
        if action == '3':
            run_stage_1 = False
            run_stage_2 = True
        elif action != '1':
            print(con.error("❌ Неверный выбор."))
            return

        if raw_artists and (run_stage_1 or run_stage_2):
            while True:
                sel_input = input(
                    f"Кого грузим? (Enter = все 1-{len(raw_artists)}, "
                    f"номера или интервал, напр. 1, 3 или 24-48): "
                ).strip()
                parsed = parse_artist_selection(sel_input, len(raw_artists))
                if parsed is not None:
                    selected_indices = parsed
                    break
                print(con.error(
                    f"❌ Введите номера или интервал от 1 до {len(raw_artists)} "
                    f"(напр. 24-48) или нажмите Enter для всех."
                ))

        if run_stage_1 and raw_artists:
            batch_override = input(
                f"Размер партии на этот запуск (Enter = {cfg['batch_size']} из конфига): "
            ).strip()
            if batch_override:
                try:
                    val = int(batch_override)
                    if val > 0:
                        effective_batch_size = val
                    else:
                        print(con.warn(f"   ⚠️  Число должно быть > 0, оставляем {cfg['batch_size']}."))
                except ValueError:
                    print(con.warn(f"   ⚠️  Некорректное число, оставляем {cfg['batch_size']}."))

    if selected_indices is None:
        selected_indices = list(range(len(raw_artists)))

    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)
    session_start_api = reader.api_calls

    if run_stage_1:
        if not raw_artists:
            print(con.warn(f"⚠️  В {args.config} список 'artists' пуст."))
            return
        if not reader.db_connection:
            print(con.error("❌ Нет подключения к БД"))
            return

        artist_cache = ArtistCache(reader)
        db_cache = DBCache()
        total_selected = len(selected_indices)
        total_added = 0

        for step_num, idx in enumerate(selected_indices, 1):
            raw_entry = raw_artists[idx]
            used = reader.api_calls - session_start_api
            if used >= MAX_SESSION_API_CALLS:
                print()
                print(con.api_error(f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"))
                break

            artist_id, _, _ = parse_artist_entry(raw_entry)
            cached = load_agent_cache(artist_id) if artist_id else {}
            info_name = load_artist_info_cache_name(artist_id) if artist_id else None
            label = format_label_fallback(raw_entry, cached, info_name)

            print(f"\n[{step_num}/{total_selected}] (#{idx + 1}) Обработка: {label}")
            spinner = Spinner("Сбор...")
            spinner.start()
            status, added = process_single_artist(
                reader,
                artist_cache,
                db_cache,
                raw_entry,
                idx,
                args.config,
                cfg['mode'],
                cfg['filter_mode'],
                cfg['batch_direction'],
                effective_batch_size,
                session_start_api,
            )
            spinner.stop()
            total_added += added

            if status == 'stop_api':
                used = reader.api_calls - session_start_api
                print()
                print(con.api_error(f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"))
                break
            if status == 'fatal_stop':
                break

        used_total = reader.api_calls - session_start_api
        print()
        print("=" * 70)
        print(con.success_banner(" ✅ ЭТАП 1 ЗАВЕРШЁН "))
        print("=" * 70)
        print(f"   Новых треков добавлено: {con.highlight(str(total_added))}")
        print(f"   Кэш агента:            {AGENT_CACHE_DIR}/")
        print(f"   API-запросов сессии:    {con.api_counter(f' {used_total}/{MAX_SESSION_API_CALLS} ')}")
        print("=" * 70)

    all_entries = load_all_agent_caches()
    entries = filter_entries_by_indices(all_entries, raw_artists, selected_indices)

    if run_stage_1:
        print_playlist_names(entries, reader=reader)

    if run_stage_2:
        export_cached_to_playlists(reader, entries, session_start_api)
    elif entries:
        ans = input("\nВыгрузить накопленные треки в плейлисты сейчас? (y/n): ").strip().lower()
        if ans in ('y', 'yes'):
            export_cached_to_playlists(reader, entries, session_start_api)


if __name__ == "__main__":
    main()
