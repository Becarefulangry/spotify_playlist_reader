#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bands_dialogs.py — меню и печать для bands_reminder.

v2.5.0:
  - _ask_playlist_action(): единый выбор Дополнить / Заменить / Отменить
    (как в discover_playlist.py).
  - ask_remove_duplicates(): предпросмотр и подтверждение удаления дублей ID.

v2.4.0 (сессия 23): bundle group + solo.
  - print_groups/print_priorities показывают '+N: имя, имя' в превью
    (get_linked_summary из bands_config).
  - build_args_interactive НЕ меняется: фильтры считаются по top-level,
    сольники не участвуют в выборе (bundle = 1 слот в ротации).

v2.3.2: normalize_json=False в build_args_interactive.
v2.3.0: ask_single_decision (y/n/a/s).
v2.2.1: PRIORITY_LABELS модульный.
"""

import argparse
import sys

from utils import console_colors as cc

from .bands_config import (
    DEFAULT_MAX_ARTISTS,
    get_artist_group, get_artist_priority, get_linked_summary,
    filter_artists,
)


PRIORITY_LABELS = {
    1: 'must', 2: 'normal', 3: 'low',
    4: 'p4', 5: 'p5', 6: 'p6', 7: 'p7',
}


def ask_single_decision(single_name, track_names):
    """
    Ручной review сингла при include_singles=True.
    Возвращает: 'y' | 'n' | 'a' | 's'
    Без TTY — 'n'.
    """
    if not sys.stdin.isatty():
        print(cc.c_warn(
            f"   ⚠️  No TTY: сингл «{single_name}» пропущен (спросим в след. раз)"
        ))
        return 'n'

    print()
    print(cc.c_bold(f"💿 Сингл: «{single_name}» ({len(track_names)} треков)"))
    for i, n in enumerate(track_names, 1):
        print(f"     {i}. {n}")
    print()
    print("  y) взять в этот раз    n) пропустить в этот раз")
    print("  a) взять всегда        s) пропускать всегда")
    while True:
        raw = input("Выбор (y/n/a/s): ").strip().lower()
        if raw in ('y', 'n', 'a', 's'):
            return raw


def _ask_playlist_action() -> str:
    """
    v2.5.0: выбор действия с плейлистом (как в discover_playlist.py).
    Возвращает: '1' | '2' | '3'.
    """
    print("   [1] Дополнить (добавить только новые, старое сохранить)")
    print("   [2] Заменить содержимое")
    print("   [3] Отменить")
    while True:
        action = input("\n👉 Выбор (Enter = 1): ").strip()
        if not action:
            action = '1'
        if action in ('1', '2', '3'):
            return action
        print(cc.c_error("❌ Введите 1, 2 или 3"))


def ask_remove_duplicates(duplicates) -> bool:
    """
    v2.5.0: показать найденные дубли artist_id и спросить, удалять ли их.
    Без TTY — ничего не удаляем, возвращаем False.
    """
    if not duplicates:
        return False

    print()
    print(cc.c_warn(f"⚠️  Найдено дублей artist_id в bands_to_listen.json: {len(duplicates)}"))
    for d in duplicates:
        if d['scope'] == 'root':
            print(
                f"   [root] id={d['id']}: "
                f"оставить «{d['keep_name']}» (idx {d['keep_idx']}), "
                f"удалить «{d['dup_name']}» (idx {d['dup_idx']})"
            )
        else:
            print(
                f"   [linked у {d['parent_name']}] id={d['id']}: "
                f"оставить «{d['keep_name']}» (idx {d['keep_idx']}), "
                f"удалить «{d['dup_name']}» (idx {d['dup_idx']})"
            )

    if not sys.stdin.isatty():
        print(cc.c_warn("   ⚠️  No TTY: дубли НЕ удалены автоматически."))
        return False

    confirm = input("\nУдалить указанные дубли и сохранить JSON? (y/n): ").strip().lower()
    return confirm in ('y', 'yes')


def _ask_int(prompt, min_val, max_val, default=None):
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            return default
        try:
            v = int(raw)
        except ValueError:
            print(cc.c_warn("   ⚠️  Нужно целое число."))
            continue
        if v < min_val or v > max_val:
            print(cc.c_warn(f"   ⚠️  Допустимо от {min_val} до {max_val}."))
            continue
        return v


def _ask_priorities(p_counts):
    sorted_p = sorted(p_counts)
    if not sorted_p:
        print(cc.c_warn("   ⚠️  Нет приоритетов."))
        return None
    labels = PRIORITY_LABELS
    print()
    print(cc.c_bold("   По приоритету:"))
    for i, p in enumerate(sorted_p, 1):
        label = labels.get(p, f'p{p}')
        print(f"  {i}) P{p} ({label:6}) ({p_counts[p]})")
    print(f"  0) Отмена")
    print()
    while True:
        raw = input('Выбор (можно несколько через запятую, например "1,2"; 0 = отмена): ').strip()
        if raw == '0':
            return None
        if not raw:
            continue
        parts = [p.strip() for p in raw.split(',')]
        chosen = set()
        bad = False
        for p in parts:
            if not p.isdigit():
                bad = True
                break
            idx = int(p)
            if idx < 1 or idx > len(sorted_p):
                bad = True
                break
            chosen.add(sorted_p[idx - 1])
        if bad:
            print(cc.c_warn(f"   ⚠️  Некорректный ввод. Диапазон: 1-{len(sorted_p)}."))
            continue
        return chosen


def _format_artist_preview(entry, max_len=60):
    """
    v2.4.0: имя + '(linked_summary)' если есть.
    Пример: 'Pulp (+1: Jarvis Cocker)'.
    """
    name = entry.get('name') or entry.get('id') or entry.get('url') or '?'
    summary = get_linked_summary(entry)
    if summary:
        return f"{name} ({summary})"[:max_len]
    return name[:max_len]


def print_groups(all_artists):
    by_group = {}
    for a in all_artists:
        if not a.get('enabled', True):
            continue
        g = get_artist_group(a)
        by_group.setdefault(g, []).append(_format_artist_preview(a))
    if not by_group:
        print(cc.c_error("❌ Нет включённых артистов."))
        return
    print(cc.c_bold("📁 Доступные группы (только enabled):\n"))
    total = 0
    for g in sorted(by_group):
        names = by_group[g]
        total += len(names)
        preview = ', '.join(names[:6])
        if len(names) > 6:
            preview += f" … +{len(names) - 6}"
        print(f"  {g:20} ({len(names):2})  {preview}")
    print(cc.c_bold(f"\n  Всего enabled: {total}"))


def print_priorities(all_artists):
    by_prio = {}
    for a in all_artists:
        if not a.get('enabled', True):
            continue
        p = get_artist_priority(a)
        by_prio.setdefault(p, []).append(_format_artist_preview(a))
    if not by_prio:
        print(cc.c_error("❌ Нет включённых артистов."))
        return
    print(cc.c_bold("📊 Распределение приоритетов (только enabled):\n"))
    total = 0
    for p in sorted(by_prio):
        names = by_prio[p]
        total += len(names)
        preview = ', '.join(names[:8])
        if len(names) > 8:
            preview += f" … +{len(names) - 8}"
        label = PRIORITY_LABELS.get(p, f'p{p}')
        print(f"  P{p} ({label:6}) ({len(names):2})  {preview}")
    print(cc.c_bold(f"\n  Всего enabled: {total}"))


def build_args_interactive(all_artists):
    enabled = [a for a in all_artists if a.get('enabled', True)]
    total_enabled = len(enabled)
    p_counts = {}
    g_counts = {}
    for a in enabled:
        p = get_artist_priority(a)
        p_counts[p] = p_counts.get(p, 0) + 1
        g = get_artist_group(a)
        g_counts[g] = g_counts.get(g, 0) + 1

    print()
    print(cc.c_bold("=" * 70))
    print(cc.c_bold("🎵 Bands you should listen to — интерактивный выбор"))
    print(cc.c_bold("=" * 70))
    print(f"   Enabled артистов в JSON: {total_enabled}")
    prio_str = ', '.join(f"P{p}: {p_counts[p]}" for p in sorted(p_counts))
    print(f"   По приоритету: {prio_str}")
    print()

    print(cc.c_bold("Отбор артистов:"))
    print(f"  1) Все enabled ({total_enabled}, cap {DEFAULT_MAX_ARTISTS})")
    print(f"  2) По приоритету ({prio_str})")
    print(f"  3) Выбрать группу ({len(g_counts)} доступно)")
    print(f"  4) Свой лимит N (сколько обрабатывать за раз)")
    print(f"  5) Показать группы и приоритеты (без запуска)")
    print(f"  0) Отмена")
    print()

    choice = _ask_int("Выбор (0-5): ", 0, 5)
    if choice == 0:
        return None
    if choice == 5:
        print()
        print_groups(all_artists)
        print()
        print_priorities(all_artists)
        print()
        print("Меню закрыто. Запусти скрипт снова, чтобы выбрать параметры.")
        return None

    groups = None
    priorities = None
    max_artists = DEFAULT_MAX_ARTISTS

    if choice == 1:
        pass
    elif choice == 2:
        priorities = _ask_priorities(p_counts)
        if priorities is None:
            return None
    elif choice == 3:
        print()
        print(cc.c_bold("Доступные группы:"))
        sorted_groups = sorted(g_counts)
        for i, g in enumerate(sorted_groups, 1):
            print(f"  {i}) {g:20} ({g_counts[g]})")
        print(f"  0) Отмена")
        print()
        idx = _ask_int(f"Выбор группы (0-{len(sorted_groups)}): ",
                       0, len(sorted_groups))
        if idx == 0:
            return None
        groups = {sorted_groups[idx - 1]}
    elif choice == 4:
        print()
        print(f"Лимит артистов за прогон (1-{total_enabled}, "
              f"default {DEFAULT_MAX_ARTISTS}, 0 = без лимита):")
        max_artists = _ask_int("N: ", 0, total_enabled,
                               default=DEFAULT_MAX_ARTISTS)

    preview, _, truncated_preview = filter_artists(
        all_artists, groups=groups, priorities=priorities,
        max_artists=max_artists,
    )
    print()
    print(cc.c_bold(f"   📊 К обработке: {len(preview)} артистов")
          + (" (обрезано по лимиту)" if truncated_preview else ""))
    if not preview:
        print(cc.c_warn("   ⚠️  После фильтров никого не осталось."))
        return None

    print()
    print(cc.c_bold("Режим:"))
    print("  1) DRY-RUN (собрать last_run.json, плейлист НЕ трогать)")
    print("  2) LIVE (очистить плейлист + залить)")
    print("  0) Отмена")
    print()
    mode = _ask_int("Выбор (0-2): ", 0, 2)
    if mode == 0:
        return None
    dry_run = (mode == 1)

    print()
    print(cc.c_bold(f"   ✅ К обработке: {len(preview)} артистов, "
                    f"режим {'DRY-RUN' if dry_run else 'LIVE'}"))
    confirm = input("Продолжить? (y/n): ").strip().lower()
    if confirm not in ('y', 'yes'):
        return None

    return argparse.Namespace(
        dry_run=dry_run,
        group=','.join(sorted(groups)) if groups else None,
        priority=','.join(str(p) for p in sorted(priorities)) if priorities else None,
        max_artists=max_artists,
        list_groups=False,
        list_priorities=False,
        normalize_json=False,
        clear_cache=False,
        no_cache=False,
        no_color=False,
    )
