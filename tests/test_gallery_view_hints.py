"""Smart browsing hints: runtime state and real command-handler integration."""
import asyncio
import logging
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from gallery_llm import event_session_key
from gallery_random_views import RecentRandomViews
from test_gallery_command_intent import compile_main_methods, plugin_stub
from test_gallery_view_feedback import FakeEvent


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def test_tracker_window_cooldown_scope_and_category():
    from gallery_view_hints import ViewHintTracker

    clock = Clock()
    tracker = ViewHintTracker(clock=clock)
    a, b, c = ("g1", "u1"), ("g1", "u2"), ("g2", "u1")
    assert not tracker.record(a, "mfy")
    clock.now += 20
    assert not tracker.record(a, "mfy")
    clock.now += 11
    assert not tracker.record(a, "mfy")  # 31s since first, 2 remain
    assert not tracker.record(b, "mfy")
    assert not tracker.record(c, "mfy")
    assert tracker.record(a, "mfy")
    for _ in range(4):
        assert not tracker.record(a, "airi")  # per-user/context cooldown across categories
    for key in (b, c):
        assert not tracker.record(key, "mfy")
        assert tracker.record(key, "mfy")
    clock.now += 1800
    assert not tracker.record(a, "mfy")
    assert not tracker.record(a, "airi")
    assert not tracker.record(a, "mfy")  # switching breaks streak
    assert not tracker.record(a, "mfy")
    assert tracker.record(a, "mfy")


def test_tracker_reset_duplicate_messages_and_capacity():
    from gallery_view_hints import ViewHintTracker

    clock = Clock()
    tracker = ViewHintTracker(clock=clock, capacity=2)
    a, b, c = ("g", "a"), ("g", "b"), ("g", "c")
    assert not tracker.record(a, "mfy", "1")
    assert not tracker.record(a, "mfy", "1")
    assert not tracker.record(a, "mfy", "2")
    tracker.reset(a)
    assert not tracker.record(a, "mfy", "3")
    assert not tracker.record(a, "mfy", "4")
    assert tracker.record(a, "mfy", "5")
    tracker.reset(a)  # using multi view does not clear the cooldown
    assert not tracker.record(a, "mfy")
    assert not tracker.record(b, "mfy")
    assert not tracker.record(c, "mfy")
    assert len(tracker._entries) == 2
    clock.now += 31
    assert not tracker.record(c, "mfy")  # expired non-cooldown entry reclaimed
    assert len(tracker._entries) == 2
    assert not tracker.record(a, "mfy")


class Event(FakeEvent):
    def __init__(self, text, *, sender="u1", origin="g1", message_id=None):
        super().__init__()
        self.message_str = text.removeprefix("/")
        self.message_obj = SimpleNamespace(message_str=text, message_id=message_id)
        self.unified_msg_origin = origin
        self.sender = sender
        self.stopped = False

    def get_sender_id(self):
        return self.sender

    def stop_event(self):
        self.stopped = True


def make_plugin(mode="no_prefix", *, enabled=True, maximum=10, available=9):
    from gallery_view_hints import ViewHintTracker
    from gallery_commands import strip_at_prefix

    names = (
        "_event_gallery_command_text", "_parse_action", "handle_gallery_message",
        "_handle_view_category", "_handle_view_multiple", "_maybe_send_view_hint", "_send_random_view",
        "_handle_random_category_images", "_handle_random_draw",
        "_view_hint_scope", "_reset_view_hint_streak", "_view_command_prefix",
        "cmd_look",
    )
    methods = compile_main_methods(*names)
    methods.update(event_session_key=event_session_key, random=random,
                   logger=logging.getLogger(__name__), MODE_PREFIX="prefix")
    plugin = plugin_stub(mode)
    plugin._strip_at_prefix = strip_at_prefix
    plugin._view_hint_tracker = ViewHintTracker(clock=Clock())
    plugin.view_repeat_avoidance_enabled = True
    plugin._recent_random_views = RecentRandomViews(clock=Clock())
    plugin._iter_image_files = lambda: [Path(f"/gallery/mfy/{i}.png") for i in range(available)]
    plugin.view_hint_enabled = enabled
    plugin.view_multiple_max = maximum
    plugin.view_multiple_mode = "single"
    plugin._iter_category_images = lambda cat: [Path(f"/gallery/{cat}/{i}.png") for i in range(available)]

    async def send_many(event, images):
        for path in images:
            await event.send(event.image_result(str(path)))
        return images

    plugin._send_as_single = send_many
    for name in names:
        setattr(plugin, name, methods[name].__get__(plugin))
    return plugin


