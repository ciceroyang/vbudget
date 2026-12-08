"""只看路由器：OCR -> 分块 -> 打分，输出 top-3 与可视化。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_demo_gen import build_invoice
from vbudget.ocr import OcrEngine
from vbudget.regions import build_blocks
from vbudget.score import score_blocks

QUERIES = [
    ("A23 这一行的订单号是多少？", "NO-20261208-4422"),
    ("A07 的金额是多少？", None),
    ("A01 的商品名称是什么？", None),
    ("合计一共多少钱", None),
    ("这个页面的标题写的是什么", None),
]


def main() -> None:
    img, _rows = build_invoice()
    print(f"图像 {img.size}")

    t0 = time.perf_counter()
    lines = OcrEngine().read(img)
    print(f"OCR: {len(lines)} 行, {time.perf_counter() - t0:.2f}s")

    blocks = build_blocks(lines, *img.size)
    kinds: dict[str, int] = {}
    for b in blocks:
        kinds[b.kind] = kinds.get(b.kind, 0) + 1
    print(f"分块: {len(blocks)} 个 (行 {kinds.get('row', 0)} / 段 {kinds.get('para', 0)}"
          f" / 带 {kinds.get('band', 0)})")

    for q, gold in QUERIES:
        t1 = time.perf_counter()
        scored = score_blocks(q, blocks, *img.size)
        dt = (time.perf_counter() - t1) * 1000
        rank = next((i + 1 for i, s in enumerate(scored) if gold and gold in s.block.text), None)
        print(f"\n[{dt:5.1f}ms] {q}   gold rank = {rank or 'n/a'}")
        for s in scored[:3]:
            print(f"   {s.score:.3f} {s.block.kind:4s} y={s.block.cy:6.0f} "
                  f"{s.block.text[:44]!r}")

    vis = img.copy()
    d = ImageDraw.Draw(vis)
    scored = score_blocks(QUERIES[0][0], blocks, *img.size)
    for i, s in enumerate(scored[:3]):
        color = [(220, 40, 40), (240, 150, 30), (60, 120, 220)][i]
        d.rectangle([s.block.x0, s.block.y0, s.block.x1, s.block.y1],
                    outline=color, width=6 if i == 0 else 3)
    out = Path("sample") / "router_viz.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    vis.resize((1000, int(vis.height * 1000 / vis.width)), Image.LANCZOS).save(out)
    print(f"\n可视化：{out}")


if __name__ == "__main__":
    main()
