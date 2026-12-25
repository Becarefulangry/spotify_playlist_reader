#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_flow.py — обработка одного слота bands_reminder.

v1.3.1: временный [dbg]-контроль перед is_pre_search_junk_album для
  диагностики заглушек вида 'None'/'Unknown'.

v1.3: поиск через кэшируемый каталог artist_albums (albums_cache) с
  fallback на /v1/search при отсутствии совпадения.

v1.2: предфильтр мусора до /v1/search, бюджет search на запуск и cache-only
  режим при активном 429 cooldown.

v1.1 (сессия 26): matched получает db_release_year (int|None).
  Данные из SQL (release_year), пока только для отображения.
  _collapse_album_versions НЕ использует release_year — обоснование
  в docstring функции.

v1.0 (сессия 24): вынесено из bands_reminder.py v2.5.1. Логика 1:1.

Содержит:
  - _collect_bundle_artists: parent + enabled linked, с резолвом имён.
  - _collapse_album_versions: схлопывание remaster/deluxe версий по normalize,
    MAX last_play в группе.
  - process_artist: bundle-aware, схлопывание, цикл по кандидатам до первого
    matched.
  - _apply_names: обновление name по id (top-level + linked).

Точка входа остаётся scripts/bands_reminder.py::main().
"""
from collections import defaultdict

from utils.artist_utils import get_artist
from utils import console_colors as cc

from .bands_config import (
    is_low_priority_album, is_pre_search_junk_album,
    get_artist_group, get_artist_priority, get_artist_include_singles,
    get_artist_id, get_artist_linked, resolve_include_singles,
    normalize,
)
from .bands_db import query_db_for_artist
from .bands_cache import (
    make_cache_key,
    cache_lookup, cache_store_skip, cache_store_no_match, cache_store_match,
    get_cached_artist_albums,
)
from .bands_spotify import (
    _api_tick, ensure_no_urllib3_retry,
    find_album_on_spotify, find_album_via_artist_albums, get_track_info,
    get_spotify_cooldown,
)
from .bands_dialogs import ask_single_decision


def _collect_bundle_artists(reader, entry, result):
    """
    v2.5.0: собирает список артистов бандла: [{name, id, include_singles, is_linked}].
    Резолвит имена через get_artist, если пусто (и копит в result['names_resolved']).
    Возвращает (bundle_artists, parent_name) или (None, None) при ошибке.
    """
    parent_name = entry.get('name') or ''
    parent_id = get_artist_id(entry)
    if not parent_id:
        return None, None

    if not parent_name:
        try:
            ensure_no_urllib3_retry(reader)
            _api_tick()
            info = get_artist(reader, parent_id)
            parent_name = (info or {}).get('name') or ''
        except Exception as e:
            result['status'] = 'artist_lookup_failed'
            result['error'] = str(e)
            return None, None
        if not parent_name:
            result['status'] = 'artist_lookup_failed'
            return None, None
        result['artist_name'] = parent_name
        result['names_resolved'][parent_id] = parent_name

    bundle = [{
        'name': parent_name,
        'id': parent_id,
        'include_singles': get_artist_include_singles(entry),
        'is_linked': False,
    }]

    for solo in get_artist_linked(entry):
        solo_id = get_artist_id(solo)
        if not solo_id:
            continue
        solo_name = solo.get('name') or ''
        if not solo_name:
            try:
                ensure_no_urllib3_retry(reader)
                _api_tick()
                info = get_artist(reader, solo_id)
                solo_name = (info or {}).get('name') or ''
            except Exception:
                solo_name = ''
            if solo_name:
                result['names_resolved'][solo_id] = solo_name
        if not solo_name:
            continue
        bundle.append({
            'name': solo_name,
            'id': solo_id,
            'include_singles': resolve_include_singles(entry, solo),
            'is_linked': True,
        })
        result['linked_names'].append(solo_name)

    return bundle, parent_name


def _collapse_album_versions(all_candidates):
    """
    v2.5.1: схлопывает версии одного альбома по (artist_id, normalize(album)).
    В каждой группе берёт элемент с MAX(last_play) — самую свежую версию.

    Зачем: у артиста в БД могут быть "Album" (2013) и "Album (2018 remaster)"
    (2026). Без схлопывания process_artist идёт по первой (2013), matched,
    возвращает db_last_play=2013 — «самый забытый» врёт, игнорируя свежее
    прослушивание ремастера.

    ⚠️ v1.1 (сессия 26): НЕ используем release_year для разделения версий.
    Причина: normalize() убирает ЛЮБЫЕ скобки — и (Live), и (Remaster), и
    (Deluxe). Без album_type в БД (studio/live/remaster) невозможно отличить:
      - "Album" (1987) + "Album (Remaster)" (2018) — ОДНА работа, схлопнуть;
      - "Album" (1987) + "Album (Live)" (2020) — РАЗНЫЕ, не схлопывать.
    По release_year оба случая — «разные годы». Разделение по году
    сломает работающий фикс v2.5.1 (Never Let Me Down).
    TODO: когда появится album_type в scrobbles — разделять по
    (normalize(album), album_type) вместо normalize(album).

    all_candidates: список [(artist_info, cand), ...], где
                    cand = {'album': ..., 'last_play': ..., 'plays': ...,
                            'release_year': int|None}
    Возвращает: тот же формат, но с одной записью на (artist_id, normalize).
    """
    groups = defaultdict(list)
    for ai, c in all_candidates:
        key = (ai['id'], normalize(c['album']))
        groups[key].append((ai, c))

    collapsed = []
    for items in groups.values():
        best = max(items, key=lambda x: x[1]['last_play'])
        collapsed.append(best)
    return collapsed


def process_artist(reader, entry, cache=None, search_budget=None,
                   cache_only=False, albums_cache=None):
    """
    v2.5.1 + v1.1 + v1.2 + v1.3: bundle-aware + схлопывание версий одного альбома
    + предфильтр мусора + artist_albums кэш + fallback на /v1/search.
    matched получает db_release_year (int|None) — из SQL, для отображения.
    """
    linked = get_artist_linked(entry)

    result = {
        'url': entry.get('url', ''),
        'artist_name': entry.get('name') or '',
        'artist_id': get_artist_id(entry),
        'group': get_artist_group(entry),
        'priority': get_artist_priority(entry),
        'include_singles': get_artist_include_singles(entry),
        'linked_count': len(linked),
        'linked_names': [],
        'matched_artist': None,
        'matched_artist_id': None,
        'status': 'pending',
        'db_candidates': [],
        'tried_albums': [],
        'skipped_low_priority': [],
        'prefilter_skipped': 0,
        'search_budget_skipped': 0,
        'cooldown_skipped': 0,
        'catalog_hits': 0,
        'catalog_fetches': 0,
        'search_fallbacks': 0,
        'matched': None,
        'track_uris': [],
        'track_count': 0,
        'cache_hits': 0,
        'cache_misses': 0,
        'cache_invalidated': 0,
        'manual_singles_decided': 0,
        'names_resolved': {},
    }

    if not result['artist_id']:
        result['status'] = 'bad_url'
        return result

    ensure_no_urllib3_retry(reader)

    # 1) Артисты бандла (parent + enabled linked)
    bundle_artists, parent_name = _collect_bundle_artists(reader, entry, result)
    if bundle_artists is None:
        return result

    # 2) Кандидаты со всех артистов: [(artist_info, cand), ...]
    all_candidates = []
    any_db_error = False
    for ai in bundle_artists:
        try:
            cands = query_db_for_artist(ai['name'])
        except Exception:
            any_db_error = True
            continue
        for c in cands:
            all_candidates.append((ai, c))

    if not all_candidates:
        result['status'] = 'db_error' if any_db_error else 'no_db_albums'
        return result

    # 3) v2.5.1: схлопывание версий одного альбома (MAX last_play)
    all_candidates = _collapse_album_versions(all_candidates)

    result['db_candidates'] = [c['album'] for _, c in all_candidates]

    # 4) Сортировка по last_play ASC (главное!), album ASC (tie-break)
    all_candidates.sort(key=lambda x: (x[1]['last_play'], x[1]['album']))

    # 5) Идём по кандидатам до первого matched
    for ai, cand in all_candidates:
        artist_name = ai['name']
        artist_id = ai['id']
        ai_include_singles = ai['include_singles']

        album_name = cand['album']
        result['tried_albums'].append(album_name)

        # --- 0.5) Временный контроль заглушек перед предфильтром ---
        if album_name and album_name.strip().lower() in ('none', 'unknown', 'unknown album'):
            print(cc.c_warn(
                f"      [dbg] {artist_name} album={album_name!r} "
                f"fn={is_pre_search_junk_album.__code__.co_filename}:"
                f"{is_pre_search_junk_album.__code__.co_firstlineno}"
            ))

        # --- 1) Предфильтр заглушек и очевидного мусора (до кэша и API) ---
        is_junk, junk_reason = is_pre_search_junk_album(
            album_name, include_singles=ai_include_singles,
        )
        if is_junk:
            result['prefilter_skipped'] += 1
            result['skipped_low_priority'].append({
                'db_album': album_name,
                'artist': artist_name,
                'spotify_album': None,
                'track_count': 0,
                'reason': junk_reason,
                'cached': False,
            })
            print(cc.c_dim(
                f"      🧹 [prefilter] {artist_name} «{album_name}» — {junk_reason}"
            ))
            continue

        # --- 1.5) Кэш ---
        cached = cache_lookup(cache, artist_name, album_name)
        if cached:
            result['cache_hits'] += 1
            skip_reason = cached.get('skip_reason')

            if (ai_include_singles
                    and skip_reason in ('сингл (album_type)', 'сборник (album_type)')
                    and (cached.get('total_tracks') or 0) >= 2):
                del cache['albums'][make_cache_key(artist_name, album_name)]
                result['cache_invalidated'] += 1
                print(cc.c_dim(
                    f"      🔄 [cache-invalidate] {artist_name} «{album_name}»: "
                    f"пересчёт при include_singles=True"
                ))
                cached = None
                skip_reason = None
            elif (not ai_include_singles
                    and not skip_reason
                    and cached.get('album_type') == 'compilation'):
                del cache['albums'][make_cache_key(artist_name, album_name)]
                result['cache_invalidated'] += 1
                print(cc.c_dim(
                    f"      🔄 [cache-invalidate] {artist_name} «{album_name}»: "
                    f"сборник при include_singles=False"
                ))
                cached = None
                skip_reason = None

            if cached:
                if skip_reason == 'no_spotify_match':
                    print(cc.c_cached(
                        f"      💾 [cached] {artist_name} «{album_name}» — no match, ищем дальше"
                    ))
                    continue

                if skip_reason:
                    result['skipped_low_priority'].append({
                        'db_album': album_name,
                        'artist': artist_name,
                        'spotify_album': cached.get('spotify_album_name'),
                        'track_count': cached.get('total_tracks') or 0,
                        'reason': skip_reason,
                        'cached': True,
                    })
                    print(cc.c_cached(
                        f"      💾 [cached] {artist_name} «{cached.get('spotify_album_name')}» "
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
                    result['matched_artist'] = artist_name
                    result['matched_artist_id'] = artist_id
                    if ai['is_linked']:
                        result['linked_to'] = parent_name
                    result['matched'] = {
                        'db_album': album_name,
                        'db_artist': artist_name,
                        'db_last_play': cand['last_play'],
                        'db_plays': cand['plays'],
                        'db_release_year': cand.get('release_year'),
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
                        f"      💾 [cached] matched {artist_name} «{cached.get('spotify_album_name')}» "
                        f"→ {len(uris)} треков{suffix}"
                    ))
                    return result

                del cache['albums'][make_cache_key(artist_name, album_name)]

        # --- 1.6) Cooldown / cache_only ---
        active_cd = get_spotify_cooldown()
        if cache_only or active_cd is not None:
            if active_cd is not None:
                result['cooldown_skipped'] += 1
            else:
                result['search_budget_skipped'] += 1
            continue

        # --- 2) Каталог artist_albums (кэш + 1 запрос вместо пачки /v1/search) ---
        had_catalog_cache = get_cached_artist_albums(albums_cache, artist_id) is not None
        sp_album, deluxe_fallback, catalog_hit = find_album_via_artist_albums(
            reader, artist_id, artist_name, album_name,
            include_singles=ai_include_singles,
            albums_cache=albums_cache,
            cache_only=False,
            allow_fetch=True,
        )
        if catalog_hit:
            if had_catalog_cache:
                result['catalog_hits'] += 1
            else:
                result['catalog_fetches'] += 1

        # --- 2.5) Fallback на /v1/search под бюджетом ---
        if not sp_album and get_spotify_cooldown() is None:
            if search_budget is not None:
                rem = search_budget.get('remaining', 0)
                if rem <= 0:
                    result['search_budget_skipped'] += 1
                    continue
                search_budget['remaining'] = rem - 1
            result['cache_misses'] += 1
            result['search_fallbacks'] += 1
            sp_album, deluxe_fallback = find_album_on_spotify(
                reader.sp, artist_name, album_name,
                include_singles=ai_include_singles,
                cache_only=False,
            )

        if not sp_album:
            if get_spotify_cooldown() is None:
                cache_store_no_match(cache, artist_name, album_name)
            print(cc.c_warn(
                f"      🔍 [no_match] {artist_name} «{album_name}» — не найден в Spotify"
            ))
            continue

        try:
            uris, names = get_track_info(reader, sp_album['id'])
        except Exception as e:
            print(cc.c_warn(f"      ⚠️  get_album_tracks fail: {e}"))
            continue
        if not uris:
            continue

        force_include = False
        pending_manual_include = False
        skip_cache = False

        if ai_include_singles and sp_album.get('album_type') == 'single':
            if len(uris) <= 1:
                result['skipped_low_priority'].append({
                    'db_album': album_name,
                    'artist': artist_name,
                    'spotify_album': sp_album.get('name'),
                    'track_count': len(uris),
                    'reason': 'сингл',
                })
                cache_store_skip(cache, artist_name, album_name,
                                 sp_album, 'сингл', len(uris), deluxe_fallback)
                print(cc.c_skip(
                    f"      ⏭  {artist_name} «{sp_album.get('name')}» — сингл "
                    f"({len(uris)} треков), ищем дальше"
                ))
                continue

            decision = ask_single_decision(sp_album.get('name'), names)
            result['manual_singles_decided'] += 1

            if decision == 'n':
                result['skipped_low_priority'].append({
                    'db_album': album_name,
                    'artist': artist_name,
                    'spotify_album': sp_album.get('name'),
                    'track_count': len(uris),
                    'reason': 'сингл (manual skip this run)',
                    'manual': 'skip_once',
                })
                print(cc.c_skip(
                    f"      ⏭  {artist_name} «{sp_album.get('name')}» — пропущен вручную (разово)"
                ))
                continue

            if decision == 's':
                cache_store_skip(cache, artist_name, album_name,
                                 sp_album, 'сингл (manual skip)',
                                 len(uris), deluxe_fallback)
                result['skipped_low_priority'].append({
                    'db_album': album_name,
                    'artist': artist_name,
                    'spotify_album': sp_album.get('name'),
                    'track_count': len(uris),
                    'reason': 'сингл (manual skip)',
                    'manual': 'skip_always',
                })
                print(cc.c_skip(
                    f"      ⏭  {artist_name} «{sp_album.get('name')}» — пропущен вручную (всегда)"
                ))
                continue

            force_include = True
            if decision == 'a':
                pending_manual_include = True
            elif decision == 'y':
                skip_cache = True

        skip, reason = is_low_priority_album(
            uris, names,
            sp_album.get('album_type'),
            sp_album.get('name'),
            include_singles=ai_include_singles,
            force_include=force_include,
        )
        if skip:
            result['skipped_low_priority'].append({
                'db_album': album_name,
                'artist': artist_name,
                'spotify_album': sp_album.get('name'),
                'track_count': len(uris),
                'reason': reason,
            })
            cache_store_skip(cache, artist_name, album_name,
                             sp_album, reason, len(uris), deluxe_fallback)
            print(cc.c_skip(
                f"      ⏭  {artist_name} «{sp_album.get('name')}» — {reason} "
                f"({len(uris)} треков), ищем дальше"
            ))
            continue

        if not skip_cache:
            cache_store_match(cache, artist_name, album_name,
                              sp_album, deluxe_fallback)
            if pending_manual_include:
                cache_key = make_cache_key(artist_name, album_name)
                if cache_key in cache['albums']:
                    cache['albums'][cache_key]['single_manual'] = 'include'

        result['status'] = 'matched'
        result['matched_artist'] = artist_name
        result['matched_artist_id'] = artist_id
        if ai['is_linked']:
            result['linked_to'] = parent_name
        result['matched'] = {
            'db_album': album_name,
            'db_artist': artist_name,
            'db_last_play': cand['last_play'],
            'db_plays': cand['plays'],
            'db_release_year': cand.get('release_year'),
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


def _apply_names(cfg, names_to_save):
    """
    v2.4.0: пройти top-level + linked, обновить name по id (где пусто).
    Возвращает число обновлённых.
    """
    count = 0
    for a in cfg.get('artists', []):
        aid = get_artist_id(a)
        if aid and aid in names_to_save and not a.get('name'):
            a['name'] = names_to_save[aid]
            count += 1
        for solo in (a.get('linked') or []):
            sid = get_artist_id(solo)
            if sid and sid in names_to_save and not solo.get('name'):
                solo['name'] = names_to_save[sid]
                count += 1
    return count
