from __future__ import annotations

from pathlib import Path

import gallery_commands as commands
import gallery_rendering as rendering


def _pixel_data(image):
    flattened = getattr(image, "get_flattened_data", None)
    if callable(flattened):
        return flattened()
    return image.getdata()


def test_category_card_entry_uses_folder_name_and_first_image():
    aliases = {
        "爱莉": "airi",
        "桃井爱莉": "airi",
        "猫猫": "shizuku",
    }

    assert commands.build_category_card_entry(
        "airi",
        aliases,
        [Path("airi/1.jpg"), Path("airi/2.jpg")],
    ) == ("airi", 2, Path("airi/1.jpg"))
    assert commands.build_category_card_entry(
        "other",
        aliases,
        [Path("other/3.webp")],
    ) == ("other", 1, Path("other/3.webp"))


def test_category_poster_uses_eight_column_cover_grid(tmp_path):
    from PIL import Image

    entries = []
    colors = [(35 + i * 19, 180 - i * 11, 40 + i * 13) for i in range(9)]
    for i, color in enumerate(colors):
        cover = tmp_path / f"cover-{i}.png"
        Image.new("RGB", (480, 320), color).save(cover)
        entries.append((f"分类{i + 1}", i + 3, cover))

    output = tmp_path / "categories.png"
    rendering.render_category_list_poster(entries, output)

    with Image.open(output).convert("RGB") as poster:
        assert poster.size == (1968, 852)
        for i, color in enumerate(colors):
            row, col = divmod(i, 8)
            # The eighth card remains in row one; the ninth starts row two.
            assert poster.getpixel((144 + col * 240, 260 + row * 344)) == color
        # No enlarged final card and no duplicate thumbnail in unused cells.
        assert poster.getpixel((384, 604)) != colors[-1]


def test_category_thumbnail_preserves_both_edges_of_wide_image(tmp_path):
    from PIL import Image, ImageDraw

    cover = tmp_path / "wide.png"
    image = Image.new("RGB", (1000, 200), (40, 180, 80))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 119, 199), fill=(230, 40, 40))
    draw.rectangle((880, 0, 999, 199), fill=(40, 80, 230))
    image.save(cover)

    output = tmp_path / "wide-poster.png"
    entries = [("A", 8, cover), ("B", 1, None), ("C", 1, None), ("D", 1, None)]
    rendering.render_category_list_poster(entries, output)

    with Image.open(output).convert("RGB") as poster:
        first_cover = poster.crop((42, 158, 246, 362))
        pixels = list(_pixel_data(first_cover))
        assert pixels.count((230, 40, 40)) > 20
        assert pixels.count((40, 80, 230)) > 20


def test_category_counts_have_fixed_aligned_row_and_long_names_fit(tmp_path):
    from PIL import Image

    cover = tmp_path / "plain.png"
    Image.new("RGB", (300, 200), (235, 235, 235)).save(cover)
    output = tmp_path / "aligned-count.png"
    entries = [
        ("A", 8888, cover),
        ("一个非常非常长的分类名称用于检查两行名称不会影响数量的对齐", 1, cover),
        ("C", 2, None),
        ("D", 3, cover),
    ]
    rendering.render_category_list_poster(entries, output)

    with Image.open(output).convert("RGB") as poster:
        for col in range(4):
            x = 32 + col * 240
            count_band = poster.crop((x + 10, 441, x + 214, 470))
            dark_pixels = sum(
                1 for r, g, b in _pixel_data(count_band)
                if r < 150 and g < 150 and b < 170
            )
            assert dark_pixels > 10
            # No text can leak into the gutter between adjacent cards.
            gutter = poster.crop((x + 228, 370, x + 236, 470))
            assert all(r >= 150 and g >= 150 and b >= 170 for r, g, b in _pixel_data(gutter))


