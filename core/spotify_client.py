import os
import json
import time
import random
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import List, Dict, Optional
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from dotenv import load_dotenv
import psycopg2

from utils.playlist_cache import PlaylistCache
from utils.db_cache import resolve_db_dsn

# 📊 api_counter: дневной счётчик (graceful fallback, если модуль ещё не создан)
try:
    from utils.api_counter import on_spotify_response as _on_spotify_response
except ImportError:
    _on_spotify_response = None

# Загружаем переменные окружения
load_dotenv()


class SpotifyPlaylistReader:
    def __init__(self, quiet=False):
        """
        Инициализация клиента Spotify

        Args:
            quiet (bool): Если True - минимальный вывод (только ошибки и результат)
        """
        self.quiet = quiet
        self.client_id = os.getenv('SPOTIFY_CLIENT_ID')
        self.client_secret = os.getenv('SPOTIFY_CLIENT_SECRET')
        self.redirect_uri = os.getenv('SPOTIFY_REDIRECT_URI')
        self.cache_file = os.getenv('CACHE_FILE', 'cache/playlist_cache.json')
        self.cache_ttl = int(os.getenv('CACHE_TTL', 3600))  # 1 час по умолчанию
        self.cache_check_cooldown = int(os.getenv('CACHE_CHECK_COOLDOWN', 300))  # 5 мин на сверку

        # Параметры подключения к БД (приоритет: DATABASE_URL / SUPABASE_DB_URL -> DB_*)
        self.db_url = resolve_db_dsn()
        self.db_host = os.getenv('DB_HOST', 'localhost')
        self.db_port = os.getenv('DB_PORT', 5432)
        self.db_name = os.getenv('DB_NAME', 'lastfm')
        self.db_user = os.getenv('DB_USER', 'artemrostokin')
        self.db_password = os.getenv('DB_PASSWORD', '')

        # Создаем папку для кэша
        os.makedirs(os.path.dirname(self.cache_file) or '.', exist_ok=True)

        # Инициализируем Spotify клиент
        self.sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
            client_id=self.client_id,
            client_secret=self.client_secret,
            redirect_uri=self.redirect_uri,
            scope="playlist-read-private playlist-read-collaborative playlist-modify-private playlist-modify-public",
            cache_path=".spotify_cache",
            show_dialog=False
        ))

        # 📊 api_counter: хук дневного счётчика на каждую HTTP-сессию spotipy.
        # Срабатывает на любой ответ Spotify API; совместим с mount() из artist_utils.
        if _on_spotify_response is not None:
            try:
                self.sp._session.hooks['response'].append(_on_spotify_response)
            except Exception:
                pass

        # Единый источник правды для кэша треков плейлистов
        self.track_cache = PlaylistCache(
            ttl_seconds=self.cache_ttl,
            check_cooldown_seconds=self.cache_check_cooldown,
            legacy_cache_file=self.cache_file,
        )
        # Сохранённый атрибут для обратной совместимости
        self.cache = self._load_cache()

        # Кэш для списка плейлистов
        self.playlists_cache_file = os.getenv('PLAYLISTS_CACHE_FILE', 'cache/playlists_cache.json')
        self.playlists_cache_ttl = int(os.getenv('PLAYLISTS_CACHE_TTL', 3600))  # 1 час
        self.playlists_cache = self._load_playlists_cache()

        # Счетчик API запросов для мониторинга
        self.api_calls = 0

        # Текущий пользователь (кэшируем для фильтрации)
        self._current_user = None

        # Флаг остановки при исчерпании квоты (QUOTA_EXCEEDED)
        self._quota_blocked = False

        # Проверяем токен
        self._check_token()

        # Подключаемся к БД
        self.db_connection = None
        self._connect_db()

        # Дополнительные настройки кэша
        self.cache_version = '2.1'
        self.max_cache_size = 100

    def _log(self, message, level="INFO"):
        """Вывод сообщения с уровнем"""
        if self.quiet and level != "ERROR" and level != "RESULT":
            return
        print(message)

    def _connect_db(self):
        """Подключается к PostgreSQL БД (Supabase/DATABASE_URL или локальные DB_*)"""
        try:
            if self.db_url:
                self.db_connection = psycopg2.connect(self.db_url)
            else:
                self.db_connection = psycopg2.connect(
                    host=self.db_host,
                    port=self.db_port,
                    database=self.db_name,
                    user=self.db_user,
                    password=self.db_password
                )
            self._log("✅ Подключение к БД")
            return True
        except Exception as e:
            self._log(f"❌ Ошибка подключения к БД: {e}", "ERROR")
            return False

    def _check_token(self):
        """Проверяет и обновляет токен доступа"""
        try:
            user = self.sp.current_user()
            self._current_user = user
            self.api_calls += 1
            self._log(f"✅ {user.get('display_name', 'Пользователь')}")
            return True
        except spotipy.exceptions.SpotifyException as e:
            if self._is_quota_exceeded(e):
                self._quota_blocked = True
                self._log("🛑 QUOTA_EXCEEDED при проверке токена", "ERROR")
                return False
            if e.http_status == 401:
                self._log("🔄 Обновление токена...")
                self.sp.auth_manager.refresh_access_token()
                self._log("✅ Токен обновлен")
                return True
            else:
                self._log(f"❌ Ошибка авторизации: {e}", "ERROR")
                return False
        except Exception as e:
            self._log(f"❌ Ошибка: {e}", "ERROR")
            return False

    def _load_cache(self):
        """Загружает legacy-кэш из файла для совместимости"""
        try:
            with open(self.cache_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save_cache(self):
        """Сохраняет legacy-кэш в файл"""
        tmp = self.cache_file + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.cache_file)

    def _is_cache_valid(self, playlist_id):
        """
        Проверяет, действителен ли кэш для плейлиста (TTL + наличие записи).
        """
        entry = self.track_cache.load_playlist_entry(playlist_id)
        if not entry or 'cached_at' not in entry:
            return False

        try:
            cache_time = datetime.fromisoformat(entry['cached_at'])
            time_diff = datetime.now() - cache_time
            is_valid = time_diff.total_seconds() < self.cache_ttl
            if not is_valid:
                self._log(
                    f"⏰ Кэш устарел ({(time_diff.total_seconds() / 60):.0f} мин > "
                    f"{self.cache_ttl / 60:.0f} мин)"
                )
            return is_valid
        except (ValueError, KeyError):
            return False

    def _is_rate_limit_error(self, exc: Exception) -> bool:
        if isinstance(exc, spotipy.exceptions.SpotifyException) and exc.http_status == 429:
            return True
        msg = str(exc).lower()
        return '429' in msg or 'rate/request limit' in msg or 'retry will occur after' in msg

    def _is_quota_exceeded(self, exc: Exception) -> bool:
        msg = str(exc).lower()
        return 'quota_exceeded' in msg or 'quota exceeded' in msg

    def _parse_retry_after(self, exc: Exception, attempt: int = 0) -> float:
        headers = getattr(exc, 'headers', None) or {}
        raw = headers.get('Retry-After') or headers.get('retry-after')
        if raw:
            try:
                return max(1.0, float(raw))
            except ValueError:
                try:
                    dt = parsedate_to_datetime(raw)
                    now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
                    return max(1.0, (dt - now).total_seconds())
                except Exception:
                    pass
        return min(2 ** attempt, 15) + random.uniform(0.2, 1.0)

    def _fetch_remote_playlist_probe(self, playlist_id: str) -> Optional[Dict]:
        """
        1 лёгкий запрос на сверку метаданных и количества треков вызванного плейлиста.
        """
        if self._quota_blocked:
            return None
        try:
            self.api_calls += 1
            meta = self.sp.playlist(
                playlist_id,
                fields='name,description,snapshot_id,items(total),tracks(total)'
            )
            if not isinstance(meta, dict):
                return None
            items_block = meta.get('items') or meta.get('tracks') or {}
            return {
                'name': meta.get('name', ''),
                'description': meta.get('description'),
                'snapshot_id': meta.get('snapshot_id', ''),
                'total': items_block.get('total'),
            }
        except TypeError:
            try:
                self.api_calls += 1
                meta = self.sp.playlist(playlist_id)
                if not isinstance(meta, dict):
                    return None
                items_block = meta.get('items') or meta.get('tracks') or {}
                return {
                    'name': meta.get('name', ''),
                    'description': meta.get('description'),
                    'snapshot_id': meta.get('snapshot_id', ''),
                    'total': items_block.get('total'),
                }
            except Exception as e:
                if self._is_quota_exceeded(e):
                    self._quota_blocked = True
                return None
        except spotipy.exceptions.SpotifyException as e:
            if self._is_quota_exceeded(e):
                self._quota_blocked = True
                self._log("🛑 QUOTA_EXCEEDED: запросы приостановлены", "ERROR")
                return None
            if e.http_status == 429:
                wait = self._parse_retry_after(e, 0)
                self._log(f"⏳ 429 при сверке {playlist_id}, Retry-After={wait:.1f}с", "WARNING")
                time.sleep(wait)
            return None
        except Exception:
            return None

    def _get_remote_snapshot_id(self, playlist_id: str) -> Optional[str]:
        """
        Получает актуальный snapshot_id:
        1) из свежего playlists_cache.json (0 запросов к API);
        2) при протухшем кэше — один лёгкий запрос метаданных плейлиста.
        """
        if self._is_playlists_cache_valid():
            for p in self.playlists_cache.get('playlists', []):
                if isinstance(p, dict) and p.get('id') == playlist_id:
                    snap = p.get('snapshot_id')
                    if snap:
                        return snap

        probe = self._fetch_remote_playlist_probe(playlist_id)
        if isinstance(probe, dict) and probe.get('snapshot_id'):
            return probe.get('snapshot_id')
        return None

    def _extract_track_from_item(self, item):
        """Извлекает информацию о треке из элемента ответа API"""
        if isinstance(item, dict) and 'item' in item:
            track = item['item']
            if track and isinstance(track, dict):
                return self._format_track_info(track, item)

        if isinstance(item, dict) and 'track' in item:
            track = item['track']
            if track and isinstance(track, dict):
                return self._format_track_info(track, item)

        if isinstance(item, dict) and 'id' in item and 'name' in item:
            return self._format_track_info(item, {})

        return None

    def _format_track_info(self, track, item):
        """Форматирует информацию о треке"""
        if not track or not isinstance(track, dict):
            return None

        if track.get('id') is None and track.get('name') is None:
            return None

        artists = []
        if 'artists' in track and isinstance(track['artists'], list):
            artists = [
                artist.get('name', 'Неизвестный артист')
                for artist in track['artists']
                if isinstance(artist, dict)
            ]

        album_name = 'Неизвестный альбом'
        if 'album' in track and isinstance(track['album'], dict):
            album_name = track['album'].get('name', 'Неизвестный альбом')

        return {
            'name': track.get('name', 'Неизвестный трек'),
            'artists': artists if artists else ['Неизвестный артист'],
            'album': album_name,
            'duration_ms': track.get('duration_ms', 0),
            'track_id': track.get('id', ''),
            'popularity': track.get('popularity', 0),
            'is_local': track.get('is_local', False),
            'added_at': item.get('added_at', '') if isinstance(item, dict) else '',
            'added_by': item.get('added_by', {}).get('id', '') if isinstance(item.get('added_by'), dict) else '',
            'explicit': track.get('explicit', False),
            'track_number': track.get('track_number', 0),
            'disc_number': track.get('disc_number', 0)
        }

    def _fetch_playlist_from_api(self, playlist_id, allow_fallback=True):
        """
        Загружает плейлист из API Spotify и сохраняет в единый PlaylistCache.
        """
        if self._quota_blocked:
            if allow_fallback:
                fallback_tracks, src = self.track_cache.get_fallback_tracks(playlist_id)
                if fallback_tracks is not None:
                    self._log(
                        f"⚠️ QUOTA_EXCEEDED: использован fallback из {src} "
                        f"({len(fallback_tracks)} треков)",
                        "WARNING",
                    )
                    return fallback_tracks
            return None

        self.api_calls += 1
        self._log(f"🌐 API #{self.api_calls}: {playlist_id}")

        try:
            playlist = self.sp.playlist(playlist_id)
            all_items = []
            remote_total = None
            items_block = playlist.get('items') or playlist.get('tracks') or {}
            if isinstance(items_block, dict):
                remote_total = items_block.get('total')

            try:
                results = self.sp.playlist_tracks(playlist_id, limit=100)
                self.api_calls += 1
                all_items.extend(results.get('items', []))
                if remote_total is None:
                    remote_total = results.get('total')

                while results.get('next'):
                    results = self.sp.next(results)
                    self.api_calls += 1
                    all_items.extend(results.get('items', []))

            except Exception as e:
                if self._is_quota_exceeded(e):
                    self._quota_blocked = True
                    raise
                if self._is_rate_limit_error(e):
                    raise
                self._log(f"⚠️ Ошибка playlist_tracks: {e}")
                try:
                    results = self.sp.playlist_items(playlist_id, limit=100)
                    self.api_calls += 1
                    all_items.extend(results.get('items', []))
                    if remote_total is None:
                        remote_total = results.get('total')

                    while results.get('next'):
                        results = self.sp.next(results)
                        self.api_calls += 1
                        all_items.extend(results.get('items', []))
                except Exception as e2:
                    if self._is_quota_exceeded(e2):
                        self._quota_blocked = True
                        raise
                    if self._is_rate_limit_error(e2):
                        raise
                    self._log(f"❌ Ошибка: {e2}", "ERROR")
                    return None

            formatted_tracks = []
            skipped_count = 0

            for item in all_items:
                track_info = self._extract_track_from_item(item)
                if track_info:
                    formatted_tracks.append(track_info)
                else:
                    skipped_count += 1

            playlist_name = playlist.get('name', 'Без названия')
            snapshot_id = playlist.get('snapshot_id', '')
            effective_remote_total = remote_total if remote_total is not None else len(all_items)

            self.track_cache.save_playlist_tracks(
                playlist_id=playlist_id,
                playlist_name=playlist_name,
                tracks=formatted_tracks,
                snapshot_id=snapshot_id,
                remote_total=effective_remote_total,
                updated_after_removal=False,
            )

            self.cache[playlist_id] = {
                'tracks': formatted_tracks,
                'cached_at': datetime.now().isoformat(),
                'playlist_name': playlist_name,
                'total_tracks': len(formatted_tracks),
                'original_total': len(all_items),
                'remote_total': effective_remote_total,
                'api_calls': self.api_calls,
                'cache_version': self.cache_version,
                'snapshot_id': snapshot_id
            }

            self._log(
                f"📊 Получено {len(formatted_tracks)} треков "
                f"(пропущено: {skipped_count}, API вызовов: {self.api_calls})"
            )
            return formatted_tracks

        except spotipy.exceptions.SpotifyException as e:
            if self._is_quota_exceeded(e):
                self._quota_blocked = True
            if e.http_status == 401 and not self._quota_blocked:
                self._check_token()
                return self._fetch_playlist_from_api(playlist_id, allow_fallback=allow_fallback)

            if allow_fallback and (self._is_rate_limit_error(e) or self._quota_blocked):
                fallback_tracks, src = self.track_cache.get_fallback_tracks(playlist_id)
                if fallback_tracks is not None:
                    self._log(
                        f"⚠️ Rate limit / quota: использован fallback из {src} "
                        f"({len(fallback_tracks)} треков)",
                        "WARNING",
                    )
                    return fallback_tracks

            self._log(f"❌ Spotify API ошибка: {e}", "ERROR")
            return None
        except Exception as e:
            if self._is_quota_exceeded(e):
                self._quota_blocked = True
            if allow_fallback and (self._is_rate_limit_error(e) or self._quota_blocked):
                fallback_tracks, src = self.track_cache.get_fallback_tracks(playlist_id)
                if fallback_tracks is not None:
                    self._log(
                        f"⚠️ Rate limit / quota: использован fallback из {src} "
                        f"({len(fallback_tracks)} треков)",
                        "WARNING",
                    )
                    return fallback_tracks
            self._log(f"❌ Ошибка: {e}", "ERROR")
            return None

    def get_playlist_tracks(
        self,
        playlist_url,
        force_refresh=False,
        allow_stale_on_snapshot_mismatch=False,
        probe: Optional[Dict] = None,
    ):
        """
        Получает треклист плейлиста с использованием единого кэша, cooldown и сверкой количества треков.
        """
        playlist_id = self._extract_playlist_id(playlist_url)
        entry = self.track_cache.load_playlist_entry(playlist_id)

        if not force_refresh and entry and self.track_cache.is_check_in_cooldown(entry):
            tracks = entry.get('tracks', [])
            self._log(f"📦 Кэш (cooldown): {playlist_id} ({len(tracks)} треков)")
            return tracks

        if self._quota_blocked:
            fallback_tracks, src = self.track_cache.get_fallback_tracks(playlist_id)
            if fallback_tracks is not None:
                self._log(f"⚠️ Квота исчерпана, fallback из {src}", "WARNING")
                return fallback_tracks
            return None

        if not force_refresh:
            if probe is None:
                probe = self._fetch_remote_playlist_probe(playlist_id)

            remote_total = probe.get('total') if isinstance(probe, dict) else None
            remote_snap = probe.get('snapshot_id', '') if isinstance(probe, dict) else ''

            if entry is not None and remote_total is not None:
                status, _ = self.track_cache.evaluate_remote_diff(
                    playlist_id=playlist_id,
                    remote_total=remote_total,
                    current_snapshot_id=remote_snap,
                )
                cached_total = entry.get('total_tracks', len(entry.get('tracks', [])))

                if status == 'match':
                    self.track_cache.mark_checked(
                        playlist_id,
                        remote_total=remote_total,
                        snapshot_id=remote_snap,
                    )
                    self._log(f"✅ Кэш актуален ({cached_total} == {remote_total}): {playlist_id}")
                    return entry.get('tracks', [])

                if status == 'count_mismatch':
                    self._log(
                        f"🔄 Расхождение треков ({playlist_id}): кэш={cached_total}, Spotify={remote_total} — обновляем",
                        "INFO",
                    )
                    return self._fetch_playlist_from_api(playlist_id, allow_fallback=True)

                if status == 'snapshot_diff' and allow_stale_on_snapshot_mismatch:
                    self.track_cache.mark_checked(
                        playlist_id,
                        remote_total=remote_total,
                        snapshot_id=remote_snap,
                    )
                    self._log(
                        f"⚠️ Плейлист {playlist_id} изменён (snapshot_id не совпал, total={remote_total}) — мягкий кэш",
                        "WARNING",
                    )
                    return entry.get('tracks', [])

            if entry is not None and remote_total is None:
                remote_snap = remote_snap or self._get_remote_snapshot_id(playlist_id) or ''
                status, _ = self.track_cache.evaluate_cache_status(
                    playlist_id,
                    current_snapshot_id=remote_snap or None,
                ) if hasattr(self.track_cache, 'evaluate_cache_status') else ('stale_ttl', entry)
                if status in ('fresh', 'snapshot_match'):
                    tracks = entry.get('tracks', [])
                    self._log(f"📦 Кэш ({status}): {playlist_id} ({len(tracks)} треков)")
                    return tracks
                if status == 'stale_snapshot' and allow_stale_on_snapshot_mismatch:
                    tracks = entry.get('tracks', [])
                    self._log(f"⚠️ Кэш (stale_snapshot, мягкий режим): {playlist_id}", "WARNING")
                    return tracks

        return self._fetch_playlist_from_api(playlist_id, allow_fallback=True)

    def _extract_playlist_id(self, url):
        """Извлекает ID плейлиста из URL"""
        if 'playlist/' in url:
            start = url.find('playlist/') + 9
            end = url.find('?', start)
            if end == -1:
                end = len(url)
            return url[start:end]
        return url

    def clear_cache(self, playlist_id=None):
        """Очищает единый кэш треков"""
        removed = self.track_cache.clear_cache(playlist_id=playlist_id)
        if playlist_id:
            self.cache.pop(playlist_id, None)
            self._log(f"🧹 Кэш очищен: {playlist_id} ({removed} файлов)")
        else:
            self.cache = {}
            self._log(f"🧹 Весь кэш очищен ({removed} файлов)")

    def update_cache_after_removal(self, playlist_id, remaining_tracks, snapshot_id=''):
        """Обновляет единый кэш после удаления треков"""
        entry = self.track_cache.load_playlist_entry(playlist_id)
        playlist_name = (
            (entry or {}).get('playlist_name')
            or self.cache.get(playlist_id, {}).get('playlist_name', 'Без названия')
        )
        snap = snapshot_id or (entry or {}).get('snapshot_id', '')

        self.track_cache.save_playlist_tracks(
            playlist_id=playlist_id,
            playlist_name=playlist_name,
            tracks=remaining_tracks,
            snapshot_id=snap,
            remote_total=len(remaining_tracks),
            updated_after_removal=True,
        )

        self.cache[playlist_id] = {
            'tracks': remaining_tracks,
            'cached_at': datetime.now().isoformat(),
            'playlist_name': playlist_name,
            'total_tracks': len(remaining_tracks),
            'original_total': len(remaining_tracks),
            'remote_total': len(remaining_tracks),
            'api_calls': self.api_calls,
            'updated_after_removal': True,
            'cache_version': self.cache_version,
            'snapshot_id': snap,
        }
        self._log(f"📦 Кэш обновлен: {len(remaining_tracks)} треков")

    def refresh_token(self):
        """Принудительно обновляет токен доступа"""
        try:
            self.sp.auth_manager.refresh_access_token()
            self._log("✅ Токен обновлен")
            return True
        except Exception as e:
            self._log(f"❌ Ошибка: {e}", "ERROR")
            return False

    def get_cache_stats(self):
        """Возвращает статистику по единому кэшу"""
        stats = {
            'total_playlists': 0,
            'total_tracks': 0,
            'api_calls': self.api_calls,
            'playlists': {}
        }

        if not os.path.exists(self.track_cache.cache_dir):
            return stats

        for fn in sorted(os.listdir(self.track_cache.cache_dir)):
            if not fn.endswith('.json'):
                continue
            path = os.path.join(self.track_cache.cache_dir, fn)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            except Exception:
                continue

            pid = data.get('playlist_id', fn)
            tracks = data.get('tracks', [])
            stats['total_playlists'] += 1
            stats['total_tracks'] += len(tracks)
            stats['playlists'][pid] = {
                'name': data.get('playlist_name', 'Без названия'),
                'tracks': len(tracks),
                'remote_total': data.get('remote_total', len(tracks)),
                'cached_at': data.get('cached_at', 'неизвестно'),
                'last_checked_at': data.get('last_checked_at', 'неизвестно'),
                'snapshot_id': data.get('snapshot_id', ''),
                'is_valid': self.track_cache.is_entry_fresh(data),
            }

        return stats

    # ========== МЕТОДЫ ДЛЯ РАБОТЫ С ПЛЕЙЛИСТАМИ ==========

    def _load_playlists_cache(self):
        """Загружает кэш списка плейлистов"""
        try:
            with open(self.playlists_cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save_playlists_cache(self):
        """Сохраняет кэш списка плейлистов"""
        os.makedirs(os.path.dirname(self.playlists_cache_file) or '.', exist_ok=True)
        tmp = self.playlists_cache_file + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.playlists_cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.playlists_cache_file)

    def _is_playlists_cache_valid(self):
        """Проверяет валидность кэша списка плейлистов"""
        if 'cached_at' not in self.playlists_cache:
            return False

        try:
            cache_time = datetime.fromisoformat(self.playlists_cache['cached_at'])
            time_diff = datetime.now() - cache_time
            return time_diff.total_seconds() < self.playlists_cache_ttl
        except (ValueError, KeyError):
            return False

    def get_current_user(self):
        """Получает информацию о текущем пользователе"""
        if self._current_user is None and not self._quota_blocked:
            try:
                self._current_user = self.sp.current_user()
                self.api_calls += 1
            except Exception as e:
                self._log(f"❌ Ошибка получения пользователя: {e}", "ERROR")
                return None
        return self._current_user

    def _filter_owned_playlists(self, playlists):
        """Фильтрует плейлисты, оставляя только созданные пользователем"""
        current_user = self.get_current_user()
        if not current_user:
            return playlists

        user_id = current_user['id']
        return [p for p in playlists if p.get('owner', {}).get('id') == user_id]

    def get_user_playlists(self, force_refresh=False, owned_only=True):
        """Получает все плейлисты пользователя с кэшированием"""
        if not force_refresh and self._is_playlists_cache_valid():
            self._log(f"📦 Кэш плейлистов: {len(self.playlists_cache.get('playlists', []))} плейлистов")
            playlists = self.playlists_cache.get('playlists', [])
            if owned_only:
                playlists = self._filter_owned_playlists(playlists)
            return playlists

        if self._quota_blocked and self.playlists_cache.get('playlists'):
            self._log("⚠️ QUOTA_EXCEEDED: использован кэш списка плейлистов", "WARNING")
            playlists = self.playlists_cache.get('playlists', [])
            return self._filter_owned_playlists(playlists) if owned_only else playlists

        self._log("🌐 Загрузка списка плейлистов из API...")
        playlists = []
        offset = 0
        limit = 50

        try:
            while True:
                results = self.sp.current_user_playlists(limit=limit, offset=offset)
                self.api_calls += 1

                items = results.get('items', [])
                if not items:
                    break

                playlists.extend(items)

                if len(items) < limit:
                    break

                offset += limit

            self.playlists_cache = {
                'playlists': playlists,
                'cached_at': datetime.now().isoformat(),
                'total': len(playlists)
            }
            self._save_playlists_cache()

            self._log(f"✅ Получено {len(playlists)} плейлистов")

            if owned_only:
                playlists = self._filter_owned_playlists(playlists)
                self._log(f"📊 Из них созданных мной: {len(playlists)}")

            return playlists

        except Exception as e:
            if self._is_quota_exceeded(e):
                self._quota_blocked = True
            if (self._is_rate_limit_error(e) or self._quota_blocked) and self.playlists_cache.get('playlists'):
                self._log("⚠️ Rate limit / quota: использован кэш списка плейлистов", "WARNING")
                playlists = self.playlists_cache.get('playlists', [])
                return self._filter_owned_playlists(playlists) if owned_only else playlists
            self._log(f"❌ Ошибка: {e}", "ERROR")
            return []

    def _fetch_playlist_with_retry(self, playlist_id, max_retries=3):
        """Загружает плейлист с повторными попытками при ошибках"""
        for attempt in range(max_retries):
            if self._quota_blocked:
                fallback_tracks, _ = self.track_cache.get_fallback_tracks(playlist_id)
                return fallback_tracks
            try:
                result = self._fetch_playlist_from_api(
                    playlist_id,
                    allow_fallback=(attempt == max_retries - 1),
                )
                if result is not None:
                    return result

            except spotipy.exceptions.SpotifyException as e:
                if self._is_quota_exceeded(e):
                    self._quota_blocked = True
                    fallback_tracks, _ = self.track_cache.get_fallback_tracks(playlist_id)
                    return fallback_tracks
                if e.http_status == 429:
                    retry_after = self._parse_retry_after(e, attempt)
                    self._log(f"⏳ Rate limit (попытка {attempt + 1}/{max_retries}), ждем {retry_after:.1f}с...")
                    time.sleep(retry_after)
                    continue
                elif e.http_status == 401:
                    self._log("🔄 Ошибка авторизации, обновляем токен...")
                    self.refresh_token()
                    time.sleep(1)
                    continue
                else:
                    self._log(f"❌ Spotify API ошибка: {e}", "ERROR")
                    if attempt < max_retries - 1:
                        time.sleep(1)
                        continue
                    return None

            except Exception as e:
                self._log(f"❌ Неизвестная ошибка: {e}", "ERROR")
                if attempt < max_retries - 1:
                    time.sleep(1)
                    continue
                return None

        self._log(f"❌ Не удалось загрузить после {max_retries} попыток", "ERROR")
        return None

    def get_all_playlist_tracks(self, force_refresh=False, owned_only=True,
                                skip_cache=False, show_progress=True):
        """Получает треки из всех плейлистов пользователя с прогресс-баром"""
        playlists = self.get_user_playlists(force_refresh=force_refresh, owned_only=owned_only)

        if not playlists:
            self._log("⚠️ Нет плейлистов для обработки", "ERROR")
            return {}

        result = {}
        total = len(playlists)
        failed = 0

        self._log(f"\n📊 Обработка {total} плейлистов...")

        for idx, playlist in enumerate(playlists, 1):
            playlist_id = playlist['id']
            playlist_name = playlist.get('name', 'Без названия')[:50]
            track_count = (playlist.get('items') or playlist.get('tracks') or {}).get('total', 0)

            if show_progress:
                progress = f"[{idx:3}/{total}]"
                if track_count > 0:
                    print(f"\r{progress} {playlist_name:50} ({track_count} треков)", end='', flush=True)
                else:
                    print(f"\r{progress} {playlist_name:50} (пустой)", end='', flush=True)

            try:
                probe = {
                    'name': playlist.get('name', ''),
                    'description': playlist.get('description'),
                    'snapshot_id': playlist.get('snapshot_id', ''),
                    'total': track_count,
                }
                if skip_cache:
                    tracks = self._fetch_playlist_with_retry(playlist_id)
                else:
                    tracks = self.get_playlist_tracks(
                        playlist_id,
                        force_refresh=force_refresh,
                        probe=probe,
                    )
                    if not tracks:
                        tracks = self._fetch_playlist_with_retry(playlist_id)

                if tracks is not None:
                    result[playlist_id] = {
                        'info': {
                            'name': playlist_name,
                            'owner': playlist.get('owner', {}).get('display_name', ''),
                            'owner_id': playlist.get('owner', {}).get('id', ''),
                            'public': playlist.get('public', False),
                            'collaborative': playlist.get('collaborative', False),
                            'total_tracks': track_count,
                            'url': playlist.get('external_urls', {}).get('spotify', ''),
                            'snapshot_id': playlist.get('snapshot_id', '')
                        },
                        'tracks': tracks
                    }
                else:
                    failed += 1
                    if show_progress:
                        print(f"\r{progress} ❌ {playlist_name:50} - ошибка загрузки", flush=True)

            except Exception as e:
                failed += 1
                self._log(f"\n⚠️ Ошибка при загрузке {playlist_name}: {e}", "ERROR")
                continue

            if idx < total and track_count > 0:
                time.sleep(0.3)

        if show_progress:
            print()
            self._log(f"\n✅ Загружено {len(result)}/{total} плейлистов")
            if failed:
                self._log(f"⚠️ Не удалось загрузить {failed} плейлистов", "WARNING")

        return result

    def get_playlists_stats(self, owned_only=True):
        """Получает детальную статистику по плейлистам"""
        playlists = self.get_user_playlists(force_refresh=False, owned_only=owned_only)

        stats = {
            'total_playlists': len(playlists),
            'total_tracks': 0,
            'empty_playlists': 0,
            'public': 0,
            'private': 0,
            'collaborative': 0,
            'playlists': []
        }

        for playlist in playlists:
            track_count = (playlist.get('items') or playlist.get('tracks') or {}).get('total', 0)
            is_public = playlist.get('public', False)
            is_collaborative = playlist.get('collaborative', False)

            stats['total_tracks'] += track_count

            if track_count == 0:
                stats['empty_playlists'] += 1

            if is_public:
                stats['public'] += 1
            else:
                stats['private'] += 1

            if is_collaborative:
                stats['collaborative'] += 1

            stats['playlists'].append({
                'id': playlist['id'],
                'name': playlist.get('name', 'Без названия'),
                'tracks': track_count,
                'public': is_public,
                'collaborative': is_collaborative,
                'owner': playlist.get('owner', {}).get('display_name', ''),
                'url': playlist.get('external_urls', {}).get('spotify', '')
            })

        stats['playlists'].sort(key=lambda x: x['tracks'], reverse=True)
        return stats

    def get_cache_stats_detailed(self):
        """Детальная статистика кэша"""
        stats = {
            'total_playlists': 0,
            'total_tracks': 0,
            'api_calls': self.api_calls,
            'cache_size_mb': 0.0,
            'playlists': {}
        }

        if not os.path.exists(self.track_cache.cache_dir):
            return stats

        total_size = 0
        for fn in sorted(os.listdir(self.track_cache.cache_dir)):
            if not fn.endswith('.json'):
                continue
            path = os.path.join(self.track_cache.cache_dir, fn)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                entry_size = os.path.getsize(path)
            except Exception:
                continue

            pid = data.get('playlist_id', fn)
            tracks = data.get('tracks', [])
            stats['total_playlists'] += 1
            stats['total_tracks'] += len(tracks)
            total_size += entry_size

            stats['playlists'][pid] = {
                'name': data.get('playlist_name', 'Без названия'),
                'tracks': len(tracks),
                'remote_total': data.get('remote_total', len(tracks)),
                'cached_at': data.get('cached_at', 'неизвестно'),
                'last_checked_at': data.get('last_checked_at', 'неизвестно'),
                'is_valid': self.track_cache.is_entry_fresh(data),
                'snapshot_id': data.get('snapshot_id', ''),
                'cache_version': data.get('cache_version', self.cache_version),
                'updated_after_removal': data.get('updated_after_removal', False),
                'size_kb': entry_size / 1024
            }

        stats['cache_size_mb'] = total_size / (1024 * 1024)
        return stats

    # ========== МЕТОДЫ ДЛЯ РАБОТЫ С БД ==========

    def check_track_listened(self, track_info):
        """Проверяет, был ли прослушан трек по данным из БД"""
        track_name = track_info.get('name', '')
        artist = track_info['artists'][0] if track_info.get('artists') else ''

        if not track_name or not artist:
            return False, "Нет данных"

        try:
            cursor = self.db_connection.cursor()
            query = """
                SELECT artist, track, play_date
                FROM public.scrobbles
                WHERE track ILIKE %s AND artist ILIKE %s
                ORDER BY play_date DESC
                LIMIT 1
            """
            cursor.execute(query, [f"%{track_name}%", f"%{artist}%"])
            result = cursor.fetchone()
            cursor.close()

            if result:
                date_str = result[2].strftime('%d.%m.%Y') if result[2] else 'дата неизвестна'
                return True, f"✅ {date_str}"
            return False, "❌ не найден"
        except Exception:
            return False, "⚠️ ошибка БД"

    def get_all_listened_tracks(self, tracks):
        """Проверяет список треков и возвращает прослушанные"""
        listened = []
        not_listened = []
        details = {}

        for idx, track in enumerate(tracks):
            is_listened, reason = self.check_track_listened(track)
            details[idx] = (is_listened, reason)
            if is_listened:
                listened.append(idx)
            else:
                not_listened.append(idx)

        return {
            'listened': listened,
            'not_listened': not_listened,
            'details': details
        }

    def remove_tracks_from_playlist(self, playlist_url, tracks_to_remove_indices):
        """Удаляет указанные треки из плейлиста и обновляет кэш"""
        playlist_id = self._extract_playlist_id(playlist_url)
        tracks = self.get_playlist_tracks(playlist_url, force_refresh=False)
        if not tracks:
            return {'success': False, 'error': 'Не удалось получить треки'}

        sorted_indices = sorted(tracks_to_remove_indices, reverse=True)
        remaining_tracks = tracks.copy()
        removed_tracks = []

        for idx in sorted_indices:
            if 0 <= idx < len(remaining_tracks):
                removed_tracks.append(remaining_tracks.pop(idx))

        if not removed_tracks:
            return {'success': False, 'error': 'Нет треков для удаления'}

        uris_to_remove = [
            f"spotify:track:{track['track_id']}"
            for track in removed_tracks
            if track.get('track_id')
        ]
        if not uris_to_remove:
            return {'success': False, 'error': 'Нет валидных URI для удаления'}

        remove_count = len(uris_to_remove)
        total_count = len(tracks)
        remove_percentage = (remove_count / total_count) * 100 if total_count > 0 else 0

        if remove_percentage > 50:
            print(f"\n⚠️  Удаляется {remove_count} из {total_count} треков ({remove_percentage:.1f}%)")
            confirm = input("Вы уверены? (yes/no): ")
            if confirm.lower() != 'yes':
                return {'success': False, 'error': 'Отменено пользователем'}

        new_snapshot_id = ''
        chunk_size = 100
        removed_chunks = []

        for i in range(0, len(uris_to_remove), chunk_size):
            chunk = uris_to_remove[i:i + chunk_size]
            try:
                resp = self.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
                self.api_calls += 1
                if isinstance(resp, dict) and resp.get('snapshot_id'):
                    new_snapshot_id = resp['snapshot_id']
                removed_chunks.append(len(chunk))
                print(f"  ✅ Часть {i // chunk_size + 1}: удалено {len(chunk)} треков")
            except Exception as e:
                print(f"  ❌ Ошибка: {e}")
                return {
                    'success': False,
                    'rate_limited': self._is_rate_limit_error(e),
                    'error': str(e),
                    'removed_chunks': removed_chunks
                }

        self.update_cache_after_removal(playlist_id, remaining_tracks, snapshot_id=new_snapshot_id)

        return {
            'success': True,
            'removed_count': remove_count,
            'removed_chunks': removed_chunks,
            'remaining_count': len(remaining_tracks),
            'snapshot_id': new_snapshot_id,
        }

    def clean_playlist(self, playlist_url, dry_run=True):
        """Основной метод: проверяет все треки плейлиста и удаляет прослушанные"""
        print("\n🧹 ОЧИСТКА ПЛЕЙЛИСТА")
        print("─" * 40)

        playlist_id = self._extract_playlist_id(playlist_url)
        probe = self._fetch_remote_playlist_probe(playlist_id)
        if probe:
            print(f"📝 {probe.get('name') or 'Без названия'}")

        tracks = self.get_playlist_tracks(playlist_url, force_refresh=False, probe=probe)
        if not tracks:
            return {'success': False, 'error': 'Не удалось получить треки'}

        print(f"\n🔍 Проверка {len(tracks)} треков...")
        check_result = self.get_all_listened_tracks(tracks)
        listened_indices = check_result['listened']

        if not listened_indices:
            print("\n✅ Все треки новые! Ничего удалять не нужно.")
            return {
                'success': True,
                'message': 'Нет прослушанных треков',
                'listened_count': 0
            }

        print(f"\n📊 Найдено {len(listened_indices)} прослушанных треков:")
        print("─" * 40)

        for idx in listened_indices:
            track = tracks[idx]
            _, reason = check_result['details'][idx]
            artists_str = ', '.join(track['artists'])
            name_display = track['name'][:45] + '...' if len(track['name']) > 45 else track['name']
            print(f"  {idx:3}. {name_display:48} {artists_str[:30]:30} {reason}")

        if dry_run:
            print(f"\n✅ DRY RUN: будет удалено {len(listened_indices)} треков")
            return {
                'success': True,
                'dry_run': True,
                'removed_count': len(listened_indices)
            }

        print(f"\n⚠️  Будет удалено {len(listened_indices)} прослушанных треков")
        confirm = input("Удалить эти треки? (y/n): ")
        if confirm.lower() != 'y':
            print("❌ Операция отменена")
            return {'success': False, 'error': 'Отменено пользователем'}

        result = self.remove_tracks_from_playlist(playlist_url, listened_indices)
        if result.get('success'):
            print(f"\n✅ Удалено {result['removed_count']} треков")
            print(f"📊 В плейлисте осталось {result['remaining_count']} треков")
        else:
            print(f"\n❌ Ошибка: {result.get('error', 'Неизвестная ошибка')}")
        return result

    def get_playlist_info(self, playlist_url):
        """Получает информацию о плейлисте"""
        playlist_id = self._extract_playlist_id(playlist_url)
        try:
            playlist = self.sp.playlist(playlist_id)
            self.api_calls += 1
            items_block = playlist.get('items') or playlist.get('tracks') or {}
            return {
                'id': playlist_id,
                'name': playlist.get('name', 'Без названия'),
                'owner': playlist.get('owner', {}).get('display_name', 'Неизвестно'),
                'public': playlist.get('public', False),
                'total_tracks': items_block.get('total', 0),
                'snapshot_id': playlist.get('snapshot_id', ''),
            }
        except Exception:
            return None

    def get_playlist_tracks_by_id(self, playlist_id):
        """Получает треки плейлиста по ID"""
        return self.get_playlist_tracks(playlist_id, force_refresh=False)
