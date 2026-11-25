#!/usr/bin/env python3
"""
Работа с кэшем треков плейлистов + система бэкапов
"""
import os
import json
import shutil
from datetime import datetime
from typing import List, Dict, Optional


class PlaylistCache:
    def __init__(self, cache_dir='cache/playlists', backup_dir='cache/backups'):
        self.cache_dir = cache_dir
        self.backup_dir = backup_dir
        os.makedirs(cache_dir, exist_ok=True)
        os.makedirs(backup_dir, exist_ok=True)
    
    # ========== ОСНОВНОЙ КЭШ ==========
    
    def get_cache_path(self, playlist_id: str, playlist_name: str) -> str:
        safe_name = "".join(c for c in playlist_name if c.isalnum() or c in (' ', '-', '_')).strip()
        safe_name = safe_name.replace(' ', '_')[:50]
        return f"{self.cache_dir}/{playlist_id}_{safe_name}.json"
    
    def save_playlist_tracks(self, playlist_id: str, playlist_name: str, tracks: List[Dict]) -> str:
        filepath = self.get_cache_path(playlist_id, playlist_name)
        data = {
            'playlist_id': playlist_id,
            'playlist_name': playlist_name,
            'exported_at': datetime.now().isoformat(),
            'total_tracks': len(tracks),
            'tracks': tracks
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return filepath
    
    def load_playlist_tracks(self, playlist_id: str, playlist_name: str) -> Optional[List[Dict]]:
        filepath = self.get_cache_path(playlist_id, playlist_name)
        if not os.path.exists(filepath):
            return None
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get('tracks', [])
        except (json.JSONDecodeError, KeyError):
            return None
    
    # ========== БЭКАПЫ ==========
    
    def _get_backup_path(self, playlist_id: str, backup_time: str = None) -> str:
        """Возвращает путь к файлу бэкапа. Если backup_time=None — берёт самый свежий."""
        if backup_time:
            return os.path.join(self.backup_dir, f"{playlist_id}_{backup_time}.json")
        
        # Ищем самый свежий бэкап для этого плейлиста
        backups = self.list_backups()
        matching = [b for b in backups if b['playlist_id'] == playlist_id]
        if not matching:
            return None
        # Сортируем по времени бэкапа (свежие сверху)
        matching.sort(key=lambda x: x['backup_at'], reverse=True)
        return matching[0]['file_path']
    
    def create_backup(self, playlist_id: str, playlist_name: str, tracks: List[Dict],
                     operation: str = 'unknown') -> str:
        """
        Создаёт полный бэкап плейлиста.
        Статус: 'pending' — операция ещё не завершена успешно.
        """
        backup_time = datetime.now().strftime('%Y%m%d_%H%M%S')
        filepath = os.path.join(self.backup_dir, f"{playlist_id}_{backup_time}.json")
        
        data = {
            'playlist_id': playlist_id,
            'playlist_name': playlist_name,
            'backup_at': datetime.now().isoformat(),
            'operation': operation,
            'status': 'pending',  # 'pending' | 'success'
            'total_tracks': len(tracks),
            'tracks': tracks
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        return filepath
    
    def confirm_backup(self, playlist_id: str, backup_time: str = None) -> bool:
        """
        Помечает бэкап как 'success' — операция завершилась успешно,
        бэкап можно удалить при выходе.
        """
        filepath = self._get_backup_path(playlist_id, backup_time)
        if not filepath or not os.path.exists(filepath):
            return False
        
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            data['status'] = 'success'
            data['confirmed_at'] = datetime.now().isoformat()
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"⚠️ Не удалось подтвердить бэкап: {e}")
            return False
    
    def list_backups(self) -> List[Dict]:
        """Возвращает список всех бэкапов с метаданными"""
        backups = []
        if not os.path.exists(self.backup_dir):
            return backups
        
        for filename in os.listdir(self.backup_dir):
            if not filename.endswith('.json'):
                continue
            filepath = os.path.join(self.backup_dir, filename)
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                backups.append({
                    'file_path': filepath,
                    'filename': filename,
                    'playlist_id': data.get('playlist_id', ''),
                    'playlist_name': data.get('playlist_name', 'Без названия'),
                    'backup_at': data.get('backup_at', ''),
                    'operation': data.get('operation', ''),
                    'status': data.get('status', 'pending'),
                    'total_tracks': data.get('total_tracks', 0)
                })
            except Exception:
                continue
        
        return backups
    
    def get_backup_tracks(self, playlist_id: str, backup_time: str = None) -> Optional[List[Dict]]:
        """Загружает треки из бэкапа"""
        filepath = self._get_backup_path(playlist_id, backup_time)
        if not filepath or not os.path.exists(filepath):
            return None
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data.get('tracks', [])
        except Exception:
            return None
    
    def delete_backup(self, filepath: str) -> bool:
        """Удаляет конкретный бэкап по пути"""
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
                return True
        except Exception as e:
            print(f"⚠️ Не удалось удалить бэкап: {e}")
        return False
    
    def cleanup_success_backups(self) -> int:
        """
        Удаляет все бэкапы со статусом 'success'.
        Возвращает количество удалённых.
        """
        count = 0
        for b in self.list_backups():
            if b['status'] == 'success':
                if self.delete_backup(b['file_path']):
                    count += 1
        return count
    
    def count_pending_backups(self) -> int:
        """Сколько бэкапов со статусом 'pending'"""
        return len([b for b in self.list_backups() if b['status'] == 'pending'])