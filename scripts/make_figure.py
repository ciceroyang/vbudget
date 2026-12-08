"""生成对照图：同样的视觉 token 预算下，均匀降采样（B1）与查询相关裁剪（B3）
模型实际看到的画面，中英各一张。

用法::

    .venv\\Scripts\\python.exe scripts/make_figure.py                 # 中英两版都出
    .venv\\Scripts\\python.exe scripts/make_figure.py --lang zh
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from media_kit import PALETTE as P
from media_kit import Canvas

from vbudget.pipeline import VBudget
from vbudget.policy import PolicyParams
from vbudget.render import render_plan
from vbudget.tokens import downscale_to_tokens

QUERY = {"zh": "图中 A23 这一行的订单号是多少？", "en": "What is the order number on row A23?"}
STR = {
    "zh": {
        "title": "同一视觉 token 预算，模型实际看到的画面",
        "query": "查询：{q}",
        "left": "B1 均匀降采样 · {tok} tok",
        "right": "B3 查询相关裁剪 · {tok} tok",
        "note": "左：整页压到 {tok} token，订单号只剩 {g}px 高，会读成别的行；"
                "右：同样预算，目标行保持原始像素。",
        "thumb": "缩略图（锚点）",
        "crop": "目标行（原始像素）",
    },
    "en": {
        "title": "Same vision-token budget, what the model actually sees",
        "query": "query: {q}",
        "left": "B1 uniform downscale · {tok} tok",
        "right": "B3 query-relevant crop · {tok} tok",
        "note": "left: the whole page squeezed to {tok} tokens — the order number is {g}px tall "
                "and gets read as another row;   right: same budget, the target row keeps native pixels.",
        "thumb": "thumbnail (anchor)",
        "crop": "target row (native pixels)",
    },
}

COL_W = 780
PAD = 34
HEADER = 132
FOOT = 78


def fit_w(img: Image.Image, w: int) -> Image.Image:
    s = w / img.width
    return img.resize((w, max(1, int(img.height * s))), Image.LANCZOS)


def build(img: Image.Image, lang: str, budget: int) -> Image.Image:
    t = STR[lang]
    vb = VBudget()
    plan = vb.plan(QUERY[lang], img, PolicyParams(budget=budget))
    w1, h1 = downscale_to_tokens(*img.size, plan.est_tokens)
    b1 = img.resize((w1, h1), Image.LANCZOS)
    thumb, *crops = render_plan(img, plan)

    left = fit_w(b1, COL_W)
    parts = [fit_w(thumb, int(COL_W * 0.42))] + [fit_w(c, COL_W) for c in crops]
    gap = 12
    right_h = sum(p.height for p in parts) + gap * (len(parts) - 1)
    right = Image.new("RGB", (COL_W, right_h), (255, 255, 255))
    y = 0
    for p in parts:
        right.paste(p, (0, y))
        y += p.height + gap

    # B1 里字形还有多高：按 OCR 行高（原图约 28px）乘降采样比例算，不写死一个目测值
    glyph_px = max(1, round(28 * b1.width / img.width))

    body_h = max(left.height, right.height)
    W = PAD * 3 + COL_W * 2
    H = HEADER + body_h + FOOT
    cv = Canvas(W, H, bg=P["paper"])
    cv.text((PAD, 34), t["title"], 29, P["ink"], "bold")
    cv.text((PAD, 78), t["query"].format(q=QUERY[lang]), 17, P["ink_muted"])
    cv.text((PAD, HEADER - 10), t["left"].format(tok=plan.est_tokens), 17, P["danger_ink"], "bold")
    cv.text((PAD * 2 + COL_W, HEADER - 10), t["right"].format(tok=plan.est_tokens), 17,
            P["accent_ink"], "bold")

    top = HEADER + 22
    cv.paste_at(left, (PAD, top))
    cv.paste_at(right, (PAD * 2 + COL_W, top))
    cv.text((PAD, H - 50), t["note"].format(tok=plan.est_tokens, g=glyph_px), 15, P["ink_muted"])
    print(f"[{lang}] plan={plan.describe()} canvas={W}x{H}")
    return cv.finish()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default=str(ROOT / "fixtures" / "invoice_4000x3000.png"))
    ap.add_argument("--budget", type=int, default=1600)
    ap.add_argument("--lang", choices=["zh", "en", "both"], default="both")
    args = ap.parse_args()

    img = Image.open(args.image).convert("RGB")
    for lang in (["zh", "en"] if args.lang == "both" else [args.lang]):
        suffix = "" if lang == "en" else ".zh-CN"
        out = ROOT / "docs" / "media" / f"compare{suffix}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        build(img, lang, args.budget).save(out)
        print(f"  -> {out.name}  {out.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
