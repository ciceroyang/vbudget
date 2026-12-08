"""渲染层的测试：锚点形态与输出数量。"""
from __future__ import annotations

from PIL import Image

from vbudget.demo import demo_figure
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


def test_demo_figure_is_a_side_by_side(tmp_path) -> None:
    """demo 图存在的意义是「一眼看到差别」，所以两边都要有内容，且宽度是两列。"""
    img = Image.new("RGB", MID, "white")
    plan = plan_crops([scored("目标", 100, 600, 900, 700)], *MID)
    out = demo_figure(img, plan, tmp_path / "demo.png", column=200)
    assert out.exists()
    with Image.open(out) as im:
        assert im.width > im.height, "对照图应该是横的"
        assert im.width >= 400, "两列 + 间距"


def test_ocr_does_not_import_numpy_at_module_level() -> None:
    """numpy 是 [ocr] extra，不能在顶层导入：否则 `pip install vbudget` 后命令直接起不来。"""
    import ast
    from pathlib import Path

    import vbudget

    src = Path(vbudget.__file__).parent / "ocr.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    module_level = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            module_level.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            module_level.add(node.module.split(".")[0])
    assert "numpy" not in module_level
    assert "rapidocr_onnxruntime" not in module_level
