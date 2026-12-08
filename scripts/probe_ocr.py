"""RapidOCR 鍐掔儫娴嬭瘯锛氳兘鍚﹀湪闀挎埅鍥句笂绋冲畾璇嗗埆涓枃锛岃€楁椂澶氬皯銆?""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_demo_gen import build_invoice  # noqa: E402


def main() -> None:
    from rapidocr_onnxruntime import RapidOCR

    img, rows = build_invoice()
    out = Path("vbudget-smoke.png")
    img.save(out)
    print(f"鍥惧儚 {img.size}, 鏂囦欢 {out}")

    engine = RapidOCR()

    for tag, im in [("鍏ㄥ昂瀵?, img), ("缂╁埌 2000px", img.resize(
            (2000, int(img.height * 2000 / img.width)), Image.LANCZOS))]:
        p = Path(f"vbudget-smoke-{tag.replace(' ', '')}.png")
        im.save(p)
        t0 = time.perf_counter()
        result, elapse = engine(str(p))
        dt = time.perf_counter() - t0
        n = len(result or [])
        print(f"\n[{tag}] {im.size} -> {n} 琛? 鑰楁椂 {dt:.2f}s (寮曟搸鑷姤 {elapse})")
        for box, text, score in (result or [])[:5]:
            print(f"   {text!r} score={float(score):.2f} box={[int(v) for v in box[0]]}")
        # 鎵惧嚭鐩爣琛?        target = rows[22]
        hits = [t for _, t, _ in (result or []) if target.order_no in t]
        print(f"   A23 鍗曞彿 {target.order_no} 鍛戒腑: {bool(hits)}")


if __name__ == "__main__":
    main()

