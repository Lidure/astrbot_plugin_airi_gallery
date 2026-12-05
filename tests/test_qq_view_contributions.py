"""Tests for the QQ-only /查看贡献 read-only self-query command."""
from __future__ import annotations

import __future__
import ast
import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from gallery_contributions import QQContributionStore, qq_upload_sender


class FakeEvent:
    def __init__(self, platform="aiocqhttp", sender="10001", group="333", command="/查看贡献"):
        self.platform = platform
        self.sender = sender
        self.group = group
        self.message_str = command
        self.message_obj = SimpleNamespace(sender_id=sender, group_id=group)
        self.sent = []
        self.stopped = False

    def get_platform_name(self):
        return self.platform

    def get_sender_id(self):
        return self.sender

    def get_group_id(self):
        return self.group

    def stop_event(self):
        self.stopped = True

    def plain_result(self, message):
        return ("text", message)

    async def send(self, result):
        self.sent.append(result)


def main_method(name):
    tree = ast.parse(Path("main.py").read_text(encoding="utf-8"))
    cls = next(item for item in tree.body if isinstance(item, ast.ClassDef) and item.name == "Main")
    node = next(item for item in cls.body if getattr(item, "name", "") == name)
    node.decorator_list = []
    unit = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    scope = {
        "asyncio": asyncio,
        "qq_upload_sender": qq_upload_sender,
        "json": json,
        "logger": logging.getLogger(__name__),
    }
    exec(compile(unit, "main.py", "exec", flags=__future__.annotations.compiler_flag), scope)
    return scope[name]


def make_plugin(tmp_path):
    store = QQContributionStore(tmp_path / "qq_upload_contributions.json")
    async def resolve_profiles(*args):
        return {}
    plugin = SimpleNamespace(
        qq_contributions=store,
        _contribution_profiles=SimpleNamespace(resolve=resolve_profiles),
        _strip_at_prefix=lambda value: value,
        _build_contribution_leaderboard_image=lambda *_: None,
    )
    plugin._handle_view_my_contribution = lambda event: main_method(
        "_handle_view_my_contribution"
    )(plugin, event)
    return plugin


def query(plugin, event):
    asyncio.run(main_method("cmd_view_my_contribution")(plugin, event))
    return event.sent


def test_query_new_user_returns_zero_without_creating_stats_file(tmp_path):
    plugin = make_plugin(tmp_path)
    assert query(plugin, FakeEvent()) == [
        ("text", "你目前累计为画廊贡献了 0 张图片。欢迎回复图片并使用 /上传<分类> 投稿！\n发送 /贡献榜 查看全图库贡献排行。")
    ]
    assert not plugin.qq_contributions.path.exists()


def test_query_existing_user_persists_across_restart_and_group_changes(tmp_path):
    plugin = make_plugin(tmp_path)
    assert plugin.qq_contributions.add("10001", 3) == 3
    assert plugin.qq_contributions.add("20002", 7) == 7
    event = FakeEvent(group="333")
    assert "贡献了 3 张" in query(plugin, event)[0][1]
    assert "10001" not in event.sent[0][1]
    assert plugin.qq_contributions.get("10001") == 3  # query is read-only

    new_instance = make_plugin(tmp_path)
    assert "贡献了 3 张" in query(new_instance, FakeEvent(group=None))[0][1]
    assert "贡献了 7 张" in query(new_instance, FakeEvent(sender="20002"))[0][1]
    assert new_instance.qq_contributions.get("10001") == 3


@pytest.mark.parametrize("message", ["查看贡献", "/查看贡献 3", "/查看贡献 他人", "/查看贡献123", "看一下贡献"])
def test_only_exact_slash_command_is_processed(tmp_path, message):
    plugin = make_plugin(tmp_path)
    assert query(plugin, FakeEvent(command=message)) == []
    assert not plugin.qq_contributions.path.exists()


def test_astrbot_waking_stage_strips_slash_but_original_message_keeps_it(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 6)
    # AstrBot WakingStage strips "/" from event.message_str before CommandFilter.
    # message_obj.message_str retains the original QQ message.
    event = FakeEvent(command="查看贡献")
    event.message_obj.message_str = "/查看贡献"
    assert "贡献了 6 张" in query(plugin, event)[0][1]
    assert plugin.qq_contributions.get("10001") == 6


