#!/usr/bin/env python3
"""
Spotify Playlist Reader - Централизованное меню и неинтерактивный CLI
"""
import argparse
import importlib
import json
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)

from utils import input_helpers
input_helpers.patch()


def clear_screen():
    os.system('clear' if os.name == 'posix' else 'cls')


def _visual_width(text):
    """
    Оценка визуальной ширины строки в терминале.
    Нужна для выравнивания цветной плашки: len() считает emoji как 1,
    а терминал показывает их двумя колонками.
    """
    width = 0
    for ch in text:
        cp = ord(ch)
        if 0x1F300 <= cp <= 0x1FAFF or 0x1F000 <= cp <= 0x1F9FF:
            width += 2          # 📊, 🔴 и подобные
        elif 0x2600 <= cp <= 0x27BF:
            width += 2          # ⚠ ✅ ☂ и подобные
        elif cp == 0xFE0F:
            width += 0          # variation selector (делает предыдущий emoji цветным)
        else:
            width += 1
    return width


def _colorize_line(text, fg, bg, target_width=70):
    """
    Возвращает строку с ANSI-цветным фоном, выровненную по target_width
    (совпадает с шириной шапки '=' * 70).
    fg/bg — коды ANSI: 30/31/.../37 для текста, 40/41/.../47 для фона,
    90..97 / 100..107 — яркие варианты.
    """
    pad = target_width - _visual_width(text)
    if pad > 0:
        text = text + ' ' * pad
    return f"\033[{fg};{bg}m{text}\033[0m"


def print_header():
    print("=" * 70)
    print("🎵 SPOTIFY PLAYLIST READER")
    print("=" * 70)
    print("  Инструменты для управления плейлистами")
    print("=" * 70)

    try:
        from utils.api_counter import get_today
        s = get_today()
        total, limit = s['total'], s['limit']
        pct = int(total / limit * 100) if limit else 0

        if total >= limit:
            fg, bg = "97", "41"        # белый на красном
            mark, note = "🔴", "  — рекомендуем паузу"
        elif total >= int(limit * 0.8):
            fg, bg = "30", "43"        # чёрный на жёлтом
            mark, note = "⚠️ ", "  — близко к порогу"
        else:
            fg, bg = "97", "48;5;93"   # белый на фиолетовом
            mark, note = "📊", ""

        line = (f"{mark} API сегодня ({s['date']}): "
                f"Spotify {s['spotify']} + Last.fm {s['lastfm']} = "
                f"{total} / {limit} ({pct}%){note}")
        print(_colorize_line(line, fg, bg))
    except Exception as e:
        print(f"📊 API сегодня: счётчик недоступен ({e})")


def print_menu():
    print("\n📋 ДОСТУПНЫЕ ФУНКЦИИ:")
    print("-" * 70)
    print("  1. 🧹 Cleaning playlist")
    print("  2. 🔄 Supabase → local PostgreSQL")
    print("  3. 🎨 Discover Artist")
    print("  4. 🎵 Bands you should listen to")
    print("  5. 📋 Album from list")
    print("  6. 🤖 Discover Agent")
    print("  7. 🔄 Поиск и удаление дубликатов")
    print("  8. 🎵 Жанровый анализ плейлиста")
    print("  9. 🎻 Classical Discover")
    print("  0. 🛠️  Служебные")
    print("-" * 70)
    print("  e. Выход")
    print("-" * 70)


def print_service_menu():
    print("\n🛠️  СЛУЖЕБНЫЕ ФУНКЦИИ:")
    print("-" * 70)
    print("  1. 📊 Показать статистику кэша")
    print("  2. 🗑️  Очистить кэш плейлистов")
    print("  3. 💾 Восстановить плейлист из бэкапа")
    print("-" * 70)
    print("  b. Назад в главное меню")
    print("-" * 70)


def run_script(script_name):
    try:
        if PROJECT_ROOT not in sys.path:
            sys.path.insert(0, PROJECT_ROOT)
        scripts_dir = os.path.join(PROJECT_ROOT, 'scripts')
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)

        module_path = script_name[:-3] if script_name.endswith('.py') else script_name
        module = importlib.import_module(module_path)

        if hasattr(module, 'main') and callable(module.main):
            module.main()
        else:
            print(f"❌ В модуле {module_path} нет функции main()")
    except ImportError as e:
        print(f"❌ Ошибка импорта: {e}")
    except Exception as e:
        print(f"❌ Ошибка: {e}")


