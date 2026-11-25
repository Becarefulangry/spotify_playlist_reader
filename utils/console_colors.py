#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Цвета для терминала — v1.0 (2026-11-18)

Простой ANSI-хелпер для консольного вывода.
Независим от utils/console.py — не трогает его поведение.

Автоотключение:
  - env NO_COLOR=1            (см. https://no-color.org/)
  - sys.stdout не TTY         (pipe / redirect)
  - явно: disable() / enable()

Использование:
    from utils import console_colors as cc
    print(cc.c_artist("[1/10] [P1] The Cure"))
    print(cc.c_matched("✅ ..."))
"""

import os
import sys

# ---- ANSI коды ----
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

BLACK = "\033[30m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
WHITE = "\033[37m"

BOLD_CYAN = BOLD + CYAN
BOLD_GREEN = BOLD + GREEN
BOLD_YELLOW = BOLD + YELLOW
BOLD_RED = BOLD + RED
BOLD_WHITE = BOLD + WHITE
DIM_CYAN = DIM + CYAN
DIM_YELLOW = DIM + YELLOW
DIM_WHITE = DIM + WHITE

_enabled = None  # ленивое определение


def _detect():
    if os.environ.get('NO_COLOR'):
        return False
    try:
        if not sys.stdout.isatty():
            return False
    except Exception:
        return False
    return True


def is_enabled():
    global _enabled
    if _enabled is None:
        _enabled = _detect()
    return _enabled


def enable():
    global _enabled
    _enabled = True


def disable():
    global _enabled
    _enabled = False


def _wrap(s, code):
    if not is_enabled():
        return s
    return f"{code}{s}{RESET}"


# ---- публичные хелперы ----

def c_artist(s):
    """Заголовок артиста: bold cyan."""
    return _wrap(s, BOLD_CYAN)


def c_matched(s):
    """Успешный match: bold green."""
    return _wrap(s, BOLD_GREEN)


def c_skip(s):
    """Свежий skip (single/live/...): dim yellow."""
    return _wrap(s, DIM_YELLOW)


def c_cached(s):
    """Cached-строка (skip или no_match): dim cyan."""
    return _wrap(s, DIM_CYAN)


def c_cached_matched(s):
    """Cached match: bold cyan."""
    return _wrap(s, BOLD_CYAN)


def c_api(s):
    """API-строка: dim white."""
    return _wrap(s, DIM_WHITE)


def c_warn(s):
    """Warning: bold yellow."""
    return _wrap(s, BOLD_YELLOW)


def c_error(s):
    """Error: bold red."""
    return _wrap(s, BOLD_RED)


def c_bold(s):
    """Bold (заголовки/итоги)."""
    return _wrap(s, BOLD)


def c_dim(s):
    """Dim (вторичное)."""
    return _wrap(s, DIM)