"""Rendering tests for the read-only contribution leaderboard poster."""
import io
from pathlib import Path

import pytest
from PIL import Image

from gallery_contributions import QQContributionStore, contribution_display_label
from gallery_contribution_poster import render_contribution_leaderboard
from gallery_contribution_profiles import ContributionProfile


@pytest.mark.parametrize("counts", [[], [3], [7, 7], [12, 9, 4], [90, 59, 38, 24, 7, 6, 1, 1],
                                    [100, 99, 98, 97, 96, 95, 94, 93, 92, 91, 90, 89]])
def test_poster_all_board_sizes(tmp_path, counts):
    store = QQContributionStore(tmp_path / "stats.json")
    for i, count in enumerate(counts):
        store.add(str(1000000000 + i), count)
    board = store.leaderboard(str(1000000000 + max(0, len(counts) - 1)))
    before = store.path.read_bytes() if store.path.exists() else None
    path = render_contribution_leaderboard(
        board, str(1000000000 + max(0, len(counts) - 1)), tmp_path / "poster.png",
        decoration_path=Path("assets/contribution_mascot.webp"),
    )
    assert path == tmp_path / "poster.png"
    with Image.open(path) as im:
        im.load()
        assert im.format == "PNG" and im.mode == "RGB"
        assert im.width == 1000
        assert 700 <= im.height <= 1850
        assert len(im.getcolors(maxcolors=1000000)) > 100
    assert (store.path.read_bytes() if store.path.exists() else None) == before


def test_poster_handles_opaque_long_and_large_labels_without_raw_id(tmp_path):
    store = QQContributionStore(tmp_path / "stats.json")
    opaque = "secret-official-id" * 6
    store.add(opaque, 9999999999999999)
    store.add("9" * 128, 100000000)
    assert opaque not in contribution_display_label(opaque)
    assert contribution_display_label("123456789") == "QQ 123456789"
    board = store.leaderboard(opaque)
    path = render_contribution_leaderboard(board, opaque, tmp_path / "poster.png",
                                         decoration_path=tmp_path / "missing.png")
    with Image.open(path) as im:
        im.load()
        assert im.size[0] == 1000


def test_poster_draws_cached_avatar_in_crowned_frame(tmp_path):
    store = QQContributionStore(tmp_path / "stats.json")
    store.add("12345678", 42)
    avatar = io.BytesIO()
    Image.new("RGB", (160, 160), "#18D45C").save(avatar, "JPEG")
    board = store.leaderboard("12345678")
    output = render_contribution_leaderboard(
        board, "12345678", tmp_path / "avatar.png",
        profiles={"12345678": ContributionProfile("超长昵称" * 15, avatar.getvalue())},
        decoration_path=Path("assets/contribution_mascot.webp"))
    with Image.open(output) as im:
        r, g, b = im.getpixel((500, 494))
        assert g > 170 and r < 80 and b < 130


def test_corrupt_cached_avatar_does_not_break_poster(tmp_path):
    store = QQContributionStore(tmp_path / "stats.json")
    store.add("12345678", 1)
    board = store.leaderboard("12345678")
    out = render_contribution_leaderboard(board, "12345678", tmp_path / "fallback.png",
        profiles={"12345678": ContributionProfile("昵称", b"corrupt")})
    with Image.open(out) as im:
        im.load()
        assert im.width == 1000

def test_poster_uses_simple_contribution_labels(tmp_path, monkeypatch):
    from PIL import ImageDraw

    labels = []
    original = ImageDraw.ImageDraw.text

    def capture(self, xy, text, *args, **kwargs):
        labels.append(text)
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", capture)
    store = QQContributionStore(tmp_path / "stats.json")
    for i in range(4):
        store.add(str(1000000000 + i), i + 1)
    render_contribution_leaderboard(store.leaderboard("1000000000"), "1000000000",
                                    tmp_path / "plain.png")
    assert "画廊贡献榜" in labels
    assert "其他贡献者" in labels
    assert "我的贡献" in labels
    assert not any("荣誉" in label or "殿堂" in label for label in labels)