def run_db_sync():
    try:
        from scripts.db_sync.sync_to_local_db import main as sync_main
        sync_main()
    except ImportError as e:
        print(f"❌ Ошибка импорта сервиса синхронизации БД: {e}")
    except Exception as e:
        print(f"❌ Ошибка: {e}")


def handle_exit():
    """
    При выходе: спрашивает про бэкапы.
    - success → предлагает удалить
    - pending → оставляет и предупреждает
    """
    try:
        from utils.playlist_cache import PlaylistCache
        cache = PlaylistCache()

        backups = cache.list_backups()
        if not backups:
            print("\n👋 До свидания!")
            return

        pending = [b for b in backups if b['status'] == 'pending']
        success = [b for b in backups if b['status'] == 'success']

        print("\n" + "=" * 70)
        print("💾 БЭКАПЫ")
        print("=" * 70)

        if success:
            print(f"\n✅ Готовы к удалению (операция прошла успешно): {len(success)}")
            for b in success:
                print(f"   • {b['playlist_name']} ({b['total_tracks']} треков, {b['backup_at'][:19]})")

        if pending:
            print(f"\n⚠️  Требуют внимания (операция могла упасть): {len(pending)}")
            for b in pending:
                print(f"   • {b['playlist_name']} ({b['total_tracks']} треков, {b['backup_at'][:19]})")

        if success:
            answer = input(f"\nУдалить {len(success)} успешных бэкапов? (y/n): ").strip().lower()
            if answer in ['y', 'yes']:
                deleted = cache.cleanup_success_backups()
                print(f"✅ Удалено бэкапов: {deleted}")
            else:
                print("💾 Бэкапы сохранены")

        if pending:
            print(f"\n⚠️  Осталось {len(pending)} бэкапов со статусом 'pending'.")
            print("   Они НЕ удалены. Проверьте эти плейлисты и при необходимости")
            print("   восстановьте их через Служебные → пункт 3.")

        print("\n👋 До свидания!")

    except Exception as e:
        print(f"\n⚠️ Ошибка при обработке бэкапов: {e}")
        print("👋 До свидания!")


def show_cache_stats():
    """Статистика кэша (плейлисты + жанры)"""
    from core.spotify_client import SpotifyPlaylistReader

    reader = SpotifyPlaylistReader(quiet=True)
    stats = reader.get_cache_stats()

    print(f"\n  🎵 ПЛЕЙЛИСТЫ В КЭШЕ")
    print(f"     Всего плейлистов: {stats['total_playlists']}")
    print(f"     Всего треков:     {stats['total_tracks']}")
    print(f"     API вызовов:      {stats['api_calls']}")

    if stats['playlists']:
        print("\n     Детали по плейлистам:")
        for pid, data in stats['playlists'].items():
            status = "✅" if data['is_valid'] else "⏰"
            print(f"       {status} {data['name'][:40]:40} ({data['tracks']} треков)")

    # Статистика кэша жанров
    try:
        from utils.genres_db import GenresDB
        genres_db = GenresDB()
        gstats = genres_db.stats()
        print(f"\n  🎼 ЖАНРЫ В КЭШЕ (SQLite)")
        print(f"     Артистов с жанрами: {gstats['total_artists']}")
        print(f"     Неудачных запросов: {gstats['failures']}")
        print(f"     Файл:               {gstats['db_path']}")
    except ImportError:
        print(f"\n  🎼 ЖАНРЫ: модуль genres_db ещё не установлен")
    except Exception as e:
        print(f"\n  🎼 ЖАНРЫ: ошибка — {e}")


