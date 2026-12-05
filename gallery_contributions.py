"""Persistent QQ contribution totals for successfully committed chat uploads.

Counters start at zero and are stored separately from the gallery image index.
Web/Cloud uploads, other platforms, failed transactions and duplicates are not
recorded by the upload handlers.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path


QQ_UPLOAD_PLATFORMS = frozenset({"aiocqhttp", "qq_official", "qq_official_webhook"})


def _event_value(event, method: str) -> str:
    getter = getattr(event, method, None)
    if not callable(getter):
        return ""
    try:
        return str(getter() or "").strip()
    except Exception:
        return ""


def qq_upload_sender(event) -> tuple[str, bool] | None:
    """Return (stable QQ sender ID, is_group) only for QQ adapter messages."""
    if _event_value(event, "get_platform_name").lower() not in QQ_UPLOAD_PLATFORMS:
        return None

    sender_id = _event_value(event, "get_sender_id")
    if not sender_id:
        message = getattr(event, "message_obj", None)
        sender_id = str(getattr(message, "sender_id", "") or "").strip()

    # Never attribute uploads to missing, placeholder or synthetic identities.
    if not sender_id or sender_id.lower() in {"0", "none", "astrbot", "unknown"}:
        return None
    if len(sender_id) > 128:
        return None

    group_id = _event_value(event, "get_group_id")
    if not group_id:
        message = getattr(event, "message_obj", None)
        group_id = str(getattr(message, "group_id", "") or "").strip()
    return sender_id, group_id not in {"", "0", "None", "none"}


def contribution_display_label(user_id: str) -> str:
    """Recognizable QQ number, or a non-disclosing stable label for opaque IDs."""
    if user_id.isascii() and user_id.isdecimal():
        return f"QQ {user_id}"
    return "用户 " + hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:10]


@dataclass(frozen=True)
class ContributionLeaderboard:
    """A single read-only snapshot of positive contribution totals."""

    entries: tuple[tuple[int, str, int], ...]
    own_rank: int | None
    own_total: int
    contributor_count: int
    total_images: int

    def render(self, sender_id: str) -> str:
        lines = ["🌸 Airi 画廊贡献榜", f"全图库累计：{self.contributor_count} 位贡献者 · {self.total_images} 张"]
        if not self.entries:
            lines.append("暂无投稿记录，欢迎成为第一位贡献者！")
        else:
            lines.append(f"—— 前 {len(self.entries)} 位贡献者 ——")
            for rank, user_id, count in self.entries:
                label = contribution_display_label(user_id)
                own = "（你）" if user_id == sender_id else ""
                lines.append(f"{rank}. {label} · {count} 张{own}")
        lines.append("")
        if self.own_rank is None:
            lines.append("你的排名：暂未上榜 · 0 张")
        else:
            lines.append(f"你的排名：第 {self.own_rank} 名 · {self.own_total} 张")
        lines.append("感谢每一位投稿者！统计仅包含 QQ 成功投稿。")
        return "\n".join(lines)


class QQContributionStore:
    """Crash-resistant per-user counter, serialized with a process-local lock."""

    VERSION = 1

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def _read(self) -> dict[str, int]:
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != self.VERSION:
            raise ValueError("unsupported QQ contribution statistics format")
        users = payload.get("users")
        if not isinstance(users, dict):
            raise ValueError("invalid QQ contribution statistics users")
        for key, count in users.items():
            if not isinstance(key, str) or not key:
                raise ValueError("invalid QQ contribution user ID")
            if type(count) is not int or count < 0:
                raise ValueError("invalid QQ contribution count")
        return users

    def get(self, sender_id: str) -> int:
        """Read one QQ account's total without creating or changing files."""
        if not sender_id or len(sender_id) > 128:
            raise ValueError("sender ID is required")
        with self._lock:
            return self._read().get(sender_id, 0)

    def leaderboard(self, sender_id: str, limit: int = 10) -> ContributionLeaderboard:
        """Rank successful contributors globally; equal totals share a rank."""
        if not sender_id or len(sender_id) > 128:
            raise ValueError("sender ID is required")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("leaderboard limit must be between 1 and 50")
        with self._lock:
            users = self._read()
        ordered = sorted(
            ((user_id, count) for user_id, count in users.items() if count > 0),
            key=lambda item: (-item[1], item[0]),
        )
        entries = []
        own_rank = None
        own_total = users.get(sender_id, 0)
        total_images = 0
        previous_count = None
        rank = 0
        for position, (user_id, count) in enumerate(ordered, start=1):
            if count != previous_count:
                rank = position
                previous_count = count
            if position <= limit:
                entries.append((rank, user_id, count))
            if user_id == sender_id:
                own_rank = rank
            total_images += count
        return ContributionLeaderboard(
            tuple(entries), own_rank, own_total, len(ordered), total_images
        )

    def add(self, sender_id: str, accepted_count: int) -> int:
        """Increment only confirmed new images; never silently reset bad data."""
        if not sender_id or len(sender_id) > 128:
            raise ValueError("sender ID is required")
        if type(accepted_count) is not int or accepted_count <= 0:
            raise ValueError("accepted_count must be a positive integer")
        with self._lock:
            users = self._read()
            total = users.get(sender_id, 0) + accepted_count
            users[sender_id] = total
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    prefix=".qq_contribution_",
                    suffix=".tmp",
                    dir=self.path.parent,
                    delete=False,
                ) as stream:
                    temp_path = Path(stream.name)
                    json.dump({"version": self.VERSION, "users": users}, stream, ensure_ascii=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp_path, self.path)
            finally:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
            return total
