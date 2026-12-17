"""QQ-only contribution tracking: persistence, messages, and commit boundaries."""
from __future__ import annotations

import __future__
import ast
import asyncio
import json
import logging
import re
import sys
import threading
import types
from unittest.mock import patch
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from gallery_contributions import QQContributionStore, qq_upload_sender
from gallery_upload_once import UploadOnceGuard


class FakeAt:
    def __init__(self, qq):
        self.qq = qq


class FakePlain:
    def __init__(self, text):
        self.text = text


class FakeEvent:
    def __init__(self, *, platform="aiocqhttp", sender="123456", group="765432", message_id=1):
        self.platform = platform
        self.sender = sender
        self.group = group
        self.sent = []
        self.message_obj = SimpleNamespace(
            sender_id=sender, group_id=group, message_id=message_id, self_id="bot"
        )
        self.unified_msg_origin = f"{platform}:session:{group or sender}"

    def get_platform_name(self):
        return self.platform

    def get_sender_id(self):
        return self.sender

    def get_group_id(self):
        return self.group

    def plain_result(self, text):
        return ("plain", text)

    def chain_result(self, chain):
        return ("chain", chain)

    async def send(self, result):
        self.sent.append(result)


def main_method(name, globals_=None):
    source = Path("main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Main")
    method = next(node for node in cls.body if getattr(node, "name", "") == name)
    method.decorator_list = []
    module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
    scope = {
        "asyncio": asyncio,
        "json": json,
        "logger": logging.getLogger(__name__),
        "qq_upload_sender": qq_upload_sender,
        "At": FakeAt,
        "Plain": FakePlain,
        "time": time,
    }
    scope.update(globals_ or {})
    exec(
        compile(module, "main.py", "exec", flags=__future__.annotations.compiler_flag),
        scope,
    )
    return scope[name]


def thanking_plugin(tmp_path):
    return SimpleNamespace(qq_contributions=QQContributionStore(tmp_path / "stats.json"))


def _run_with_fake_components(coro):
    fake = types.ModuleType("astrbot.api.message_components")
    fake.At = FakeAt
    fake.Plain = FakePlain
    with patch.dict(sys.modules, {"astrbot.api.message_components": fake}):
        return asyncio.run(coro)


def send_thanks(plugin, event, message, count):
    handler = main_method("_send_chat_upload_success")
    _run_with_fake_components(handler(plugin, event, message, count))


def test_all_users_start_at_zero_and_persist_separately(tmp_path):
    file = tmp_path / "plugin_data" / "qq_upload_contributions.json"
    store = QQContributionStore(file)
    assert not file.exists()
    assert store.add("111", 2) == 2
    assert store.add("222", 5) == 5
    assert QQContributionStore(file).add("111", 3) == 5
    assert json.loads(file.read_text(encoding="utf-8")) == {
        "version": 1, "users": {"111": 5, "222": 5}
    }


def test_concurrent_increment_is_not_lost(tmp_path):
    store = QQContributionStore(tmp_path / "stats.json")
    with ThreadPoolExecutor(max_workers=12) as pool:
        outputs = list(pool.map(lambda _: store.add("111", 1), range(60)))
    assert sorted(outputs) == list(range(1, 61))
    assert QQContributionStore(store.path).add("111", 2) == 62


def test_counter_rejects_bad_data_without_reset(tmp_path):
    file = tmp_path / "stats.json"
    file.write_text('{"version":1,"users":{"111":-7}}', encoding="utf-8")
    with pytest.raises(ValueError):
        QQContributionStore(file).add("111", 1)
    assert "-7" in file.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        QQContributionStore(file).add("111", 0)
    file.write_text("{ invalid JSON", encoding="utf-8")
    with pytest.raises(ValueError):
        QQContributionStore(file).add("111", 1)
    assert file.read_text(encoding="utf-8") == "{ invalid JSON"


@pytest.mark.parametrize(
    ("platform", "sender", "group", "expected"),
    [
        ("aiocqhttp", "111", "222", ("111", True)),
        ("aiocqhttp", "111", None, ("111", False)),
        ("qq_official", "ABCD_OpenID", "group", ("ABCD_OpenID", True)),
        ("qq_official_webhook", "ABCD_OpenID", None, ("ABCD_OpenID", False)),
        ("telegram", "111", "222", None),
        ("discord", "111", "222", None),
        ("wechat", "111", None, None),
        ("aiocqhttp", "", "222", None),
        ("aiocqhttp", "astrbot", "222", None),
    ],
)
def test_qq_sender_filter_is_platform_and_identity_scoped(platform, sender, group, expected):
    assert qq_upload_sender(FakeEvent(platform=platform, sender=sender, group=group)) == expected