def test_numbered_collage_uses_eight_columns_and_preserves_compression(tmp_path):
    from PIL import Image

    images = []
    colors = [(30 + i * 20, 180 - i * 12, 50 + i * 11) for i in range(9)]
    for i, color in enumerate(colors):
        path = tmp_path / f"{101 + i}.png"
        Image.new("RGB", (250, 500) if i % 2 else (500, 250), color).save(path)
        images.append((101 + i, path))

    for compress, scale in ((False, 0.5), (True, 0.5), (True, 0.85)):
        output = tmp_path / f"collage-{compress}-{scale}.png"
        rendering.render_category_collage(
            "测试分类", images, output, compress=compress, scale=scale,
        )
        effective = scale if compress else 1.0
        thumb = max(96, round(220 * effective))
        inset = max(6, round(8 * effective))
        gap = max(8, round(14 * effective))
        outer = max(16, round(28 * effective))
        label_h = max(30, round(38 * effective))
        card_w = thumb + 2 * inset
        card_h = thumb + inset + label_h
        header_h = max(86, round(112 * effective))
        with Image.open(output).convert("RGB") as poster:
            assert poster.size == (outer * 2 + 8 * card_w + 7 * gap,
                                   header_h + 2 * card_h + gap + outer)
            for i, color in enumerate(colors):
                row, col = divmod(i, 8)
                x = outer + col * (card_w + gap)
                y = header_h + row * (card_h + gap)
                assert poster.getpixel((x + card_w // 2, y + inset + thumb // 2)) == color
                band = poster.crop((x + inset, y + inset + thumb, x + card_w - inset, y + card_h))
                assert any(r < 100 and g < 100 and b < 140 for r, g, b in _pixel_data(band))


def test_collage_transparent_and_unreadable_thumbnails_keep_their_cells(tmp_path):
    from PIL import Image, ImageDraw

    icon = tmp_path / "transparent.png"
    image = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((80, 80, 139, 139), fill=(230, 40, 40, 255))
    image.save(icon)
    missing = tmp_path / "missing.png"
    output = tmp_path / "placeholder.png"
    errors = []
    rendering.render_category_collage(
        "分类", [(1, icon), (2, missing)], output,
        on_error=lambda path, exc: errors.append(path),
    )
    assert errors == [missing]
    with Image.open(output).convert("RGB") as poster:
        # Both cells remain fixed; alpha is composited on a light background.
        x, y = 28 + 8, 112 + 8
        assert poster.getpixel((x + 110, y + 110)) == (230, 40, 40)
        assert poster.getpixel((x + 20, y + 20)) == (245, 244, 249)


def test_category_larger_labels_adapt_long_names_and_keep_count_separate(tmp_path):
    from PIL import Image

    cover = tmp_path / "cover.png"
    Image.new("RGB", (250, 250), (240, 240, 240)).save(cover)
    entries = [
        ("爱莉", 1000, cover),
        ("桃井爱莉超长分类名称以及测试数字123456789", 99, cover),
        ("MiKu写真集", 250, cover),
    ]
    draws = []
    original = rendering._draw_centered_text

    def record(drawer, text, font, center_x, center_y, **kwargs):
        # Measure actual glyph bounds rather than assuming font ascenders.
        box = drawer.textbbox((0, 0), text, font=font)
        draws.append((text, font, center_x, center_y, box[2] - box[0], box[3] - box[1]))
        return original(drawer, text, font, center_x, center_y, **kwargs)

    rendering._draw_centered_text = record
    try:
        rendering.render_category_list_poster(entries, tmp_path / "labels.png")
    finally:
        rendering._draw_centered_text = original

    assert len({d[2] for d in draws}) == 3
    for center_x in sorted({d[2] for d in draws}):
        labels = [d for d in draws if d[2] == center_x]
        count = labels[-1]
        names = labels[:-1]
        assert 1 <= len(names) <= 2
        assert all(name[4] <= 200 for name in names)
        assert all(name[3] + name[5] / 2 < count[3] - count[5] / 2 for name in names)
        assert count[3] == 455
        assert count[3] + count[5] / 2 < 476
        assert count[4] <= 200
    short = next(d for d in draws if d[0] == "爱莉")
    # Fonts use nominal 27px for names and 23px for counts, with the shared
    # rounded font optionally scaled by its loader.
    assert getattr(short[1], "size", 27) >= 27
    assert getattr(next(d for d in draws if d[0] == "1000 张")[1], "size", 23) >= 23
