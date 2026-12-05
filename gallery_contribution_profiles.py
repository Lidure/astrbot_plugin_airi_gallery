"""Read-only QQ public profile enrichment, with bounded requests and memory cache."""
from __future__ import annotations

import asyncio
import io
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass

import aiohttp

_MAX_AVATAR_BYTES = 256 * 1024
_AVATAR_URL = "https://q1.qlogo.cn/g"


@dataclass(frozen=True)
class ContributionProfile:
    nickname: str = ""
    avatar: bytes | None = None  # normalized 160px JPEG; no raw remote metadata


def clean_nickname(value) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = "".join(" " if ch.isspace() else ch for ch in value
                      if ch.isspace() or not unicodedata.category(ch).startswith("C"))
    return " ".join(cleaned.split())[:40]


def normalize_avatar(raw: bytes) -> bytes | None:
    if not raw or len(raw) > _MAX_AVATAR_BYTES:
        return None
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(raw)) as original:
            if min(original.size) < 8 or max(original.size) > 2048:
                return None
            avatar = ImageOps.fit(original.convert("RGB"), (160, 160), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        avatar.save(out, "JPEG", quality=88)
        return out.getvalue()
    except Exception:
        return None


def _event_value(event, name):
    try:
        return str(getattr(event, name)() or "")
    except Exception:
        return ""


class QQContributionProfileCache:
    """Only the top ten numeric QQ accounts; no third-party nickname service.

    Successful results last six hours; partial or failed fetches retry later.
    An asyncio lock coalesces concurrent cold queries. No profile data is written
    to the contribution file or to disk.
    """

    def __init__(self):
        self._lock = asyncio.Lock()
        self._cache = OrderedDict()
        self._max_entries = 256

    def _get(self, key):
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            self._cache.move_to_end(key)
            return cached[1]
        self._cache.pop(key, None)
        return None

    def _put(self, key, profile):
        ttl = 21600 if profile.nickname and profile.avatar else 180 if profile.nickname or profile.avatar else 30
        self._cache[key] = (time.monotonic() + ttl, profile)
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)

    async def _fetch_nickname(self, event, uid, self_id):
        bot = getattr(event, "bot", None)
        caller = getattr(bot, "call_action", None)
        if not callable(caller):
            return ""
        try:
            routing = {"self_id": self_id} if self_id else {}
            result = await asyncio.wait_for(
                caller(action="get_stranger_info", user_id=int(uid), no_cache=False, **routing),
                timeout=1.8,
            )
            if isinstance(result, dict):
                data = result.get("data")
                if isinstance(data, dict):
                    result = data
                return clean_nickname(result.get("nickname") or result.get("nick"))
        except Exception:
            pass
        return ""

    async def _fetch_avatar(self, session, uid):
        # Numeric QQ IDs only, fixed Tencent endpoint, no supplied URLs or redirects.
        async with session.get(
            _AVATAR_URL, params={"b": "qq", "nk": uid, "s": "100"},
            allow_redirects=False,
        ) as response:
            if response.status != 200:
                return None
            if not response.headers.get("Content-Type", "").lower().startswith("image/"):
                return None
            raw = bytearray()
            async for chunk in response.content.iter_chunked(16384):
                raw.extend(chunk)
                if len(raw) > _MAX_AVATAR_BYTES:
                    return None
        return await asyncio.to_thread(normalize_avatar, bytes(raw))

    async def resolve(self, event, user_ids) -> dict[str, ContributionProfile]:
        if _event_value(event, "get_platform_name").lower() != "aiocqhttp":
            return {}
        # Reject synthetic, malformed and opaque official API identifiers.
        ids = list(dict.fromkeys(uid for uid in user_ids if isinstance(uid, str)
                                and uid.isascii() and uid.isdecimal() and 5 <= len(uid) <= 13))[:10]
        if not ids:
            return {}
        self_id = _event_value(event, "get_self_id")
        scope = self_id or str(id(getattr(event, "bot", event)))

        def snapshot():
            return {uid: profile for uid in ids if (profile := self._get((scope, uid))) is not None}

        found = snapshot()
        if len(found) == len(ids):
            return found
        try:
            await asyncio.wait_for(self._lock.acquire(), timeout=3.0)
        except asyncio.TimeoutError:
            return snapshot()
        try:
            found = snapshot()
            missing = [uid for uid in ids if uid not in found]
            if not missing:
                return found
            timeout = aiohttp.ClientTimeout(total=2.2, connect=1.0)
            connector = aiohttp.TCPConnector(limit=10)
            async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
                async def fetch(uid):
                    nickname, avatar = await asyncio.gather(
                        self._fetch_nickname(event, uid, self_id),
                        asyncio.wait_for(self._fetch_avatar(session, uid), timeout=2.4),
                        return_exceptions=True,
                    )
                    profile = ContributionProfile(
                        nickname if isinstance(nickname, str) else "",
                        avatar if isinstance(avatar, bytes) else None,
                    )
                    self._put((scope, uid), profile)
                    return uid, profile
                found.update(await asyncio.gather(*(fetch(uid) for uid in missing)))
            return found
        except Exception:
            return snapshot()
        finally:
            self._lock.release()
