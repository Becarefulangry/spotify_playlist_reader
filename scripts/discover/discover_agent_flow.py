#!/usr/bin/env python3
"""Логика Этапов 1, 1.5 и 2 для Discover Agent."""
from typing import Dict, List, Optional, Set, Tuple

from core.spotify_client import SpotifyPlaylistReader
from utils import console as con
from utils.db_cache import DBCache
from utils.artist_cache import ArtistCache
from utils.artist_utils import (
    disable_auto_retry,
    get_artist,
    format_rate_limit_message,
    RateLimitError,
    GeoBlockError,
    TransientNetworkError,
)
from scripts.discover.discover_config import (
    MAX_SESSION_API_CALLS,
    DISCOGRAPHY_MODES,
    truncate,
    parse_album_release_year,
)
from scripts.discover.discover_filters import (
    filter_solo_tracks,
    prune_remixes,
    deduplicate_tracks,
    apply_batch_direction,
)
from scripts.discover.discover_playlist import (
    find_existing_playlist,
    append_tracks_to_playlist,
    prompt_for_playlist_id,
    update_playlist_description,
)
from scripts.discover.discover_agent_config import (
    load_agent_cache,
    load_artist_info_cache_name,
    mark_agent_cache_exported,
    parse_artist_entry,
    save_agent_cache,
    update_config_artist_label,
    build_export_metadata,
)


def _format_export_status(cached: Dict, tracks_cnt: int) -> str:
    if not cached:
        return ""
    if 'exported_tracks_count' not in cached and not cached.get('last_exported_at'):
        return con.muted("не выгружалось") if tracks_cnt > 0 else ""
    exp_cnt = int(cached.get('exported_tracks_count') or 0)
    pending = max(0, tracks_cnt - exp_cnt)
    if pending > 0:
        return con.warn(f"не выгружено: +{pending} (выгружено {exp_cnt})")
    if tracks_cnt > 0:
        return con.ok(f"выгружено ({exp_cnt})")
    return con.muted("выгружено (0)")


def prefetch_missing_artist_names(cfg: Dict, config_path: str) -> None:
    """Дозапрашивает имена для новых артистов без имени и обновляет конфиг."""
    raw_artists = cfg.get('artists') or []
    missing_indices: List[Tuple[int, str, str]] = []

    for idx, raw_entry in enumerate(raw_artists):
        artist_id, hint_name, target_part = parse_artist_entry(raw_entry)
        if not artist_id:
            continue
        cached = load_agent_cache(artist_id)
        info_name = load_artist_info_cache_name(artist_id)
        known_name = cached.get('artist_name') or hint_name or info_name
        if not known_name:
            missing_indices.append((idx, artist_id, target_part))
        elif not hint_name:
            update_config_artist_label(config_path, idx, known_name, target_part or artist_id)

    if not missing_indices:
        return

    print(con.info(f"\n🔎 Обнаружено новых артистов без имени: {len(missing_indices)} — получаем имена..."))
    reader = SpotifyPlaylistReader(quiet=True)
    disable_auto_retry(reader)

    for idx, artist_id, target_part in missing_indices:
        try:
            artist = get_artist(reader, artist_id)
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при получении имени артиста')))
            break
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            break
        except TransientNetworkError as e:
            print(con.warn(f"   📡 Сетевой сбой при получении имени ({artist_id}): {e}"))
            continue

        if artist and artist.get('name'):
            name = str(artist['name']).strip()
            update_config_artist_label(config_path, idx, name, target_part or artist_id)
            print(f"   ✅ {artist_id} → {con.highlight(name)}")


