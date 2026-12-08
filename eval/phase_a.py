"""阶段 A：离线规划（不加载大模型）。

对评测图做 OCR，缓存结果，并打印足够的信息用于出题。
产物：eval/work/<name>.lines.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.ocr import OcrEngine  # noqa: E402

IMAGES = [
    "eval/raw/user-resume.png",
    "eval/raw/user-modelscope.png",
    "eval/raw/wiki-ml-long.png",
]

OUT = Path("eval/work")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    engine = OcrEngine()
    for path in IMAGES:
        p = Path(path)
        img = Image.open(p)
        t0 = time.perf_counter()
        lines = engine.read(img)
        dt = time.perf_counter() - t0
        mp = img.width * img.height / 1e6
        print(f"\n=== {p.name}  {img.width}x{img.height}  {mp:.1f}MP  "
              f"{len(lines)} 行  {dt:.1f}s ===")

        dump = [{"text": l.text, "x0": l.x0, "y0": l.y0, "x1": l.x1,
                 "y1": l.y1, "score": l.score} for l in lines]
        (OUT / f"{p.stem}.lines.json").write_text(
            json.dumps(dump, ensure_ascii=False), encoding="utf-8")

        ordered = sorted(lines, key=lambda l: l.cy)
        if len(ordered) > 40:
            print("-- 前 12 行 --")
            for l in ordered[:12]:
                print(f"  y={l.cy:6.0f} {l.text[:64]!r}")
            print("-- 中段 8 行 --")
            mid = ordered[len(ordered) // 2: len(ordered) // 2 + 8]
            for l in mid:
                print(f"  y={l.cy:6.0f} {l.text[:64]!r}")
        for l in ordered[:0]:
            pass


if __name__ == "__main__":
    main()
