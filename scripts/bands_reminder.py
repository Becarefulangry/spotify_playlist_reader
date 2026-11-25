#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bands you should listen to — v2.3.2 (2026-11-24)

= Что нового в v2.3.2 =

  - data/bands_to_listen.json сохраняется в «плоском» виде (каждый
    артист — одной строкой). Раньше json.dump(indent=2) при авторезолве
    имён разворачивал файл на многострочный вид — ручные правки
    пользователя «разваливались».
  - Новый флаг --normalize-json: пересохраняет JSON в плоском виде
    и выходит (0 API). Не запускает прогон.
  - Функция dump_bands_json — в bands_config.py (v2.3.2).

= v2.3.1 (сессия 20) =

  Фикс решения 'y' в ручном review синглов (include_singles=True):
    - 'y' = «взять в этот раз» → matched, НО не кэшируется.
    - 'a' = «взять всегда» → matched + кэш (single_manual='include').
    - 'n' = «пропустить в этот раз» → не matched, не кэшируется.
    - 's' = «пропускать всегда» → cached skip_reason='сингл (manual skip)'.

= v2.3.0 (сессия 19) =

  Флаг include_singles на артиста (вариант B):
    - include_singles=true — не отбрасывать синглы/EP.
    - При включении флага кэшированные записи с skip_reason=
      'сингл (album_type)' и total_tracks>=2 инвалидируются.
    - Ручной review (y/n/a/s) — только для синглов 2+ треков.
    - find_album_on_spotify с include_singles=True: single без deluxe
      получает отдельный уровень preference.

= v2.2.1 (сессия 19) =

  - fast-fail при 429 Retry-After > 300 в bands_spotify.
  - PRIORITY_LABELS (p1–p7 + fallback) в bands_dialogs.
  - [no_match] в свежем прогоне.

= v2.2.0 (рефакторинг, шаги 5 + 6) =
  См. саммари.

Использование:
  python3 scripts/bands_reminder.py                        # ИНТЕРАКТИВНОЕ МЕНЮ
  python3 scripts/bands_reminder.py --dry-run
  python3 scripts/bands_reminder.py --group uk-indie
  python3 scripts/bands_reminder.py --priority 1
  python3 scripts/bands_reminder.py --priority 1,2 --max-artists 10
  python3 scripts/bands_reminder.py --max-artists 0
  python3 scripts/bands_reminder.py --list-groups
  python3 scripts/bands_reminder.py --list-priorities
  python3 scripts/bands_reminder.py --normalize-json
  python3 scripts/bands_reminder.py --clear-cache
  python3 scripts/bands_reminder.py --dry-run --priority 1 --no-cache
  python3 scripts/bands_reminder.py --dry-run --priority 1 --no-color
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import argparse
import json
from datetime import datetime

from core.spotify_client import SpotifyPlaylistReader
from utils.artist_utils import get_artist
from utils import console_colors as cc

from bands_config import (
    BANDS_JSON, CACHE_DIR, LAST_RUN_JSON, ALBUM_LOOKUP_JSON,
    PLAYLIST_ID_DEFAULT, CHUNK_SIZE, DEFAULT_MAX_ARTISTS,
    is_low_priority_album, extract_artist_id,
    get_artist_group, get_artist_priority, get_artist_include_singles,
    parse_csv_groups, parse_csv_priorities, filter_artists,
    dump_bands_json,
)
from bands_db import query_db_for_artist
from bands_cache import (
    load_cache, save_cache, clear_cache_file, make_cache_key,
    cache_lookup, cache_store_skip, cache_store_no_match, cache_store_match,
)
from bands_spotify import (
    _api_tick, _reset_api_counter, get_session_api_calls, _format_api_line,
    _call_with_429_retry, find_album_on_spotify, get_track_info,
    update_playlist_description,
)
from bands_dialogs import (
    build_args_interactive, print_groups, print_priorities,
    ask_single_decision,
)

try:
    from utils.api_counter import get_today as _get_api_today
except ImportError:
    _get_api_today = None