def print_agent_preview(cfg: Dict, config_path: str,
                        effective_batch_size: Optional[int] = None) -> None:
    """Показывает состояние конфига и локального кэша агента."""
    mode_key = cfg['mode']
    filter_mode = cfg['filter_mode']
    batch_direction = cfg['batch_direction']
    batch_size = effective_batch_size if effective_batch_size is not None else cfg['batch_size']
    raw_artists = cfg['artists']

    print(f"📄 Конфиг: {con.highlight(config_path)}")
    print(f"   Режим: [{mode_key}] {DISCOGRAPHY_MODES[mode_key]['name']}")
    print(f"   Фильтр: {filter_mode} | Направление: {batch_direction} | Партия: {batch_size}")
    print(f"   Лимит API сессии: {MAX_SESSION_API_CALLS}")
    print("-" * 70)
    print(con.header("📊 ТЕКУЩЕЕ СОСТОЯНИЕ ПО АРТИСТАМ (из локального кэша):"))

    if not raw_artists:
        print(con.warn("   ⚠️  Список 'artists' в конфиге пуст."))
        print("-" * 70)
        return

    total_cached_tracks = 0
    total_next_albums = 0
    total_unexported = 0

    for idx, raw_entry in enumerate(raw_artists, 1):
        artist_id, hint_name, _ = parse_artist_entry(raw_entry)
        cached = load_agent_cache(artist_id) if artist_id else {}
        info_name = load_artist_info_cache_name(artist_id) if artist_id else None

        display_name = (
            cached.get('artist_name')
            or hint_name
            or info_name
            or artist_id
            or truncate(str(raw_entry), 40)
        )

        if cached:
            tracks_cnt = len(cached.get('tracks') or [])
            proc_cnt = int(cached.get('processed_albums') or len(cached.get('processed_album_ids') or []))
            tot_cnt = int(cached.get('total_albums') or 0)
            total_cached_tracks += tracks_cnt

            exp_cnt = int(cached.get('exported_tracks_count') or 0)
            if 'exported_tracks_count' in cached or cached.get('last_exported_at'):
                total_unexported += max(0, tracks_cnt - exp_cnt)
            else:
                total_unexported += tracks_cnt

            exp_status = _format_export_status(cached, tracks_cnt)
            exp_part = f" · {exp_status}" if exp_status else ""

            if tot_cnt > 0 and proc_cnt >= tot_cnt:
                print(
                    f"  {idx}. [✅] {con.highlight(display_name)} — "
                    f"{tracks_cnt} треков · {proc_cnt}/{tot_cnt} альбомов "
                    f"({con.ok('пройдено полностью')}, след. партия: 0){exp_part}"
                )
            elif tot_cnt > 0:
                rem_cnt = max(0, tot_cnt - proc_cnt)
                next_take = min(batch_size, rem_cnt)
                total_next_albums += next_take
                print(
                    f"  {idx}. {con.highlight(display_name)} — "
                    f"{tracks_cnt} треков · {proc_cnt}/{tot_cnt} альбомов "
                    f"(осталось {rem_cnt}, след. партия: {con.accent(str(next_take))}){exp_part}"
                )
            else:
                total_next_albums += batch_size
                print(
                    f"  {idx}. {con.highlight(display_name)} — "
                    f"{tracks_cnt} треков · обработано {proc_cnt} альбомов{exp_part}"
                )
        else:
            total_next_albums += batch_size
            print(
                f"  {idx}. {con.highlight(display_name)} — "
                f"{con.muted('новый (в кэше ещё нет)')} · след. партия: {con.accent(str(batch_size))} альбомов"
            )

    print("-" * 70)
    print(
        f"   Итого в кэше: {con.highlight(str(total_cached_tracks))} треков "
        f"(не выгружено: {con.accent(str(total_unexported))}) | "
        f"К обработке: до {con.accent(str(total_next_albums))} альбомов"
    )
    print("-" * 70)


def _resolve_artist(reader, raw_entry) -> Optional[Dict]:
    artist_id, _, target_part = parse_artist_entry(raw_entry)
    if artist_id:
        return get_artist(reader, artist_id)
    print(con.warn(f"   ⚠️  Не распознана ссылка/ID артиста: {target_part}"))
    return None