def test_group_upload_mentions_sender_and_tallies_only_accepted_images(tmp_path):
    plugin = thanking_plugin(tmp_path)
    event = FakeEvent()
    send_thanks(plugin, event, "成功上传 2 张到【airi图片】；完全重复 1 张已拦截。", 2)
    kind, parts = event.sent[0]
    assert kind == "chain"
    assert isinstance(parts[0], FakeAt) and parts[0].qq == "123456"
    assert isinstance(parts[1], FakePlain)
    assert "成功上传 2 张" in parts[1].text
    assert "贡献了 2 张" in parts[1].text
    assert "累计贡献 2 张" in parts[1].text
    assert "完全重复 1 张" in parts[1].text
    send_thanks(plugin, FakeEvent(message_id=2), "成功上传 1 张。", 1)
    assert "累计贡献 4 张" in event_text(plugin, event_id=3, sender="123456", tmp_path=tmp_path)


def event_text(plugin, event_id, sender, tmp_path):
    event = FakeEvent(sender=sender, message_id=event_id)
    send_thanks(plugin, event, "成功上传 1 张。", 1)
    return event.sent[0][1][1].text


def test_private_and_non_qq_do_not_mention_or_count_incorrectly(tmp_path):
    plugin = thanking_plugin(tmp_path)
    private = FakeEvent(group=None)
    send_thanks(plugin, private, "成功上传 1 张。", 1)
    assert private.sent[0][0] == "plain"
    assert "累计贡献 1 张" in private.sent[0][1]
    other = FakeEvent(platform="telegram")
    send_thanks(plugin, other, "成功上传 3 张。", 3)
    assert other.sent == [("plain", "成功上传 3 张。")]
    assert QQContributionStore(plugin.qq_contributions.path).add("123456", 1) == 2


def test_zero_accepted_and_failed_stat_store_do_not_fake_thanks(tmp_path):
    plugin = thanking_plugin(tmp_path)
    event = FakeEvent()
    send_thanks(plugin, event, "成功上传 0 张；完全重复 2 张已拦截。", 0)
    assert event.sent == [("plain", "成功上传 0 张；完全重复 2 张已拦截。")]
    assert not plugin.qq_contributions.path.exists()

    plugin.qq_contributions.path.write_text("not JSON", encoding="utf-8")
    broken = FakeEvent(message_id=2)
    send_thanks(plugin, broken, "成功上传 2 张。", 2)
    assert broken.sent[0][0] == "plain"
    assert "贡献统计暂不可用" in broken.sent[0][1]
    assert "累计贡献" not in broken.sent[0][1]
    assert plugin.qq_contributions.path.read_text(encoding="utf-8") == "not JSON"


def test_group_mention_failure_falls_back_to_plain_text(tmp_path):
    plugin = thanking_plugin(tmp_path)
    event = FakeEvent()
    original_send = event.send

    async def fail_at(result):
        if result[0] == "chain":
            raise RuntimeError("adapter cannot @")
        await original_send(result)

    event.send = fail_at
    send_thanks(plugin, event, "成功上传 1 张。", 1)
    assert event.sent[0][0] == "plain"
    assert "累计贡献 1 张" in event.sent[0][1]


def upload_plugin(tmp_path, *, committed=True, outcomes=None):
    contributor = thanking_plugin(tmp_path)
    contributor._is_allowed = lambda event: True
    contributor._upload_once = UploadOnceGuard()
    contributor._resolve_existing_category_dir = lambda category: tmp_path / category

    async def images(event):
        return [("one.png", b"a"), ("two.png", b"b")]
    contributor._get_reply_images = images
    contributor._prepare_remote_upload_guard = lambda category: (True, [], 0)
    contributor._store_unique_image_batch = lambda *args, **kwargs: (
        outcomes if outcomes is not None else [
            (tmp_path / "airi" / "1.png", SimpleNamespace(reason="ok")),
            (tmp_path / "airi" / "2.png", SimpleNamespace(reason="ok")),
        ]
    )
    contributor._push_staged_upload_transaction = lambda paths, category: committed
    contributor._send_chat_upload_success = lambda event, summary, count: main_method(
        "_send_chat_upload_success"
    )(contributor, event, summary, count)
    async def hint(*args, **kwargs):
        return None
    contributor._send_upload_decision_hint = hint
    return contributor


