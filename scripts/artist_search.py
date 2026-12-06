#!/usr/bin/env python3
"""
artist_search.py — поиск артиста Spotify (общий для discover и classical).

v1.0 (сессия 25): вынесено из discover_artist.py v3.8 и
classical_discover.py v5. Обе функции были идентичны построчно —
дублирование устранено. Логика 1:1.

Точки входа (discover_artist.py, classical_discover.py) импортируют
find_artist оттуда.
"""
from typing import Dict, Optional

from utils import console as con
from utils.progress_bar import Spinner
from utils.artist_utils import (
    parse_artist_url,
    search_artist_by_name,
    get_artist,
    format_rate_limit_message,
    RateLimitError,
    GeoBlockError,
    TransientNetworkError,
)


def find_artist(reader) -> Optional[Dict]:
    """
    Интерактивный поиск артиста Spotify: URL или имя.
    Обрабатывает 429 / геоблок / временный сетевой сбой.
    Возвращает artist dict или None при отмене / ошибке.
    """
    print()
    print(con.header("🎨 ПОИСК АРТИСТА"))
    print("-" * 70)
    print("💡 Введите имя артиста ИЛИ ссылку Spotify (open.spotify.com/artist/...)")
    print()

    while True:
        user_input = input("🔍 Поиск (или 'e' для выхода): ").strip()
        if user_input.lower() in ['exit', 'quit', 'q', 'e']:
            return None
        if not user_input:
            continue

        artist_id = parse_artist_url(user_input)
        if artist_id:
            print(f"\n🔗 Ссылка распознана. Загрузка артиста...")
            spinner = Spinner("Загрузка...")
            spinner.start()
            try:
                artist = get_artist(reader, artist_id)
                spinner.stop()
                if artist:
                    print(f"{con.ok('✅')} {artist.get('name')}")
                    return artist
                return None
            except RateLimitError as e:
                spinner.stop()
                print(con.api_error(format_rate_limit_message(
                    e.retry_after, context='при загрузке артиста')))
                return None
            except GeoBlockError:
                spinner.stop()
                print(con.api_error("🌍 Spotify недоступен в вашей стране."))
                return None
            except TransientNetworkError as e:
                spinner.stop()
                print(con.api_error(f"📡 Сетевой сбой: {e}"))
                return None

        print(f"\n🔍 Поиск '{user_input}'...")
        spinner = Spinner("Поиск...")
        spinner.start()
        try:
            matches = search_artist_by_name(reader, user_input)
        except RateLimitError as e:
            spinner.stop()
            print(con.api_error(format_rate_limit_message(
                e.retry_after, context='при поиске артиста')))
            return None
        except GeoBlockError:
            spinner.stop()
            print(con.api_error("🌍 Spotify недоступен в вашей стране."))
            return None
        except TransientNetworkError as e:
            spinner.stop()
            print(con.api_error(f"📡 Сетевой сбой: {e}"))
            return None
        spinner.stop()

        if len(matches) == 0:
            print(con.warn(f"❌ Артист '{user_input}' не найден."))
            continue

        if len(matches) == 1:
            artist = matches[0]
            print(f"{con.ok('✅ Найден:')} {artist.get('name')}")
            return artist

        print(f"\n{con.warn('⚠️  Найдено несколько артистов:')}")
        for i, a in enumerate(matches, 1):
            print(f"   [{i}] {a.get('name')} (id: {a.get('id')})")
        print(f"\n💡 Вставьте ссылку на нужного артиста в Spotify.")