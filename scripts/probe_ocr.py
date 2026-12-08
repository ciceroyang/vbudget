"""OCR 冒烟测试：能否在长截图上稳定识别中文，耗时多少。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_demo_gen import build_invoice


def main() -> None:
    from rapidocr_onnxruntime import RapidOCR

    img, rows = build_invoice()
    out = Path("fixtures") / "invoice_smoke.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(f"图像 {img.size} -> {out}")

    engine = RapidOCR()
    for tag, im in [("全尺寸", img),
                    ("缩到 2000px", img.resize((2000, int(img.height * 2000 / img.width)),
                                              Image.LANCZOS))]:
        p = out.with_name(f"invoice_smoke_{tag}.png")
        im.save(p)
        t0 = time.perf_counter()
        result, elapse = engine(str(p))
        dt = time.perf_counter() - t0
        n = len(result or [])
        print(f"\n[{tag}] {im.size} -> {n} 行, 耗时 {dt:.2f}s (引擎自报 {elapse})")
        for box, text, score in (result or [])[:5]:
            print(f"   {text!r} score={float(score):.2f} box={[int(v) for v in box[0]]}")
        target = rows[22]
        hits = [t for _, t, _ in (result or []) if target.order_no in t]
        print(f"   A23 单号 {target.order_no} 命中: {bool(hits)}")


if __name__ == "__main__":
    main()
