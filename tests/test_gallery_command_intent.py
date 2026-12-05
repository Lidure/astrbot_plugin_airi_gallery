"""Make bare 看/看看 commands safe in normal conversation."""
import __future__
import ast
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from gallery_commands import (
    match_view_command,
    match_view_all_command,
    parse_view_target,
    parse_delete_command,
    sanitize_component,
    should_handle_gallery_category_view,
)


CATEGORIES = ["airi", "猫羽雫", "miku", "mfy"]
ALIASES = {"爱莉": "airi", "小猫": "猫羽雫"}


@pytest.mark.parametrize(
    ("command", "category", "expected"),
    [
        ("看airi", "airi", True),
        ("看看爱莉", "爱莉", True),
        ("看小猫", "小猫", True),
        ("看knd图片", "knd图片", False),
        ("看看knd图片", "knd图片", False),
        ("看不存在分类", "不存在分类", False),
        ("看全部knd图片", "knd图片", False),
        ("/看不存在", "不存在", True),
        ("/看全部不存在", "不存在", True),
        ("/看knd图片", "knd图片", True),
        ("/看看knd图片", "knd图片", True),
        ("看人家说，类似于把你的脸ai到美钞上，然后说你是dcz",
         "人家说，类似于把你的脸ai到美钞上，然后说你是dcz", False),
        ("看人家说你是dcz", "人家说你是dcz", False),
        ("看看这张图片", "这张图片", False),
        ("看你的图片", "你的图片", False),
        ("看看能不能发图", "能不能发图", False),
        ("看一个并不存在的分类，但是不知道如何处理", "一个并不存在的分类，但是不知道如何处理", False),
        ("看这事到底是为什么", "这事到底是为什么", False),
        ("看" + "长" * 26 + "图片", "长" * 26 + "图片", False),
    ],
)
def test_gallery_view_intent_filter(command, category, expected):
    assert should_handle_gallery_category_view(command, category, CATEGORIES, ALIASES) is expected


def compile_main_methods(*names):
    tree = ast.parse(Path("main.py").read_text(encoding="utf-8"))
    cls = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "Main")
    nodes = []
    for node in cls.body:
        if getattr(node, "name", None) in names:
            node.decorator_list = []
            nodes.append(node)
    assert set(names) == {node.name for node in nodes}
    module = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(module)
    scope = {
        "re": re,
        "DEFAULT_CATEGORY": "default",
        "_sanitize_component": sanitize_component,
        "_parse_gallery_view_target": parse_view_target,
        "_parse_gallery_delete_command": parse_delete_command,
        "_should_handle_gallery_category_view": should_handle_gallery_category_view,
    }
    exec(compile(module, "main.py", "exec", flags=__future__.annotations.compiler_flag), scope)
    return scope


def plugin_stub(mode="no_prefix"):
    return SimpleNamespace(
        _replace_command_aliases=lambda text: text,
        view_command_mode=mode,
        _match_view_command=lambda text: match_view_command(text, use_prefix=mode == "prefix"),
        _match_view_all_command=lambda text: match_view_all_command(text, use_prefix=mode == "prefix"),
        _resolve_alias=lambda name: ALIASES.get(name, name),
        _list_category_names=lambda: CATEGORIES,
        category_aliases=ALIASES,
    )


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("看人家说，类似于把你的脸ai到美钞上，然后说你是dcz", None),
        ("看看这张图片", None),
        ("看你怎么说", None),
        ("看knd图片", None),
        ("看看knd图片 3", None),
        ("看看爱莉", ("view_category", "airi")),
        ("看小猫", ("view_category", "猫羽雫")),
        ("看airi", ("view_category", "airi")),
        ("看不存在分类", None),
        ("看全部knd图片", None),
        ("/看全部knd图片", ("view_all_category", "knd图片")),
        ("/看knd图片", ("view_category", "knd图片")),
        ("/看看knd图片 3", ("view_multiple", ("knd图片", 3))),
        ("/看不存在分类", ("view_category", "不存在分类")),
        ("/看airi", ("view_category", "airi")),
        ("看全部爱莉", ("view_all_category", "airi")),
        ("/看陌生", ("view_category", "陌生")),
        ("看陌生", None),
        ("看看123", ("view_number", 123)),
        ("看100-103", ("view_range", (100, 103))),
    ],
)
def test_full_main_parser_avoids_false_positive_in_chat(message, expected):
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub(), message) == expected