def view(plugin, text, **kwargs):
    event = Event(text, **kwargs)
    asyncio.run(plugin.handle_gallery_message(event))
    return event


@pytest.mark.parametrize(("mode", "commands", "expected"), [
    ("no_prefix", ["看airi", "看看爱莉", "看爱莉"], "看爱莉 5"),
    ("no_prefix", ["查看mfy"] * 3, "查看mfy 5"),
    ("prefix", ["/看airi", "/查看爱莉", "/看爱莉"], "/看爱莉 5"),
])
def test_actual_single_view_routes_and_tip_keeps_alias_prefix(mode, commands, expected):
    plugin = make_plugin(mode)
    events = [view(plugin, command, message_id=str(i + 1)) for i, command in enumerate(commands)]
    assert [len(e.sent) for e in events] == [1, 1, 2]
    assert all(e.stopped and e.sent[0][0] == "image" for e in events)
    tip = events[-1].sent[-1][1]
    assert expected in tip and "最多" in tip and "9" in tip and "/画廊帮助" in tip
    assert all(len(view(plugin, commands[-1]).sent) == 1 for _ in range(4))


@pytest.mark.parametrize(("enabled", "maximum", "available", "expected"), [
    (False, 10, 9, None), (True, 1, 9, None), (True, 10, 1, None),
    (True, 3, 9, "看mfy 3"), (True, 10, 2, "看mfy 2"),
])
def test_tip_respects_config_and_available_pictures(enabled, maximum, available, expected):
    plugin = make_plugin(enabled=enabled, maximum=maximum, available=available)
    events = [view(plugin, "看mfy") for _ in range(3)]
    if expected is None:
        assert [len(e.sent) for e in events] == [1, 1, 1]
    else:
        assert len(events[-1].sent) == 2
        assert expected in events[-1].sent[-1][1]


def test_different_users_groups_or_missing_sender_dont_count_together():
    plugin = make_plugin()
    for sender, origin in [("a", "g1"), ("a", "g2"), ("b", "g1"),
                           ("", "g1"), ("", "g1"), ("", "g1")]:
        assert len(view(plugin, "看mfy", sender=sender, origin=origin).sent) == 1
    assert len(view(plugin, "看mfy", sender="a").sent) == 1
    assert len(view(plugin, "看mfy", sender="a").sent) == 2


def test_explicit_multiple_view_resets_streak_and_does_not_hint():
    plugin = make_plugin()
    assert len(view(plugin, "看mfy").sent) == 1
    assert len(view(plugin, "看mfy").sent) == 1
    assert len(view(plugin, "看mfy 5").sent) == 5
    assert len(view(plugin, "看mfy").sent) == 1
    assert len(view(plugin, "看mfy").sent) == 1
    assert len(view(plugin, "看mfy").sent) == 2


def test_same_message_dispatched_via_two_handlers_counts_once():
    plugin = make_plugin()
    event = Event("/看mfy", message_id="111")
    asyncio.run(plugin.handle_gallery_message(event))
    asyncio.run(plugin.cmd_look(event))
    assert len(event.sent) == 2  # existing sends; no duplicate hint
    assert len(view(plugin, "/看mfy", message_id="112").sent) == 1
    assert len(view(plugin, "/看mfy", message_id="113").sent) == 2


def test_tip_send_failure_does_not_interrupt_normal_browsing():
    plugin = make_plugin()
    for _ in range(2):
        view(plugin, "看mfy")
    event = Event("看mfy")

    async def send(result):
        if result[0] == "text":
            raise RuntimeError("hint send failed")
        event.sent.append(result)

    event.send = send
    asyncio.run(plugin.handle_gallery_message(event))
    assert event.stopped and len(event.sent) == 1 and event.sent[0][0] == "image"


def test_config_enabled_by_default():
    import json
    schema = json.loads(Path("_conf_schema.json").read_text())
    assert schema["view_hint_enabled"]["type"] == "bool"
    assert schema["view_hint_enabled"]["default"] is True
