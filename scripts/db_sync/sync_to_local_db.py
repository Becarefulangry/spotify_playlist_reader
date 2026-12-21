#!/usr/bin/env python3
"""
Синхронизация таблицы public.scrobbles: Supabase → локальный PostgreSQL.
Встроенный сервис для spotify_playlist_reader (логи в cache/sync_to_local_db.log).
"""
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Tuple

import psycopg2
from dotenv import load_dotenv
from tqdm import tqdm

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"
FALLBACK_ENV_PATH = Path("/Users/artemrostokin/lastfm-sync/.env")

if DEFAULT_ENV_PATH.exists():
    load_dotenv(dotenv_path=DEFAULT_ENV_PATH)
elif FALLBACK_ENV_PATH.exists():
    load_dotenv(dotenv_path=FALLBACK_ENV_PATH)

LOG_FILE = PROJECT_ROOT / "cache" / "sync_to_local_db.log"
LOCK_FILE = PROJECT_ROOT / "cache" / ".sync_to_local_db.lock"
BATCH_SIZE = int(os.getenv("SUPABASE_SYNC_BATCH_SIZE", "50000")) #значение параметра в первую очередь меняется в .env и тут тоже


def get_supabase_config() -> dict:
    return {
        "host": os.getenv("SUPABASE_HOST"),
        "port": int(os.getenv("SUPABASE_PORT", "5432")),
        "database": os.getenv("SUPABASE_DATABASE"),
        "user": os.getenv("SUPABASE_USER"),
        "password": os.getenv("SUPABASE_PASSWORD", ""),
        "sslmode": "require",
        "connect_timeout": 30,
    }


def get_local_db_config() -> dict:
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "5432")),
        "database": os.getenv("DB_NAME", "lastfm"),
        "user": os.getenv("DB_USER", "artemrostokin"),
        "password": os.getenv("DB_PASSWORD", ""),
    }


def log_message(msg: str, also_print: bool = True, log_file: Path = LOG_FILE) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    full_msg = f"[{timestamp}] {msg}"
    if also_print:
        print(full_msg)
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(full_msg + "\n")
    except Exception as e:
        print(f"⚠️ Не удалось записать в лог: {e}")


def get_local_count(local_cfg: Optional[dict] = None) -> int:
    cfg = local_cfg or get_local_db_config()
    conn = psycopg2.connect(**cfg)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM public.scrobbles")
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def get_total_count(supabase_cfg: Optional[dict] = None) -> int:
    cfg = supabase_cfg or get_supabase_config()
    conn = psycopg2.connect(**cfg)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM public.scrobbles")
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def get_supabase_data_batch(offset: int, limit: int, supabase_cfg: Optional[dict] = None):
    cfg = supabase_cfg or get_supabase_config()
    conn = psycopg2.connect(**cfg)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, artist, album, track, play_date, release_year,
                       track_id, album_id, primary_artist_id, isrc, album_type
                FROM public.scrobbles
                ORDER BY play_date DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset),
            )
            return cur.fetchall()
    finally:
        conn.close()


def clear_local_table(local_cfg: Optional[dict] = None, log_file: Path = LOG_FILE) -> None:
    log_message("🧹 Очищаю локальную таблицу scrobbles...", log_file=log_file)
    cfg = local_cfg or get_local_db_config()
    conn = psycopg2.connect(**cfg)
    try:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE public.scrobbles CASCADE;")
        conn.commit()
        log_message("✅ Локальная таблица очищена", log_file=log_file)
    finally:
        conn.close()


def insert_to_local(rows, local_cfg: Optional[dict] = None) -> int:
    cfg = local_cfg or get_local_db_config()
    conn = psycopg2.connect(**cfg)
    try:
        inserted = 0
        with conn.cursor() as cur:
            for row in rows:
                cur.execute(
                    """
                    INSERT INTO public.scrobbles
                        (id, artist, album, track, play_date, release_year,
                         track_id, album_id, primary_artist_id, isrc, album_type)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    row,
                )
                if cur.rowcount > 0:
                    inserted += 1
        conn.commit()
        return inserted
    finally:
        conn.close()


def verify_local_meta(local_cfg: Optional[dict] = None) -> Tuple[int, int, int, int]:
    cfg = local_cfg or get_local_db_config()
    conn = psycopg2.connect(**cfg)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE release_year IS NOT NULL) AS with_year,
                    COUNT(*) FILTER (WHERE track_id IS NOT NULL) AS with_track_id,
                    COUNT(*) FILTER (WHERE isrc IS NOT NULL) AS with_isrc,
                    COUNT(*) FILTER (WHERE album_type IS NOT NULL) AS with_album_type
                FROM public.scrobbles
                """
            )
            row = cur.fetchone()
            return tuple(int(x or 0) for x in row)  # type: ignore[return-value]
    finally:
        conn.close()


