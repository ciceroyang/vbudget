"""把一次规划落成一张「对照图」：左边是同样预算下把整张图缩小，右边是 vbudget 真正发出去的。

用途是让人在 10 秒内看到差别，而不是读表格：

    python -m vbudget.cli demo screenshot.png -q "A23 的订单号是多少？"

整张图只在本地处理，不调用模型。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .policy import Plan
from .render import render_plan
from .tokens import downscale_to_tokens

BG = (246, 246, 249)
INK = (28, 28, 34)
MUTED = (110, 110, 122)
RED = (190, 60, 40)
BLUE = (30, 110, 170)
GAP = 28
HEADER = 104
FOOTER = 64


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _fit(img: Image.Image, width: int) -> Image.Image:
    s = width / img.width
    return img.resize((width, max(1, int(img.height * s))), Image.LANCZOS)


def _stack(images: list[Image.Image], width: int) -> Image.Image:
    parts = [_fit(i, width) for i in images]
    height = sum(p.height for p in parts) + GAP // 3 * (len(parts) - 1)
    sheet = Image.new("RGB", (width, height), (255, 255, 255))
    y = 0
    for p in parts:
        sheet.paste(p, (0, y))
        y += p.height + GAP // 3
    return sheet


def demo_figure(img: Image.Image, plan: Plan, out_path: str | Path,
                column: int = 720) -> Path:
    """同样 token 预算下的两种画面，并排一张图。"""
    tokens = max(2, plan.est_tokens)
    w1, h1 = downscale_to_tokens(*img.size, tokens)
    shrunk = img.resize((w1, h1), Image.LANCZOS) if (w1, h1) != img.size else img.copy()

    left = _fit(shrunk, column)
    right = _stack(render_plan(img, plan), column)

    body = max(left.height, right.height)
    width = column * 2 + GAP * 3
    height = HEADER + GAP + body + FOOTER
    canvas = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(canvas)

    d.text((GAP, 26), "Same vision-token budget, what the model actually sees",
           font=_font(26, True), fill=INK)
    d.text((GAP, 62), f"image {img.width}x{img.height}   plan {plan.describe()}",
           font=_font(15), fill=MUTED)

    left_label = f"uniform downscale · {tokens} tok"
    right_label = f"vbudget · {tokens} tok"
    d.text((GAP, HEADER - 22), left_label, font=_font(16, True), fill=RED)
    d.text((GAP * 2 + column, HEADER - 22), right_label, font=_font(16, True), fill=BLUE)
    canvas.paste(left, (GAP, HEADER + GAP))
    canvas.paste(right, (GAP * 2 + column, HEADER + GAP))

    note = ("left: the whole page squeezed into the same budget, small type is destroyed;   "
            "right: one thumbnail plus the target region at native resolution.")
    d.text((GAP, height - 36), note, font=_font(14), fill=MUTED)

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(p)
    return p


__all__ = ["demo_figure"]
