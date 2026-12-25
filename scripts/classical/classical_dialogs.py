#!/usr/bin/env python3
"""
Classical Dialogs — меню и печать отчётов.

v5.0 (сессия 23): вынесено из classical_discover.py v4. Логика не менялась.

Содержит:
- ask_artist_role: композитор / исполнитель.
- ask_batch_direction: с ранних / с поздних / чередование.
- print_in_progress_list: блок «В работе: N альбомов» (вынесено из main).
- print_tracks_list: блок «НЕПРОСЛУШАННЫЕ ТРЕКИ» (вынесено из main).
"""
from typing import Dict, List, Optional, Tuple

from utils import console as con

from .classical_config import truncate, parse_album_release_year


def ask_artist_role(previous_role: Optional[str] = None) -> str:
    print()
    print(con.header("🎭 Кто это?"))
    print("   [1] Композитор (Бетховен, Бах, Моцарт)")
    print("   [2] Исполнитель / дирижёр / оркестр")
    print(con.muted("\n💡 Механика одинаковая: album-группа, мягкий фильтр, live не отсекаем."))

    default = '1'
    if previous_role == 'performer':
        default = '2'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('исполнитель')}")
    elif previous_role == 'composer':
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('композитор')}")

    while True:
        choice = input(f"\n👉 Выбор (Enter = {default}): ").strip()
        if not choice:
            choice = default
        if choice == '1':
            return 'composer'
        if choice == '2':
            return 'performer'
        print(con.error("❌ Введите 1 или 2"))


def ask_batch_direction(previous_direction: Optional[str],
                        earliest_year: int, latest_year: int) -> str:
    print()
    print(con.header("📦 Откуда брать партию?"))
    print(f"   [1] От самых ранних ({earliest_year or '????'} → {latest_year or '????'})")
    print("       — исторические записи, часто моно")
    print(f"   [2] От самых поздних ({latest_year or '????'} → {earliest_year or '????'})")
    print("       — зрелые записи, часто стерео/цифра")
    print("   [3] Чередование (пополам старых и новых)")

    default = '1'
    if previous_direction == 'newest_first':
        default = '2'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('с конца')}")
    elif previous_direction == 'interleave':
        default = '3'
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('чередование')}")
    elif previous_direction == 'oldest_first':
        print(f"   {con.muted('Прошлый выбор:')} {con.accent('с начала')}")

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


def print_in_progress_list(in_progress: List[Tuple[Dict, int, int]]):
    """Печатает 'В работе: N альбомов' + список."""
    print()
    print(con.header(f"📌 В работе: {len(in_progress)} альбомов"))
    print(con.muted("   Взяты в плейлист, но не все треки прослушаны:"))
    for i, (album, listened, total) in enumerate(in_progress[:10], 1):
        year = parse_album_release_year(album.get('release_date', ''))
        print(f"   [{i:2}] {year} {truncate(album.get('name', '?'), 55)} ({listened}/{total})")
    if len(in_progress) > 10:
        print(con.muted(f"   ... и ещё {len(in_progress) - 10}"))


def print_tracks_list(tracks: List[Dict], max_show: int = 20):
    """Печатает 'НЕПРОСЛУШАННЫЕ ТРЕКИ' + список."""
    print()
    print(con.header(f"📋 НЕПРОСЛУШАННЫЕ ТРЕКИ (первые {min(max_show, len(tracks))}):"))
    for i, t in enumerate(tracks[:max_show], 1):
        name = truncate(t.get('name', ''), 70)
        print(f"   [{i:2}] {name}")
    if len(tracks) > max_show:
        print(con.muted(f"   ... и ещё {len(tracks) - max_show}"))