"""token 估算的回归测试。

这些数字全部来自 Qwenox(gfx1151) 的真实请求，是估计算法的标定依据。
换模型/换引擎后必须重跑 scripts/verify_tokens.py 并更新这里。
"""
from __future__ import annotations

import pytest

from vbudget.tokens import (QWENOX, VisionSpec, downscale_to_tokens,
                            effective_resolution, image_tokens, smart_resize)

MEASURED = [
    (32, 32, 66), (64, 64, 66), (100, 100, 66), (128, 128, 66),
    (200, 200, 66), (256, 256, 66), (320, 320, 102),
    (448, 448, 198), (896, 896, 786), (1024, 1024, 1026),
    (1280, 720, 882), (1920, 1080, 2042), (2560, 1440, 3602),
    (3000, 3000, 3602), (4000, 3000, 3521),
]


@pytest.mark.parametrize("w,h,expected", MEASURED)
def test_calibration_points_exact(w: int, h: int, expected: int) -> None:
    assert image_tokens(w, h, QWENOX) == expected


def test_min_pixels_floor() -> None:
    # 低于 256² 一律被放大到 256²，所以 token 数相同
    assert image_tokens(32, 32) == image_tokens(256, 256) == 66


def test_max_pixels_clamp_preserves_aspect() -> None:
    w, h = effective_resolution(4000, 3000)
    assert (w, h) == (2208, 1632)
    # 边长要向下对齐到 32 的倍数，比例会有 ~1.5% 的形变，属于预期内
    assert w / h == pytest.approx(4000 / 3000, rel=0.02)


def test_smart_resize_aligns_to_factor() -> None:
    for w, h in [(1000, 700), (1281, 721), (4000, 3000)]:
        ew, eh = effective_resolution(w, h)
        assert ew % QWENOX.factor == 0
        assert eh % QWENOX.factor == 0


def test_downscale_to_tokens_respects_budget() -> None:
    for budget in (200, 600, 1200):
        w, h = downscale_to_tokens(4000, 3000, budget)
        assert image_tokens(w, h) <= budget * 1.05


def test_invalid_size() -> None:
    with pytest.raises(ValueError):
        smart_resize(0, 100)


def test_custom_spec_is_respected() -> None:
    spec = VisionSpec(px_per_token=28, factor=28,
                      min_pixels=4 * 28 * 28, max_pixels=1280 * 28 * 28)
    # 与 Qwenox 预设不同，结果必须不同
    assert image_tokens(896, 896, spec) != image_tokens(896, 896, QWENOX)