def upload_method(ack_delay=3.0):
    return main_method(
        "_handle_upload",
        {
            "UPLOAD_BATCH_MAX": 100,
            "UPLOAD_ACK_DELAY_SECONDS": ack_delay,
            "compress_large_upload_image": lambda image: (image, False),
            "validate_image_payload": lambda image: SimpleNamespace(extension=".png", content=image),
            "UploadPayloadTooLarge": ValueError,
            "Path": Path,
        },
    )


def test_batch_counts_only_after_commit_and_duplicate_invocation_is_ignored(tmp_path):
    plugin = upload_plugin(tmp_path)
    method = upload_method()
    event = FakeEvent(message_id=101)
    _run_with_fake_components(method(plugin, event, "airi"))
    assert "累计贡献 2 张" in event.sent[-1][1][1].text
    second_wrapper = FakeEvent(message_id=101)
    _run_with_fake_components(method(plugin, second_wrapper, "airi"))
    assert second_wrapper.sent == []
    next_message = FakeEvent(message_id=102)
    _run_with_fake_components(method(plugin, next_message, "airi"))
    assert "累计贡献 4 张" in next_message.sent[-1][1][1].text


def test_batch_failed_commit_never_counts_and_never_thanks(tmp_path):
    plugin = upload_plugin(tmp_path, committed=False)
    event = FakeEvent(message_id=201)
    _run_with_fake_components(upload_method()(plugin, event, "airi"))
    assert event.sent[0][0] == "plain"
    assert "远程上传事务失败" in event.sent[0][1]
    assert not plugin.qq_contributions.path.exists()


def test_duplicates_only_never_count_as_contribution(tmp_path):
    decisions = [
        (None, SimpleNamespace(reason="exact_duplicate", exact_match=None, similar_matches=[])),
        (None, SimpleNamespace(reason="exact_duplicate", exact_match=None, similar_matches=[])),
    ]
    plugin = upload_plugin(tmp_path, outcomes=decisions)
    event = FakeEvent(message_id=301)
    _run_with_fake_components(upload_method()(plugin, event, "airi"))
    assert "成功上传 0 张" in event.sent[-1][1]
    assert len(event.sent) == 1
    assert not plugin.qq_contributions.path.exists()


def test_force_similar_success_counts_one_and_failure_does_not(tmp_path):
    method = main_method("_handle_force_similar_upload", {
        "SIMILAR_UPLOAD_CONFIRM_TTL": 300,
        "logger": logging.getLogger(__name__),
    })
    plugin = thanking_plugin(tmp_path)
    plugin._is_allowed = lambda event: True
    plugin._upload_once = UploadOnceGuard()
    plugin._remote_delete_preview_key = lambda event: "key"
    plugin._pending_similar_upload_lock = threading.RLock()
    plugin._pending_similar_uploads = {
        "key": {
            "created_at": time.time(),
            "category": "airi",
            "suffix": ".png",
            "image_bytes": b"abc",
            "fingerprint": object(),
        }
    }
    plugin._resolve_existing_category_dir = lambda category: tmp_path / category
    plugin._prepare_remote_upload_guard = lambda cat: (True, [], 0)
    plugin._store_unique_image = lambda *args, **kwargs: (
        tmp_path / "airi" / "20.png", SimpleNamespace(reason="ok")
    )
    plugin._push_staged_upload_transaction = lambda paths, category: True
    plugin._send_chat_upload_success = lambda event, summary, count: main_method(
        "_send_chat_upload_success"
    )(plugin, event, summary, count)
    event = FakeEvent(message_id=401)
    _run_with_fake_components(method(plugin, event))
    assert "累计贡献 1 张" in event.sent[-1][1][1].text
    assert "已确认相似图片并强制上传" in event.sent[-1][1][1].text
    assert "key" not in plugin._pending_similar_uploads

    # New confirm request, but remote transaction fails this time.
    plugin._pending_similar_uploads["key"] = {
        "created_at": time.time(), "category": "airi", "suffix": ".png",
        "image_bytes": b"def", "fingerprint": object()
    }
    plugin._push_staged_upload_transaction = lambda paths, category: False
    failed = FakeEvent(message_id=402)
    _run_with_fake_components(method(plugin, failed))
    assert "远程上传或感知索引更新失败" in failed.sent[0][1]
    assert QQContributionStore(plugin.qq_contributions.path).add("123456", 1) == 2


