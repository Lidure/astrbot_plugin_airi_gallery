from types import SimpleNamespace
import pytest
from gallery_at_routing import parse_natural_view, direct_at_text, CommandHintCooldown, command_for

C = ["桃井爱莉图片", "miku", "猫猫", "mfy3"]
A = {"爱莉": C[0], "咪库": "miku", "失效": "不存在"}
@pytest.mark.parametrize("text, expected", [
    ("查看画廊", ("list_categories", None)),
    ("来几张爱莉", ("view_multiple", (C[0], 3))),
    ("发5张爱莉", ("view_multiple", (C[0], 5))),
    ("爱莉来三张", ("view_multiple", (C[0], 3))),
    ("给我看看爱莉", ("view_category", C[0])),
    ("来几个表情包", ("random_draw", 3)),
    ("发两张咪库的图片", ("view_multiple", ("miku", 2))),
    ("来点爱莉", ("view_multiple", (C[0], 3))),
    ("看mfy3", ("view_category", "mfy3")),
    ("来二十张猫猫", ("view_multiple", ("猫猫", 20))),
    ("你觉得爱莉可爱吗", None),
    ("介绍一下爱莉", None),
    ("来几张不存在角色", None),
    ("来几张失效", None),
    ("看爱莉是什么意思", None),
    ("删除分类", None),
    ("/删除123", None),
    ("来几张爱莉然后讲个笑话", None),
    ("我想看爱莉，为什么呢", None),
    ("发0张爱莉", None),
    ("来几张爱莉？", None),
])
def test_natural(text, expected):
    assert parse_natural_view(text, C, A) == expected

class At:
    def __init__(self, qq): self.qq = qq
class Plain:
    def __init__(self, text): self.text = text
def event(parts):
    return SimpleNamespace(get_messages=lambda: parts, get_self_id=lambda: "42")

def test_real_leading_at():
    assert direct_at_text(event([At(42), Plain("来几张"), Plain("爱莉")]), At, Plain) == "来几张爱莉"
    for parts in ([At(12), Plain("来几张爱莉")], [Plain("聊天"), At(42), Plain("看爱莉")], [At(42), Plain("看爱莉"), object()], [Plain("@42 看爱莉")]):
        assert direct_at_text(event(parts), At, Plain) is None

def test_cooldown():
    now = [0]
    tracker = CommandHintCooldown(clock=lambda: now[0], capacity=2)
    assert tracker.claim(("g", "u"), 30)
    assert not tracker.claim(("g", "u"), 30)
    assert tracker.claim(("g", "v"), 30)
    assert not tracker.claim(("g", "w"), 30)
    now[0] = 30
    assert tracker.claim(("g", "w"), 30)
    assert not tracker.claim(None, 30)
    assert not tracker.claim(("g", "u"), 30, 0)

def test_command():
    assert command_for("爱莉", 3, "/") == "/看爱莉 3"
    assert command_for("爱莉", 1, "") == "看爱莉"
    assert command_for("", 4, "") == "/抽表情 4"