def process_single_artist(
    reader,
    artist_cache: ArtistCache,
    db_cache: DBCache,
    raw_entry,
    entry_index: int,
    config_path: str,
    mode_key: str,
    filter_mode: str,
    batch_direction: str,
    batch_size: int,
    session_start_api: int,
) -> Tuple[str, int]:
    """Обрабатывает одного артиста для Этапа 1."""
    _, hint_name, target_part = parse_artist_entry(raw_entry)

    try:
        artist = _resolve_artist(reader, raw_entry)
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке артиста')))
        return 'fatal_stop', 0
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
        return 'fatal_stop', 0
    except TransientNetworkError as e:
        print(con.api_error(f"   📡 Сетевой сбой при загрузке артиста: {e}"))
        return 'skipped', 0

    if not artist:
        return 'skipped', 0

    artist_id = artist['id']
    artist_name = artist.get('name') or hint_name or 'Unknown'
    update_config_artist_label(config_path, entry_index, artist_name, target_part or artist_id)

    mode_cfg = DISCOGRAPHY_MODES[mode_key]
    include_groups = mode_cfg['include_groups']
    include_types = mode_cfg['types']
    include_remixes = mode_cfg.get('include_remixes', False)

    if reader.db_connection:
        db_cache.refresh_for_artists(reader.db_connection, [artist_name])

    try:
        all_albums, _ = artist_cache.get_artist_albums(artist_id, include_groups=include_groups)
    except RateLimitError as e:
        print(con.api_error(format_rate_limit_message(
            e.retry_after, context='при загрузке альбомов')))
        return 'fatal_stop', 0
    except GeoBlockError:
        print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
        return 'fatal_stop', 0
    except TransientNetworkError as e:
        print(con.api_error(f"   📡 Сетевой сбой при загрузке альбомов: {e}"))
        return 'skipped', 0

    albums = [a for a in (all_albums or []) if a.get('album_type') in include_types]
    albums.sort(key=lambda a: parse_album_release_year(a.get('release_date', '')))

    cached_agent = load_agent_cache(artist_id)
    processed_ids: Set[str] = set(cached_agent.get('processed_album_ids') or [])
    collected_tracks: List[Dict] = list(cached_agent.get('tracks') or [])
    initial_tracks_count = len(collected_tracks)

    remaining = [a for a in albums if a.get('id') and a['id'] not in processed_ids]
    if not remaining:
        print(f"   [✅] {artist_name} — все альбомы ({len(albums)}) уже обработаны, "
              f"треков в кэше: {len(collected_tracks)}")
        save_agent_cache(
            artist_id, artist_name, mode_key, filter_mode, batch_direction,
            len(albums), processed_ids, collected_tracks,
        )
        return 'ok', 0

    batch = apply_batch_direction(remaining, batch_direction, batch_size)

    for album in batch:
        if (reader.api_calls - session_start_api) >= MAX_SESSION_API_CALLS:
            return 'stop_api', len(collected_tracks) - initial_tracks_count

        try:
            raw_tracks, _ = artist_cache.get_album_tracks(album['id'])
        except RateLimitError as e:
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при загрузке треков')))
            save_agent_cache(
                artist_id, artist_name, mode_key, filter_mode, batch_direction,
                len(albums), processed_ids, collected_tracks,
            )
            return 'fatal_stop', len(collected_tracks) - initial_tracks_count
        except GeoBlockError:
            print(con.api_error("🌍 Spotify недоступен в вашей стране. Включите VPN."))
            save_agent_cache(
                artist_id, artist_name, mode_key, filter_mode, batch_direction,
                len(albums), processed_ids, collected_tracks,
            )
            return 'fatal_stop', len(collected_tracks) - initial_tracks_count
        except TransientNetworkError as e:
            print(con.warn(f"   📡 Сетевой сбой на альбоме '{truncate(album.get('name', '?'), 40)}': {e} — пропуск альбома"))
            continue

        solo, _ = filter_solo_tracks(raw_tracks, album, artist_name, mode=filter_mode)
        if not include_remixes:
            solo, _ = prune_remixes(solo)

        if filter_mode == 'loose' and solo and reader.db_connection:
            artists_to_load = {
                a for t in solo for a in t.get('artists', []) if a and not db_cache.has_artist(a)
            }
            if artists_to_load:
                db_cache.refresh_for_artists(reader.db_connection, list(artists_to_load))

        new_unlistened = []
        for t in solo:
            artists = t.get('artists') or [artist_name]
            found = (
                db_cache.is_track_listened_soft_multi(t['name'], artists)
                if filter_mode == 'loose'
                else db_cache.is_track_listened_soft(artist_name, t['name'])
            )
            if not found:
                new_unlistened.append(t)

        collected_tracks.extend(new_unlistened)
        collected_tracks = deduplicate_tracks(collected_tracks)
        processed_ids.add(album['id'])

        save_agent_cache(
            artist_id, artist_name, mode_key, filter_mode, batch_direction,
            len(albums), processed_ids, collected_tracks,
        )

    added_now = len(collected_tracks) - initial_tracks_count
    done_mark = "[✅] " if len(albums) > 0 and len(processed_ids) >= len(albums) else ""
    print(f"   {done_mark}{artist_name} — {len(batch)} альбомов (прогресс {len(processed_ids)}/{len(albums)}), "
          f"всего треков: {len(collected_tracks)} (+{added_now})")
    return 'ok', added_now