def test_batch_mixed_duplicates_and_similar_continue_and_reply_only_once(tmp_path):
    decisions = [
        (None, SimpleNamespace(reason="exact_duplicate")),
        (None, SimpleNamespace(reason="similar")),
        (tmp_path / "airi" / "1.png", SimpleNamespace(reason="ok")),
        (None, SimpleNamespace(reason="similar")),
        (tmp_path / "airi" / "2.png", SimpleNamespace(reason="ok")),
    ]
    plugin = upload_plugin(tmp_path, outcomes=decisions)

    async def images(event):
        return [(f"{n}.png", bytes([n])) for n in range(1, 6)]

    async def forbidden_hint(*args, **kwargs):
        pytest.fail("batch must not send individual comparison messages")

    def store(*args, **kwargs):
        assert kwargs["stop_on_similar"] is False
        return decisions

    plugin._get_reply_images = images
    plugin._store_unique_image_batch = store
    plugin._send_upload_decision_hint = forbidden_hint
    plugin._cache_similar_upload = lambda **kwargs: pytest.fail("ambiguous confirmation")
    event = FakeEvent(message_id=501)
    _run_with_fake_components(upload_method()(plugin, event, "airi"))
    assert len(event.sent) == 1
    message = event.sent[0][1][1].text
    assert "成功上传 2 张" in message
    assert "完全重复 1 张" in message
    assert "相似图片 2 张" in message
    assert "第 2、4 张" in message
    assert "累计贡献 2 张" in message


def test_large_duplicate_batch_never_renders_or_sends_individual_hints(tmp_path):
    plugin = upload_plugin(
        tmp_path, outcomes=[(None, SimpleNamespace(reason="exact_duplicate"))] * 100
    )

    async def images(event):
        return [(f"{n}.png", bytes([n])) for n in range(105)]

    async def forbidden_hint(*args, **kwargs):
        pytest.fail("batch duplicate feedback must be aggregated")

    plugin._get_reply_images = images
    plugin._send_upload_decision_hint = forbidden_hint
    event = FakeEvent(message_id=502)
    _run_with_fake_components(upload_method()(plugin, event, "airi"))
    assert len(event.sent) == 1
    message = event.sent[0][1]
    assert "完全重复 100 张" in message
    assert "剩余 5 张未处理" in message
    assert not plugin.qq_contributions.path.exists()


def test_single_duplicate_keeps_comparison_hint(tmp_path):
    plugin = upload_plugin(
        tmp_path, outcomes=[(None, SimpleNamespace(reason="exact_duplicate"))]
    )
    calls = []

    async def images(event):
        return [("one.png", b"a")]

    async def hint(*args, **kwargs):
        calls.append(kwargs)

    plugin._get_reply_images = images
    plugin._send_upload_decision_hint = hint
    event = FakeEvent(message_id=503)
    _run_with_fake_components(upload_method()(plugin, event, "airi"))
    assert len(calls) == 1
    assert calls[0]["pending_image_bytes"] == b"a"
    assert "完全重复 1 张" in event.sent[-1][1]


def test_slow_extraction_acknowledges_once_before_final_result(tmp_path):
    plugin = upload_plugin(tmp_path)
    event = FakeEvent(message_id=601)

    async def exercise():
        seen_notice = asyncio.Event()
        original_send = event.send

        async def send(result):
            await original_send(result)
            if result[0] == "plain" and "已收到投稿请求" in result[1]:
                seen_notice.set()

        async def images(_event):
            await asyncio.wait_for(seen_notice.wait(), timeout=1)
            return [("one.png", b"a"), ("two.png", b"b")]

        event.send = send
        plugin._get_reply_images = images
        await upload_method(ack_delay=0.01)(plugin, event, "airi")
        await asyncio.sleep(0.03)

    _run_with_fake_components(exercise())
    assert len(event.sent) == 2
    assert "已收到投稿请求" in event.sent[0][1]
    assert "成功上传 2 张" in event.sent[1][1][1].text


def test_fast_upload_no_late_acknowledgement(tmp_path):
    plugin = upload_plugin(tmp_path)
    event = FakeEvent(message_id=602)

    async def exercise():
        await upload_method(ack_delay=0.1)(plugin, event, "airi")
        await asyncio.sleep(0.15)

    _run_with_fake_components(exercise())
    assert len(event.sent) == 1
    assert "成功上传 2 张" in event.sent[0][1][1].text


def test_slow_failed_extraction_has_notice_then_error(tmp_path):
    plugin = upload_plugin(tmp_path)
    event = FakeEvent(message_id=603)

    async def images(_event):
        await asyncio.sleep(0.06)
        return []

    plugin._get_reply_images = images
    _run_with_fake_components(upload_method(ack_delay=0.01)(plugin, event, "airi"))
    assert len(event.sent) == 2
    assert "已收到投稿请求" in event.sent[0][1]
    assert "请先回复图片" in event.sent[1][1]


