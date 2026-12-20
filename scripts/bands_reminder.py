#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bands you should listen to — v2.7.0 (2026-12-20)

= Что нового в v2.7.0 =

  - Проверка дублей artist_id в bands_to_listen.json (root-root и внутри
    одного linked) с предварительным подтверждением удаления.
  - Компактное описание плейлиста одной строкой (≤ 300 символов) с
    условиями отбора, режимом заливки и количеством треков.
  - Режим «Дополнить» ([1] Дополнить / [2] Заменить / [3] Отменить)
    с дедупликацией по URI, как в discover_playlist.py.
  - В конце DRY-RUN (в TTY) можно сразу перейти к заливке в плейлист
    без повторного прогона; last_run.json теперь сохраняется и в DRY-RUN.

= v2.6.0 (2026-11-30) =

  Рефакторинг: логика обработки слота вынесена в bands_flow.py.
  - _collect_bundle_artists, _collapse_album_versions, process_artist,
    _apply_names → bands_flow.py (v1.0).
  - В bands_reminder.py остались: main(), save_last_run, _entry_label,
    _print_matched.
  Логика 1:1 с v2.5.1. Только перенос.

= v2.5.1 (2026-11-29) =

  Схлопывание версий одного альбома по normalize(album), MAX(last_play)
  в группе. Фикс «David Bowie Never Let Me Down (2013 + 2018 remaster)».

= v2.5.0 (2026-11-28) =

  bundle = 1 слот. process_artist bundle-aware: собирает кандидатов
  со всех артистов бандла (parent + enabled linked), сортирует по
  last_play ASC, идёт до первого matched.

= v2.4.0 (2026-11-28) =

  bundle group + solo (linked), url→id, --normalize-json расширен.

= v2.3.2, v2.3.1, v2.3.0, v2.2.1, v2.2.0 = — см. саммари v3.17.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import argparse
import json
from datetime import datetime

from core.spotify_client import SpotifyPlaylistReader
from utils import console_colors as cc

from bands_config import (
    BANDS_JSON, CACHE_DIR, LAST_RUN_JSON, ALBUM_LOOKUP_JSON,
    PLAYLIST_ID_DEFAULT, CHUNK_SIZE, DEFAULT_MAX_ARTISTS,
    get_artist_group, get_artist_priority, get_artist_include_singles,
    get_artist_id, get_artist_linked,
    migrate_urls_to_ids,
    find_duplicate_artist_ids, remove_duplicate_artist_ids,
    parse_csv_groups, parse_csv_priorities, filter_artists,
    dump_bands_json,
)
from bands_cache import (
    load_cache, save_cache, clear_cache_file,
)
from bands_spotify import (
    _reset_api_counter, get_session_api_calls, _format_api_line,
    _call_with_429_retry, get_playlist_track_uris,
    update_playlist_description,
)
from bands_dialogs import (
    build_args_interactive, print_groups, print_priorities,
    _ask_playlist_action, ask_remove_duplicates,
)
from bands_flow import (
    process_artist, _apply_names,
)

try:
    from utils.api_counter import get_today as _get_api_today
except ImportError:
    _get_api_today = None


def save_last_run(payload):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LAST_RUN_JSON, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _entry_label(entry):
    """v2.5.0: 'Name (+N)' для бандла, 'Name' для обычного."""
    name = entry.get('name') or get_artist_id(entry) or '?'
    linked_count = len(get_artist_linked(entry))
    if linked_count:
        return f"{name} (+{linked_count})"
    return name


def _print_matched(result):
    """v2.5.0: печать matched с учётом bundle."""
    m = result['matched']
    matched_from = m.get('db_artist') or result['artist_name']
    linked_count = result.get('linked_count', 0)

    if linked_count:
        print("   " + cc.c_matched(
            f"✅ {result['artist_name']} (+{linked_count}) → «{m['db_album']}» "
            f"от {matched_from}"
        ))
    else:
        print("   " + cc.c_matched(
            f"✅ {result['artist_name']} → «{m['db_album']}»"
        ))

    print(f"      последнее прослушивание: {m['db_last_play']} "
          f"({m['db_plays']} прослушиваний)")
    rel = m.get('spotify_release_date')
    deluxe_mark = " [deluxe-fallback]" if m.get('deluxe_fallback') else ""
    manual = m.get('single_manual')
    manual_mark = ""
    if manual == 'include':
        manual_mark = " [manual include]"
    elif manual == 'once':
        manual_mark = " [manual once]"
    if rel:
        print(f"      Spotify: «{m['spotify_album_name']}» ({rel}), "
              f"{result['track_count']} треков{deluxe_mark}{manual_mark}")
    else:
        print(f"      Spotify: «{m['spotify_album_name']}», "
              f"{result['track_count']} треков{deluxe_mark}{manual_mark}")