def save_last_run(payload):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LAST_RUN_JSON, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def process_artist(reader, entry, cache=None):
    include_singles = get_artist_include_singles(entry)

    result = {
        'url': entry.get('url', ''),
        'artist_name': entry.get('name') or '',
        'artist_id': extract_artist_id(entry.get('url', '')),
        'group': get_artist_group(entry),
        'priority': get_artist_priority(entry),
        'include_singles': include_singles,
        'status': 'pending',
        'db_candidates': [],
        'tried_albums': [],
        'skipped_low_priority': [],
        'matched': None,
        'track_uris': [],
        'track_count': 0,
        'cache_hits': 0,
        'cache_misses': 0,
        'cache_invalidated': 0,
        'manual_singles_decided': 0,
    }

    if not result['artist_id']:
        result['status'] = 'bad_url'
        return result

    if not result['artist_name']:
        try:
            _api_tick()
            info = get_artist(reader, result['artist_id'])
            name = (info or {}).get('name')
            if not name:
                result['status'] = 'artist_lookup_failed'
                return result
            result['artist_name'] = name
        except Exception as e:
            result['status'] = 'artist_lookup_failed'
            result['error'] = str(e)
            return result

    try:
        candidates = query_db_for_artist(result['artist_name'])
    except Exception as e:
        result['status'] = 'db_error'
        result['error'] = str(e)
        return result

    result['db_candidates'] = candidates
    if not candidates:
        result['status'] = 'no_db_albums'
        return result

    for cand in candidates:
        album_name = cand['album']
        result['tried_albums'].append(album_name)

        # --- 1) Кэш ---
        cached = cache_lookup(cache, result['artist_name'], album_name)
        if cached:
            result['cache_hits'] += 1
            skip_reason = cached.get('skip_reason')

            # v2.3.0: инвалидация старых авто-skip'ов синглов
            if (include_singles
                    and skip_reason == 'сингл (album_type)'
                    and (cached.get('total_tracks') or 0) >= 2):
                del cache['albums'][make_cache_key(result['artist_name'], album_name)]
                result['cache_invalidated'] += 1
                print(cc.c_dim(
                    f"      🔄 [cache-invalidate] «{album_name}»: "
                    f"пересчёт при include_singles=True"
                ))
                cached = None
                skip_reason = None

            if cached:
                if skip_reason == 'no_spotify_match':
                    print(cc.c_cached(
                        f"      💾 [cached] «{album_name}» — no match, ищем дальше"
                    ))
                    continue

                if skip_reason:
                    result['skipped_low_priority'].append({
                        'db_album': album_name,
                        'spotify_album': cached.get('spotify_album_name'),
                        'track_count': cached.get('total_tracks') or 0,
                        'reason': skip_reason,
                        'cached': True,
                    })
                    print(cc.c_cached(
                        f"      💾 [cached] «{cached.get('spotify_album_name')}» "
                        f"— {skip_reason}, ищем дальше"
                    ))
                    continue

                sp_album_id = cached.get('spotify_album_id')
                if sp_album_id:
                    try:
                        uris, names = get_track_info(reader, sp_album_id)
                    except Exception as e:
                        print(cc.c_warn(f"      ⚠️  get_album_tracks (cached) fail: {e}"))
                        continue
                    if not uris:
                        continue

                    result['status'] = 'matched'
                    result['matched'] = {
                        'db_album': album_name,
                        'db_last_play': cand['last_play'],
                        'db_plays': cand['plays'],
                        'spotify_album_id': sp_album_id,
                        'spotify_album_name': cached.get('spotify_album_name'),
                        'spotify_album_artists': [],
                        'spotify_total_tracks': cached.get('total_tracks'),
                        'spotify_release_date': None,
                        'spotify_album_type': cached.get('album_type'),
                        'deluxe_fallback': cached.get('deluxe_fallback', False),
                        'cached': True,
                        'single_manual': cached.get('single_manual'),
                    }
                    result['track_uris'] = uris
                    result['track_count'] = len(uris)
                    suffix = ' [deluxe-fallback]' if cached.get('deluxe_fallback') else ''
                    if cached.get('single_manual') == 'include':
                        suffix += ' [manual include]'
                    print(cc.c_cached_matched(
                        f"      💾 [cached] matched «{cached.get('spotify_album_name')}» "
                        f"→ {len(uris)} треков{suffix}"
                    ))
                    return result

                del cache['albums'][make_cache_key(result['artist_name'], album_name)]

        # --- 2) Свежий поиск ---
        result['cache_misses'] += 1
        sp_album, deluxe_fallback = find_album_on_spotify(
            reader.sp, result['artist_name'], album_name,
            include_singles=include_singles,
        )
        if not sp_album:
            cache_store_no_match(cache, result['artist_name'], album_name)
            print(cc.c_warn(
                f"      🔍 [no_match] «{album_name}» — не найден в Spotify"
            ))
            continue

        try:
            uris, names = get_track_info(reader, sp_album['id'])
        except Exception as e:
            print(cc.c_warn(f"      ⚠️  get_album_tracks fail: {e}"))
            continue
        if not uris:
            continue

        # --- 2a) Ручной review синглов при include_singles=True ---
        force_include = False
        pending_manual_include = False
        skip_cache = False  # v2.3.1: 'y' — matched сейчас, не кэшируем

        if include_singles and sp_album.get('album_type') == 'single':
            # 1-трековые отбрасываем без вопросов (вариант B)
            if len(uris) <= 1:
                result['skipped_low_priority'].append({
                    'db_album': album_name,
                    'spotify_album': sp_album.get('name'),
                    'track_count': len(uris),
                    'reason': 'сингл',
                })
                cache_store_skip(cache, result['artist_name'], album_name,
                                 sp_album, 'сингл', len(uris), deluxe_fallback)
                print(cc.c_skip(
                    f"      ⏭  «{sp_album.get('name')}» — сингл "
                    f"({len(uris)} треков), ищем дальше"
                ))
                continue

            decision = ask_single_decision(sp_album.get('name'), names)
            result['manual_singles_decided'] += 1

            if decision == 'n':
                result['skipped_low_priority'].append({
                    'db_album': album_name,
                    'spotify_album': sp_album.get('name'),
                    'track_count': len(uris),
                    'reason': 'сингл (manual skip this run)',
                    'manual': 'skip_once',
                })
                print(cc.c_skip(
                    f"      ⏭  «{sp_album.get('name')}» — пропущен вручную (разово)"
                ))
                continue

            if decision == 's':
                cache_store_skip(cache, result['artist_name'], album_name,
                                 sp_album, 'сингл (manual skip)',
                                 len(uris), deluxe_fallback)
                result['skipped_low_priority'].append({
                    'db_album': album_name,
                    'spotify_album': sp_album.get('name'),
                    'track_count': len(uris),
                    'reason': 'сингл (manual skip)',
                    'manual': 'skip_always',
                })
                print(cc.c_skip(
                    f"      ⏭  «{sp_album.get('name')}» — пропущен вручную (всегда)"
                ))
                continue

            # y / a — берём
            force_include = True
            if decision == 'a':
                pending_manual_include = True
            elif decision == 'y':
                # v2.3.1: 'y' — matched сейчас, но НЕ кэшируем match.
                skip_cache = True

        # --- 2b) is_low_priority_album ---
        skip, reason = is_low_priority_album(
            uris, names,
            sp_album.get('album_type'),
            sp_album.get('name'),
            include_singles=include_singles,
            force_include=force_include,
        )
        if skip:
            result['skipped_low_priority'].append({
                'db_album': album_name,
                'spotify_album': sp_album.get('name'),
                'track_count': len(uris),
                'reason': reason,
            })
            cache_store_skip(cache, result['artist_name'], album_name,
                             sp_album, reason, len(uris), deluxe_fallback)
            print(cc.c_skip(
                f"      ⏭  «{sp_album.get('name')}» — {reason} "
                f"({len(uris)} треков), ищем дальше"
            ))
            continue

        # v2.3.1: 'y' не кэшируем — следующий прогон спросит снова
        if not skip_cache:
            cache_store_match(cache, result['artist_name'], album_name,
                              sp_album, deluxe_fallback)
            if pending_manual_include:
                cache_key = make_cache_key(result['artist_name'], album_name)
                if cache_key in cache['albums']:
                    cache['albums'][cache_key]['single_manual'] = 'include'

        result['status'] = 'matched'
        result['matched'] = {
            'db_album': album_name,
            'db_last_play': cand['last_play'],
            'db_plays': cand['plays'],
            'spotify_album_id': sp_album['id'],
            'spotify_album_name': sp_album.get('name'),
            'spotify_album_artists': [a.get('name') for a in sp_album.get('artists', [])],
            'spotify_total_tracks': sp_album.get('total_tracks'),
            'spotify_release_date': sp_album.get('release_date'),
            'spotify_album_type': sp_album.get('album_type'),
            'deluxe_fallback': deluxe_fallback,
            'cached': False,
            'single_manual': 'include' if pending_manual_include else ('once' if skip_cache else None),
        }
        result['track_uris'] = uris
        result['track_count'] = len(uris)
        return result

    result['status'] = 'no_spotify_match'
    return result


