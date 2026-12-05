"""Bounded, cached read-only QQ profile enrichment for the contribution poster."""
import asyncio
import io
from types import SimpleNamespace

import pytest
from PIL import Image

from gallery_contribution_profiles import (
    ContributionProfile, QQContributionProfileCache, clean_nickname, normalize_avatar
)


class Bot:
    def __init__(self):
        self.calls = []
    async def call_action(self, **kwargs):
        self.calls.append(kwargs)
        return {"nickname": "  桃井爱莉\n\x00❤  ", "card": "不使用群名片"}


def event(bot, platform="aiocqhttp", self_id="12345"):
    return SimpleNamespace(bot=bot, get_platform_name=lambda: platform, get_self_id=lambda: self_id)


def png():
    out = io.BytesIO()
    Image.new("RGB", (240, 200), "pink").save(out, "PNG")
    return out.getvalue()


def test_avatar_normalization_and_limits():
    data = normalize_avatar(png())
    with Image.open(io.BytesIO(data)) as im:
        assert im.size == (160, 160) and im.format == "JPEG"
    assert normalize_avatar(b"not an image") is None
    assert normalize_avatar(b"x" * (256 * 1024 + 1)) is None


def test_nickname_scrubbing():
    assert clean_nickname("  a\n\x00b\u202e   c  ") == "a b c"
    assert len(clean_nickname("长" * 80)) == 40
    assert clean_nickname(None) == ""


def test_profiles_fetch_public_nickname_and_reuse_cache(monkeypatch):
    async def run():
        cache = QQContributionProfileCache()
        bot = Bot()
        calls = []
        async def avatar(session, uid):
            calls.append(uid)
            return b"jpeg"
        monkeypatch.setattr(cache, "_fetch_avatar", avatar)
        ids = ["12345678", "87654321", "12345678", "opaque_secret"]
        a = await cache.resolve(event(bot), ids)
        b = await cache.resolve(event(bot), ids)
        assert a == b and set(a) == {"12345678", "87654321"}
        assert all(p.nickname == "桃井爱莉 ❤" and p.avatar == b"jpeg" for p in a.values())
        assert len(bot.calls) == 2 and len(calls) == 2
        assert all(c["action"] == "get_stranger_info" and c["self_id"] == "12345"
                   and c["no_cache"] is False for c in bot.calls)
    asyncio.run(run())


def test_no_opaque_or_non_qq_fetch(monkeypatch):
    async def run():
        cache = QQContributionProfileCache()
        bot = Bot()
        async def fail(*args):
            raise AssertionError("no avatar request expected")
        monkeypatch.setattr(cache, "_fetch_avatar", fail)
        assert await cache.resolve(event(bot, "qq_official"), ["12345678"]) == {}
        assert await cache.resolve(event(bot), ["opaque", "1", "99999999999999999999999"]) == {}
        assert bot.calls == []
    asyncio.run(run())


def test_timeout_or_error_keeps_partial_profile_and_negative_cache(monkeypatch):
    async def run():
        cache = QQContributionProfileCache()
        bot = Bot()
        calls = []
        async def avatar(*args):
            calls.append(1)
            raise TimeoutError()
        monkeypatch.setattr(cache, "_fetch_avatar", avatar)
        profiles = await cache.resolve(event(bot), ["12345678"])
        assert profiles["12345678"] == ContributionProfile("桃井爱莉 ❤", None)
        assert await cache.resolve(event(bot), ["12345678"]) == profiles
        assert len(calls) == 1
        assert len(bot.calls) == 1
    asyncio.run(run())


def test_concurrent_queries_coalesce_and_scope_per_bot(monkeypatch):
    async def run():
        cache = QQContributionProfileCache()
        bot = Bot()
        calls = []
        async def avatar(session, uid):
            calls.append(uid)
            await asyncio.sleep(0.03)
            return b"jpeg"
        monkeypatch.setattr(cache, "_fetch_avatar", avatar)
        a,b = await asyncio.gather(cache.resolve(event(bot), ["12345678"]),
                                   cache.resolve(event(bot), ["12345678"]))
        assert a==b and len(calls)==1
        await cache.resolve(event(bot,self_id="67890"), ["12345678"])
        assert len(bot.calls)==2
    asyncio.run(run())
