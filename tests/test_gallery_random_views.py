"""Random browse history: TTL, scope isolation, concurrent requests and transport."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from gallery_random_views import RecentRandomViews
from test_gallery_view_feedback import compile_main_methods
from test_gallery_view_hints import Clock, Event, make_plugin, view

A = ("g1", "u1")
B = ("g1", "u2")
C = ("g2", "u1")


def files(n, category="mfy", offset=0):
    return [Path(f"/gallery/{category}/{i}.png") for i in range(offset, offset + n)]


def draw(tracker, scope, images, count):
    reservation = tracker.reserve(scope, images, count)
    tracker.finish(reservation, reservation.paths)
    return reservation.paths


def test_fresh_first_then_oldest_and_no_duplicates():
    clock = Clock()
    tracker = RecentRandomViews(clock=clock)
    images = files(13)
    first = set(draw(tracker, A, images, 5))
    clock.now += 1
    second = set(draw(tracker, A, images, 5))
    assert first.isdisjoint(second)
    clock.now += 1
    third = draw(tracker, A, images, 5)
    assert len(third) == len(set(third)) == 5
    assert set(third[:3]) == set(images) - first - second
    assert set(third[3:]) <= first
    clock.now += 1
    # Fresh files exhausted; the three earliest files not yet reused go first.
    assert set(draw(tracker, A, images, 3)) == first - set(third)


def test_single_and_batch_share_scope_but_not_other_users_or_groups():
    tracker = RecentRandomViews()
    images = files(5)
    first = draw(tracker, A, images, 1)
    for scope in (B, C, None):
        assert set(draw(tracker, scope, first, 1)) == set(first)
    assert set(draw(tracker, A, images, 4)) == set(images) - set(first)


def test_expiry_is_per_file_and_window_is_rolling():
    clock = Clock()
    tracker = RecentRandomViews(clock=clock)
    images = files(4)
    first = draw(tracker, A, images, 2)
    clock.now += 100
    second = draw(tracker, A, images, 2)
    assert set(first).isdisjoint(second)
    clock.now += 200
    assert set(draw(tracker, A, images, 2)) == set(first)


def test_deleted_files_and_shared_path_candidates_are_safe():
    tracker = RecentRandomViews()
    images = files(3)
    draw(tracker, A, images, 3)
    new = files(1, offset=3)[0]
    available = [images[2], new, new]
    result = draw(tracker, A, available, 100)
    assert result == [new, images[2]]  # new upload first; deleted files never selected


def test_separate_pending_reservations_then_partial_failure():
    tracker = RecentRandomViews()
    images = files(6)
    r1 = tracker.reserve(A, images, 3)
    r2 = tracker.reserve(A, images, 3)
    assert set(r1.paths).isdisjoint(r2.paths)
    tracker.finish(r1, r1.paths[:1])
    tracker.finish(r2, r2.paths)
    assert set(draw(tracker, A, images, 2)) == set(r1.paths[1:])
    assert not tracker._entries[A].pending


def test_small_pool_pending_reuse_is_reference_counted():
    tracker = RecentRandomViews()
    images = files(2)
    r1 = tracker.reserve(A, images, 2)
    r2 = tracker.reserve(A, images, 2)
    tracker.finish(r1, [])
    assert set(tracker._entries[A].pending) == set(images)
    tracker.finish(r2, images)
    assert not tracker._entries[A].pending
    assert set(tracker._entries[A].recent) == set(images)


def test_history_budget_and_scope_eviction_preserve_active_reservations():
    tracker = RecentRandomViews(scope_capacity=2, history_capacity=3)
    images = files(4)
    r1 = tracker.reserve(A, images, 2)
    draw(tracker, B, images, 4)
    assert sum(len(s.recent) for s in tracker._entries.values()) == 3
    r2 = tracker.reserve(C, images, 2)
    assert set(tracker._entries) == {A, C}
    untracked = tracker.reserve(B, images, 2)
    assert untracked.state is None  # full of in-flight requests
    tracker.finish(r1, r1.paths)
    tracker.finish(r2, r2.paths)
    assert sum(len(s.recent) for s in tracker._entries.values()) <= 3
    assert all(not state.pending for state in tracker._entries.values())


def test_command_integration_alias_compact_single_and_global_draw():
    plugin = make_plugin(available=26, enabled=False)
    # The hint toggle must not disable the independent random-view tracker.
    events = [view(plugin, cmd) for cmd in ("看mfy 5", "看mfy5", "查看mfy 10", "看mfy", "/抽表情 5")]
    sent = [path for event in events for kind, path in event.sent if kind == "image"]
    assert [len(event.sent) for event in events] == [5, 5, 10, 1, 5]
    assert len(sent) == len(set(sent)) == 26
    # Aliases resolve to the actual file pool; no separate history by spelling.
    first, second = [view(plugin, cmd) for cmd in ("看airi 5", "看爱莉5")]
    assert set(first.sent).isdisjoint(second.sent)


def test_filtered_random_command_and_full_draw_share_history():
    plugin = make_plugin(available=10)
    images = files(10, "airi图片")
    plugin._list_category_names = lambda: ["airi图片"]
    plugin._iter_category_images = lambda category: images
    plugin._iter_image_files = lambda: images

    async def run():
        a, b = Event("看随机图片 5"), Event("/抽表情 5")
        await plugin._handle_random_category_images(a, 5)
        await plugin._handle_random_draw(b, 5)
        assert len(a.sent) == len(b.sent) == 5
        assert set(a.sent).isdisjoint(b.sent)

    asyncio.run(run())


def test_disabled_or_unidentified_scope_is_stateless():
    plugin = make_plugin(available=9)
    plugin.view_repeat_avoidance_enabled = False
    view(plugin, "看mfy 5")
    assert not plugin._recent_random_views._entries
    plugin.view_repeat_avoidance_enabled = True
    view(plugin, "看mfy 5", sender="")
    assert not plugin._recent_random_views._entries


def test_concurrent_batch_handler_reserves_before_await():
    plugin = make_plugin(available=12)
    first_entered = asyncio.Event()
    release_first = asyncio.Event()
    a, b = Event("看mfy 5"), Event("看mfy 5")

    async def delayed_send(result):
        a.sent.append(result)
        if not first_entered.is_set():
            first_entered.set()
            await release_first.wait()

    a.send = delayed_send

    async def run():
        first = asyncio.create_task(plugin._handle_view_multiple(a, "mfy", 5))
        await first_entered.wait()
        await plugin._handle_view_multiple(b, "mfy", 5)
        release_first.set()
        await first

    asyncio.run(run())
    assert len(a.sent) == len(b.sent) == 5
    assert set(a.sent).isdisjoint(b.sent)


@pytest.mark.parametrize("mode", ["single", "forward"])
def test_real_transport_partial_failure_records_only_success(monkeypatch, mode):
    plugin = make_plugin(available=2)
    plugin.view_forward_threshold = 2 if mode == "forward" else 51
    methods = compile_main_methods("_send_as_single", "_send_as_forward")
    methods["Image"] = SimpleNamespace(fromFileSystem=lambda path: path)
    monkeypatch.setitem(sys.modules, "astrbot.api.message_components", SimpleNamespace(
        Node=lambda **fields: fields, Nodes=lambda nodes: nodes,
    ))
    plugin._send_as_single = methods["_send_as_single"].__get__(plugin)
    plugin._send_as_forward = methods["_send_as_forward"].__get__(plugin)
    event = Event("看mfy 2")
    event.make_result = lambda: SimpleNamespace(file_image=lambda path: None)
    event.chain_result = lambda x: ("forward", x)
    failed = "/gallery/mfy/1.png"

    async def send(result):
        if result != ("image", "/gallery/mfy/0.png"):
            raise RuntimeError("simulated transport failure")
        event.sent.append(result)

    event.send = send
    asyncio.run(plugin._handle_view_multiple(event, "mfy", 2))
    assert event.sent == [("image", "/gallery/mfy/0.png")]
    next_event = Event("看mfy")
    asyncio.run(plugin._handle_view_category(next_event, "mfy"))
    assert next_event.sent == [("image", failed)]


def test_failed_single_request_releases_reservation():
    plugin = make_plugin(available=3)
    event = Event("看mfy")

    async def fail(result):
        raise RuntimeError("simulated send failure")

    event.send = fail
    with pytest.raises(RuntimeError):
        asyncio.run(plugin._handle_view_category(event, "mfy"))
    state = next(iter(plugin._recent_random_views._entries.values()))
    assert not state.recent and not state.pending


def test_explicit_number_still_sends_exact_requested_file():
    plugin = make_plugin(available=2)
    first = view(plugin, "看mfy").sent[0][1]
    plugin._find_by_index = lambda index: Path(first)
    handler = compile_main_methods("_handle_view_number")["_handle_view_number"]
    for _ in range(2):
        event = Event("#123")
        asyncio.run(handler(plugin, event, 123))
        assert event.sent == [("image", first)]


def test_config_enabled_by_default():
    schema = json.loads(Path("_conf_schema.json").read_text())
    assert schema["view_repeat_avoidance_enabled"]["type"] == "bool"
    assert schema["view_repeat_avoidance_enabled"]["default"] is True


@pytest.mark.parametrize("count", [0, 1, 2, 3, 5])
def test_single_transport_sends_one_message_per_image_in_order(count):
    method = compile_main_methods("_send_as_single")["_send_as_single"]
    event = Event("看mfy")
    paths = files(count)
    sent = asyncio.run(method(None, event, paths))
    assert sent == paths
    assert event.sent == [("image", str(path)) for path in paths]
