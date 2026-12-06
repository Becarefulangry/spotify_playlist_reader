#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Хот-фикс консольного ввода — v1.2 (2026-11-27)

Проблема:
  1) Пользователь набирает "y" на русской раскладке → получается "н",
     "n" → "т". Старый код ожидал только 'y'/'yes' → отменял сессию
     впустую.
  2) Пользователь набирает "e" (exit) на русской раскладке → получается
     "у", и меню main.py не узнаёт команду выхода.

Решение: monkey-patch builtins.input(). Работает в двух режимах:

  A) y/n-промпты ("(y/n)", "y / n", "[y/n]", "(y/n, ...)"):
     y → н, n → т, плюс семантические: д/да, нет.
     Невалидный ввод → переспрос (без сброса сессии).

  B) Меню-промпты ("Выберите действие:", "Выбор (0-5):", "пункт"):
     одиночный кириллический символ из ЙЦУКЕН переводится в QWERTY.
     Главный кейс — "у" → "e" (exit в главном меню).
     Цифры и латиница не трогаются.
     Многосимвольный ввод не переводится (осторожность).

  C) Промпты с расширенным набором (y/n/a/s и шире) НЕ перехватываются
     как y/n — уходят в menu-режим (если содержат «Выбор»/«Выбер») или
     возвращаются как есть. Это фикс v1.2: раньше шаблон y/n матчил
     "Выбор (y/n/a/s): " и ломал ввод 'a' в bands_reminder.ask_single_decision.

Все остальные промпты (имя артиста, выбор номера, Enter-для-продолжения,
группы, приоритеты) — без изменений.

Использование:
    from utils import input_helpers
    input_helpers.patch()          # в начале main()

Или из main.py один раз при старте — покрывает все скрипты.
"""

import builtins
import re

_orig_input = builtins.input
_patched = False

# ---------- y/n ----------

# Промпт "похож на y/n": что-то вроде y/n, y / n, [y/n], (y/n, Enter=...)
_YN_PROMPT = re.compile(r'[yу]\s*[\/|]\s*[nнт]', re.IGNORECASE)

# v1.2: расширенный набор (y/n/a/s, y/n/m, y/n/1 ...) — это НЕ y/n.
# Ловим как минимум один дополнительный "/X" после "y/n".
_MULTI_CHOICE_PROMPT = re.compile(
    r'[yу]\s*[\/|]\s*[nнт]\s*[\/|]\s*[a-zа-яё0-9]',
    re.IGNORECASE,
)

# Что считаем "да"
_YES = {'y', 'yes', 'yeah', 'yep', 'д', 'да', 'н'}  # н — физ. клавиша y
# Что считаем "нет"
_NO = {'n', 'no', 'nope', 'нет', 'т'}               # т — физ. клавиша n

# ---------- меню (v1.1) ----------

# Промпт меню: содержит "Выбер" ("Выберите"/"Выбери"), "выбор", "действие", "пункт".
# Сюда НЕ попадают y/n-промпты (у них другой шаблон) и свободные поля ввода.
_MENU_PROMPT = re.compile(
    r'(?:Выбер|выбор|действие|пункт)',
    re.IGNORECASE,
)

# ЙЦУКЕН → QWERTY: одиночные буквы, которые могут быть набраны не в той
# раскладке в меню. Полная карта — на случай будущих меню с буквами.
_CYR_TO_LAT = {
    'й': 'q', 'ц': 'w', 'у': 'e', 'к': 'r', 'е': 't', 'н': 'y', 'г': 'u',
    'ш': 'i', 'щ': 'o', 'з': 'p', 'х': '[', 'ъ': ']',
    'ф': 'a', 'ы': 's', 'в': 'd', 'а': 'f', 'п': 'g', 'р': 'h', 'о': 'j',
    'л': 'k', 'д': 'l', 'ж': ';', 'э': "'",
    'я': 'z', 'ч': 'x', 'с': 'c', 'м': 'v', 'и': 'b', 'т': 'n', 'ь': 'm',
    'б': ',', 'ю': '.',
}


def _looks_like_yn(prompt):
    if not isinstance(prompt, str):
        return False
    # v1.2: y/n/a/s и шире — это НЕ y/n, не перехватываем.
    if _MULTI_CHOICE_PROMPT.search(prompt):
        return False
    return bool(_YN_PROMPT.search(prompt))


def _looks_like_menu(prompt):
    if not isinstance(prompt, str):
        return False
    return bool(_MENU_PROMPT.search(prompt))


def _smart_input(prompt=''):
    """Обёртка над input() с двумя режимами (см. докстринг модуля)."""
    if not isinstance(prompt, str):
        return _orig_input(prompt)

    # --- A) y/n ---
    if _looks_like_yn(prompt):
        while True:
            s = _orig_input(prompt)
            low = s.strip().lower()

            # Пустой ввод (Enter) — не трогаем, пусть вызывающий решает:
            # у кого-то есть default, у кого-то Enter = отмена.
            if low == '':
                return ''

            if low in _YES:
                return 'y'
            if low in _NO:
                return 'n'

            print(f"   ⚠️  Не понял «{s}». Введи y/д (да) или n/нет (нет).")

    # --- B) меню ---
    if _looks_like_menu(prompt):
        s = _orig_input(prompt)
        low = s.strip().lower()
        # Переводим ТОЛЬКО одиночный кириллический символ.
        # Цифры, латиница, многосимвольный ввод — как есть.
        if len(low) == 1 and low in _CYR_TO_LAT:
            return _CYR_TO_LAT[low]
        return s

    # --- C) всё остальное ---
    return _orig_input(prompt)


def patch():
    """Включает фикс. Идемпотентно — повторный вызов ничего не делает."""
    global _patched
    if _patched:
        return
    builtins.input = _smart_input
    _patched = True


def unpatch():
    """Возвращает оригинальный input(). Для тестов/отладки."""
    global _patched
    builtins.input = _orig_input
    _patched = False