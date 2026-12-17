#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Клиент получения жанров артистов (MusicBrainz + опциональный fallback на Discogs).

Сохраняет whitelist-фильтрацию по GENRE_WHITELIST и REGION_WHITELIST:
отбираются только музыкальные жанры и полезные региональные теги.
"""
import os
import time
from typing import Dict, List, Optional
import requests
from dotenv import load_dotenv

load_dotenv()

try:
    from utils.api_counter import increment as _api_increment
except ImportError:
    def _api_increment(source='lastfm'):
        pass


GENRE_WHITELIST = {
    # ---------- Основные жанры ----------
    'jazz', 'rock', 'pop', 'hip-hop', 'hip hop', 'rap', 'electronic',
    'folk', 'indie', 'metal', 'classical', 'blues', 'soul', 'funk',
    'reggae', 'country', 'punk', 'ambient', 'experimental', 'alternative',
    'r&b', 'rnb', 'disco', 'house', 'techno', 'trip-hop', 'downtempo',
    'bossa nova', 'samba', 'afrobeat', 'latin', 'k-pop', 'j-pop',
    'soundtrack', 'chanson', 'chanson francaise', 'easy listening',
    'new age', 'world', 'opera', 'ska', 'swing', 'bebop',

    # ---------- Jazz-поджанры ----------
    'free jazz', 'nu jazz', 'nu-jazz', 'modern jazz', 'jazz fusion',
    'jazz-funk', 'jazz-fusion', 'jazz rock', 'jazz-rock', 'jazz guitar',
    'jazz piano', 'jazz bass', 'jazz vocal', 'jazz vocals', 'jazz rap',
    'jazz hop', 'jazzhop', 'lo-fi jazzhop', 'jazz latino',
    'smooth jazz', 'vocal jazz', 'contemporary jazz', 'avant-garde jazz',
    'avant jazz', 'avant-jazz', 'acid jazz', 'latin jazz', 'ethio-jazz',
    'ethio jazz', 'spiritual jazz', 'dark jazz', 'cool jazz',
    'straight-ahead jazz', 'world jazz', 'female jazz', 'synth jazz',
    'afro-cuban jazz', 'progressive jazz',

    # ---------- Rock / Metal ----------
    'classic rock', 'hard rock', 'prog rock', 'progressive rock',
    'indie rock', 'indie pop', 'indie folk', 'alt-country', 'post-rock',
    'psychedelic rock', 'stoner rock', 'surf rock', 'garage rock',
    'noise rock', 'art rock', 'art punk', 'post-punk', 'coldwave',
    'new wave', 'shoegaze', 'slowcore', 'dream pop', 'bedroom pop',
    'black metal', 'doom metal', 'post-metal', 'stoner metal',
    'stoner', 'doomgaze', 'speed metal', 'thrash metal', 'metalcore',
    'punk rock', 'pop punk', 'dance-punk', 'garage punk', 'soft rock',
    'pop rock', 'blues rock', 'psychedelic',

    # ---------- Электроника ----------
    'idm', 'drum and bass', 'dnb', 'drum n bass', 'drumnbass', 'jungle',
    'liquid funk', 'drumfunk', 'neurofunk', 'microfunk', 'dubstep',
    'breakbeat', 'synthpop', 'synth', 'synth-pop', 'acid house',
    'deep house', 'outsider house', 'tropical house', 'trance',
    'atmospheric', 'atmospheric drum and bass', 'soulful drum and bass',
    'chiptune', '8-bit', 'drone', 'hauntology', 'space age pop',

    # ---------- Soul / R&B / Funk ----------
    'neo soul', 'indie soul', 'alt-r&b', 'alternative rnb',
    'contemporary r&b', 'quiet storm', 'boogie',

    # ---------- Hip-hop ----------
    'underground hip-hop', 'instrumental hip-hop', 'jazz rap',
    'gangsta rap', 'trap', 'phonk', 'grime', 'ukg', 'drill',

    # ---------- Folk / Country / Americana ----------
    'folk pop', 'indie folk', 'folk rock', 'americana', 'newgrass',
    'alt-country', 'country', 'bluegrass', 'singer-songwriter',
    'experimental folk', 'avant-folk', 'psychedelic folk',

    # ---------- Latin / African / World ----------
    'mpb', 'zamrock', 'cumbia', 'bolero', 'flamenco', 'rumba gitana',
    'spaghetti western', 'afro-cuban', 'afrobeat', 'ethio-jazz',
    'reggae', 'dub', 'dancehall',

    # ---------- Классика и саундтреки ----------
    'contemporary classical', 'romantic', 'baroque', 'chamber music',
    'modern classical', 'minimal', 'minimalism',
    'soundtrack', 'score', 'original soundtrack',

    # ---------- Прочее ----------
    'post-metal', 'post-rock', 'post-punk', 'touhou', 'spiritual',
    'improvisation', 'free improvisation', 'spoken word', 'poetry',
    'cinematic', 'lounge', 'bossa', 'bossa nova', 'salsa',
    'boogaloo', 'mod', 'torch song', 'cabaret', 'vaudeville',
    'sophisti-pop', 'soft rock', 'yacht rock', 'adult contemporary',
    'vaporwave', 'lo-fi', 'lofi', 'chillhop', 'boom bap',
}


REGION_WHITELIST = {
    'polish', 'poland',
    'brazil', 'brazilian',
    'bogota', 'colombia',
    'japanese', 'japan',
    'icelandic', 'iceland',
    'albanian', 'albania',
    'israeli', 'israel',
    'benin', 'zambia',
    'cuba', 'cuban',
    'swiss', 'switzerland', 'belgium', 'london',
    'italiana', 'italy',
    'france', 'french',
    'estonian', 'russia', 'russian',
    'australia', 'australian',
    'chinese', 'lebanese', 'scandinavian', 'nashville',
    'detroit', 'new york', 'brooklyn', 'bristol', 'amsterdam',
    'germany', 'german', 'portuguese',
    'indigenous', 'british', 'american', 'canadian',
    'united states', 'uk',
}


class GenresClient:
    """Клиент жанров: MusicBrainz (основной) + Discogs (опциональный fallback)."""

    MB_SEARCH_URL = 'https://musicbrainz.org/ws/2/artist/'
    MB_LOOKUP_URL = 'https://musicbrainz.org/ws/2/artist/{mbid}'
    DISCOGS_SEARCH_URL = 'https://api.discogs.com/database/search'

    # Чуть бережнее 1 req/sec, чтобы снизить 503 от MusicBrainz
    REQUEST_INTERVAL = 1.3
    MAX_RETRIES = 3

    def __init__(
        self,
        user_agent: Optional[str] = None,
        discogs_token: Optional[str] = None,
        discogs_key: Optional[str] = None,
        discogs_secret: Optional[str] = None,
        discogs_user_agent: Optional[str] = None,
    ):
        self.user_agent = (
            user_agent
            or os.getenv('MUSICBRAINZ_USER_AGENT')
            or 'SpotifyPlaylistReader/1.0 (https://github.com/Becarefulangry/spotify_playlist_reader)'
        )
        self.discogs_user_agent = (
            discogs_user_agent
            or os.getenv('DISCOGS_USER_AGENT')
            or self.user_agent
        )
        self.discogs_token = discogs_token or os.getenv('DISCOGS_TOKEN')
        self.discogs_key = discogs_key or os.getenv('DISCOGS_KEY')
        self.discogs_secret = discogs_secret or os.getenv('DISCOGS_SECRET')
        self._last_request_time = 0.0
        self._session = requests.Session()

    def _wait_rate_limit(self):
        elapsed = time.time() - self._last_request_time
        if elapsed < self.REQUEST_INTERVAL:
            time.sleep(self.REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.time()

    def _is_valid_tag(self, name: str) -> bool:
        tag = (name or '').strip().lower()
        if not tag or len(tag) < 3 or len(tag) > 40:
            return False
        return tag in GENRE_WHITELIST or tag in REGION_WHITELIST

    def _filter_tags(self, raw_names: List[str], limit: int) -> List[str]:
        result: List[str] = []
        seen = set()
        for raw in raw_names:
            tag = (raw or '').strip().lower()
            if not tag or tag in seen:
                continue
            if self._is_valid_tag(tag):
                seen.add(tag)
                result.append(tag)
                if len(result) >= limit:
                    break
        return result

    def _mb_get_json(self, url: str, params: Dict) -> Optional[Dict]:
        headers = {
            'User-Agent': self.user_agent,
            'Accept': 'application/json',
            'Connection': 'close',
        }

        for attempt in range(1, self.MAX_RETRIES + 1):
            self._wait_rate_limit()
            _api_increment('lastfm')
            try:
                resp = self._session.get(url, params=params, headers=headers, timeout=15)
                if resp.status_code == 404:
                    return {}
                if resp.status_code in (429, 500, 502, 503, 504):
                    if attempt < self.MAX_RETRIES:
                        time.sleep(1.5 * attempt)
                        continue
                    print(f"⚠️ MusicBrainz HTTP {resp.status_code} ({url})")
                    return None
                if resp.status_code != 200:
                    print(f"⚠️ MusicBrainz HTTP {resp.status_code} ({url})")
                    return None
                return resp.json()
            except requests.exceptions.RequestException as e:
                if attempt < self.MAX_RETRIES:
                    time.sleep(1.5 * attempt)
                    continue
                print(f"⚠️ Ошибка сети MusicBrainz ({url}): {e}")
                return None
            except Exception as e:
                print(f"⚠️ Ошибка парсинга MusicBrainz ({url}): {e}")
                return None

        return None

    def _fetch_from_musicbrainz(self, artist: str, limit: int) -> Optional[List[str]]:
        search_data = self._mb_get_json(
            self.MB_SEARCH_URL,
            params={'query': f'artist:"{artist}"', 'fmt': 'json', 'limit': 3},
        )
        if search_data is None:
            return None

        artists = search_data.get('artists') or []
        if not artists:
            search_data = self._mb_get_json(
                self.MB_SEARCH_URL,
                params={'query': artist, 'fmt': 'json', 'limit': 3},
            )
            if search_data is None:
                return None
            artists = search_data.get('artists') or []

        if not artists:
            return []

        best = artists[0]
        mbid = best.get('id')
        candidates: List[str] = []

        for g in best.get('genres') or []:
            if isinstance(g, dict) and g.get('name'):
                candidates.append(g['name'])
        for t in best.get('tags') or []:
            if isinstance(t, dict) and t.get('name'):
                candidates.append(t['name'])

        if not candidates and mbid:
            lookup_data = self._mb_get_json(
                self.MB_LOOKUP_URL.format(mbid=mbid),
                params={'inc': 'genres+tags', 'fmt': 'json'},
            )
            if lookup_data:
                for g in lookup_data.get('genres') or []:
                    if isinstance(g, dict) and g.get('name'):
                        candidates.append(g['name'])
                for t in lookup_data.get('tags') or []:
                    if isinstance(t, dict) and t.get('name'):
                        candidates.append(t['name'])

        return self._filter_tags(candidates, limit)

    def _has_discogs_credentials(self) -> bool:
        return bool(self.discogs_token or (self.discogs_key and self.discogs_secret))

    def _fetch_from_discogs(self, artist: str, limit: int) -> List[str]:
        if not self._has_discogs_credentials():
            return []

        self._wait_rate_limit()
        _api_increment('lastfm')

        headers = {
            'User-Agent': self.discogs_user_agent,
            'Accept': 'application/json',
        }
        params: Dict = {
            'q': artist,
            'type': 'release',
            'per_page': 5,
        }
        if self.discogs_token:
            headers['Authorization'] = f'Discogs token={self.discogs_token}'
        else:
            params['key'] = self.discogs_key
            params['secret'] = self.discogs_secret

        try:
            resp = self._session.get(
                self.DISCOGS_SEARCH_URL,
                params=params,
                headers=headers,
                timeout=15,
            )
            if resp.status_code != 200:
                print(f"⚠️ Discogs HTTP {resp.status_code} для '{artist}'")
                return []

            data = resp.json()
            candidates: List[str] = []
            for item in (data or {}).get('results') or []:
                if not isinstance(item, dict):
                    continue
                for g in item.get('genre') or []:
                    candidates.append(str(g))
                for s in item.get('style') or []:
                    candidates.append(str(s))

            return self._filter_tags(candidates, limit)
        except Exception as e:
            print(f"⚠️ Ошибка Discogs для '{artist}': {e}")
            return []

    def get_artist_top_tags(self, artist: str, limit: int = 30) -> Optional[List[str]]:
        if not (artist or '').strip():
            return []

        mb_tags = self._fetch_from_musicbrainz(artist.strip(), limit)
        if mb_tags is None:
            return None
        if mb_tags:
            return mb_tags

        if self._has_discogs_credentials():
            return self._fetch_from_discogs(artist.strip(), limit)

        return []