def _print_upload_preview(run_payload, all_uris):
    """Печать таблицы треков к заливке перед подтверждением."""
    print()
    print("─" * 60)
    print(cc.c_bold("📋 К заливке:"))
    for r in run_payload['artists']:
        if r['status'] == 'matched':
            m = r['matched']
            deluxe_mark = " [deluxe-fallback]" if m.get('deluxe_fallback') else ""
            manual = m.get('single_manual')
            manual_mark = ""
            if manual == 'include':
                manual_mark = " [manual]"
            elif manual == 'once':
                manual_mark = " [once]"
            lc = r.get('linked_count', 0)
            bundle_mark = f" (+{lc})" if lc else ""
            from_mark = ""
            if lc and m.get('db_artist') and m['db_artist'] != r['artist_name']:
                from_mark = f" от {m['db_artist']}"
            print(f"   {r['artist_name']:30}{bundle_mark} → «{m['db_album']}»  "
                  f"({r['track_count']} треков){deluxe_mark}{manual_mark}{from_mark}")
    print(f"   ─────────────────────────────────────────────────")
    print(cc.c_bold(f"   Итого: {len(all_uris)} треков"))
    print("─" * 60)


def _apply_playlist_action(reader, playlist_id, all_uris, run_payload, cache):
    """
    v2.7.0: выбор действия с плейлистом ([1] Дополнить / [2] Заменить / [3] Отменить),
    заливка чанками и обновление компактного описания (≤ 300 знаков).
    """
    _print_upload_preview(run_payload, all_uris)
    print()
    action = _ask_playlist_action()
    if action == '3':
        print(cc.c_error("❌ Отменено (last_run.json сохранён)"))
        save_last_run(run_payload)
        return

    try:
        append_stats = None
        action_key = None

        if action == '1':
            # Режим «Дополнить»: подтягиваем текущие URI и дедуплицируем
            action_key = 'append'
            existing_uris = get_playlist_track_uris(reader.sp, playlist_id, reader=reader)
            print(cc.c_dim(f"📥 В плейлисте уже {len(existing_uris)} треков"))
            seen = set(existing_uris)
            uris_to_add = []
            skipped_existing = 0
            for uri in all_uris:
                if uri in seen:
                    skipped_existing += 1
                else:
                    uris_to_add.append(uri)
                    seen.add(uri)

            if skipped_existing:
                print(cc.c_dim(f"ℹ️  Уже есть в плейлисте (или дубль): {skipped_existing}"))

            run_payload['playlist_action'] = 'append'
            run_payload['skipped_existing'] = skipped_existing

            if not uris_to_add:
                print(cc.c_warn("⚠️  Новых треков нет — плейлист не изменён."))
                append_stats = (0, skipped_existing)
                desc_ok, desc_text = update_playlist_description(
                    reader.sp, playlist_id, len(existing_uris),
                    filters_meta=run_payload.get('filters'),
                    action=action_key,
                    append_stats=append_stats,
                )
                run_payload['playlist_description_updated'] = desc_ok
                run_payload['playlist_description'] = desc_text
                return

            added = 0
            for i in range(0, len(uris_to_add), CHUNK_SIZE):
                chunk = uris_to_add[i:i + CHUNK_SIZE]
                _call_with_429_retry(
                    reader.sp.playlist_add_items, playlist_id, chunk,
                    context='playlist_add',
                )
                added += len(chunk)
                print(f"   + добавлено {added}/{len(uris_to_add)}")

            run_payload['playlist_filled'] = True
            run_payload['added_tracks'] = added
            append_stats = (added, skipped_existing)
            total_in_playlist = len(existing_uris) + added

            desc_ok, desc_text = update_playlist_description(
                reader.sp, playlist_id, total_in_playlist,
                filters_meta=run_payload.get('filters'),
                action=action_key,
                append_stats=append_stats,
            )
            run_payload['playlist_description_updated'] = desc_ok
            run_payload['playlist_description'] = desc_text
            print(cc.c_matched(
                f"✅ Готово: +{added} треков (всего ~{total_in_playlist}) в {playlist_id}"
            ))
            print(_format_api_line(prefix=""))

        elif action == '2':
            # Режим «Заменить содержимое»
            action_key = 'replace'
            run_payload['playlist_action'] = 'replace'

            _call_with_429_retry(
                reader.sp.playlist_replace_items, playlist_id, [],
                context='playlist_replace',
            )
            run_payload['playlist_cleared'] = True
            print("🧹 Плейлист очищен")

            added = 0
            for i in range(0, len(all_uris), CHUNK_SIZE):
                chunk = all_uris[i:i + CHUNK_SIZE]
                _call_with_429_retry(
                    reader.sp.playlist_add_items, playlist_id, chunk,
                    context='playlist_add',
                )
                added += len(chunk)
                print(f"   + залито {added}/{len(all_uris)}")

            run_payload['playlist_filled'] = True
            run_payload['added_tracks'] = added

            desc_ok, desc_text = update_playlist_description(
                reader.sp, playlist_id, added,
                filters_meta=run_payload.get('filters'),
                action=action_key,
            )
            run_payload['playlist_description_updated'] = desc_ok
            run_payload['playlist_description'] = desc_text

            print(cc.c_matched(f"✅ Готово: {added} треков в {playlist_id}"))
            print(_format_api_line(prefix=""))
    except Exception as e:
        print(cc.c_error(f"❌ Ошибка при работе с плейлистом: {e}"))
    finally:
        save_last_run(run_payload)
        if cache is not None:
            save_cache(cache)