def test_original_frame_atlas_has_three_clear_portrait_centers():
    from gallery_contribution_poster import FRAME_ATLAS_PATH
    with Image.open(FRAME_ATLAS_PATH) as im:
        assert im.size == (1320, 440)
        assert im.mode == "RGBA"
        for i in range(3):
            cx = i * 440 + 220
            # An unobstructed core prevents artwork from covering QQ portraits.
            assert im.getchannel("A").crop((cx-70,156,cx+70,296)).getextrema() == (0,0)
            assert im.getchannel("A").crop((i*440,0,(i+1)*440,440)).getextrema() == (0,255)
        assert im.crop((0, 0, 440, 440)).tobytes() != im.crop((440, 0, 880, 440)).tobytes()


def test_missing_frame_asset_still_renders_leaderboard(tmp_path, monkeypatch):
    import gallery_contribution_poster as poster
    monkeypatch.setattr(poster, "FRAME_ATLAS_PATH", tmp_path / "missing.webp")
    store = QQContributionStore(tmp_path / "stats.json")
    store.add("12345678", 12)
    result = poster.render_contribution_leaderboard(store.leaderboard("12345678"),
                                                    "12345678", tmp_path / "fallback_frame.png")
    with Image.open(result) as im:
        im.load()
        assert im.width == 1000

def test_stickers_atlas_is_three_transparent_nonempty_poses():
    from gallery_contribution_poster import STICKER_ATLAS_PATH
    with Image.open(STICKER_ATLAS_PATH) as im:
        assert im.size == (864, 288)
        assert im.mode == "RGBA"
        for i in range(3):
            alpha = im.getchannel("A").crop((i*288, 0, (i+1)*288, 288))
            lo, hi = alpha.getextrema()
            assert lo == 0 and hi == 255
            assert alpha.getbbox() is not None
        assert im.crop((0,0,288,288)).tobytes() != im.crop((288,0,576,288)).tobytes()


def test_stickers_combine_with_podium_and_missing_asset_falls_back(tmp_path, monkeypatch):
    from PIL import ImageChops
    import gallery_contribution_poster as poster
    store = QQContributionStore(tmp_path / "stats.json")
    ids = [str(1000000000+i) for i in range(4)]
    for uid,count in zip(ids,[90,59,38,24]):
        store.add(uid,count)
    board = store.leaderboard(ids[3])
    portrait = io.BytesIO()
    Image.new("RGB", (160,160), "#18D45C").save(portrait,"JPEG")
    profiles = {uid: ContributionProfile("昵称",portrait.getvalue()) for uid in ids}
    with_stickers = poster.render_contribution_leaderboard(board, ids[3], tmp_path/"with.png", profiles=profiles)
    monkeypatch.setattr(poster, "STICKER_ATLAS_PATH", tmp_path/"missing.webp")
    without = poster.render_contribution_leaderboard(board,ids[3],tmp_path/"without.png",profiles=profiles)
    with Image.open(with_stickers) as a, Image.open(without) as b:
        assert a.size == b.size
        # Each of the three card visuals differs from the centered fallback.
        for box in [(36,381,336,603),(350,356,650,603),(664,381,964,603)]:
            assert ImageChops.difference(a.crop(box),b.crop(box)).getbbox() is not None
        # Every core and side of the real QQ portraits stays visible despite the
        # decorative character; only the peripheral ornament may intersect.
        for cx,cy in [(233,509),(453,492),(767,509)]:
            for dx,dy in [(0,0),(-40,0),(40,0),(0,35), (48,0), (-48,0)]:
                r,g,bv=a.getpixel((cx+dx,cy+dy))
                assert g>170 and r<80 and bv<130
        # No independent sticker clutter in header, rows, footer or own card.
        for box in [(0,0,1000,349),(0,728,1000,a.height)]:
            assert ImageChops.difference(a.crop(box),b.crop(box)).getbbox() is None
