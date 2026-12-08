"""渲染层的测试：锚点形态与输出数量。"""
from __future__ import annotations

from PIL import Image

from vbudget.policy import PolicyParams, plan_crops, plan_downscale
from vbudget.regions import Block
from vbudget.render import contact_sheet, render_plan, visualize
from vbudget.score import Scored

TALL = (1920, 9385)
MID = (2142, 1632)


def scored(text: str, x0: float, y0: float, x1: float, y1: float) -> Scored:
    b = Block(text=text, x0=x0, y0=y0, x1=x1, y1=y1, kind="row")
    return Scored(block=b, score=1.0, bm25=1.0, exact=0.0, raw=1.0)


def test_tall_page_anchor_is_not_a_sliver() -> None:
    """回归：曾经把 1920x9385 等比缩成长边 512，得到 42x208 的细条。"""
    img = Image.new("RGB", TALL, "white")
    plan = plan_crops([scored("ISBN", 166, 7847, 1466, 8763)], *TALL)
    out = render_plan(img, plan)
    anchor = out[0]
    assert min(anchor.size) >= 200, f"锚点退化成了 {anchor.size}"
    assert anchor.width > anchor.height or anchor.height >= 200


def test_downscale_mode_returns_single_image() -> None:
    img = Image.new("RGB", MID, "white")
    plan = plan_downscale(*MID, PolicyParams(budget=600))
    out = render_plan(img, plan)
    assert len(out) == 1
    assert out[0].size == plan.downscale_size


def test_crop_mode_includes_anchor_and_crops() -> None:
    img = Image.new("RGB", MID, "white")
    plan = plan_crops([scored("目标", 100, 600, 900, 700)], *MID)
    out = render_plan(img, plan)
    assert len(out) == 1 + len(plan.crops)


def test_crop_scale_is_applied() -> None:
    img = Image.new("RGB", TALL, "white")
    plan = plan_crops([scored("大块", 0, 3000, 1920, 3600)], *TALL,
                      PolicyParams(budget=900))
    out = render_plan(img, plan)
    crop = out[-1]
    assert crop.width <= plan.crops[0].w


def test_visualize_and_sheet(tmp_path) -> None:
    img = Image.new("RGB", MID, "white")
    plan = plan_crops([scored("目标", 100, 600, 900, 700)], *MID)
    p1 = visualize(img, plan, tmp_path / "viz.png")
    p2 = contact_sheet(render_plan(img, plan), tmp_path / "sheet.png")
    assert p1.exists() and p2.exists()
    with Image.open(p2) as im:
        assert im.width > 0 and im.height > 0