# ---------- main ----------

def main():
    if '--no-color' in sys.argv:
        cc.disable()

    parser = argparse.ArgumentParser(
        description='Bands you should listen to (v2.3.2)',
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
                             f'default {DEFAULT_MAX_ARTISTS})')
    parser.add_argument('--list-groups', action='store_true',
                        help='Показать доступные группы и выйти')
    parser.add_argument('--list-priorities', action='store_true',
                        help='Показать распределение приоритетов и выйти')
    parser.add_argument('--normalize-json', action='store_true',
                        help='Пересохранить bands_to_listen.json в плоском виде '
                             'и выйти (0 API)')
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
        dump_bands_json(cfg, BANDS_JSON)
        print(f"💾 {BANDS_JSON.name} пересохранён в плоском виде")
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
    print(f"🎯 Плейлист: {playlist_id}")
    print(f"🚦 Режим: {'DRY-RUN' if args.dry_run else 'LIVE (очистка + заливка)'}")

    singles_artists = [a for a in filtered if get_artist_include_singles(a)]
    if singles_artists:
        names = ', '.join((a.get('name') or a.get('url', '?')[:40])
                          for a in singles_artists)
        print(f"   💿 include_singles=True у: {names}")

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
            pct = int(s['total'] / s['limit'] * 100) if s['limit'] else 0
            print(cc.c_api(f"📊 API до запуска: Spotify {s['spotify']} + "
                           f"Last.fm {s['lastfm']} = {s['total']}/{s['limit']} ({pct}%)"))
        except Exception as e:
            print(cc.c_warn(f"📊 API до запуска: счётчик недоступен ({e})"))
    print()

    reader = SpotifyPlaylistReader(quiet=True)

    run_payload = {
        'run_at': datetime.now().isoformat(timespec='seconds'),
        'playlist_id': playlist_id,
        'dry_run': args.dry_run,
        'cache_enabled': cache is not None,
        'filters': {
            'group': sorted(groups) if groups else None,
            'priority': sorted(priorities) if priorities else None,
            'max_artists': max_artists,
            'total_enabled_in_json': total_enabled,
            'processed': len(filtered),
            'truncated': truncated,
        },
        'artists': [],
        'playlist_cleared': False,
        'playlist_filled': False,
        'added_tracks': 0,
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

    for idx, entry in enumerate(filtered, 1):
        label = entry.get('name') or entry.get('url', '?')
        prio_mark = f"[P{get_artist_priority(entry)}]"
        singles_mark = " [singles]" if get_artist_include_singles(entry) else ""
        print(cc.c_artist(f"[{idx}/{len(filtered)}] {prio_mark}{singles_mark} {label}"))

        result = process_artist(reader, entry, cache)
        run_payload['artists'].append(result)
        total_skipped += len(result['skipped_low_priority'])
        cache_hits_total += result.get('cache_hits', 0)
        cache_misses_total += result.get('cache_misses', 0)
        cache_invalidated_total += result.get('cache_invalidated', 0)
        manual_singles_total += result.get('manual_singles_decided', 0)

        if result['status'] == 'matched':
            m = result['matched']
            if m.get('deluxe_fallback'):
                deluxe_fallback_count += 1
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
                f"   ❌ {result['artist_name'] or entry.get('url')}: "
                f"{result['status']} {result.get('error', '')}"
            ))

        print(_format_api_line())

        if result['artist_name'] and not entry.get('name'):
            names_to_save[entry['url']] = result['artist_name']

        save_last_run(run_payload)
        if cache is not None:
            save_cache(cache)

    if names_to_save:
        for a in all_artists:
            if a.get('url') in names_to_save and not a.get('name'):
                a['name'] = names_to_save[a['url']]
        dump_bands_json(cfg, BANDS_JSON)
        print(f"\n💾 Обновил имена в {BANDS_JSON.name} ({len(names_to_save)}) "
              f"[плоский вид]")

    matched_n = sum(1 for r in run_payload['artists'] if r['status'] == 'matched')
    print()
    print(cc.c_bold(
        f"📊 Итог: {matched_n}/{len(filtered)} артистов → {len(all_uris)} треков "
        f"| пропущено (сингл/live/саундтрек/демо/ремикс): {total_skipped} "
        f"| API за сессию: {get_session_api_calls()}"
    ))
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

    if not all_uris:
        print(cc.c_warn("⚠️  Ничего не собрано — плейлист не трогаем"))
        save_last_run(run_payload)
        return

    if args.dry_run:
        print(cc.c_bold("🚦 DRY-RUN: плейлист НЕ трогаем"))
        print(f"   (live-прогон залил бы {len(all_uris)} треков)")
        return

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
            print(f"   {r['artist_name']:30} → «{m['db_album']}»  "
                  f"({r['track_count']} треков){deluxe_mark}{manual_mark}")
    print(f"   ─────────────────────────────────────────────────")
    print(cc.c_bold(f"   Итого: {len(all_uris)} треков"))
    print("─" * 60)

    confirm = input(f"\nОчистить плейлист и залить {len(all_uris)} треков? (y/n): ").strip().lower()
    if confirm not in ('y', 'yes'):
        print(cc.c_error("❌ Отменено (last_run.json сохранён)"))
        save_last_run(run_payload)
        return

    try:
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

        desc_ok, desc_text = update_playlist_description(reader.sp, playlist_id, added)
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


if __name__ == '__main__':
    main()