def test_prefix_only_mode_remains_strict():
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub("prefix"), "看knd图片") is None
    assert parse_action(plugin_stub("prefix"), "/看knd图片") == ("view_category", "knd图片")


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        ("cmd_look", "看人家说，类似于把你的脸ai到美钞上，然后说你是dcz"),
        ("cmd_look", "看看这张图片"),
        ("cmd_view_all", "看全部的话，应该再试试"),
    ],
)
def test_registered_command_handlers_do_not_upgrade_chat_to_slash(handler, message):
    method = compile_main_methods(handler)[handler]
    seen = []
    plugin = SimpleNamespace(
        _strip_at_prefix=lambda raw: raw,
        _event_gallery_command_text=lambda event: event.message_str,
        _parse_action=lambda raw: seen.append(raw) or None,
    )
    event = SimpleNamespace(message_str=message)
    asyncio.run(method(plugin, event))
    assert seen == [message]


def test_duplicate_number_repair_requires_explicit_slash():
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub(), "/修复编号冲突") == ("repair_duplicate_numbers", None)
    assert parse_action(plugin_stub(), "修复编号冲突") is None


@pytest.mark.parametrize("allowed", [True, False])
def test_duplicate_number_repair_admin_only(allowed):
    from unittest.mock import AsyncMock, Mock

    handler = compile_main_methods("cmd_repair_duplicate_numbers")["cmd_repair_duplicate_numbers"]
    result = {"ok": True, "renamed": 1, "mapping": [("a/1.png", "a/2.png")]}
    plugin = SimpleNamespace(
        _event_gallery_command_text=lambda _: "/修复编号冲突",
        _is_allowed=lambda _: allowed,
        _repair_duplicate_numbers=AsyncMock(return_value=result),
        _format_duplicate_repair_report=Mock(return_value="修复完成"),
    )
    event = SimpleNamespace(send=AsyncMock(), plain_result=lambda text: text, stop_event=Mock())
    asyncio.run(handler(plugin, event))
    if allowed:
        plugin._repair_duplicate_numbers.assert_awaited_once()
        assert event.send.await_args.args == ("修复完成",)
    else:
        plugin._repair_duplicate_numbers.assert_not_awaited()
        assert event.send.await_args.args == ("没有权限执行此操作。",)


@pytest.mark.parametrize("mode", ["no_prefix", "prefix"])
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("#123", ("view_number", 123)),
        ("# 123", ("view_number", 123)),
        ("＃１２３", ("view_number", 123)),
        ("/#123", ("view_number", 123)),
        ("#123 - 125", ("view_range", (123, 125))),
        ("#123 - #125", ("view_range", (123, 125))),
        ("#123至125", ("view_range", (123, 125))),
    ],
)
def test_explicit_hash_shortcut_is_available_in_both_view_modes(mode, message, expected):
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub(mode), message) == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("看123 - 125", ("view_range", (123, 125))),
        ("查看123", ("view_number", 123)),
        ("查看 #123", ("view_number", 123)),
        ("看123－125", ("view_range", (123, 125))),
        ("看123到125", ("view_range", (123, 125))),
        ("查看123 至 125", ("view_range", (123, 125))),
        ("查看mfy", ("view_category", "mfy")),
        ("查看全部mfy", ("view_all_category", "mfy")),
        ("查看所有 爱莉", ("view_all_category", "airi")),
        ("看看全部mfy", ("view_all_category", "mfy")),
        ("看看所有mfy", ("view_all_category", "mfy")),
        ("看mfy 3张", ("view_multiple", ("mfy", 3))),
        ("查看爱莉 3 张", ("view_multiple", ("airi", 3))),
        ("查看随机图片 3张", ("random_category_images", 3)),
        ("看随机图片3", ("random_category_images", 3)),
        ("/抽表情3张", ("random_draw", 3)),
        ("/抽表情 3 张", ("random_draw", 3)),
        ("查看最近上传 5张", ("view_recent", 5)),
        ("看最近10", ("view_recent", 10)),
        ("/查看画廊", ("list_categories", None)),
    ],
)
def test_browsing_compatibility_maps_to_existing_actions(message, expected):
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub(), message) == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("查看123", None),
        ("/查看123", ("view_number", 123)),
        ("查看全部mfy", None),
        ("/查看全部mfy", ("view_all_category", "mfy")),
        ("看看全部mfy", None),
        ("/看看全部mfy", ("view_all_category", "mfy")),
        ("查看随机图片3", None),
        ("/查看随机图片3", ("random_category_images", 3)),
        ("看mfy 3张", None),
        ("/看mfy 3张", ("view_multiple", ("mfy", 3))),
    ],
)
def test_compatibility_keeps_slash_prefix_for_word_commands(message, expected):
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub("prefix"), message) == expected