def _fetch_existing_playlist_names(reader) -> Optional[Set[str]]:
    if reader is None:
        return None
    try:
        names: Set[str] = set()
        sp = getattr(reader, 'sp', None)
        if sp is None:
            return None
        offset = 0
        while True:
            page = sp.current_user_playlists(limit=50, offset=offset)
            items = (page or {}).get('items') or []
            for pl in items:
                pl_name = str((pl or {}).get('name') or '').strip()
                if pl_name:
                    names.add(pl_name.lower())
            if not page or not page.get('next') or not items:
                break
            offset += len(items)
        return names
    except Exception:
        return None


def print_playlist_names(entries: List[Dict], reader=None) -> None:
    """Этап 1.5: печать списка имён '<artist> — Discover Artist' с проверкой Spotify."""
    print()
    print("=" * 70)
    print(con.header("📝 ЭТАП 1.5 — СПИСОК НАЗВАНИЙ ПЛЕЙЛИСТОВ ДЛЯ SPOTIFY"))
    print("=" * 70)
    if not entries:
        print(con.warn("⚠️  В кэше агента нет записей с артистами."))
        return

    existing_names = _fetch_existing_playlist_names(reader)
    ordered = (
        sorted(entries, key=lambda e: f"{e.get('artist_name', 'Unknown')} — Discover Artist".lower() in existing_names)
        if existing_names is not None
        else entries
    )

    to_create_count = 0
    for entry in ordered:
        artist_name = entry.get('artist_name', 'Unknown')
        tracks_count = len(entry.get('tracks') or [])
        playlist_name = f"{artist_name} — Discover Artist"

        if existing_names is None:
            print(playlist_name)
            print(f"- {tracks_count} треков")
        elif playlist_name.lower() in existing_names:
            print(playlist_name)
            print(f"- {tracks_count} треков · {con.ok('✅ уже есть в Spotify')}")
        else:
            to_create_count += 1
            print(con.accent(playlist_name))
            print(f"- {tracks_count} треков · {con.warn('🆕 СОЗДАТЬ В SPOTIFY')}")

    print("=" * 70)
    if existing_names is not None:
        if to_create_count > 0:
            print(con.warn(f"   Нужно создать в Spotify: {to_create_count} плейлист(ов)"))
        else:
            print(con.ok("   ✅ Все плейлисты из списка уже существуют в Spotify!"))
        print("=" * 70)


def export_cached_to_playlists(reader, entries: List[Dict], session_start_api: int) -> None:
    """Этап 2: выгрузка треков из кэша агента в плейлисты + обновление описания."""
    print()
    print("=" * 70)
    print(con.header("📤 ЭТАП 2 — ВЫГРУЗКА В ПЛЕЙЛИСТЫ"))
    print("=" * 70)

    if not entries:
        print(con.warn("⚠️  Нет данных в кэше агента для выгрузки."))
        return

    for entry in entries:
        if (reader.api_calls - session_start_api) >= MAX_SESSION_API_CALLS:
            used = reader.api_calls - session_start_api
            print(con.api_error(f"🛑 Достигнут лимит API за сессию: {used}/{MAX_SESSION_API_CALLS}"))
            break

        artist_name = entry.get('artist_name', 'Unknown')
        tracks = entry.get('tracks') or []
        playlist_name = f"{artist_name} — Discover Artist"

        if not tracks:
            print(f"\n{artist_name} — 0 треков в кэше, пропуск.")
            mark_agent_cache_exported(entry, 0)
            continue

        print(f"\n🎵 {con.accent(playlist_name)} ({len(tracks)} треков в кэше)")
        existing = find_existing_playlist(reader, playlist_name)
        playlist_id: Optional[str] = None

        if existing:
            playlist_id = existing['id']
            print(f"   Найден существующий плейлист: {playlist_name}")
        else:
            ans = input("   Плейлист не найден. Указать ссылку/ID или пропустить? (y/n): ").strip().lower()
            if ans in ('y', 'yes'):
                playlist_id = prompt_for_playlist_id(reader, playlist_name)
            if not playlist_id:
                print(con.muted(f"   ⏭️  Пропущено: {playlist_name}"))
                continue

        added, skipped, combined = append_tracks_to_playlist(reader, playlist_id, tracks)
        total_in_playlist = len(combined) if combined else len(tracks)
        mark_agent_cache_exported(entry, len(tracks))
        update_playlist_description(
            reader,
            playlist_id,
            build_export_metadata(entry),
            tracks_count=total_in_playlist,
            append_stats=(added, skipped),
        )
        print(f"   {artist_name} — {len(tracks)} треков (добавлено {added}, пропущено {skipped})")
