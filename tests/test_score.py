"""打分与位置先验的测试。"""
from __future__ import annotations

from vbudget.regions import Block
from vbudget.score import ascii_tokens, region_bonus, score_blocks, tokenize


def blk(text: str, x0: float, y0: float, x1: float, y1: float,
        kind: str = "row") -> Block:
    return Block(text=text, x0=x0, y0=y0, x1=x1, y1=y1, kind=kind)


def test_tokenize_keeps_identifiers() -> None:
    toks = tokenize("图中 A23 这一行的订单号 NO-20261208-4422")
    assert "a23" in toks
    assert "no" in toks
    assert any(t.isdigit() for t in toks)


def test_ascii_tokens_keeps_ip_and_port_whole() -> None:
    assert ascii_tokens("A23 是 1 个") == ["a23"]
    # 回归：早期正则会把它拆成 ["127.0", "0.1", "9931"]，导致地址类查询匹配不上
    assert ascii_tokens("127.0.0.1:9931") == ["127.0.0.1:9931"]


def test_exact_identifier_wins() -> None:
    blocks = [
        blk("订单明细汇总 2026-12-08 共40条", 0, 0, 3000, 60),
        blk("A23 延长线 NO-20261208-4422 1489.38", 0, 1640, 3600, 1700),
        blk("A22 读卡器 NO-20261208-4421 1915.74", 0, 1570, 3600, 1630),
    ]
    ranked = score_blocks("A23 这一行的订单号是多少？", blocks)
    assert ranked[0].block.text.startswith("A23")


def test_region_bonus_top() -> None:
    b = blk("127.0.0.1:9931", 0, 40, 900, 80)
    assert region_bonus("地址栏里的端口号是多少？", b, 2400, 1504) > 0
    assert region_bonus("图里有什么内容？", b, 2400, 1504) == 0


def test_region_bonus_wide_taskbar_uses_overlap_not_center() -> None:
    """回归：任务栏被 OCR 并成一整条宽块，中心点落在画面中部，
    但它确实在底部 —— 必须仍然吃到位置先验。"""
    taskbar = blk("QQ 浏览器 该请求无法协助 23:17", 700, 1440, 1900, 1490)
    assert taskbar.cx < 0.55 * 2400        # 中心点在左半，旧实现会漏判
    assert region_bonus("右下角任务栏显示的时间是几点？", taskbar, 2400, 1504) > 0


def test_region_bonus_ignores_mid_image_block() -> None:
    mid = blk("正文段落", 200, 600, 1200, 660)
    assert region_bonus("右下角任务栏显示的时间是几点？", mid, 2400, 1504) == 0


def test_region_prior_changes_ranking() -> None:
    mid = blk("时间 2026-12-04", 200, 600, 900, 660)
    corner = blk("23:17", 2280, 1456, 2360, 1490)
    q = "右下角任务栏显示的时间是几点？"
    assert score_blocks(q, [mid, corner], 2400, 1504)[0].block.text == "23:17"
    # 不给尺寸时先验不生效，说明它是尺寸相关的显式信号
    assert score_blocks(q, [mid, corner])[0].block.text == "时间 2026-12-04"