def test_acknowledgement_send_failure_does_not_block_upload(tmp_path):
    plugin = upload_plugin(tmp_path)
    event = FakeEvent(message_id=604)
    original_send = event.send

    async def images(_event):
        await asyncio.sleep(0.06)
        return [("one.png", b"a"), ("two.png", b"b")]

    async def send(result):
        if result[0] == "plain" and "已收到投稿请求" in result[1]:
            raise RuntimeError("adapter unavailable")
        await original_send(result)

    plugin._get_reply_images = images
    event.send = send
    _run_with_fake_components(upload_method(ack_delay=0.01)(plugin, event, "airi"))
    assert len(event.sent) == 1
    assert "成功上传 2 张" in event.sent[0][1][1].text


@pytest.mark.parametrize("count", [1, 2, 3, 100])
def test_batch_comparison_message_is_bounded(tmp_path, count):
    fake = types.ModuleType("astrbot.api.message_components")
    fake.Plain = FakePlain
    fake.Node = lambda **kw: SimpleNamespace(**kw)
    fake.Nodes = lambda nodes: SimpleNamespace(nodes=nodes)
    image = SimpleNamespace(fromFileSystem=lambda path: path)
    rendered = []
    def render(*args, **kwargs):
        rendered.append(args)
    plugin = SimpleNamespace(
        collage_font_path=None,
        _prepare_generated_output_dir=lambda: tmp_path,
        _upload_match_label=lambda match: f"#{match.number}",
        _load_upload_match_preview_bytes_sync=lambda match: b"candidate",
    )
    event = FakeEvent()
    handler = main_method("_send_batch_upload_comparisons", {
        "UPLOAD_BATCH_COMPARE_MAX": 20,
        "_build_upload_comparison_card": render,
        "Image": image,
    })
    conflicts = [(n, SimpleNamespace(number=n), n % 2 == 0, b"pending")
                 for n in range(1, count + 1)]
    with patch.dict(sys.modules, {"astrbot.api.message_components": fake}):
        asyncio.run(handler(plugin, event, conflicts))
    assert len(event.sent) == 1
    assert len(rendered) == min(count, 20)
    chain = event.sent[0][1]
    if count <= 2:
        assert len(chain) == count * 2
    else:
        assert len(chain) == 1
        nodes = chain[0].nodes
        assert len(nodes) == min(count, 20) + int(count > 20)
        if count > 20:
            assert "#100" in nodes[-1].content[0].text
    assert rendered[0][0] == b"candidate"
    if count >= 2:
        assert rendered[1][0] == b"pending"


def test_batch_forward_failure_does_not_resend(tmp_path):
    fake = types.ModuleType("astrbot.api.message_components")
    fake.Plain = FakePlain
    fake.Node = lambda **kw: SimpleNamespace(**kw)
    fake.Nodes = lambda nodes: SimpleNamespace(nodes=nodes)
    event = FakeEvent()
    attempts = []
    async def fail(result):
        attempts.append(result)
        raise RuntimeError("forward unavailable")
    event.send = fail
    plugin = SimpleNamespace(
        collage_font_path=None,
        _prepare_generated_output_dir=lambda: tmp_path,
        _upload_match_label=lambda match: "#1",
    )
    handler = main_method("_send_batch_upload_comparisons", {
        "UPLOAD_BATCH_COMPARE_MAX": 20,
        "_build_upload_comparison_card": lambda *a, **kw: None,
        "Image": SimpleNamespace(fromFileSystem=lambda path: path),
    })
    with patch.dict(sys.modules, {"astrbot.api.message_components": fake}):
        asyncio.run(handler(plugin, event, [(n, object(), True, b"a") for n in range(3)]))
    assert len(attempts) == 1


def test_batch_comparisons_follow_summary_and_commit(tmp_path):
    match = SimpleNamespace(number=42)
    plugin = upload_plugin(tmp_path, outcomes=[
        (None, SimpleNamespace(reason="exact_duplicate", exact_match=match)),
        (tmp_path / "airi" / "1.png", SimpleNamespace(reason="ok")),
    ])
    event = FakeEvent()
    sent_conflicts = []
    async def details(_event, conflicts):
        assert len(event.sent) == 1
        assert "成功上传 1 张" in event.sent[0][1][1].text
        sent_conflicts.extend(conflicts)
        await event.send(event.plain_result("查重详情"))
    plugin._send_batch_upload_comparisons = details
    _run_with_fake_components(upload_method()(plugin, event, "airi"))
    assert len(event.sent) == 2
    assert sent_conflicts == [(1, match, True, b"a")]
