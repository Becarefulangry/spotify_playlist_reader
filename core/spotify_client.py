import os
import json
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple, Any
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from dotenv import load_dotenv
import psycopg2
from psycopg2 import sql, extras
import re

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
        
        # Параметры подключения к БД
        self.db_host = os.getenv('DB_HOST', 'localhost')
        self.db_port = os.getenv('DB_PORT', 5432)
        self.db_name = os.getenv('DB_NAME', 'lastfm')
        self.db_user = os.getenv('DB_USER', 'artemrostokin')
        self.db_password = os.getenv('DB_PASSWORD', '')
        
        # Создаем папку для кэша
        os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
        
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
        
        # Загружаем кэш
        self.cache = self._load_cache()
        
        # Кэш для списка плейлистов
        self.playlists_cache_file = os.getenv('PLAYLISTS_CACHE_FILE', 'cache/playlists_cache.json')
        self.playlists_cache_ttl = int(os.getenv('PLAYLISTS_CACHE_TTL', 3600))  # 1 час
        self.playlists_cache = self._load_playlists_cache()
        
        # Проверяем токен
        self._check_token()
        
        # Подключаемся к БД
        self.db_connection = None
        self._connect_db()
        
        # Счетчик API запросов для мониторинга
        self.api_calls = 0
        
        # Текущий пользователь (кэшируем для фильтрации)
        self._current_user = None
        
        # Дополнительные настройки кэша
        self.cache_version = '1.0'
        self.max_cache_size = 100
    
    def _log(self, message, level="INFO"):
        """Вывод сообщения с уровнем"""
        if self.quiet and level != "ERROR" and level != "RESULT":
            return
        print(message)
    
    def _connect_db(self):
        """Подключается к PostgreSQL БД"""
        try:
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
            self._log(f"✅ {user['display_name']}")
            return True
        except spotipy.exceptions.SpotifyException as e:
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
        """Загружает кэш из файла"""
        try:
            with open(self.cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
    
    def _save_cache(self):
        """Сохраняет кэш в файл"""
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)
    
    def _is_cache_valid(self, playlist_id):
        """
        Проверяет, действителен ли кэш для плейлиста
        
        Кэш считается действительным если:
        1. Плейлист есть в кэше
        2. Время жизни кэша (TTL) не истекло
        """
        if playlist_id not in self.cache:
            return False
        
        # Проверяем наличие временной метки
        if 'cached_at' not in self.cache[playlist_id]:
            return False
        
        try:
            cache_time = datetime.fromisoformat(self.cache[playlist_id]['cached_at'])
            time_diff = datetime.now() - cache_time
            is_valid = time_diff.total_seconds() < self.cache_ttl
            
            if not is_valid:
                self._log(f"⏰ Кэш устарел ({(time_diff.total_seconds() / 60):.0f} мин > {self.cache_ttl/60:.0f} мин)")
            
            return is_valid
        except (ValueError, KeyError):
            return False
    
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
            artists = [artist.get('name', 'Неизвестный артист') for artist in track['artists'] if isinstance(artist, dict)]
        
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
    
    def _fetch_playlist_from_api(self, playlist_id):
        """
        Загружает плейлист из API Spotify
        
        Returns:
            list: Список треков или None в случае ошибки
        """
        self.api_calls += 1
        self._log(f"🌐 API #{self.api_calls}: {playlist_id}")
        
        try:
            playlist = self.sp.playlist(playlist_id)
            
            all_items = []
            
            try:
                results = self.sp.playlist_tracks(playlist_id, limit=100)
                self.api_calls += 1  # playlist_tracks тоже считается
                all_items.extend(results['items'])
                
                while results['next']:
                    results = self.sp.next(results)
                    self.api_calls += 1
                    all_items.extend(results['items'])
                    
            except Exception as e:
                self._log(f"⚠️ Ошибка playlist_tracks: {e}")
                try:
                    results = self.sp.playlist_items(playlist_id, limit=100)
                    self.api_calls += 1
                    all_items.extend(results['items'])
                    
                    while results['next']:
                        results = self.sp.next(results)
                        self.api_calls += 1
                        all_items.extend(results['items'])
                except Exception as e2:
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
            
            # Сохраняем в кэш с полной информацией
            self.cache[playlist_id] = {
                'tracks': formatted_tracks,
                'cached_at': datetime.now().isoformat(),
                'playlist_name': playlist.get('name', 'Без названия'),
                'total_tracks': len(formatted_tracks),
                'original_total': len(all_items),
                'api_calls': self.api_calls,
                'cache_version': self.cache_version,
                'snapshot_id': playlist.get('snapshot_id', '')
            }
            self._save_cache()
            
            self._log(f"📊 Получено {len(formatted_tracks)} треков (API вызовов: {self.api_calls})")
            return formatted_tracks
            
        except spotipy.exceptions.SpotifyException as e:
            self._log(f"❌ Spotify API ошибка: {e}", "ERROR")
            if e.http_status == 401:
                self._check_token()
                return self._fetch_playlist_from_api(playlist_id)
            return None
        except Exception as e:
            self._log(f"❌ Ошибка: {e}", "ERROR")
            return None
    
    def get_playlist_tracks(self, playlist_url, force_refresh=False):
        """
        Получает треклист плейлиста с использованием кэша
        
        Args:
            playlist_url (str): URL плейлиста Spotify
            force_refresh (bool): Принудительно обновить из API
            
        Returns:
            list: Список треков или None в случае ошибки
        """
        playlist_id = self._extract_playlist_id(playlist_url)
        
        # Проверяем кэш
        if not force_refresh and self._is_cache_valid(playlist_id):
            self._log(f"📦 Кэш: {playlist_id} ({len(self.cache[playlist_id]['tracks'])} треков)")
            return self.cache[playlist_id]['tracks']
        
        # Загружаем из API
        return self._fetch_playlist_from_api(playlist_id)
    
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
        """Очищает кэш"""
        if playlist_id:
            if playlist_id in self.cache:
                del self.cache[playlist_id]
                self._save_cache()
                self._log(f"🧹 Кэш очищен: {playlist_id}")
        else:
            self.cache = {}
            self._save_cache()
            self._log("🧹 Весь кэш очищен")
    
    def update_cache_after_removal(self, playlist_id, remaining_tracks):
        """
        Обновляет кэш после удаления треков
        
        Args:
            playlist_id (str): ID плейлиста
            remaining_tracks (list): Список оставшихся треков
        """
        if playlist_id in self.cache:
            # Сохраняем существующую информацию о плейлисте
            playlist_name = self.cache[playlist_id].get('playlist_name', 'Без названия')
            
            # Обновляем кэш с новым списком треков
            self.cache[playlist_id] = {
                'tracks': remaining_tracks,
                'cached_at': datetime.now().isoformat(),
                'playlist_name': playlist_name,
                'total_tracks': len(remaining_tracks),
                'original_total': len(remaining_tracks),
                'api_calls': self.api_calls,
                'updated_after_removal': True,
                'cache_version': self.cache_version
            }
            self._save_cache()
            self._log(f"📦 Кэш обновлен: {len(remaining_tracks)} треков")
        else:
            # Если плейлиста нет в кэше, создаем новый
            self.cache[playlist_id] = {
                'tracks': remaining_tracks,
                'cached_at': datetime.now().isoformat(),
                'playlist_name': 'Без названия',
                'total_tracks': len(remaining_tracks),
                'original_total': len(remaining_tracks),
                'api_calls': self.api_calls,
                'updated_after_removal': True,
                'cache_version': self.cache_version
            }
            self._save_cache()
    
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
        """Возвращает статистику по кэшу"""
        stats = {
            'total_playlists': len(self.cache),
            'total_tracks': 0,
            'api_calls': self.api_calls,
            'playlists': {}
        }
        
        for pid, data in self.cache.items():
            track_count = len(data.get('tracks', []))
            stats['total_tracks'] += track_count
            stats['playlists'][pid] = {
                'name': data.get('playlist_name', 'Без названия'),
                'tracks': track_count,
                'cached_at': data.get('cached_at', 'неизвестно'),
                'is_valid': self._is_cache_valid(pid)
            }
        
        return stats
    
    # ========== НОВЫЕ МЕТОДЫ ДЛЯ РАБОТЫ С ПЛЕЙЛИСТАМИ ==========
    
    def _load_playlists_cache(self):
        """Загружает кэш списка плейлистов"""
        try:
            with open(self.playlists_cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
    
    def _save_playlists_cache(self):
        """Сохраняет кэш списка плейлистов"""
        with open(self.playlists_cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.playlists_cache, f, ensure_ascii=False, indent=2)
    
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
        if self._current_user is None:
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
        owned = [p for p in playlists if p.get('owner', {}).get('id') == user_id]
        return owned
    
    def get_user_playlists(self, force_refresh=False, owned_only=True):
        """
        Получает все плейлисты пользователя с кэшированием
        
        Args:
            force_refresh (bool): Принудительно обновить из API
            owned_only (bool): Только плейлисты, созданные пользователем
            
        Returns:
            list: Список плейлистов
        """
        # Проверяем кэш
        if not force_refresh and self._is_playlists_cache_valid():
            self._log(f"📦 Кэш плейлистов: {len(self.playlists_cache.get('playlists', []))} плейлистов")
            playlists = self.playlists_cache.get('playlists', [])
            if owned_only:
                playlists = self._filter_owned_playlists(playlists)
            return playlists
        
        # Загружаем из API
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
            
            # Сохраняем ВСЕ плейлисты в кэш (без фильтрации)
            self.playlists_cache = {
                'playlists': playlists,
                'cached_at': datetime.now().isoformat(),
                'total': len(playlists)
            }
            self._save_playlists_cache()
            
            self._log(f"✅ Получено {len(playlists)} плейлистов")
            
            # Фильтруем если нужно
            if owned_only:
                playlists = self._filter_owned_playlists(playlists)
                self._log(f"📊 Из них созданных мной: {len(playlists)}")
            
            return playlists
            
        except Exception as e:
            self._log(f"❌ Ошибка: {e}", "ERROR")
            return []
    
    def _fetch_playlist_with_retry(self, playlist_id, max_retries=3):
        """
        Загружает плейлист с повторными попытками при ошибках
        
        Args:
            playlist_id (str): ID плейлиста
            max_retries (int): Максимальное количество попыток
            
        Returns:
            list: Список треков или None в случае ошибки
        """
        last_error = None
        
        for attempt in range(max_retries):
            try:
                # Пробуем загрузить через основной метод
                result = self._fetch_playlist_from_api(playlist_id)
                if result is not None:
                    return result
                
            except spotipy.exceptions.SpotifyException as e:
                last_error = e
                
                # Обработка Rate Limit (HTTP 429)
                if e.http_status == 429:
                    retry_after = 2 ** attempt  # Экспоненциальная задержка
                    self._log(f"⏳ Rate limit (попытка {attempt + 1}/{max_retries}), ждем {retry_after}с...")
                    time.sleep(retry_after)
                    continue
                
                # Обработка ошибки авторизации (HTTP 401)
                elif e.http_status == 401:
                    self._log(f"🔄 Ошибка авторизации, обновляем токен...")
                    self.refresh_token()
                    time.sleep(1)
                    continue
                
                # Другие ошибки
                else:
                    self._log(f"❌ Spotify API ошибка: {e}", "ERROR")
                    if attempt < max_retries - 1:
                        time.sleep(1)
                        continue
                    return None
                    
            except Exception as e:
                last_error = e
                self._log(f"❌ Неизвестная ошибка: {e}", "ERROR")
                if attempt < max_retries - 1:
                    time.sleep(1)
                    continue
                return None
        
        self._log(f"❌ Не удалось загрузить после {max_retries} попыток", "ERROR")
        return None
    
    def get_all_playlist_tracks(self, force_refresh=False, owned_only=True, 
                                skip_cache=False, show_progress=True):
        """
        Получает треки из всех плейлистов пользователя с прогресс-баром
        
        Args:
            force_refresh (bool): Принудительно обновить все плейлисты
            owned_only (bool): Только созданные пользователем плейлисты
            skip_cache (bool): Игнорировать кэш для отдельных плейлистов
            show_progress (bool): Показывать прогресс-бар
            
        Returns:
            dict: {playlist_id: {'info': {...}, 'tracks': [...]}}
        """
        # Получаем список плейлистов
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
            track_count = playlist.get('tracks', {}).get('total', 0)
            
            # Прогресс-бар
            if show_progress:
                progress = f"[{idx:3}/{total}]"
                if track_count > 0:
                    print(f"\r{progress} {playlist_name:50} ({track_count} треков)", end='', flush=True)
                else:
                    print(f"\r{progress} {playlist_name:50} (пустой)", end='', flush=True)
            
            try:
                # Загружаем треки с повторными попытками
                if skip_cache:
                    tracks = self._fetch_playlist_with_retry(playlist_id)
                else:
                    # Сначала пробуем кэш
                    tracks = self.get_playlist_tracks(playlist_id, force_refresh=force_refresh)
                    
                    # Если кэш пуст, загружаем с повторными попытками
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
            
            # Защита от бана - пауза между плейлистами
            if idx < total and track_count > 0:
                time.sleep(0.3)  # Небольшая задержка
        
        # Итоговый вывод
        if show_progress:
            print()  # Переход на новую строку
            self._log(f"\n✅ Загружено {len(result)}/{total} плейлистов")
            if failed:
                self._log(f"⚠️ Не удалось загрузить {failed} плейлистов", "WARNING")
        
        return result
    
    def get_playlists_stats(self, owned_only=True):
        """
        Получает детальную статистику по плейлистам
        
        Args:
            owned_only (bool): Только созданные пользователем
            
        Returns:
            dict: Статистика
        """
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
            track_count = playlist.get('tracks', {}).get('total', 0)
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
        
        # Сортируем по количеству треков
        stats['playlists'].sort(key=lambda x: x['tracks'], reverse=True)
        
        return stats
    
    def get_cache_stats_detailed(self):
        """
        Детальная статистика кэша
        """
        stats = {
            'total_playlists': len(self.cache),
            'total_tracks': 0,
            'api_calls': self.api_calls,
            'cache_size_mb': 0,
            'playlists': {}
        }
        
        total_size = 0
        
        for pid, data in self.cache.items():
            track_count = len(data.get('tracks', []))
            stats['total_tracks'] += track_count
            
            # Примерный размер в байтах
            entry_size = len(json.dumps(data))
            total_size += entry_size
            
            stats['playlists'][pid] = {
                'name': data.get('playlist_name', 'Без названия'),
                'tracks': track_count,
                'cached_at': data.get('cached_at', 'неизвестно'),
                'is_valid': self._is_cache_valid(pid),
                'snapshot_id': data.get('snapshot_id', ''),
                'cache_version': data.get('cache_version', ''),
                'updated_after_removal': data.get('updated_after_removal', False),
                'size_kb': entry_size / 1024
            }
        
        stats['cache_size_mb'] = total_size / (1024 * 1024)
        return stats

    # ========== МЕТОДЫ ДЛЯ РАБОТЫ С БД ==========
    
    def check_track_listened(self, track_info):
        """
        Проверяет, был ли прослушан трек по данным из БД
        
        Args:
            track_info (dict): Информация о треке из Spotify
            
        Returns:
            tuple: (bool, str) - (прослушан, детали)
        """
        track_name = track_info.get('name', '')
        artist = track_info['artists'][0] if track_info.get('artists') else ''
        
        if not track_name or not artist:
            return False, "Нет данных"
        
        try:
            cursor = self.db_connection.cursor()
            
            query = """
                SELECT artist, track, play_date 
                FROM public.scrobbles 
                WHERE 
                    track ILIKE %s 
                    AND artist ILIKE %s
                ORDER BY play_date DESC 
                LIMIT 1
            """
            
            cursor.execute(query, [f"%{track_name}%", f"%{artist}%"])
            result = cursor.fetchone()
            cursor.close()
            
            if result:
                date_str = result[2].strftime('%d.%m.%Y') if result[2] else 'дата неизвестна'
                return True, f"✅ {date_str}"
            else:
                return False, "❌ не найден"
                
        except Exception as e:
            return False, f"⚠️ ошибка БД"
    
    def get_all_listened_tracks(self, tracks):
        """
        Проверяет список треков и возвращает прослушанные
        
        Args:
            tracks (list): Список треков из плейлиста
            
        Returns:
            dict: {
                'listened': [индексы прослушанных треков],
                'not_listened': [индексы непрослушанных треков],
                'details': {индекс: (bool, причина)}
            }
        """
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
        """
        Удаляет указанные треки из плейлиста и обновляет кэш
        
        Args:
            playlist_url (str): URL плейлиста
            tracks_to_remove_indices (list): Индексы треков для удаления
            
        Returns:
            dict: Результат операции
        """
        playlist_id = self._extract_playlist_id(playlist_url)
        
        # Получаем текущий список треков (из кэша, без запроса к API)
        tracks = self.get_playlist_tracks(playlist_url, force_refresh=False)
        
        if not tracks:
            # Если кэш пуст, загружаем из API
            tracks = self.get_playlist_tracks(playlist_url, force_refresh=True)
            if not tracks:
                return {'success': False, 'error': 'Не удалось получить треки'}
        
        # Сортируем индексы для удаления в обратном порядке (с конца)
        # чтобы не сбивать нумерацию при удалении
        sorted_indices = sorted(tracks_to_remove_indices, reverse=True)
        
        # Создаем список оставшихся треков
        remaining_tracks = tracks.copy()
        removed_tracks = []
        
        for idx in sorted_indices:
            if 0 <= idx < len(remaining_tracks):
                removed_tracks.append(remaining_tracks.pop(idx))
        
        if not removed_tracks:
            return {'success': False, 'error': 'Нет треков для удаления'}
        
        # Получаем URI для удаления из Spotify API
        uris_to_remove = []
        for track in removed_tracks:
            if track.get('track_id'):
                uris_to_remove.append(f"spotify:track:{track['track_id']}")
        
        if not uris_to_remove:
            return {'success': False, 'error': 'Нет валидных URI для удаления'}
        
        remove_count = len(uris_to_remove)
        total_count = len(tracks)
        remove_percentage = (remove_count / total_count) * 100 if total_count > 0 else 0
        
        # ЗАЩИТА: Если удаляется больше 50% плейлиста
        if remove_percentage > 50:
            print(f"\n⚠️  Удаляется {remove_count} из {total_count} треков ({remove_percentage:.1f}%)")
            confirm = input("Вы уверены? (yes/no): ")
            if confirm.lower() != 'yes':
                return {'success': False, 'error': 'Отменено пользователем'}
        
        # РЕАЛЬНОЕ УДАЛЕНИЕ в Spotify
        try:
            chunk_size = 100
            removed_chunks = []
            
            for i in range(0, len(uris_to_remove), chunk_size):
                chunk = uris_to_remove[i:i+chunk_size]
                
                try:
                    self.sp.playlist_remove_all_occurrences_of_items(playlist_id, chunk)
                    removed_chunks.append(len(chunk))
                    print(f"  ✅ Часть {i//chunk_size + 1}: удалено {len(chunk)} треков")
                except Exception as e:
                    print(f"  ❌ Ошибка: {e}")
                    return {
                        'success': False,
                        'error': str(e),
                        'removed_chunks': removed_chunks
                    }
            
            # ОБНОВЛЯЕМ КЭШ с оставшимися треками (без API запроса!)
            self.update_cache_after_removal(playlist_id, remaining_tracks)
            
            return {
                'success': True,
                'removed_count': remove_count,
                'removed_chunks': removed_chunks,
                'remaining_count': len(remaining_tracks)
            }
            
        except Exception as e:
            print(f"❌ Ошибка: {e}")
            return {
                'success': False,
                'error': str(e),
                'removed_count': 0
            }
    
    def clean_playlist(self, playlist_url, dry_run=True):
        """
        Основной метод: проверяет все треки плейлиста и удаляет прослушанные
        
        Args:
            playlist_url (str): URL плейлиста
            dry_run (bool): Если True - только показывает что будет удалено
            
        Returns:
            dict: Результат операции
        """
        print("\n🧹 ОЧИСТКА ПЛЕЙЛИСТА")
        print("─" * 40)
        
        # Получаем информацию о плейлисте
        playlist_id = self._extract_playlist_id(playlist_url)
        try:
            playlist = self.sp.playlist(playlist_id)
            self.api_calls += 1
            print(f"📝 {playlist.get('name', 'Без названия')}")
            print(f"👤 {playlist.get('owner', {}).get('display_name', 'Неизвестно')}")
        except:
            pass
        
        # Получаем треки (из кэша если есть)
        tracks = self.get_playlist_tracks(playlist_url, force_refresh=False)
        
        if not tracks:
            print("⚠️ Кэш пуст или устарел, загружаем из API...")
            tracks = self.get_playlist_tracks(playlist_url, force_refresh=True)
        
        if not tracks:
            return {'success': False, 'error': 'Не удалось получить треки'}
        
        # Проверяем какие треки прослушаны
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
        
        # Показываем найденные прослушанные треки
        print(f"\n📊 Найдено {len(listened_indices)} прослушанных треков:")
        print("─" * 40)
        
        for idx in listened_indices:
            track = tracks[idx]
            is_listened, reason = check_result['details'][idx]
            artists_str = ', '.join(track['artists'])
            name_display = track['name'][:45] + '...' if len(track['name']) > 45 else track['name']
            print(f"  {idx:3}. {name_display:48} {artists_str[:30]:30} {reason}")
        
        if dry_run:
            print(f"\n✅ DRY RUN: будет удалено {len(listened_indices)} треков")
            print("   Для реального удаления запустите с флагом --delete")
            return {
                'success': True,
                'dry_run': True,
                'removed_count': len(listened_indices)
            }
        
        # РЕАЛЬНОЕ УДАЛЕНИЕ
        print(f"\n⚠️  Будет удалено {len(listened_indices)} прослушанных треков")
        confirm = input("Удалить эти треки? (y/n): ")
        
        if confirm.lower() != 'y':
            print("❌ Операция отменена")
            return {'success': False, 'error': 'Отменено пользователем'}
        
        # Выполняем удаление (с обновлением кэша)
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
            return {
                'id': playlist_id,
                'name': playlist.get('name', 'Без названия'),
                'owner': playlist.get('owner', {}).get('display_name', 'Неизвестно'),
                'public': playlist.get('public', False),
                'total_tracks': playlist.get('tracks', {}).get('total', 0),
            }
        except Exception as e:
            return None
    
    def get_playlist_tracks_by_id(self, playlist_id):
        """Получает треки плейлиста по ID"""
        return self.get_playlist_tracks(playlist_id, force_refresh=False)