def _acquire_lock(lock_file: Path) -> bool:
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    if lock_file.exists():
        return False
    lock_file.write_text(f"pid={os.getpid()} started={datetime.now().isoformat()}\n", encoding="utf-8")
    return True


def _release_lock(lock_file: Path) -> None:
    try:
        if lock_file.exists():
            lock_file.unlink()
    except OSError:
        pass


def run_sync(
    batch_size: int = BATCH_SIZE,
    confirm_callback: Optional[Callable[[int, int], bool]] = None,
    log_file: Path = LOG_FILE,
) -> bool:
    """
    Запускает синхронизацию Supabase → локальный PostgreSQL.
    confirm_callback(supabase_total, local_before) -> bool (если передан).
    """
    supa_cfg = get_supabase_config()
    local_cfg = get_local_db_config()

    missing = [k for k in ("host", "database", "user", "password") if not supa_cfg.get(k)]
    if missing:
        print(f"❌ Не заданы переменные Supabase в .env: {', '.join(missing)}")
        return False

    if not _acquire_lock(LOCK_FILE):
        print(f"⚠️ Синхронизация уже запущена (найден lock-файл: {LOCK_FILE})")
        return False

    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text("", encoding="utf-8")

        log_message("=" * 60, log_file=log_file)
        log_message("🔄 СИНХРОНИЗАЦИЯ: SUPABASE → ЛОКАЛЬНАЯ БД", log_file=log_file)
        log_message("=" * 60, log_file=log_file)

        local_before = get_local_count(local_cfg)
        total = get_total_count(supa_cfg)
        log_message(f"📊 Локальная БД до синка: {local_before} | Supabase: {total}", log_file=log_file)

        if total <= 0:
            log_message("⚠️ В Supabase 0 записей — TRUNCATE отменён для безопасности", log_file=log_file)
            return False

        if confirm_callback is not None and not confirm_callback(total, local_before):
            log_message("❌ Синхронизация отменена пользователем", log_file=log_file)
            return False

        clear_local_table(local_cfg, log_file=log_file)

        log_message(f"📥 Загружаю данные порциями по {batch_size} записей...", log_file=log_file)
        total_inserted = 0

        with tqdm(total=total, desc="Загрузка и вставка", unit="запись") as pbar:
            for offset in range(0, total, batch_size):
                rows = get_supabase_data_batch(offset, batch_size, supa_cfg)
                if not rows:
                    break
                inserted = insert_to_local(rows, local_cfg)
                total_inserted += inserted
                pbar.update(len(rows))

        local_count = get_local_count(local_cfg)
        with_year, with_track_id, with_isrc, with_album_type = verify_local_meta(local_cfg)

        log_message("=" * 60, log_file=log_file)
        log_message("✅ СИНХРОНИЗАЦИЯ ЗАВЕРШЕНА", log_file=log_file)
        log_message(f"   Supabase:           {total} записей", log_file=log_file)
        log_message(f"   Локальная БД:       {local_count} записей (вставлено за проход: {total_inserted})", log_file=log_file)
        log_message(f"   С release_year:     {with_year}", log_file=log_file)
        log_message(f"   С track_id:         {with_track_id}", log_file=log_file)
        log_message(f"   С isrc:             {with_isrc}", log_file=log_file)
        log_message(f"   С album_type:       {with_album_type}", log_file=log_file)
        log_message("=" * 60, log_file=log_file)
        return True

    except Exception as e:
        log_message(f"❌ Ошибка синхронизации: {e}", log_file=log_file)
        return False
    finally:
        _release_lock(LOCK_FILE)


def main() -> int:
    def _ask_confirm(supa_total: int, local_before: int) -> bool:
        delta = supa_total - local_before
        delta_str = f" ({delta:+d})" if delta != 0 else ""
        print(f"\n⚠️  ВНИМАНИЕ: будет выполнен TRUNCATE локальной public.scrobbles ({local_before} строк)")
        print(f"   и загрузка {supa_total}{delta_str} строк из Supabase (batch={BATCH_SIZE}).")
        ans = input("Продолжить? (y/n): ").strip().lower()
        return ans in ("y", "yes")

    ok = run_sync(batch_size=BATCH_SIZE, confirm_callback=_ask_confirm)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
