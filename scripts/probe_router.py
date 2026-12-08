"""D3-4 楠岃瘉锛氫笉璋?VLM锛屽彧鐪嬭矾鐢卞櫒鑳藉惁鎶婄洰鏍囪鎺掑埌绗竴銆?
璺?OCR -> 鍒嗗潡 -> 鎵撳垎锛屽鑻ュ共鏌ヨ杈撳嚭 top-5 涓?hit@k锛屽苟鐢讳竴寮犲彲瑙嗗寲鍥俱€?"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_demo_gen import build_invoice  # noqa: E402
from vbudget.ocr import OcrEngine  # noqa: E402
from vbudget.regions import build_blocks  # noqa: E402
from vbudget.score import score_blocks  # noqa: E402

QUERIES = [
    ("A23 杩欎竴琛岀殑璁㈠崟鍙锋槸澶氬皯锛?, "NO-20261208-4422"),
    ("A07 鐨勯噾棰濇槸澶氬皯锛?, None),
    ("A01 鐨勫晢鍝佸悕绉版槸浠€涔堬紵", None),
    ("鍚堣涓€鍏卞灏戦挶", None),
    ("杩欎釜椤甸潰鐨勬爣棰樺啓鐨勬槸浠€涔?, None),
]


def main() -> None:
    img, rows = build_invoice()
    print(f"鍥惧儚 {img.size}")

    t0 = time.perf_counter()
    engine = OcrEngine()
    lines = engine.read(img)
    t_ocr = time.perf_counter() - t0
    print(f"OCR: {len(lines)} 琛? {t_ocr:.2f}s锛堢浜屾鍚屽浘搴斾负 0锛岀紦瀛橈級")

    t1 = time.perf_counter()
    blocks = build_blocks(lines, *img.size)
    t_blk = time.perf_counter() - t1
    kinds = {}
    for b in blocks:
        kinds[b.kind] = kinds.get(b.kind, 0) + 1
    print(f"鍒嗗潡: {len(blocks)} 涓?(琛?{kinds.get('row',0)} / 娈?{kinds.get('para',0)}"
          f" / 甯?{kinds.get('band',0)}), {t_blk * 1000:.1f}ms")

    def gold_for(row_idx: int, text: str) -> str:
        return text

    print()
    for q, gold in QUERIES:
        t2 = time.perf_counter()
        scored = score_blocks(q, blocks)
        dt = (time.perf_counter() - t2) * 1000
        rank = None
        if gold:
            for i, s in enumerate(scored):
                if gold in s.block.text:
                    rank = i + 1
                    break
        head = f"[{dt:5.1f}ms] {q}"
        print(head)
        print(f"        gold rank = {rank if rank else 'n/a'}")
        for s in scored[:3]:
            bb = f"({int(s.block.x0)},{int(s.block.y0)})"
            print(f"        {s.score:.3f} {s.block.kind:4s} {bb:>16} "
                  f"{s.block.text[:46]!r}")

    # 鍙鍖?    vis = img.copy()
    d = ImageDraw.Draw(vis)
    scored = score_blocks(QUERIES[0][0], blocks)
    for i, s in enumerate(scored[:3]):
        color = [(220, 40, 40), (240, 150, 30), (60, 120, 220)][i]
        d.rectangle([s.block.x0, s.block.y0, s.block.x1, s.block.y1],
                    outline=color, width=6 if i == 0 else 3)
    out = Path("vbudget-router-viz.png")
    vis.resize((1000, int(vis.height * 1000 / vis.width)), Image.LANCZOS).save(out)
    print(f"\n鍙鍖栵細{out}")


if __name__ == "__main__":
    main()

