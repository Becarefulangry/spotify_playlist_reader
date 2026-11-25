#!/usr/bin/env python3
"""
Клиент Last.fm API для получения жанров артистов.

Использует whitelist-фильтрацию: сохраняются только настоящие музыкальные
жанры и региональные теги. Мусор типа 'chill', 'coffee', '3am', 'coding'
и 'female vocalists' отбрасывается автоматически.
"""
import os
import time
import requests
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()

# 📊 api_counter: дневной счётчик (graceful fallback, если модуль ещё не создан)
try:
    from utils.api_counter import increment as _api_increment
except ImportError:
    def _api_increment(source='lastfm'):
        pass


# ========== WHITELIST ЖАНРОВ ==========
# Основные жанры, поджанры, стили — всё, что реально описывает музыку.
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
    'afro-cuban jazz', 'jazz fusion', 'progressive jazz',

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
    'poetry', 'cinematic', 'lounge', 'bossa', 'bossa nova', 'salsa',
    'boogaloo', 'mod', 'torch song', 'cabaret', 'vaudeville',
    'sophisti-pop', 'soft rock', 'yacht rock', 'adult contemporary',
    'vaporwave', 'lo-fi', 'lofi', 'chillhop', 'boom bap',
}


# ========== WHITELIST РЕГИОНОВ ==========
# Региональные/национальные теги, которые тоже полезны.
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


class LastFMClient:
    """Обёртка над Last.fm API с rate limiter"""

    API_URL = 'https://ws.audioscrobbler.com/2.0/'

    # Не чаще 1 запроса в секунду — безопасно для Last.fm.
    REQUEST_INTERVAL = 1.0

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv('LASTFM_API_KEY')
        if not self.api_key:
            raise ValueError(
                "❌ Не задан LASTFM_API_KEY. "
                "Получите ключ на https://www.last.fm/api/account/create "
                "и добавьте в .env"
            )
        self._last_request_time = 0.0

    def _wait_rate_limit(self):
        """Пауза между запросами"""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.REQUEST_INTERVAL:
            time.sleep(self.REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.time()

    def _is_valid_tag(self, name: str) -> bool:
        """Проверяет, что тег — настоящий музыкальный жанр или регион."""
        name = name.strip().lower()
        if not name:
            return False
        if len(name) < 3 or len(name) > 40:
            return False
        return name in GENRE_WHITELIST or name in REGION_WHITELIST

    def get_artist_top_tags(self, artist: str, limit: int = 30) -> Optional[List[str]]:
        """
        Возвращает список жанровых тегов артиста.
        - Запрашивает у Last.fm до `limit` тегов.
        - Фильтрует через whitelist (музыкальные жанры + регионы).
        - Возвращает None при ошибке API.
        """
        self._wait_rate_limit()

        # 📊 api_counter: учёт дневного лимита (запрос будет отправлен)
        _api_increment('lastfm')

        params = {
            'method': 'artist.gettoptags',
            'artist': artist,
            'api_key': self.api_key,
            'format': 'json',
            'autocorrect': 1,
        }

        try:
            resp = requests.get(self.API_URL, params=params, timeout=10)

            if resp.status_code == 404:
                return []

            if resp.status_code != 200:
                print(f"⚠️ Last.fm HTTP {resp.status_code} для '{artist}'")
                return None

            data = resp.json()

            if 'error' in data:
                print(f"⚠️ Last.fm error для '{artist}': {data.get('message')}")
                return None

            tags_raw = data.get('toptags', {}).get('tag', [])
            if not tags_raw:
                return []

            result = []
            for tag in tags_raw:
                name = tag.get('name', '').strip().lower()
                if self._is_valid_tag(name):
                    result.append(name)
                    if len(result) >= limit:
                        break

            return result

        except requests.exceptions.Timeout:
            print(f"⚠️ Timeout при запросе '{artist}'")
            return None
        except requests.exceptions.RequestException as e:
            print(f"⚠️ Ошибка сети для '{artist}': {e}")
            return None
        except Exception as e:
            print(f"⚠️ Неизвестная ошибка для '{artist}': {e}")
            return None