def main():
    if '--no-color' in sys.argv:
        cc.disable()

    parser = argparse.ArgumentParser(
        description='Bands you should listen to (v2.7.0)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--dry-run', action='store_true',
                        help='Только собрать last_run.json, плейлист не трогать')
    parser.add_argument('--group', type=str, default=None,
                        help='Фильтр по группе (через запятую: uk-indie,us-indie)')
    parser.add_argument('--priority', type=str, default=None,
                        help='Фильтр по приоритету (через запятую: 1,2)')
    parser.add_argument('--max-artists', type=int, default=DEFAULT_MAX_ARTISTS,
                        help=f'Лимит артистов за прогон (0 = без лимита, '
                             f'default {DEFAULT_MAX_ARTISTS}). bundle = 1 слот')
    parser.add_argument('--list-groups', action='store_true',
                        help='Показать доступные группы и выйти')
    parser.add_argument('--list-priorities', action='store_true',
                        help='Показать распределение приоритетов и выйти')
    parser.add_argument('--normalize-json', action='store_true',
                        help='url→id + пересохранить JSON в плоском виде и выйти (0 API)')
    parser.add_argument('--clear-cache', action='store_true',
                        help='Удалить album_lookup.json и выйти (0 API)')
    parser.add_argument('--no-cache', action='store_true',
                        help='Игнорировать кэш в этом прогоне (не читать, не писать)')
    parser.add_argument('--no-color', action='store_true',
                        help='Отключить цвета в логе (также NO_COLOR=1)')

    if not BANDS_JSON.exists():
        print(cc.c_error(f"❌ Не найден {BANDS_JSON}"))
        sys.exit(1)

    with open(BANDS_JSON, 'r', encoding='utf-8') as f:
        cfg = json.load(f)

    # v2.7.0: проверка дублей artist_id (root-root и внутри одного linked)
    duplicates = find_duplicate_artist_ids(cfg)
    if duplicates and ask_remove_duplicates(duplicates):
        n_removed = remove_duplicate_artist_ids(cfg, duplicates)
        if n_removed:
            dump_bands_json(cfg, BANDS_JSON)
            print(cc.c_matched(
                f"💾 Удалено дублей: {n_removed} ({BANDS_JSON.name} пересохранён)"
            ))

    all_artists = cfg.get('artists', [])

    _effective_argv = [a for a in sys.argv if a != '--no-color']
    interactive = (len(_effective_argv) <= 1 and sys.stdin.isatty())

    if interactive:
        args = build_args_interactive(all_artists)
        if args is None:
            print(cc.c_error("❌ Отменено"))
            return
    else:
        if len(_effective_argv) <= 1 and not sys.stdin.isatty():
            print(cc.c_warn(
                "⚠️  Запуск без флагов и без TTY: используются дефолты "
                f"(--max-artists {DEFAULT_MAX_ARTISTS}, без фильтров)."
            ))
        args = parser.parse_args()

    # --- offline-операции ---
    if getattr(args, 'normalize_json', False):
        migrated, errors = migrate_urls_to_ids(cfg)
        dump_bands_json(cfg, BANDS_JSON)
        print(f"💾 {BANDS_JSON.name} пересохранён в плоском виде (url→id: {migrated})")
        for e in errors:
            print(f"  ⚠️  {e}")
        return

    if args.clear_cache:
        clear_cache_file()
        return
    if args.list_groups:
        print_groups(all_artists)
        return
    if args.list_priorities:
        print_priorities(all_artists)
        return

    playlist_id = cfg.get('playlist_id') or PLAYLIST_ID_DEFAULT

    groups = parse_csv_groups(args.group)
    priorities = parse_csv_priorities(args.priority)
    max_artists = args.max_artists if args.max_artists is None else max(args.max_artists, 0)

    filtered, total_enabled, truncated = filter_artists(
        all_artists, groups=groups, priorities=priorities,
        max_artists=max_artists,
    )

    if not filtered:
        print(cc.c_error("❌ После фильтров не осталось enabled-артистов."))
        if groups:
            print(f"   --group: {', '.join(sorted(groups))}")
        if priorities:
            print(f"   --priority: {', '.join(str(p) for p in sorted(priorities))}")
        print("   Подсказка: `--list-groups` или `--list-priorities`.")
        sys.exit(1)

    to_process = filtered
    n_bundles = sum(1 for a in filtered if get_artist_linked(a))
    n_linked_total = sum(len(get_artist_linked(a)) for a in filtered)

    _reset_api_counter()

    print(cc.c_bold(f"📋 Enabled в JSON: {total_enabled} (всего записей: {len(all_artists)})"))
    if groups:
        print(f"   --group: {', '.join(sorted(groups))}")
    if priorities:
        print(f"   --priority: {', '.join(str(p) for p in sorted(priorities))}")
    if truncated:
        print(cc.c_warn(f"   ⚠️  --max-artists={max_artists}: обрезано до {len(filtered)} "
                        f"(сортировка по priority)"))
    else:
        print(f"   🎯 К обработке: {len(filtered)}")
    if n_bundles:
        print(cc.c_dim(f"   ↳ bundle: {n_bundles} слотов с {n_linked_total} linked "
                       f"(один matched на бандл)"))
    print(f"🎯 Плейлист: {playlist_id}")
    print(f"🚦 Режим: {'DRY-RUN' if args.dry_run else 'LIVE (дополнение/замена)'}")

    singles_artists = [a for a in to_process if get_artist_include_singles(a)]
    if singles_artists:
        names = ', '.join((a.get('name') or get_artist_id(a) or '?')
                          for a in singles_artists)
        print(f"   💿 include_singles=True у (parent): {names}")

    cache = load_cache(no_cache=args.no_cache)
    if cache is None:
        print("📦 Кэш: отключён (--no-cache)")
    elif cache.get('albums'):
        print(cc.c_dim(f"📦 Кэш: {len(cache['albums'])} записей ({ALBUM_LOOKUP_JSON.name})"))
    else:
        print("📦 Кэш: пуст (создастся при прогоне)")

    if _get_api_today is not None:
        try:
            s = _get_api_today()
            spotify_calls = s.get('spotify', s.get('total', 0))
            limit = s.get('limit') or 0
            if limit:
                pct = int(spotify_calls / limit * 100)
                print(cc.c_api(f"📊 API до запуска: Spotify {spotify_calls}/{limit} ({pct}%)"))
            else:
                print(cc.c_api(f"📊 API до запуска: Spotify {spotify_calls}"))
        except Exception as e:
            print(cc.c_warn(f"📊 API до запуска: счётчик недоступен ({e})"))


    reader = SpotifyPlaylistReader(quiet=True)

    run_payload = {
        'run_at': datetime.now().isoformat(timespec='seconds'),
        'playlist_id': playlist_id,
        'dry_run': args.dry_run,
        'playlist_action': 'dry-run' if args.dry_run else None,
        'cache_enabled': cache is not None,
        'filters': {
            'group': sorted(groups) if groups else None,
            'priority': sorted(priorities) if priorities else None,
            'max_artists': max_artists,
            'total_enabled_in_json': total_enabled,
            'processed': len(filtered),
            'bundles_with_linked': n_bundles,
            'linked_count_total': n_linked_total,
            'truncated': truncated,
        },
        'artists': [],
        'playlist_cleared': False,
        'playlist_filled': False,
        'added_tracks': 0,
        'skipped_existing': 0,
        'total_skipped_low_priority': 0,
        'total_manual_singles_decided': 0,
        'total_cache_invalidated': 0,
        'playlist_description_updated': False,
        'playlist_description': '',
    }
    save_last_run(run_payload)

    all_uris = []
    names_to_save = {}
    total_skipped = 0
    cache_hits_total = 0
    cache_misses_total = 0
    cache_invalidated_total = 0
    manual_singles_total = 0
    deluxe_fallback_count = 0

    for idx, entry in enumerate(to_process, 1):
        prio_mark = f"[P{get_artist_priority(entry)}]"
        singles_mark = " [singles]" if get_artist_include_singles(entry) else ""
        print(cc.c_artist(f"[{idx}/{len(to_process)}] {prio_mark}{singles_mark} "
                          f"{_entry_label(entry)}"))

        result = process_artist(reader, entry, cache)
        run_payload['artists'].append(result)
        total_skipped += len(result['skipped_low_priority'])
        cache_hits_total += result.get('cache_hits', 0)
        cache_misses_total += result.get('cache_misses', 0)
        cache_invalidated_total += result.get('cache_invalidated', 0)
        manual_singles_total += result.get('manual_singles_decided', 0)

        if result['status'] == 'matched':
            if result['matched'].get('deluxe_fallback'):
                deluxe_fallback_count += 1
            _print_matched(result)
            all_uris.extend(result['track_uris'])
        elif result['status'] == 'no_db_albums':
            print(cc.c_warn(f"   ⚠️  {result['artist_name']}: нет альбомов в БД"))
        elif result['status'] == 'no_spotify_match':
            print(cc.c_warn(
                f"   ⚠️  {result['artist_name']}: ни один из "
                f"{len(result['tried_albums'])} альбомов не найден в Spotify"
            ))
        else:
            print(cc.c_error(
                f"   ❌ {result['artist_name'] or result.get('artist_id')}: "
                f"{result['status']} {result.get('error', '')}"
            ))

        print(_format_api_line())

        for aid, name in (result.get('names_resolved') or {}).items():
            if name:
                names_to_save[aid] = name

        save_last_run(run_payload)
        if cache is not None:
            save_cache(cache)

    if names_to_save:
        n_updated = _apply_names(cfg, names_to_save)
        if n_updated:
            dump_bands_json(cfg, BANDS_JSON)
            print(f"\n💾 Обновил имена в {BANDS_JSON.name} ({n_updated}) "
                  f"[плоский вид]")

    matched_n = sum(1 for r in run_payload['artists'] if r['status'] == 'matched')
    print()
    print(cc.c_bold(
        f"📊 Итог: {matched_n}/{len(to_process)} слотов → {len(all_uris)} треков "
        f"| пропущено (сингл/live/саундтрек/демо/ремикс): {total_skipped} "
        f"| API за сессию: {get_session_api_calls()}"
    ))
    if n_bundles:
        print(f"   ↳ bundle: {n_bundles} слотов с {n_linked_total} linked")
    if deluxe_fallback_count:
        print(f"   📦 deluxe-fallback: {deluxe_fallback_count}")
    if cache_invalidated_total:
        print(f"   🔄 cache-invalidate: {cache_invalidated_total} "
              f"(пересчёт синглов при include_singles=True)")
    if manual_singles_total:
        print(f"   💿 manual singles review: {manual_singles_total}")
    if cache is not None:
        print(cc.c_dim(
            f"📦 Кэш: {cache_hits_total} hit / {cache_misses_total} miss "
            f"(кандидатов) | записей в файле: {len(cache['albums'])}"
        ))
    run_payload['total_skipped_low_priority'] = total_skipped
    run_payload['cache_hits'] = cache_hits_total
    run_payload['cache_misses'] = cache_misses_total
    run_payload['cache_entries'] = len(cache['albums']) if cache else 0
    run_payload['deluxe_fallback_count'] = deluxe_fallback_count
    run_payload['total_cache_invalidated'] = cache_invalidated_total
    run_payload['total_manual_singles_decided'] = manual_singles_total

    # Всегда сохраняем итоговые счётчики (в том числе в DRY-RUN)
    save_last_run(run_payload)

    if not all_uris:
        print(cc.c_warn("⚠️  Ничего не собрано — плейлист не трогаем"))
        return

    if args.dry_run:
        print(cc.c_bold("🚦 DRY-RUN: плейлист НЕ трогаем"))
        print(f"   (live-прогон залил бы {len(all_uris)} треков)")
        if sys.stdin.isatty():
            proceed = input(
                f"\nВсё же добавить эти {len(all_uris)} треков в плейлист? (y/n): "
            ).strip().lower()
            if proceed in ('y', 'yes'):
                _apply_playlist_action(reader, playlist_id, all_uris, run_payload, cache)
        return

    _apply_playlist_action(reader, playlist_id, all_uris, run_payload, cache)


if __name__ == '__main__':
    main()