def test_plain_text_is_ignored_even_after_private_wake_normalization(tmp_path):
    plugin = make_plugin(tmp_path)
    event = FakeEvent(command="查看贡献", group=None)
    event.message_obj.message_str = "查看贡献"
    assert query(plugin, event) == []
    # Prefix on normalized message alone cannot bypass original command check.
    other = FakeEvent(command="/查看贡献")
    other.message_obj.message_str = "查看贡献"
    assert query(plugin, other) == []


def test_missing_raw_message_only_uses_verifiable_prefixed_text(tmp_path):
    plugin = make_plugin(tmp_path)
    normalized = FakeEvent(command="查看贡献")
    assert query(plugin, normalized) == []
    prefixed = FakeEvent(command="/查看贡献")
    assert "0 张" in query(plugin, prefixed)[0][1]


def test_non_qq_platform_is_rejected_without_reading_data(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 5)
    event = FakeEvent(platform="telegram")
    assert query(plugin, event) == [
        ("text", "仅支持在 QQ 中查询自己的画廊贡献，请发送 /查看贡献。")
    ]
    assert plugin.qq_contributions.get("10001") == 5


def test_missing_sender_does_not_expose_or_infer_other_user_totals(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 9)
    event = FakeEvent(sender="")
    assert "仅支持在 QQ 中查询" in query(plugin, event)[0][1]
    assert "9 张" not in event.sent[0][1]


