"""用实测点校验 tokens.VisionSpec 的标定是否精确。

这些数字全部来自 Qwenox(gfx1151) 真实请求：图像 token = prompt_tokens - 纯文本基线。
只要公式对，每个点都应精确命中（误差 0）。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.tokens import QWENOX, effective_resolution, image_tokens  # noqa: E402

# (width, height, 实测图像 token 数)
MEASURED = [
    (32, 32, 66), (64, 64, 66), (100, 100, 66), (128, 128, 66),
    (200, 200, 66), (256, 256, 66), (320, 320, 102),
    (448, 448, 198), (896, 896, 786), (1024, 1024, 1026),
    (1280, 720, 882), (1920, 1080, 2042), (2560, 1440, 3602),
    (3000, 3000, 3602), (4000, 3000, 3521),
]


def main() -> int:
    bad = 0
    print(f"{'size':>12} {'实测':>8} {'预测':>8} {'误差':>6} {'引擎内实际分辨率':>20}")
    for w, h, actual in MEASURED:
        pred = image_tokens(w, h, QWENOX)
        diff = pred - actual
        ew, eh = effective_resolution(w, h, QWENOX)
        flag = "" if diff == 0 else "  <-- MISMATCH"
        if diff != 0:
            bad += 1
        print(f"{w}x{h:<7} {actual:>8} {pred:>8} {diff:>6} {f'{ew}x{eh}':>20}{flag}")

    print()
    if bad:
        print(f"FAIL: {bad}/{len(MEASURED)} 个点不匹配")
        return 1
    print(f"OK: {len(MEASURED)} 个点全部精确匹配")

    w, h = 4000, 3000
    ew, eh = effective_resolution(w, h, QWENOX)
    print(f"\n分辨率损失示例：{w}x{h} 送进引擎后实际只看到 {ew}x{eh}"
          f"（线性保留 {ew / w:.0%}），小字会直接糊掉。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
