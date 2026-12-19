#!/usr/bin/env python3
"""
Единый кэш треков плейлистов (с snapshot_id, TTL и fallback на бэкапы)
+ система бэкапов.
"""
import os
import json
import glob
from datetime import datetime
from typing import List, Dict, Optional, Tuple


class PlaylistCache:
    def __init__(
        self,
        cache_dir: str = 'cache/playlists',
        backup_dir: str = 'cache/backups',
        ttl_seconds: Optional[int] = None,
        legacy_cache_file: str = 'cache/playlist_cache.json',
    ):
        self.cache_dir = cache_dir
        self.backup_dir = backup_dir
        self.legacy_cache_file = legacy_cache_file
        env_ttl = os.getenv('CACHE_TTL', '3600')
        self.ttl_seconds = int(ttl_seconds if ttl_seconds is not None else env_ttl)
        os.makedirs(cache_dir, exist_ok=True)
        os.makedirs(backup_dir, exist_ok=True)

    # ========== ОСНОВНОЙ КЭШ ==========

    def get_cache_path(self, playlist_id: str, playlist_name: str = '') -> str:
        safe_name = "".join(
            c for c in (playlist_name or '') if c.isalnum() or c in (' ', '-', '_')
        ).strip()
        safe_name = safe_name.replace(' ', '_')[:50]
        if safe_name:
            return os.path.join(self.cache_dir, f"{playlist_id}_{safe_name}.json")
        matches = sorted(glob.glob(os.path.join(self.cache_dir, f"{playlist_id}_*.json")))
        if matches:
            return matches[0]
        return os.path.join(self.cache_dir, f"{playlist_id}.json")

    def _find_existing_cache_file(self, playlist_id: str, playlist_name: str = '') -> Optional[str]:
        preferred = self.get_cache_path(playlist_id, playlist_name)
        if os.path.exists(preferred):
            return preferred
        matches = sorted(
            glob.glob(os.path.join(self.cache_dir, f"{playlist_id}*.json")),
            key=os.path.getmtime,
            reverse=True,
        )
        return matches[0] if matches else None

    def save_playlist_tracks(
        self,
        playlist_id: str,
        playlist_name: str,
        tracks: List[Dict],
        snapshot_id: str = '',
        updated_after_removal: bool = False,
    ) -> str:
        existing = self._find_existing_cache_file(playlist_id, playlist_name)
        prev_snapshot = ''
        if existing:
            try:
                with open(existing, 'r', encoding='utf-8') as f:
                    prev = json.load(f)
                prev_snapshot = prev.get('snapshot_id', '')
            except Exception:
                prev_snapshot = ''

        now_iso = datetime.now().isoformat()
        filepath = self.get_cache_path(playlist_id, playlist_name)
        data = {
            'playlist_id': playlist_id,
            'playlist_name': playlist_name or 'Без названия',
            'snapshot_id': snapshot_id or prev_snapshot,
            'cached_at': now_iso,
            'updated_at': now_iso,
            'total_tracks': len(tracks),
            'updated_after_removal': updated_after_removal,
            'tracks': tracks,
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        if existing and existing != filepath and os.path.exists(existing):
            try:
                os.remove(existing)
            except OSError:
                pass

        return filepath

    def load_playlist_entry(self, playlist_id: str, playlist_name: str = '') -> Optional[Dict]:
        filepath = self._find_existing_cache_file(playlist_id, playlist_name)
        if filepath and os.path.exists(filepath):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, dict) and 'tracks' in data:
                    data.setdefault('playlist_id', playlist_id)
                    data.setdefault('playlist_name', playlist_name or 'Без названия')
                    data.setdefault('snapshot_id', '')
                    return data
            except (json.JSONDecodeError, KeyError, OSError):
                pass

        # Мягкая миграция из legacy cache/playlist_cache.json
        if os.path.exists(self.legacy_cache_file):
            try:
                with open(self.legacy_cache_file, 'r', encoding='utf-8') as f:
                    legacy = json.load(f)
                entry = legacy.get(playlist_id)
                if isinstance(entry, dict) and 'tracks' in entry:
                    migrated = {
                        'playlist_id': playlist_id,
                        'playlist_name': entry.get('playlist_name', playlist_name or 'Без названия'),
                        'snapshot_id': entry.get('snapshot_id', ''),
                        'cached_at': entry.get('cached_at', datetime.now().isoformat()),
                        'updated_at': entry.get('cached_at', datetime.now().isoformat()),
                        'total_tracks': len(entry.get('tracks', [])),
                        'updated_after_removal': bool(entry.get('updated_after_removal', False)),
                        'tracks': entry.get('tracks', []),
                    }
                    self.save_playlist_tracks(
                        playlist_id,
                        migrated['playlist_name'],
                        migrated['tracks'],
                        snapshot_id=migrated['snapshot_id'],
                        updated_after_removal=migrated['updated_after_removal'],
                    )
                    return migrated
            except Exception:
                return None

        return None

    def load_playlist_tracks(self, playlist_id: str, playlist_name: str = '') -> Optional[List[Dict]]:
        entry = self.load_playlist_entry(playlist_id, playlist_name)
        return entry.get('tracks', []) if entry is not None else None

    def is_entry_fresh(self, entry: Optional[Dict], ttl_seconds: Optional[int] = None) -> bool:
        if not entry or 'cached_at' not in entry:
            return False
        ttl = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        try:
            cached_at = datetime.fromisoformat(entry['cached_at'])
            return (datetime.now() - cached_at).total_seconds() < ttl
        except (ValueError, TypeError):
            return False

    def evaluate_cache_status(
        self,
        playlist_id: str,
        current_snapshot_id: Optional[str] = None,
        playlist_name: str = '',
    ) -> Tuple[str, Optional[Dict]]:
        """
        Возвращает (status, entry):
          - 'fresh'          : TTL актуален и snapshot_id (если известен) совпадает
          - 'snapshot_match' : snapshot_id совпал, даже если TTL истёк
          - 'stale_snapshot' : snapshot_id изменился (ручное вмешательство)
          - 'stale_ttl'      : запись есть, но TTL истёк (snapshot_id не передан)
          - 'missing'        : кэша нет
        """
        entry = self.load_playlist_entry(playlist_id, playlist_name)
        if not entry:
            return 'missing', None

        cached_snap = entry.get('snapshot_id', '')
        fresh = self.is_entry_fresh(entry)

        if current_snapshot_id:
            if cached_snap and current_snapshot_id == cached_snap:
                return ('fresh' if fresh else 'snapshot_match'), entry
            return 'stale_snapshot', entry

        return ('fresh' if fresh else 'stale_ttl'), entry

    def remove_tracks_from_cache(
        self,
        playlist_id: str,
        track_ids_or_uris: List[str],
        new_snapshot_id: str = '',
        playlist_name: str = '',
    ) -> Optional[List[Dict]]:
        entry = self.load_playlist_entry(playlist_id, playlist_name)
        if not entry:
            return None
        target_ids = {
            t.replace('spotify:track:', '').strip()
            for t in track_ids_or_uris
            if t
        }
        remaining = [
            tr for tr in entry.get('tracks', [])
            if (tr.get('track_id') or '').strip() not in target_ids
        ]
        self.save_playlist_tracks(
            playlist_id,
            entry.get('playlist_name', playlist_name or 'Без названия'),
            remaining,
            snapshot_id=new_snapshot_id or entry.get('snapshot_id', ''),
            updated_after_removal=True,
        )
        return remaining

    def clear_cache(self, playlist_id: Optional[str] = None) -> int:
        removed = 0
        if playlist_id:
            for path in glob.glob(os.path.join(self.cache_dir, f"{playlist_id}*.json")):
                try:
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
        else:
            for path in glob.glob(os.path.join(self.cache_dir, "*.json")):
                try:
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
        return removed

    def get_fallback_tracks(self, playlist_id: str, playlist_name: str = '') -> Tuple[Optional[List[Dict]], str]:
        entry = self.load_playlist_entry(playlist_id, playlist_name)
        if entry and entry.get('tracks') is not None:
            return entry['tracks'], f"кэш ({entry.get('cached_at', 'неизвестно')[:19]})"
        backup_tracks = self.get_backup_tracks(playlist_id)
        if backup_tracks is not None:
            return backup_tracks, "последний бэкап"
        return None, ""

    # ========== БЭКАПЫ ==========

    def _get_backup_path(self, playlist_id: str, backup_time: str = None) -> Optional[str]:
        if backup_time:
            return os.path.join(self.backup_dir, f"{playlist_id}_{backup_time}.json")

        backups = self.list_backups()
        matching = [b for b in backups if b['playlist_id'] == playlist_id]
        if not matching:
            return None
        matching.sort(key=lambda x: x['backup_at'], reverse=True)
        return matching[0]['file_path']

    def create_backup(
        self,
        playlist_id: str,
        playlist_name: str,
        tracks: List[Dict],
        operation: str = 'unknown',
    ) -> str:
        backup_time = datetime.now().strftime('%Y%m%d_%H%M%S')
        filepath = os.path.join(self.backup_dir, f"{playlist_id}_{backup_time}.json")
        data = {
            'playlist_id': playlist_id,
            'playlist_name': playlist_name,
            'backup_at': datetime.now().isoformat(),
            'operation': operation,
            'status': 'pending',
            'total_tracks': len(tracks),
            'tracks': tracks,
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return filepath

    def confirm_backup(self, playlist_id: str, backup_time: str = None) -> bool:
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
                    'total_tracks': data.get('total_tracks', 0),
                })
            except Exception:
                continue
        return backups

    def get_backup_tracks(self, playlist_id: str, backup_time: str = None) -> Optional[List[Dict]]:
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
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
                return True
        except Exception as e:
            print(f"⚠️ Не удалось удалить бэкап: {e}")
        return False

    def cleanup_success_backups(self) -> int:
        count = 0
        for b in self.list_backups():
            if b['status'] == 'success' and self.delete_backup(b['file_path']):
                count += 1
        return count

    def count_pending_backups(self) -> int:
        return len([b for b in self.list_backups() if b['status'] == 'pending'])
