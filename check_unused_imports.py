#!/usr/bin/env python3
"""Ищет импорты, которые не используются в файле (по AST)."""
import ast
import sys
from pathlib import Path


def check(file_path: str):
    source = Path(file_path).read_text()
    tree = ast.parse(source)

    imported = {}  # name -> line
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                imported[name] = node.lineno
        elif isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split('.')[0]
                imported[name] = node.lineno

    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used.add(node.id)

    unused = {n: l for n, l in imported.items() if n not in used}

    print(f"Файл: {file_path}")
    print(f"Всего импортов: {len(imported)}")
    print(f"Не используется: {len(unused)}")
    print()
    for name, line in sorted(unused.items(), key=lambda x: x[1]):
        print(f"  строка {line}: {name}")
    print()
    if 'to_api_exception' in unused:
        print("❌ to_api_exception — МЁРТВЫЙ импорт, можно удалить")
    elif 'to_api_exception' in imported:
        print("✅ to_api_exception — используется, оставить")


if __name__ == '__main__':
    check(sys.argv[1] if len(sys.argv) > 1 else 'scripts/discover_artist.py')