@pytest.mark.parametrize("mode", ["no_prefix", "prefix"])
@pytest.mark.parametrize(
    "message",
    [
        "#123 哈哈", "#mfy", "##123", "#123 456", "#123-",
        "今天的编号是 #123", "#123，看看", "查看一下这个问题",
        "查看全部文件有什么用", "看看全部人的意见", "查看不存在的分类",
        "删除123", "#删除123", "#修复编号冲突", "抽表情3张",
    ],
)
def test_shortcuts_never_turn_unrelated_chat_or_management_words_into_actions(mode, message):
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    assert parse_action(plugin_stub(mode), message) is None


def test_existing_contribution_command_does_not_become_a_category_view():
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    plugin = plugin_stub()
    plugin._list_category_names = lambda: ["贡献", "画廊", "mfy"]
    assert parse_action(plugin, "/查看贡献") is None
    assert parse_action(plugin, "查看贡献") is None
    assert parse_action(plugin, "/查看画廊") == ("list_categories", None)


@pytest.mark.parametrize(
    ("raw", "processed", "mode", "expected"),
    [
        ("#123", "#123", "no_prefix", ("number", 123)),
        ("#123", "123", "prefix", ("number", 123)),
        ("＃123", "123", "prefix", ("number", 123)),
        ("#看mfy", "看mfy", "no_prefix", None),
        ("#123\n-125", "#123\n-125", "no_prefix", None),
        ("/#123", "#123", "prefix", ("number", 123)),
        ("/查看全部mfy", "查看全部mfy", "prefix", ("all", "mfy")),
        ("看123 - 125", "看123 - 125", "no_prefix", ("range", (123, 125))),
        ("#123 哈哈", "#123 哈哈", "no_prefix", None),
        ("查看全部mfy", "查看全部mfy", "prefix", None),
    ],
)
def test_compatibility_routes_real_event_and_stops_llm_only_when_recognized(raw, processed, mode, expected):
    from gallery_commands import strip_at_prefix

    methods = compile_main_methods("_event_gallery_command_text", "_parse_action", "handle_gallery_message")
    plugin = plugin_stub(mode)
    plugin._strip_at_prefix = strip_at_prefix
    plugin._event_gallery_command_text = lambda event: methods["_event_gallery_command_text"](plugin, event)
    plugin._parse_action = lambda text: methods["_parse_action"](plugin, text)
    calls = []
    stopped = []

    async def number(event, index):
        calls.append(("number", index))

    async def view_all(event, category):
        calls.append(("all", category))

    async def view_range(event, start, end):
        calls.append(("range", (start, end)))

    async def category(event, name):
        calls.append(("category", name))

    plugin._handle_view_category = category
    plugin._handle_view_number = number
    plugin._handle_view_all_category = view_all
    plugin._handle_view_range = view_range
    event = SimpleNamespace(
        message_str=processed, message_obj=SimpleNamespace(message_str=raw),
        stop_event=lambda: stopped.append(True),
    )
    asyncio.run(methods["handle_gallery_message"](plugin, event))
    assert calls == ([expected] if expected else [])
    assert stopped == ([True] if expected else [])


