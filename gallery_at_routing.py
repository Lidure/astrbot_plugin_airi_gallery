from __future__ import annotations

import random
import re
import time
from collections import OrderedDict

_NUM = r"(?:[0-9]{1,4}|[一二两三四五六七八九十]{1,3}|几|好几|一些|点)"
_UNIT = r"(?:张|个|幅)"
_VERB = r"(?:给我来|给我发|给我看看|给我看|来|发|给我|整|看看|看|查看)"
_SUFFIX = r"(?:的?(?:图片|表情包|表情|图))?"
_CN = dict(zip("一二三四五六七八九", range(1, 10)))
_CN["两"] = 2


def parse_count(value, default):
    if not value:
        return 1
    if value in {"几", "好几", "一些", "点"}:
        return default
    if value.isascii() and value.isdigit():
        return int(value)
    if value in _CN:
        return _CN[value]
    if value == "十":
        return 10
    if value.count("十") == 1:
        a, b = value.split("十")
        if (not a or a in _CN) and (not b or b in _CN):
            return _CN.get(a, 1) * 10 + _CN.get(b, 0)
    return None


def direct_at_text(event, at_type, plain_type):
    """Only a real leading self mention followed by plain text; no quotes/media."""
    try:
        parts = event.get_messages()
        self_id = str(event.get_self_id() or "")
    except (AttributeError, TypeError):
        return None
    if not self_id:
        return None
    found = False
    chunks = []
    for part in parts:
        if not found:
            if isinstance(part, plain_type) and not str(part.text or "").strip():
                continue
            if isinstance(part, at_type) and str(part.qq) == self_id:
                found = True
                continue
            return None
        if not isinstance(part, plain_type):
            return None
        chunks.append(str(part.text or ""))
    return "".join(chunks).strip() if found else None


def parse_natural_view(text, categories, aliases, default=3):
    """Full-match read-only intents against the live catalog; no fuzzy guessing."""
    text = str(text or "").strip().rstrip("。！!~～").strip()
    if not text or len(text) > 160 or "\n" in text or "\r" in text or text.startswith(("/", "／", "#", "＃")):
        return None
    text = re.sub(r"^(?:请|麻烦你|帮我|可以|能不能)\s*", "", text, count=1)
    text = re.sub(r"\s*(?:吧|呗|哦)$", "", text)
    if text in {"查看画廊", "分类列表", "看画廊", "看看画廊"}:
        return "list_categories", None
    if text in {"画廊帮助", "图库帮助"}:
        return "help", None
    candidates = {}
    for name in categories:
        if name:
            candidates.setdefault(name.casefold(), set()).add(name)
    for alias, target in aliases.items():
        if target in categories and alias:
            candidates.setdefault(alias.casefold(), set()).add(target)
    known = {key: next(iter(values)) for key, values in candidates.items() if len(values) == 1}
    # Reject ambiguous aliases/canonical names; never turn unknown categories into random.
    for name in sorted(known, key=len, reverse=True):
        escaped = re.escape(name)
        patterns = (
            rf"{_VERB}\s*(?P<n>{_NUM})\s*{_UNIT}\s*{escaped}{_SUFFIX}",
            rf"{_VERB}\s*{escaped}{_SUFFIX}(?:\s*(?P<n>{_NUM})\s*{_UNIT}?)?",
            rf"{escaped}{_SUFFIX}\s*{_VERB}\s*(?P<n>{_NUM})\s*{_UNIT}",
            rf"{_VERB}\s*(?P<n>点|一些)\s*{escaped}{_SUFFIX}",
        )
        for pattern in patterns:
            m = re.fullmatch(pattern, text, re.IGNORECASE)
            if m:
                n = parse_count(m.group("n"), default)
                if n is not None and n > 0:
                    return ("view_category", known[name]) if n == 1 else ("view_multiple", (known[name], n))
    m = re.fullmatch(rf"(?:随机|随便)?\s*{_VERB}\s*(?:(?P<n>{_NUM})\s*{_UNIT}?)?\s*(?:图片|图|表情包|表情)", text)
    if m:
        n = parse_count(m.group("n"), default)
        if n is not None and n > 0:
            return "random_draw", n
    return None


class CommandHintCooldown:
    """Bounded per-user/per-chat cooldown; one recommendation per event."""
    def __init__(self, clock=time.monotonic, capacity=4096):
        self.clock = clock
        self.capacity = capacity
        self.entries = OrderedDict()

    def claim(self, key, seconds, probability=100):
        if key is None or probability <= 0:
            return False
        now = self.clock()
        if self.entries.get(key, -1) > now:
            return False
        if random.random() * 100 >= probability:
            return False
        if key not in self.entries and len(self.entries) >= self.capacity:
            for k, expiry in list(self.entries.items()):
                if expiry <= now:
                    del self.entries[k]
            if len(self.entries) >= self.capacity:
                return False
        self.entries[key] = now + seconds
        return True


def command_for(category, count, prefix):
    if category:
        return f"{prefix}看{category}" + (f" {count}" if count > 1 else "")
    return "/抽表情" + (f" {count}" if count > 1 else "")