def test_bad_file_does_not_reset_and_reports_read_failure(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.path.write_text("{not valid json", encoding="utf-8")
    event = FakeEvent()
    assert "统计暂时无法读取" in query(plugin, event)[0][1]
    assert plugin.qq_contributions.path.read_text(encoding="utf-8") == "{not valid json"


def test_read_only_store_query_rejects_invalid_id(tmp_path):
    store = QQContributionStore(tmp_path / "stats.json")
    with pytest.raises(ValueError):
        store.get("")
    with pytest.raises(ValueError):
        store.get("x" * 129)
    assert not store.path.exists()


def test_registered_command_has_explicit_slash_trigger():
    source = Path("main.py").read_text(encoding="utf-8")
    assert '@filter.command("查看贡献")' in source
    assert 'normalized not in {"/查看贡献", "查看贡献"}' in source
    assert 'getattr(getattr(event, "message_obj", None), "message_str", None)' in source
    assert 'self._strip_at_prefix(original.strip()) != "/查看贡献"' in source
    assert "await self._handle_view_my_contribution(event)" in source
    assert "QQ 群或私聊" in source


def rank_query(plugin, event):
    plugin._handle_contribution_leaderboard = lambda event: main_method(
        "_handle_contribution_leaderboard"
    )(plugin, event)
    asyncio.run(main_method("cmd_contribution_leaderboard")(plugin, event))
    return event.sent


def test_leaderboard_snapshot_sorted_tied_and_read_only(tmp_path):
    store = QQContributionStore(tmp_path / "stats.json")
    # Deliberately add users out of order, including zero-count historical record.
    store.path.write_text(json.dumps({"version": 1, "users": {
        "20002": 10, "10001": 10, "30003": 7, "40004": 0
    }}), encoding="utf-8")
    before = store.path.read_bytes()
    snapshot = store.leaderboard("30003", limit=2)
    assert snapshot.entries == ((1, "10001", 10), (1, "20002", 10))
    assert (snapshot.own_rank, snapshot.own_total) == (3, 7)
    assert (snapshot.contributor_count, snapshot.total_images) == (3, 27)
    assert store.leaderboard("40004").own_rank is None
    assert store.leaderboard("50005").own_total == 0
    assert store.path.read_bytes() == before


def test_leaderboard_empty_does_not_create_store(tmp_path):
    plugin = make_plugin(tmp_path)
    event = FakeEvent(command="/贡献榜")
    assert "暂无投稿记录" in rank_query(plugin, event)[0][1]
    assert event.stopped
    assert not plugin.qq_contributions.path.exists()


@pytest.mark.parametrize("command", ["贡献榜", "查看贡献榜", "贡献排行", "查看贡献排行"])
@pytest.mark.parametrize("stripped", [False, True])
def test_leaderboard_explicit_commands_and_own_rank(tmp_path, command, stripped):
    plugin = make_plugin(tmp_path)
    for i in range(1, 13):
        plugin.qq_contributions.add(str(10000 + i), 13 - i)
    before = plugin.qq_contributions.path.read_bytes()
    event = FakeEvent(sender="10012", command=command if stripped else "/" + command)
    event.message_obj.message_str = "/" + command
    text = rank_query(plugin, event)[0][1]
    assert "画廊贡献榜" in text
    assert "12 位贡献者" in text and "78 张" in text
    assert "1. QQ 10001 · 12 张" in text
    assert "10. QQ 10010 · 3 张" in text
    assert "11. QQ" not in text and "12. QQ" not in text
    assert "你的排名：第 12 名 · 1 张" in text
    assert event.stopped
    assert plugin.qq_contributions.path.read_bytes() == before


@pytest.mark.parametrize("raw,command", [
    ("贡献榜", "贡献榜"), ("查看贡献榜", "/查看贡献榜"),
    ("/贡献榜 3", "/贡献榜 3"), ("/贡献榜abc", "/贡献榜abc"),
    ("/查看贡献", "/贡献榜"), ("今天看贡献榜", "贡献榜"),
])
def test_leaderboard_ignores_chat_and_nonexact_commands(tmp_path, raw, command):
    plugin = make_plugin(tmp_path)
    event = FakeEvent(command=command)
    event.message_obj.message_str = raw
    assert rank_query(plugin, event) == []
    assert not event.stopped and not plugin.qq_contributions.path.exists()


def test_leaderboard_private_and_group_same_totals_and_own_marker(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 2)
    for group in [None, "333", "555"]:
        event = FakeEvent(group=group, command="/贡献榜")
        message = rank_query(plugin, event)[0][1]
        assert "1. QQ 10001 · 2 张（你）" in message
        assert "你的排名：第 1 名 · 2 张" in message


def test_leaderboard_masks_official_opaque_ids_and_never_mentions(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("opaque_OPEN_ID_secret", 12)
    event = FakeEvent(platform="qq_official", sender="opaque_OPEN_ID_secret", command="/贡献榜")
    message = rank_query(plugin, event)[0][1]
    assert "opaque_OPEN_ID_secret" not in message
    assert "（你）" in message and "12 张" in message
    assert "@" not in message


def test_leaderboard_invalid_sender_and_nonqq_do_not_read_or_expose(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 9)
    for event in [FakeEvent(platform="telegram", command="/贡献榜"),
                  FakeEvent(sender="", command="/贡献榜")]:
        message = rank_query(plugin, event)[0][1]
        assert "仅支持在 QQ" in message
        assert "10001" not in message and "9 张" not in message
        assert event.stopped


def test_leaderboard_corrupt_file_never_reset(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.path.write_text("not JSON", encoding="utf-8")
    event = FakeEvent(command="/贡献榜")
    assert "统计暂时无法读取" in rank_query(plugin, event)[0][1]
    assert plugin.qq_contributions.path.read_text() == "not JSON"


def test_leaderboard_missing_raw_only_explicit_slash(tmp_path):
    plugin = make_plugin(tmp_path)
    assert rank_query(plugin, FakeEvent(command="贡献榜")) == []
    assert "暂无投稿记录" in rank_query(plugin, FakeEvent(command="/贡献榜"))[0][1]


def test_leaderboard_discovery_in_personal_query(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 3)
    assert "/贡献榜" in query(plugin, FakeEvent())[0][1]


def test_leaderboard_prefers_image_with_no_duplicate_text(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 5)
    image = tmp_path / "rank.png"
    image.write_bytes(b"test")
    plugin._build_contribution_leaderboard_image = lambda board, sender, profiles: image
    event = FakeEvent(command="/贡献榜")
    event.image_result = lambda path: ("image", path)
    assert rank_query(plugin, event) == [("image", str(image))]
    assert event.stopped


def test_leaderboard_render_failure_falls_back_to_text(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 5)
    def fail(*args):
        raise OSError("font unavailable")
    plugin._build_contribution_leaderboard_image = fail
    event = FakeEvent(command="/贡献榜")
    result = rank_query(plugin, event)
    assert len(result) == 1 and result[0][0] == "text"
    assert "你的排名：第 1 名 · 5 张" in result[0][1]


def test_leaderboard_image_send_failure_falls_back_to_text(tmp_path):
    plugin = make_plugin(tmp_path)
    plugin.qq_contributions.add("10001", 5)
    image = tmp_path / "rank.png"
    image.write_bytes(b"test")
    plugin._build_contribution_leaderboard_image = lambda board, sender, profiles: image
    event = FakeEvent(command="/贡献榜")
    event.image_result = lambda path: ("image", path)
    original = event.send
    async def send(result):
        if result[0] == "image":
            raise RuntimeError("adapter refused image")
        await original(result)
    event.send = send
    assert rank_query(plugin, event)[0][0] == "text"
