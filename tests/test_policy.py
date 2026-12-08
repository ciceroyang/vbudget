"""预算分配与自适应策略的测试。"""
from __future__ import annotations

import pytest

from vbudget.policy import (PolicyParams, band_for, estimate, plan_crops,
                            plan_downscale, plan_for)
from vbudget.regions import Block
from vbudget.score import Scored
from vbudget.tokens import QWENOX, image_tokens

TALL = (1920, 9385)      # 18 MP 长网页
SMALL = (1191, 1581)     # 1.9 MP 简历
MID = (2142, 1632)       # 3.5 MP


def scored(text: str, x0: float, y0: float, x1: float, y1: float,
           raw: float = 1.0) -> Scored:
    b = Block(text=text, x0=x0, y0=y0, x1=x1, y1=y1, kind="row")
    return Scored(block=b, score=raw, bm25=raw, exact=0.0, raw=raw)


def test_mode_threshold() -> None:
    p = PolicyParams()
    assert p.mode_for(*SMALL) == "downscale"
    assert p.mode_for(*MID) == "downscale"
    assert p.mode_for(*TALL) == "crop"


def test_mode_can_be_disabled() -> None:
    p = PolicyParams(adaptive=False)
    assert p.mode_for(*SMALL) == "crop"


def test_plan_for_returns_none_for_big_image() -> None:
    assert plan_for(*TALL) is None
    assert plan_for(*SMALL) is not None


def test_plan_downscale_respects_budget() -> None:
    p = PolicyParams(budget=1200)
    plan = plan_downscale(*MID, p)
    assert plan.mode == "downscale"
    assert plan.est_tokens <= 1200
    assert image_tokens(*plan.downscale_size) <= 1200 * 1.05


def test_tall_page_uses_band_anchor() -> None:
    """回归：1920x9385 等比缩到长边 512 会得到 42x208 的细条，
    必须换成裁剪邻域的横带。"""
    w, h = TALL
    plan = plan_crops([scored("ISBN 978-0-07-042807-2", 166, 7847, 1466, 8763)],
                      w, h, PolicyParams())
    assert plan.anchor_bands, "超长图必须用横带作锚"
    band = plan.anchor_bands[0]
    assert band.w == w                      # 全宽
    assert band.y0 <= 7847 and band.y1 >= 8763   # 覆盖裁剪
    assert band.h > 200                     # 不是细条


def test_small_page_uses_thumb_not_band() -> None:
    w, h = MID
    plan = plan_crops([scored("Unsloth AI", 123, 684, 1000, 800)], w, h)
    assert not plan.anchor_bands
    assert plan.has_thumb


def test_budget_drops_second_region_first() -> None:
    w, h = TALL
    items = [scored("A 目标", 100, 2000, 900, 2100, raw=1.0),
             scored("B 次选", 100, 4000, 900, 4100, raw=0.95)]
    plan = plan_crops(items, w, h, PolicyParams(budget=400))
    assert len(plan.crops) == 1
    assert any("budget-drop-second" in n for n in plan.notes)


def test_budget_shrinks_crop_but_keeps_anchor() -> None:
    w, h = TALL
    plan = plan_crops([scored("超宽块", 0, 3000, w, 3600)], w, h,
                      PolicyParams(budget=900))
    assert plan.crop_scale < 1.0
    assert plan.anchor_bands, "裁剪被压缩后锚点仍在"
    assert plan.est_tokens <= 900 * 1.1


def test_estimate_matches_rendered_tokens() -> None:
    w, h = TALL
    plan = plan_crops([scored("X", 100, 5000, 900, 5100)], w, h)
    manual = 0
    for b in plan.anchor_bands:
        from vbudget.policy import render_size
        rw, rh = render_size(b.w, b.h, plan.band_long_side)
        manual += image_tokens(rw, rh)
    for b in plan.crops:
        manual += image_tokens(int(b.w * plan.crop_scale), int(b.h * plan.crop_scale))
    assert estimate(plan, w, h) == manual


def test_band_for_clamps_to_image() -> None:
    from vbudget.policy import Box
    band = band_for(1000, 500, Box(0, 10, 1000, 40))
    assert band.y0 == 0 and band.y1 <= 500
    band2 = band_for(1000, 500, Box(0, 470, 1000, 500))
    assert band2.y1 == 500


def test_empty_candidates_still_returns_plan() -> None:
    plan = plan_crops([], 1000, 800)
    assert plan.notes and plan.crops == []
    assert plan.est_tokens > 0
