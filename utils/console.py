#!/usr/bin/env python3
"""
Цветной вывод в терминал.

Если stdout не TTY (например, `python3 main.py > out.txt`) — цвета отключаются.
"""
import sys


_COLOR_ENABLED = sys.stdout.isatty()


def _fg(text: str, code: str, bold: bool = False) -> str:
    if not _COLOR_ENABLED:
        return text
    b = '1;' if bold else ''
    return f"\033[{b}{code}m{text}\033[0m"


def _bg(text: str, bg_code: str, fg_code: str = '97', bold: bool = True) -> str:
    if not _COLOR_ENABLED:
        return text
    b = '1;' if bold else ''
    return f"\033[{b}{fg_code};{bg_code}m{text}\033[0m"


# ========== Foreground (цветной текст) ==========

GREEN = '92'
YELLOW = '93'
RED = '91'
CYAN = '96'
MAGENTA = '95'
GRAY = '90'
BRIGHT_ORANGE = '38;5;208'


def ok(text: str) -> str:
    """Успех — зелёный."""
    return _fg(text, GREEN, bold=True)


def warn(text: str) -> str:
    """Предупреждение — жёлтый."""
    return _fg(text, YELLOW, bold=True)


def error(text: str) -> str:
    """Ошибка — красный."""
    return _fg(text, RED, bold=True)


def info(text: str) -> str:
    """Информация — cyan."""
    return _fg(text, CYAN)


def header(text: str) -> str:
    """Заголовок секции — cyan bold."""
    return _fg(text, CYAN, bold=True)


def accent(text: str) -> str:
    """Акцент (важное значение) — magenta bold."""
    return _fg(text, MAGENTA, bold=True)


def muted(text: str) -> str:
    """Приглушённый текст — серый."""
    return _fg(text, GRAY)


def highlight(text: str) -> str:
    """Яркий акцент (итоговые числа) — оранжевый bold."""
    return _fg(text, BRIGHT_ORANGE, bold=True)


# ========== Background (яркий фон) ==========

BG_RED = '48;5;196'
BG_GREEN = '48;5;34'
BG_YELLOW = '48;5;226'
BG_ORANGE = '48;5;208'


def api_counter(text: str) -> str:
    """Счётчик API — яркий оранжевый фон, белый текст."""
    return _bg(text, BG_ORANGE)


def api_warn(text: str) -> str:
    """Предупреждение по API (80/100) — жёлтый фон, чёрный текст."""
    return _bg(text, BG_YELLOW, fg_code='30')


def api_error(text: str) -> str:
    """Ошибка API (429, геоблок) — красный фон, белый текст."""
    return _bg(text, BG_RED)


def success_banner(text: str) -> str:
    """Успешное завершение — зелёный фон."""
    return _bg(text, BG_GREEN)


def warn_banner(text: str) -> str:
    """Предупреждающий баннер — жёлтый фон, чёрный текст."""
    return _bg(text, BG_YELLOW, fg_code='30')


def error_banner(text: str) -> str:
    """Ошибочный баннер — красный фон."""
    return _bg(text, BG_RED)