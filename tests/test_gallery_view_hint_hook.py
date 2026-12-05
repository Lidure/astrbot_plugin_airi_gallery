"""Successful single-category sends reach the contextual hint, not failed sends."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_gallery_view_feedback import FakeEvent, compile_main_methods
from gallery_random_views import RecentRandomViews


@pytest.mark.parametrize('fail', [False, True])
def test_single_category_hint_is_only_after_image_send(fail):
    methods = compile_main_methods('_handle_view_category', '_send_random_view')
    handler = methods['_handle_view_category']
    event = FakeEvent()
    images = [Path('/gallery/mfy/1.png'), Path('/gallery/mfy/2.png')]

    async def hint(event, category, image_count):
        assert event.sent and event.sent[0][0] == 'image'
        assert category == 'mfy' and image_count == 2

    plugin = SimpleNamespace(_iter_category_images=lambda category: images,
                             _maybe_send_view_hint=AsyncMock(side_effect=hint))
    plugin.view_repeat_avoidance_enabled = False
    plugin._recent_random_views = RecentRandomViews()
    plugin._send_random_view = methods['_send_random_view'].__get__(plugin)
    if fail:
        event.send = AsyncMock(side_effect=RuntimeError('send failed'))
        with pytest.raises(RuntimeError, match='send failed'):
            asyncio.run(handler(plugin, event, 'mfy'))
        plugin._maybe_send_view_hint.assert_not_awaited()
    else:
        asyncio.run(handler(plugin, event, 'mfy'))
        plugin._maybe_send_view_hint.assert_awaited_once_with(event, 'mfy', 2)
