"""Soft rose and lilac gallery contribution poster with cached QQ profiles."""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Mapping

try:
    from .gallery_contributions import ContributionLeaderboard, contribution_display_label
    from .gallery_contribution_profiles import ContributionProfile
    from .gallery_rendering import interpolate_color, load_collage_font, supported_rounded_path
except ImportError:
    from gallery_contributions import ContributionLeaderboard, contribution_display_label
    from gallery_contribution_profiles import ContributionProfile
    from gallery_rendering import interpolate_color, load_collage_font, supported_rounded_path


FRAME_ATLAS_PATH = Path(__file__).resolve().parent / "assets" / "contribution_frames.webp"
STICKER_ATLAS_PATH = Path(__file__).resolve().parent / "assets" / "contribution_stickers.webp"


def render_contribution_leaderboard(
    board: ContributionLeaderboard,
    sender_id: str,
    output_path: Path,
    *,
    profiles: Mapping[str, ContributionProfile] | None = None,
    font_path: str | None = None,
    decoration_path: Path | None = None,
) -> Path:
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    profiles = profiles or {}
    width, outer = 1000, 30
    podium, other = board.entries[:3], board.entries[3:]
    section_end = 724 if podium else 560
    if other:
        section_end += 66 + len(other) * 82 + 10
    own_y = section_end + 24
    height = own_y + 178

    canvas = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(canvas)
    ink, muted, rose, gold = "#49303E", "#8E7480", "#AA5276", "#C3904F"
    for y in range(height):
        draw.line((0, y, width, y), fill=interpolate_color(
            (255, 250, 244), (249, 232, 242), y / max(1, height-1)
        ))
    fonts = {}
    # The original artwork is stored as three transparent frames in a single
    # lossless WebP atlas; load once, locally. No external frame provider.
    frame_atlas = None
    if podium:
        try:
            with Image.open(FRAME_ATLAS_PATH) as opened:
                if opened.size == (1320, 440):
                    frame_atlas = opened.convert("RGBA")
        except (OSError, ValueError):
            pass

    # Three original Airi chibi poses for the top-three portrait compositions.
    # Missing/corrupt decorative art never prevents the leaderboard rendering.
    sticker_atlas = None
    try:
        with Image.open(STICKER_ATLAS_PATH) as opened:
            if opened.size == (864, 288):
                sticker_atlas = opened.convert("RGBA")
    except (OSError, ValueError):
        pass

    def sticker(index, cx, cy, size):
        if sticker_atlas is None:
            return False
        tile = sticker_atlas.crop((index * 288, 0, (index + 1) * 288, 288))
        tile = tile.resize((size, size), Image.Resampling.LANCZOS)
        canvas.paste(tile, (cx-size//2, cy-size//2), tile)
        return True

    def font(size, style="regular", value=""):
        effective_path = supported_rounded_path(font_path, value)
        key = size, style, effective_path
        if key not in fonts:
            loaded = None
            if style != "regular" and not effective_path and not os.environ.get("AIRI_GALLERY_FONT_PATH"):
                file = "NotoSerifCJK-Bold.ttc" if style == "serif" else "NotoSansCJK-Bold.ttc"
                for root in ("/usr/share/fonts/opentype/noto", "/usr/share/fonts/truetype/noto"):
                    try:
                        loaded = ImageFont.truetype(str(Path(root)/file), size, index=2)
                        break
                    except OSError:
                        pass
            fonts[key] = loaded or load_collage_font(size, effective_path, text=value) or ImageFont.load_default()
        return fonts[key]

    def text(value, x, y, size, color=ink, *, align="left", max_width=None, style="regular"):
        value = str(value)
        size = int(size)
        minimum = max(14, int(size*.63))
        chosen = font(size, style, value)
        if max_width is not None:
            while size > minimum and draw.textlength(value, font=chosen) > max_width:
                size = max(size-2, minimum)
                chosen = font(size, style, value)
            if draw.textlength(value, font=chosen) > max_width:
                while len(value) > 1 and draw.textlength(value+"…", font=chosen) > max_width:
                    value = value[:-1]
                value += "…"
        left, top, right, bottom = draw.textbbox((0,0), value, font=chosen)
        tw = right-left
        dx = x-(tw/2 if align=="center" else tw if align=="right" else 0)
        draw.text((round(dx-left), y-top), value, fill=color, font=chosen)

    def rr(box, radius=20, fill="white", outline=None, line=1):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=line)

    def grad(box, start, end, radius=24, *, horizontal=False):
        x,y,x2,y2=map(int,box)
        w,h=x2-x+1,y2-y+1
        image=Image.new("RGB",(w,h))
        d=ImageDraw.Draw(image)
        for i in range(w if horizontal else h):
            color=interpolate_color(start,end,i/max(1,(w if horizontal else h)-1))
            d.line((i,0,i,h) if horizontal else (0,i,w,i),fill=color)
        mask=Image.new("L",(w,h),0)
        ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),radius,fill=255)
        canvas.paste(image,(x,y),mask)

    def shadow(box, radius=24):
        x,y,x2,y2=box
        rr((x+3,y+6,x2+3,y2+6),radius,"#E7D0D7")

    def star(x,y,r,c):
        draw.polygon([(x,y-r),(x+r//3,y-r//3),(x+r,y),(x+r//3,y+r//3),
                      (x,y+r),(x-r//3,y+r//3),(x-r,y),(x-r//3,y-r//3)],fill=c)

    def heart(x,y,r,c):
        draw.ellipse((x-r,y-r,x,y),fill=c)
        draw.ellipse((x,y-r,x+r,y),fill=c)
        draw.polygon([(x-r,y-r//2),(x+r,y-r//2),(x,y+r)],fill=c)

    def dot(x,y,r,c):
        draw.ellipse((x-r,y-r,x+r,y+r), fill=c)

    def rim(cx,cy,r,c,w=2):
        draw.ellipse((cx-r,cy-r,cx+r,cy+r),outline=c,width=w)

    def avatar(uid,cx,cy,r,accent,pale,frame=True):
        profile=profiles.get(uid)
        if frame:
            dot(cx,cy,r+9,pale)
            rim(cx,cy,r+9,accent,3)
            rim(cx,cy,r+5,"#FFFDF7",3)
        # Render a portrait or neutral custom heart, never external profile placeholders.
        valid=False
        if profile and profile.avatar:
            try:
                with Image.open(io.BytesIO(profile.avatar)) as src:
                    face=ImageOps.fit(src.convert("RGB"),(r*2,r*2),Image.Resampling.LANCZOS)
                mask=Image.new("L",(r*2,r*2),0)
                ImageDraw.Draw(mask).ellipse((0,0,r*2-1,r*2-1),fill=255)
                canvas.paste(face,(cx-r,cy-r),mask)
                valid=True
            except Exception:
                pass
        if not valid:
            dot(cx,cy,r,pale)
            heart(cx,cy,max(8,r//3),accent)
        rim(cx,cy,r,"#FFFCF8",2)

    def podium_avatar(uid,cx,cy,r,accent,pale,rank):
        # Keep the center of the real QQ avatar clear. In the source SVG the
        # 220x220 frame has its portrait center at (110,113), radius 63.
        if frame_atlas is None:
            avatar(uid,cx,cy,r,accent,pale)
            return
        avatar(uid,cx,cy,r,accent,pale,frame=False)
        index = max(0,min(2,rank-1))
        tile = frame_atlas.crop((index*440,0,(index+1)*440,440))
        size = round(220*r/63)
        tile = tile.resize((size,size),Image.Resampling.LANCZOS)
        canvas.paste(tile,(cx-size//2,cy-round(113*size/220)),tile)

    def names(uid):
        p=profiles.get(uid)
        account=contribution_display_label(uid)
        return (p.nickname,account) if p and p.nickname else (account,"QQ 贡献者")

    # Restrained glitter lattice and delicate border.
    for y in range(20,height,94):
        star(13,y,4,"#DDB7C3"); star(width-13,y+40,4,"#DDB7C3")
    # A soft rose-lilac illustration cover with a fine champagne-gold border.
    hero=(outer,28,width-outer,326)
    shadow(hero,32)
    grad(hero,(255,249,245),(240,219,236),32,horizontal=True)
    rr(hero,32,None,"#CDA581",2)
    rr((outer+8,36,width-outer-8,318),26,None,"#E2BDA5",1)
    for r in (100,116,132):
        rim(811,177,r,"#D9B7CA",1)
    for x,y,r in [(625,72,10),(656,259,8),(938,65,10),(950,268,7),(709,95,4),(899,288,5)]:
        star(x,y,r,"#D3AB85")
    # A delicate cluster of rose-pink glints ties the text and main art together.
    star(520,126,7,"#D9B2C5"); star(590,171,4,"#DFBED0")
    heart(573,100,6,"#E4BACB")
    if decoration_path:
        try:
            with Image.open(decoration_path) as opened:
                art=opened.convert("RGBA")
                art.thumbnail((356,280),Image.Resampling.LANCZOS)
            canvas.paste(art,(810-art.width//2,317-art.height),art)
        except (OSError,ValueError):
            heart(810,168,43,"#F5D4D2")
    else:
        heart(810,168,43,"#F5D4D2")
    rr((57,53,247,87),15,"#F4E0E0")
    text("AIRI  ·  GALLERY",152,63,16,"#98647D",align="center",style="bold",max_width=170)
    text("画廊贡献榜",56,106,60,"#70445C",style="serif",max_width=550)
    text("感谢每一份温柔的分享。",59,179,26,"#966479",max_width=550)
    draw.line((59,218,603,218),fill="#D9B4C3",width=1)
    text(f"{board.contributor_count:,}",59,237,39,"#70445C",style="bold",max_width=220)
    text("累计贡献者",59,284,20,"#966479")
    draw.line((288,238,288,302),fill="#D9B4C3",width=1)
    text(f"{board.total_images:,}",316,237,39,"#70445C",style="bold",max_width=264)
    text("累计成功投稿 · 张",316,284,20,"#966479")

    medals = {
        1: ((255,252,236),(251,231,189),"#C99B43","#80531E","#FBE3A7","#FFF6DF"),
        2: ((252,250,255),(232,229,247),"#A5A0CA","#635B8C","#E9E5FA","#F7F5FF"),
        3: ((255,248,244),(249,222,208),"#C78F78","#925A49","#F6D8CA","#FFF4ED"),
    }

    def heading(title,english,y):
        star(outer+12,y+18,10,gold)
        text(title,outer+34,y,32,ink,style="serif")
        text(english,width-outer,y+8,18,rose,align="right",style="bold")
        draw.line((outer,y+48,width-outer,y+48),fill="#CFA991",width=1)
        star(width//2,y+48,5,gold)

    if podium:
        arranged=[podium[1],podium[0],podium[2]] if len(podium)==3 else list(podium)
        cw,gap=300,14
        x0=(width-(cw*len(arranged)+gap*(len(arranged)-1)))//2
        for i,(rank,uid,count) in enumerate(arranged):
            start,end,accent,dark,pale,light=medals.get(rank,medals[3])
            x=x0+i*(cw+gap)
            y=355 if rank==1 else 380
            box=(x,y,x+cw,721)
            shadow(box,27)
            grad(box,start,end,27)
            rr(box,27,None,accent,2)
            rr((x+8,y+8,x+cw-8,713),22,None,light,2)
            rr((x+16,y+17,x+95,y+50),16,pale)
            text(f"NO. {rank:02d}",x+55,y+24,16,dark,align="center",style="bold")
            if uid==sender_id:
                rr((x+cw-62,y+17,x+cw-17,y+50),16,"#F3CCDC")
                text("你",x+cw-39,y+24,17,rose,align="center",style="bold")
            cx,cy=x+cw//2, y+127
            radius=63 if rank==1 else 59
            if sticker_atlas is not None:
                # Assemble the two visual subjects in the same card. Alternating
                # the silhouette balances the podium; the avatar itself remains
                # entirely clear of the character (only outer ornament may touch).
                pose = podium.index((rank,uid,count))
                sticker_left = len(arranged)==3 and i==0
                portrait_x = x+(197 if sticker_left else 103)
                sticker_x = x+(70 if sticker_left else 230)
                portrait_y = y+(137 if rank==1 else 129)
                # A larger character and slightly smaller portrait frame fill the
                # reserved row. Their opaque bounds do not intersect the portrait.
                radius=59 if rank==1 else 56
                podium_avatar(uid,portrait_x,portrait_y,radius,accent,pale,rank)
                star(sticker_x,y+57,5,accent)
                star(sticker_x-18,y+64,3,accent); star(sticker_x+18,y+64,3,accent)
                sticker(pose,sticker_x,y+(138 if rank==1 else 131),134 if rank==1 else 132)
            else:
                podium_avatar(uid,cx,cy,radius,accent,pale,rank)
            nickname_y,account_y=598,637
            nickname,account=names(uid)
            text(nickname,cx,nickname_y,29,dark,align="center",max_width=cw-30,style="bold")
            text(account,cx,account_y,19,dark,align="center",max_width=cw-30)
            draw.line((x+34,661,x+cw-34,661),fill=accent,width=1)
            text(f"{count:,} 张",cx,671,36,dark,align="center",max_width=cw-40,style="bold")
            star(x+31,690,6,accent); star(x+cw-31,690,6,accent)

        if other:
            heading("其他贡献者","CONTRIBUTORS",748)
            top=board.entries[0][2]
            chart_y=806
            end_y=chart_y+len(other)*82+8
            shadow((outer,chart_y,width-outer,end_y),24)
            rr((outer,chart_y,width-outer,end_y),24,"#FFFCF9","#DCC0C6",2)
            for i,(rank,uid,count) in enumerate(other):
                y=chart_y+4+i*82
                if uid==sender_id:
                    rr((outer+7,y+5,width-outer-7,y+78),17,"#F9E5ED")
                elif i:
                    draw.line((outer+19,y,width-outer-19,y),fill="#EEDFE2",width=1)
                text(f"{rank:02d}",outer+37,y+26,24,rose,align="center",style="bold")
                avatar(uid,outer+94,y+41,26,"#CA94A9","#F8DEE9",False)
                nickname,account=names(uid)
                suffix="（你）" if uid==sender_id else ""
                text(nickname+suffix,outer+135,y+13,26,ink,max_width=339,style="bold")
                text(account,outer+136,y+48,18,muted,max_width=339)
                bar_x,bar_w=532,220
                rr((bar_x,y+34,bar_x+bar_w,y+46),6,"#F2E4E8")
                rw=max(6,round(bar_w*count/top))
                rr((bar_x,y+34,bar_x+rw,y+46),6,"#CE91A8")
                text(f"{count:,} 张",width-outer-22,y+26,27,rose,align="right",max_width=175,style="bold")
    else:
        rr((outer,354,width-outer,556),24,"#FFF9F4","#E7C8CB",2)
        heart(500,409,20,"#D5A1AC")
        text("还没有贡献记录",500,453,34,rose,align="center",style="serif")
        text("欢迎分享喜欢的图片！",500,504,23,muted,align="center")

    own_box=(outer,own_y,width-outer,own_y+119)
    shadow(own_box,24)
    grad(own_box,(255,246,242),(249,221,232),24,horizontal=True)
    rr(own_box,24,None,"#D5A6AA",2)
    rr((outer+18,own_y+22,outer+84,own_y+88),19,"#DDB1BB")
    heart(outer+51,own_y+54,15,"#FFF7EB")
    text("我的贡献",outer+103,own_y+18,23,rose,style="bold")
    rank="暂未上榜" if board.own_rank is None else f"第 {board.own_rank:,} 名"
    text(rank,outer+102,own_y+54,41,ink,max_width=440,style="serif")
    text(f"{board.own_total:,} 张",width-outer-22,own_y+43,44,rose,align="right",max_width=330,style="bold")
    text("感谢每一位分享者  ·  QQ 成功投稿累计统计",width//2,own_y+143,21,muted,align="center",max_width=920)

    output_path=Path(output_path)
    output_path.parent.mkdir(parents=True,exist_ok=True)
    canvas.save(output_path,format="PNG",optimize=True)
    return output_path