def run_service_menu():
    while True:
        clear_screen()
        print_header()
        print_service_menu()

        choice = input("\n👉 Выберите действие: ").strip().lower()

        if choice == 'b':
            break

        elif choice == '1':
            print("\n" + "=" * 70)
            print("📊 СТАТИСТИКА КЭША")
            print("=" * 70)
            try:
                show_cache_stats()
            except Exception as e:
                print(f"❌ Ошибка: {e}")
            input("\nНажмите Enter для продолжения...")

        elif choice == '2':
            print("\n" + "=" * 70)
            print("🗑️  ОЧИСТКА КЭША ПЛЕЙЛИСТОВ")
            print("=" * 70)
            print("\n⚠️  Будут удалены:")
            print("   • Кэш плейлистов (cache/playlist_cache.json)")
            print("   • Кэш списка плейлистов (cache/playlists_cache.json)")
            print()
            print("ℹ️  Кэш жанров (cache/genres.db) НЕ удаляется —")
            print("   он накапливается и ускоряет последующие запуски.")
            print("   Если нужно сбросить — удалите файл вручную:")
            print("   rm cache/genres.db")
            print()
            confirm = input("Удалить кэш плейлистов? (y/n): ").strip().lower()
            if confirm == 'y':
                try:
                    from core.spotify_client import SpotifyPlaylistReader
                    reader = SpotifyPlaylistReader(quiet=True)
                    reader.clear_cache()
                    print("✅ Кэш плейлистов очищен")
                except Exception as e:
                    print(f"❌ Ошибка: {e}")
            else:
                print("❌ Отменено")
            input("\nНажмите Enter для продолжения...")

        elif choice == '3':
            print("\n" + "=" * 70)
            print("💾 ВОССТАНОВЛЕНИЕ ИЗ БЭКАПА")
            print("=" * 70)
            run_script('restore_backup')
            input("\nНажмите Enter для продолжения...")

        else:
            print("\n❌ Неверный выбор. Пожалуйста, выберите 1-3 или 'b' для возврата.")
            input("Нажмите Enter для продолжения...")


# ========== НЕИНТЕРАКТИВНЫЙ CLI (для GitHub Actions / Telegram / cron) ==========

def _db_config_info() -> dict:
    from utils.db_cache import resolve_db_dsn
    dsn = resolve_db_dsn()
    host = (os.getenv("DB_HOST") or "").strip()
    name = (os.getenv("DB_NAME") or "").strip()
    if dsn:
        source = "env_url"
        configured = True
    elif host or name:
        source = "db_env"
        configured = True
    else:
        source = "none"
        configured = False
    return {"db_configured": configured, "db_source": source}


def _cli_status(args) -> int:
    db_info = _db_config_info()
    payload = {
        "ok": True,
        "api": None,
        "cache": None,
        "backups": None,
        "db_configured": db_info["db_configured"],
        "db_source": db_info["db_source"],
        "db_connected": False,
    }
    try:
        from utils.api_counter import get_today
        payload["api"] = get_today()
    except Exception as e:
        payload["api_error"] = str(e)

    reader = None
    try:
        from core.spotify_client import SpotifyPlaylistReader
        reader = SpotifyPlaylistReader(quiet=True)
        payload["db_connected"] = reader.db_connection is not None
        stats = reader.get_cache_stats()
        payload["cache"] = {
            "total_playlists": stats.get("total_playlists"),
            "total_tracks": stats.get("total_tracks"),
            "api_calls": stats.get("api_calls"),
        }
    except Exception as e:
        payload["cache_error"] = str(e)

    try:
        from utils.playlist_cache import PlaylistCache
        backups = PlaylistCache().list_backups()
        payload["backups"] = {
            "total": len(backups),
            "pending": sum(1 for b in backups if b.get("status") == "pending"),
            "success": sum(1 for b in backups if b.get("status") == "success"),
        }
    except Exception as e:
        payload["backups_error"] = str(e)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        api = payload.get("api")
        if api:
            print(f"API ({api['date']}): Spotify {api['spotify']} + Last.fm {api['lastfm']} = {api['total']}/{api['limit']}")
        cache = payload.get("cache")
        if cache:
            print(f"Cache: {cache['total_playlists']} playlists, {cache['total_tracks']} tracks")
        backups = payload.get("backups")
        if backups:
            print(f"Backups: total={backups['total']}, pending={backups['pending']}, success={backups['success']}")
        print(f"DB: configured={payload['db_configured']} ({payload['db_source']}), connected={payload['db_connected']}")
    return 0


