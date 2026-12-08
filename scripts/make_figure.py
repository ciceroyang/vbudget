"""生成对照图：同一个 token 预算下，B1（均匀降采样）与 B3（查询相关裁剪）
模型实际看到的内容并排。

用法：
    python scripts/make_figure.py --image fixtures/invoice_4000x3000.png \
        --query "图中 A23 这一行的订单号是多少？" --out sample/compare.png
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams  # noqa: E402
from vbudget.render import render_plan  # noqa: E402
from vbudget.tokens import QWENOX, downscale_to_tokens, image_tokens  # noqa: E402

FONT = r"C:\Windows\Fonts\msyh.ttc"
FONT_BD = r"C:\Windows\Fonts\msyhbd.ttc"
BG = (246, 246, 249)
INK = (28, 28, 34)
MUTED = (110, 110, 122)
COL_W = 780
PAD = 28
HEADER = 96


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BD if bold else FONT, size)


def fit_width(img: Image.Image, w: int) -> Image.Image:
    s = w / img.width
    return img.resize((w, max(1, int(img.height * s))), Image.LANCZOS)


def stack(images: list[Image.Image], w: int, gap: int = 10) -> Image.Image:
    fitted = [fit_width(i, w) for i in images]
    h = sum(i.height for i in fitted) + gap * (len(fitted) - 1)
    sheet = Image.new("RGB", (w, max(1, h)), (255, 255, 255))
    y = 0
    for i in fitted:
        sheet.paste(i, (0, y))
        y += i.height + gap
    return sheet


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--query", default="图中 A23 这一行的订单号是多少？")
    ap.add_argument("--budget", type=int, default=1600)
    ap.add_argument("--out", default="sample/compare.png")
    args = ap.parse_args()

    img = Image.open(args.image).convert("RGB")
    vb = VBudget()
    plan = vb.plan(args.query, img, PolicyParams(budget=args.budget))

    w1, h1 = downscale_to_tokens(*img.size, plan.est_tokens)
    b1 = img.resize((w1, h1), Image.LANCZOS)
    b3 = render_plan(img, plan)

    left = fit_width(b1, COL_W)
    # 右侧：缩略图缩小（它只是定位锚点），目标块占满整列 —— 重点是后者
    thumb, *crops = b3
    right_parts = [fit_width(thumb, int(COL_W * 0.45))]
    right_parts += [fit_width(c, COL_W) for c in crops]
    gap = 10
    right = Image.new(
        "RGB",
        (COL_W, sum(i.height for i in right_parts) + gap * (len(right_parts) - 1)),
        (255, 255, 255))
    y = 0
    for part in right_parts:
        right.paste(part, (0, y))
        y += part.height + gap

    body_h = max(left.height, right.height)
    W = PAD * 3 + COL_W * 2
    H = HEADER + PAD + body_h + PAD + 46
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)

    d.text((PAD, 24), "同一视觉 token 预算，模型实际看到的画面", font=font(30, True), fill=INK)
    d.text((PAD, 66), f"查询：{args.query}", font=font(18), fill=MUTED)

    d.text((PAD, HEADER), f"B1 均匀降采样 · {plan.est_tokens} tok",
           font=font(20, True), fill=(190, 60, 40))
    d.text((PAD * 2 + COL_W, HEADER), f"B3 查询相关裁剪 · {plan.est_tokens} tok",
           font=font(20, True), fill=(30, 110, 170))

    top = HEADER + 34
    canvas.paste(left, (PAD, top))
    canvas.paste(right, (PAD * 2 + COL_W, top))

    note = ("左：整页缩到 1100 token，单号被压成 8px，读成别的行；"
            "右：同样预算，目标行保持原始像素。")
    d.text((PAD, H - 38), note, font=font(17), fill=MUTED)

    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(p)
    print(f"计划 {plan.describe()}")
    print(f"输出 {p}  ({canvas.width}x{canvas.height})")


if __name__ == "__main__":
    main()
