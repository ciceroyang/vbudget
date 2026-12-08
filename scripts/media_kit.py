"""README 图片的共用渲染底座。

四件事在这里统一，免得两个生成器各写一套、最后风格打架：

1. **超采样**：所有绘制都在 2× 画布上做，最后 LANCZOS 缩到目标尺寸。
   直接按目标尺寸画中文字，笔画会发虚、圆角会出锯齿；2× 画再缩小才干净。
2. **字体查找**：Windows / macOS / Linux 各有一份候选，找不到就退回 PIL 默认字体。
3. **调色板**：一个中性阶梯 + 一个强调色。整段动图里只有「强调」和「警示」两种彩色，
   其余全是灰阶 —— 颜色用来指路，不用来装饰。
4. **版面**：``kicker`` / ``progress`` / 卡片边框的共用画法，保证每帧的栅格一致。

坐标一律用「逻辑像素」（1200×675 那套），``Canvas`` 内部乘 ``SS``。
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

#: 超采样倍数：画在 2× 画布上，输出时缩回逻辑尺寸
SS = 2

#: 输出尺寸相对逻辑尺寸的比例。0.85 让 GIF 少 28% 的像素，README 里按 880px 宽显示时看不出差别
OUT_SCALE = 0.85

W, H = 1200, 675
MARGIN = 56

#: 深色版面（动图）。中性阶梯 + 琥珀色强调；警示/通过各一个低饱和色。
PALETTE = {
    "bg": (13, 14, 17),
    "surface": (21, 23, 28),
    "surface_soft": (27, 30, 36),
    "border": (35, 38, 45),
    "border_strong": (52, 57, 66),
    "text": (236, 237, 239),
    "text_soft": (176, 181, 189),
    "muted": (126, 133, 144),
    "faint": (86, 92, 101),
    "accent": (224, 177, 92),
    "accent_soft": (150, 118, 61),
    "danger": (201, 123, 110),
    "success": (127, 185, 138),
    # 浅色版面（对照图）
    "paper": (250, 249, 246),
    "ink": (23, 24, 27),
    "ink_muted": (110, 115, 121),
    "accent_ink": (138, 95, 27),
    "danger_ink": (176, 88, 74),
}

FONT_DIRS = [
    "C:/Windows/Fonts/",
    "/System/Library/Fonts/",
    "/Library/Fonts/",
    "/usr/share/fonts/truetype/",
    "/usr/share/fonts/opentype/",
]
CJK_REGULAR = ["msyh.ttc", "simhei.ttf", "PingFang.ttc", "Hiragino Sans GB.ttc",
               "NotoSansCJK-Regular.ttc", "NotoSansSC-Regular.otf", "DejaVuSans.ttf"]
CJK_BOLD = ["msyhbd.ttc", "simhei.ttf", "PingFang.ttc", "Hiragino Sans GB.ttc",
            "NotoSansCJK-Bold.ttc", "NotoSansSC-Bold.otf", "DejaVuSans-Bold.ttf"]
MONO = ["consola.ttf", "Menlo.ttc", "DejaVuSansMono.ttf", "NotoSansMono-Regular.ttf"]


def _pick(names: list[str]) -> str | None:
    for base in FONT_DIRS:
        for name in names:
            p = Path(base) / name
            if p.exists():
                return str(p)
    return None


_PATHS = {"reg": _pick(CJK_REGULAR), "bold": _pick(CJK_BOLD), "mono": _pick(MONO)}
_PATHS["bold"] = _PATHS["bold"] or _PATHS["reg"]
_PATHS["mono"] = _PATHS["mono"] or _PATHS["reg"]
_CACHE: dict[tuple[int, str], ImageFont.FreeTypeFont] = {}


def font(size: float, kind: str = "reg") -> ImageFont.FreeTypeFont:
    """按逻辑字号取字体；实际像素是 round(size × SS)。"""
    path = _PATHS[kind]
    px = max(6, round(size * SS))
    key = (px, path or "")
    if key not in _CACHE:
        _CACHE[key] = ImageFont.truetype(path, px) if path else ImageFont.load_default(px)
    return _CACHE[key]


class Canvas:
    """逻辑坐标系上的画布；内部 2× 超采样。"""

    def __init__(self, w: int = W, h: int = H, bg=None):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w * SS, h * SS), bg or PALETTE["bg"])
        self.d = ImageDraw.Draw(self.img)

    # ---------- 文本 ----------
    def text(self, xy, s: str, size=20, fill=None, kind="reg", anchor="la") -> float:
        x, y = xy[0] * SS, xy[1] * SS
        self.d.text((x, y), s, font=font(size, kind), fill=fill or PALETTE["text"], anchor=anchor)
        return self.length(s, size, kind)

    def text_mixed(self, xy, parts, size=20, fill=None) -> float:
        x, y = xy
        for s, kind in parts:
            self.text((x, y), s, size, fill, kind)
            x += self.length(s, size, kind)
        return x

    def length(self, s: str, size=20, kind="reg") -> float:
        return self.d.textlength(s, font=font(size, kind)) / SS

    def wrap(self, s: str, width: float, size=20, kind="reg") -> int:
        """按像素宽度折行（中文按字符折，英文按词折）。"""
        if self.length(s, size, kind) <= width:
            return 1
        return len(textwrap.wrap(s, width=max(1, int(width / max(1, self.length("字", size, kind))))))

    # ---------- 版面 ----------
    def kicker(self, xy, index: str, label: str, colour=None) -> None:
        """场景编号 + 名称，小字距，给整段动图一个编辑式的骨架。"""
        x = self.text((xy[0], xy[1] + 2), index, 12, colour or PALETTE["accent"], "mono")
        self.text((xy[0] + x + 12, xy[1]), label, 12, PALETTE["faint"])

    def progress(self, ratio: float, colour=None) -> None:
        self.rect((0, 0, self.w, 2), fill=PALETTE["border"])
        self.rect((0, 0, max(0.0, min(1.0, ratio)) * self.w, 2), fill=colour or PALETTE["accent"])

    def card(self, box, radius=12, fill=None, outline=None) -> None:
        self.rrect(box, radius=radius, fill=fill or PALETTE["surface"],
                   outline=outline or PALETTE["border"])

    # ---------- 形状 ----------
    def rect(self, box, fill=None, outline=None, width=1) -> None:
        self.d.rectangle([v * SS for v in box], fill=fill, outline=outline,
                         width=max(1, round(width * SS)))

    def rrect(self, box, radius=10, fill=None, outline=None, width=1) -> None:
        self.d.rounded_rectangle([v * SS for v in box], radius=radius * SS, fill=fill,
                                 outline=outline, width=max(1, round(width * SS)))

    def shade(self, holes, alpha: int = 140) -> None:
        """压暗整幅画布，只在 holes 里留出亮区 —— 比给 50 个框描边干净得多。"""
        overlay = Image.new("RGBA", self.img.size, (13, 14, 17, alpha))
        d = ImageDraw.Draw(overlay)
        for box in holes:
            d.rectangle([v * SS for v in box], fill=(0, 0, 0, 0))
        merged = Image.alpha_composite(self.img.convert("RGBA"), overlay).convert("RGB")
        self.img.paste(merged, (0, 0))

    def line(self, xy, fill=None, width=1) -> None:
        self.d.line([v * SS for v in xy], fill=fill or PALETTE["border"],
                    width=max(1, round(width * SS)))

    # ---------- 图片 ----------
    def paste_at(self, im: Image.Image, xy) -> None:
        """按逻辑坐标贴一张已经是目标尺寸的图。"""
        scaled = im.resize((im.width * SS, im.height * SS), Image.LANCZOS)
        self.img.paste(scaled, (int(xy[0] * SS), int(xy[1] * SS)))

    def paste_fit(self, im: Image.Image, box, shadow: bool = False, cover: bool = False):
        """把图片按比例放进逻辑 box；返回 (x, y, w, h) 逻辑值。"""
        x0, y0, x1, y1 = box
        bw, bh = x1 - x0, y1 - y0
        s = max(bw / im.width, bh / im.height) if cover else min(bw / im.width, bh / im.height)
        nw, nh = max(1, int(im.width * s)), max(1, int(im.height * s))
        ox, oy = x0 + (bw - nw) / 2, y0 + (bh - nh) / 2
        scaled = im.resize((nw * SS, nh * SS), Image.LANCZOS)
        if shadow:
            self.rect((ox + 3, oy + 4, ox + nw + 3, oy + nh + 4), fill=(0, 0, 0))
        self.img.paste(scaled, (int(ox * SS), int(oy * SS)))
        return ox, oy, nw, nh

    # ---------- 输出 ----------
    def finish(self) -> Image.Image:
        return self.img.resize((int(self.w * OUT_SCALE), int(self.h * OUT_SCALE)), Image.LANCZOS)


def fade(a: Image.Image, b: Image.Image, steps: int = 2) -> list[Image.Image]:
    """两帧之间的交叉淡入。"""
    return [Image.blend(a, b, (i + 1) / (steps + 1)) for i in range(steps)]


def save_gif(frames: list[Image.Image], durations: list[int], path: str | Path,
             colors: int = 180) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    pal = [f.convert("RGB").convert("P", palette=Image.ADAPTIVE, colors=colors) for f in frames]
    pal[0].save(out, save_all=True, append_images=pal[1:], duration=durations, loop=0,
                optimize=True, disposal=2)
    return out