@pytest.mark.parametrize(
    ("mode", "message", "expected"),
    [
        ("no_prefix", "看mfy3", ("view_multiple", ("mfy", 3))),
        ("no_prefix", "看mfy3张", ("view_multiple", ("mfy", 3))),
        ("no_prefix", "查看mfy3 张", ("view_multiple", ("mfy", 3))),
        ("no_prefix", "看看mfy 3", ("view_multiple", ("mfy", 3))),
        ("no_prefix", "看mfy３张", ("view_multiple", ("mfy", 3))),
        ("no_prefix", "/看mfy12", ("view_multiple", ("mfy", 12))),
        ("no_prefix", "看爱莉5", ("view_multiple", ("airi", 5))),
        ("no_prefix", "查看小猫4张", ("view_multiple", ("猫羽雫", 4))),
        ("no_prefix", "看mfy0", ("view_multiple", ("mfy", 0))),
        ("no_prefix", "看mfy99", ("view_multiple", ("mfy", 99))),
        ("prefix", "/看mfy3", ("view_multiple", ("mfy", 3))),
        ("prefix", "/查看爱莉5张", ("view_multiple", ("airi", 5))),
        ("prefix", "看mfy3", None),
        ("no_prefix", "看不认识的分类3", None),
        ("no_prefix", "/看不认识的分类3", ("view_category", "不认识的分类3")),
        ("no_prefix", "看人家说3张", None),
        ("no_prefix", "看mfy3是什么", None),
        ("no_prefix", "看123", ("view_number", 123)),
        ("no_prefix", "#123", ("view_number", 123)),
        ("no_prefix", "看123 - 125", ("view_range", (123, 125))),
        ("no_prefix", "看随机图片3", ("random_category_images", 3)),
        ("no_prefix", "看最近3", ("view_recent", 3)),
    ],
)
def test_compact_category_view_intent(mode, message, expected):
    parse = compile_main_methods("_parse_action")["_parse_action"]
    assert parse(plugin_stub(mode), message) == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("看mfy3", ("view_category", "mfy3")),
        ("看mfy3 2", ("view_multiple", ("mfy3", 2))),
        ("看mfy33", ("view_multiple", ("mfy3", 3))),
        ("看mfy33张", ("view_multiple", ("mfy3", 3))),
        ("看mfy3张", ("view_category", "mfy3张")),
        ("看爱莉2", ("view_category", "airi")),
        ("看爱莉23", ("view_multiple", ("airi", 3))),
        ("看不存在别名3", None),
        ("/看链式别名3", ("view_category", "链式别名3")),
        ("看全部mfy3", ("view_all_category", "mfy3")),
        ("看全部mfy33", None),
        ("看123", ("view_number", 123)),
    ],
)
def test_compact_view_prefers_exact_name_then_longest_known_prefix(message, expected):
    parse = compile_main_methods("_parse_action")["_parse_action"]
    plugin = plugin_stub()
    categories = CATEGORIES + ["mfy3", "mfy3张", "123"]
    aliases = {**ALIASES, "爱莉2": "airi", "不存在别名": "缺失分类", "链式别名": "爱莉"}
    plugin._list_category_names = lambda: categories
    plugin.category_aliases = aliases
    plugin._resolve_alias = lambda name: aliases.get(name, name)
    assert parse(plugin, message) == expected


@pytest.mark.parametrize("mode", ["no_prefix", "prefix"])
@pytest.mark.parametrize("command", ["查看贡献榜", "/查看贡献榜", "查看贡献排行", "/查看贡献排行"])
def test_contribution_leaderboard_is_not_a_category_view(mode, command):
    parse_action = compile_main_methods("_parse_action")["_parse_action"]
    plugin = plugin_stub(mode)
    plugin._list_category_names = lambda: ["贡献榜", "贡献排行"]
    assert parse_action(plugin, command) is None