def _resolve_playlist_id(reader, identifier: str):
    sys.path.insert(0, os.path.join(PROJECT_ROOT, 'scripts'))
    import clean_playlist as cp

    pid = cp.is_playlist_url(identifier)
    if pid:
        return pid

    playlists = reader.get_user_playlists(force_refresh=False, owned_only=True) or []
    for p in playlists:
        if p.get("id") == identifier:
            return identifier

    found = cp._search_playlists(playlists, identifier)
    if not found:
        return None
    return found[0].get("id")


def _cli_clean(args) -> int:
    # По умолчанию dry-run, если не передан --yes
    dry_run = args.dry_run or not args.yes
    try:
        from core.spotify_client import SpotifyPlaylistReader
        from utils.playlist_cache import PlaylistCache
        from utils.db_cache import DBCache
        sys.path.insert(0, os.path.join(PROJECT_ROOT, 'scripts'))
        import clean_playlist as cp

        reader = SpotifyPlaylistReader(quiet=True)
        playlist_id = _resolve_playlist_id(reader, args.playlist)
        if not playlist_id:
            print(f"❌ Плейлист не найден: {args.playlist}", file=sys.stderr)
            return 2

        if dry_run:
            probe = reader._fetch_remote_playlist_probe(playlist_id) or {}
            tracks = reader.get_playlist_tracks(playlist_id, force_refresh=False, probe=probe) or []
            artists = cp.get_unique_artists(tracks)
            db_cache = DBCache()
            matched = 0
            if reader.db_connection and artists:
                if db_cache.refresh_for_artists(reader.db_connection, artists):
                    res = db_cache.find_tracks_batch_soft(tracks)
                    matched = sum(
                        1 for idx in res.get("found", [])
                        if (res.get("details", {}).get(idx) or {}).get("ids")
                    )
            summary = {
                "mode": "dry-run",
                "playlist_id": playlist_id,
                "playlist_name": probe.get("name"),
                "total_tracks": len(tracks),
                "unique_artists": len(artists),
                "candidate_listened": matched,
            }
            if args.json:
                print(json.dumps(summary, ensure_ascii=False))
            else:
                print(f"[DRY-RUN] {summary['playlist_name'] or playlist_id}: "
                      f"кандидатов к удалению {matched} из {len(tracks)}")
            return 0

        ok = cp.clean_playlist_by_id(reader, PlaylistCache(), DBCache(), playlist_id)
        return 0 if ok else 1
    except Exception as e:
        print(f"❌ Ошибка clean: {e}", file=sys.stderr)
        return 1


def _cli_cache_clear(args) -> int:
    if not args.yes:
        print("❌ Для очистки кэша в CLI передайте --yes", file=sys.stderr)
        return 2
    from core.spotify_client import SpotifyPlaylistReader
    reader = SpotifyPlaylistReader(quiet=True)
    reader.clear_cache()
    print("✅ Кэш плейлистов очищен")
    return 0


def _cli_forward_module(module_path: str, forward_args: list, label: str) -> int:
    try:
        mod = importlib.import_module(module_path)
    except Exception as e:
        print(f"❌ Не удалось импортировать {module_path}: {e}", file=sys.stderr)
        return 1

    if not hasattr(mod, "main"):
        print(f"❌ У {module_path} нет main()", file=sys.stderr)
        return 2

    old_argv = sys.argv
    try:
        sys.argv = [module_path] + list(forward_args)
        mod.main()
        return 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        return code
    except Exception as e:
        print(f"❌ Ошибка {label}: {e}", file=sys.stderr)
        return 1
    finally:
        sys.argv = old_argv


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spr", description="Spotify Playlist Reader CLI")
    sub = parser.add_subparsers(dest="command")

    p_status = sub.add_parser("status", help="Статус API, кэша, бэкапов и БД")
    p_status.add_argument("--json", action="store_true", help="Вывод в JSON")

    p_clean = sub.add_parser("clean", help="Очистка плейлиста (по умолчанию dry-run)")
    p_clean.add_argument("--playlist", required=True, help="ID, URL или название плейлиста")
    p_clean.add_argument("--dry-run", action="store_true", help="Только оценка без удаления")
    p_clean.add_argument("--yes", action="store_true", help="Подтвердить реальное удаление")
    p_clean.add_argument("--json", action="store_true", help="Краткий JSON-итог в dry-run")

    p_clear = sub.add_parser("cache-clear", help="Очистить кэш плейлистов")
    p_clear.add_argument("--yes", action="store_true", help="Подтвердить очистку")

    for name, mod_path, desc in [
        ("bands", "scripts.bands.bands_reminder", "Bands you should listen to"),
        ("album-list", "artist_album_list", "Album from list"),
        ("discover-agent", "scripts.discover.discover_agent", "Discover Agent"),
    ]:
        p = sub.add_parser(name, help=desc)
        p.add_argument("extra", nargs=argparse.REMAINDER, help="Аргументы для модуля")
        p.set_defaults(_mod_path=mod_path, _label=desc)

    return parser


