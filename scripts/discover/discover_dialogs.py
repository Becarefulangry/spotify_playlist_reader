#!/usr/bin/env python3
"""
Discover Dialogs — интерактивные меню и отчёты.

Содержит все функции «спросить пользователя» и «напечатать отчёт»:
- ask_live_filter: подтверждение фильтра live.
- print_grouping_report: отчёт о схлопнутых версиях.
- ask_filter_mode: строгий/мягкий режим фильтра артистов.
- ask_batch_direction: направление партий (с начала / с конца / чередование).
- print_discover_refresh_report: отчёт о перепроверке накопленных треков.
- print_tracks_table: таблица треков.

Перенесено из discover_artist.py v3.5 без изменения логики.
"""
from typing import Dict, List, Optional, Tuple

from utils import console as con

from scripts.discover.discover_config import (
    truncate,
    format_duration,
    parse_album_release_year,
    MIN_TRACK_DURATION_MS,
    LARGE_DISCOGRAPHY_THRESHOLD,
)


def ask_live_filter(excluded: List[Dict]) -> bool:
    """
    Спрашивает, исключать ли live-альбомы из выборки.
    True = исключить, False = оставить всё.
    """
    if not excluded:
        return True

    print()
    print(con.header(f"🎙️  Найдено live-альбомов по названию: {len(excluded)}"))
    for a in excluded[:10]:
        name = truncate(a.get('name', '?'), 60)
        year = parse_album_release_year(a.get('release_date', ''))
        print(f"     • {name} ({year})")
    if len(excluded) > 10:
        print(con.muted(f"     ... и ещё {len(excluded) - 10}"))
    print()
    print("   [1] Исключить live из этой выборки (рекомендуется)")
    print("   [2] Включить всё, включая live")
    print(con.muted("   💡 Если в списке есть студийный альбом — выберите [2]."))
    print(con.muted("      Live можно пройти отдельно через режим [3]."))

    while True:
        choice = input("\n👉 Выбор (Enter = 1): ").strip()
        if not choice or choice == '1':
            return True
        if choice == '2':
            return False
        print(con.error("❌ Введите 1 или 2"))


def print_grouping_report(grouped_details: List[Tuple[str, List[str]]]):
    """Показывает, какие версии были объединены."""
    if not grouped_details:
        return
    total_removed = sum(len(r) for _, r in grouped_details)
    print()
    print(con.info(f"🔄 Сгруппировано версий: {total_removed} → базовые"))
    for base_name, removed in grouped_details[:5]:
        print(con.muted(f"     • {truncate(base_name, 50)} (убрано: {len(removed)})"))
    if len(grouped_details) > 5:
        print(con.muted(f"     ... и ещё {len(grouped_details) - 5} групп"))


def ask_filter_mode(previous_mode: Optional[str]) -> str:
    print()
    print(con.header("🎤 Режим фильтрации артистов:"))
    print("   [1] Строгий — только сольные треки артиста")
    print("       (рок, поп, инди, хип-хоп)")
    print("   [2] Мягкий — артист присутствует среди исполнителей")
    print("       (классика, джаз, опера)")

    if previous_mode == 'loose':
        default = '2'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('мягкий')}")
    elif previous_mode == 'strict':
        default = '1'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('строгий')}")
    else:
        default = '1'

    while True:
        choice = input(f"\n👉 Выбор (Enter = {default}): ").strip()
        if not choice:
            choice = default
        if choice == '1':
            return 'strict'
        if choice == '2':
            return 'loose'
        print(con.error("❌ Введите 1 или 2"))


def ask_batch_direction(previous_direction: Optional[str], total_albums: int) -> str:
    print()
    print(con.header("📦 Откуда брать партию?"))
    print("   [1] С начала — от старых к новым (хронология карьеры)")
    print("   [2] С конца — от новых к старым (сначала свежее)")
    print("   [3] Чередование — половина старых, половина новых")

    if total_albums > LARGE_DISCOGRAPHY_THRESHOLD:
        print()
        print(con.warn(f"   ⚠️  Большая дискография ({total_albums} альбомов)."))
        print(con.warn(f"   Рекомендуется [2] — иначе можно застрять на ранних годах."))

    if previous_direction in ('oldest_first', 'newest_first', 'interleave'):
        default_map = {
            'oldest_first': '1',
            'newest_first': '2',
            'interleave': '3',
        }
        default = default_map[previous_direction]
        label_map = {
            'oldest_first': 'с начала',
            'newest_first': 'с конца',
            'interleave': 'чередование',
        }
        print(f"   {con.muted('Прошлый выбор:')} {con.accent(label_map[previous_direction])}")
    else:
        default = '2' if total_albums > LARGE_DISCOGRAPHY_THRESHOLD else '1'

    while True:
        choice = input(f"\n👉 Выбор (Enter = {default}): ").strip()
        if not choice:
            choice = default
        if choice == '1':
            return 'oldest_first'
        if choice == '2':
            return 'newest_first'
        if choice == '3':
            return 'interleave'
        print(con.error("❌ Введите 1, 2 или 3"))


def print_discover_refresh_report(report: Dict):
    if report['initial'] == 0:
        return

    print()
    print(con.header(f"🧹 Перепроверка накопленных треков ({report['initial']}):"))
    if report.get('artists_loaded'):
        print(f"   {con.info('📚 догружено артистов в БД:')} {report['artists_loaded']}")
    if report['short_removed']:
        print(f"   {con.warn('⏱️  коротких')} (<{MIN_TRACK_DURATION_MS // 1000}с): {report['short_removed']}")
    if report['now_listened']:
        print(f"   {con.ok('✅ теперь прослушано:')} {report['now_listened']}")

    remaining = report['remaining']
    if remaining > 0:
        print(f"   {con.highlight(f'🆕 осталось непрослушанных: {remaining}')}")
    else:
        print(f"   {con.ok('🆕 осталось непрослушанных: 0')}")

    if report['now_listened'] or report['short_removed']:
        print(con.muted("💾 discover_results обновлён"))


def print_tracks_table(tracks: List[Dict], max_show: int = 20):
    print()
    print(con.header(f"📋 НЕПРОСЛУШАННЫЕ ТРЕКИ (первые {min(max_show, len(tracks))}):"))
    print("=" * 110)

    h_no = con.info(f"{'№':<4}")
    h_track = con.info(f"{'Трек':<55}")
    h_dur = con.info(f"{'Длит.':<8}")
    h_album = con.info("Альбом")
    print(f"  {h_no} {h_track} {h_dur} {h_album}")
    print(con.muted("-" * 110))

    for i, t in enumerate(tracks[:max_show], 1):
        name = truncate(t.get('name', ''), 53)
        dur = format_duration(t.get('duration_ms', 0))
        album = truncate(t.get('album', ''), 38)
        print(f"  [{i:3}] {name:<55} {dur:<8} {album}")

    if len(tracks) > max_show:
        print(con.muted(f"\n  ... и еще {len(tracks) - max_show} треков"))
    print("=" * 110)