def main():
    if len(sys.argv) > 1:
        parser = build_cli_parser()
        args = parser.parse_args()

        if args.command == "status":
            sys.exit(_cli_status(args))
        elif args.command == "clean":
            sys.exit(_cli_clean(args))
        elif args.command == "cache-clear":
            sys.exit(_cli_cache_clear(args))
        elif args.command in ("bands", "album-list", "discover-agent"):
            sys.exit(_cli_forward_module(args._mod_path, args.extra, args._label))
        else:
            parser.print_help()
            sys.exit(2)

    # Интерактивный режим (без аргументов)
    while True:
        clear_screen()
        print_header()
        print_menu()

        choice = input("\n👉 Выберите действие: ").strip().lower()

        if choice == 'e':
            handle_exit()
            break

        elif choice == '1':
            print("\n" + "=" * 70)
            print("🧹 ЗАПУСК: Cleaning playlist")
            print("=" * 70)
            run_script('clean_playlist')
            input("\nНажмите Enter для продолжения...")

        elif choice == '2':
            print("\n" + "=" * 70)
            print("🔄 ЗАПУСК: Supabase → local PostgreSQL")
            print("=" * 70)
            run_db_sync()
            input("\nНажмите Enter для продолжения...")

        elif choice == '3':
            print("\n" + "=" * 70)
            print("🎨 ЗАПУСК: Discover Artist")
            print("=" * 70)
            run_script('scripts.discover.discover_artist')
            input("\nНажмите Enter для продолжения...")

        elif choice == '4':
            print("\n" + "=" * 70)
            print("🎵 ЗАПУСК: Bands you should listen to")
            print("=" * 70)
            run_script('scripts.bands.bands_reminder')
            input("\nНажмите Enter для продолжения...")

        elif choice == '5':
            print("\n" + "=" * 70)
            print("📋 ЗАПУСК: Album from list")
            print("=" * 70)
            run_script('artist_album_list')
            input("\nНажмите Enter для продолжения...")

        elif choice == '6':
            print("\n" + "=" * 70)
            print("🤖 ЗАПУСК: Discover Agent")
            print("=" * 70)
            run_script('scripts.discover.discover_agent')
            input("\nНажмите Enter для продолжения...")

        elif choice == '7':
            print("\n" + "=" * 70)
            print("🔄 ЗАПУСК: Поиск и удаление дубликатов")
            print("=" * 70)
            run_script('dedup_playlist')
            input("\nНажмите Enter для продолжения...")

        elif choice == '8':
            print("\n" + "=" * 70)
            print("🎵 ЗАПУСК: Жанровый анализ плейлиста")
            print("=" * 70)
            run_script('genre_analysis')
            input("\nНажмите Enter для продолжения...")

        elif choice == '9':
            print("\n" + "=" * 70)
            print("🎻 ЗАПУСК: Classical Discover")
            print("=" * 70)
            run_script('scripts.classical.classical_discover')
            input("\nНажмите Enter для продолжения...")

        elif choice == '0':
            run_service_menu()

        else:
            print("\n❌ Неверный выбор. Пожалуйста, выберите 0-9 или 'e' для выхода.")
            input("Нажмите Enter для продолжения...")


if __name__ == "__main__":
    main()
