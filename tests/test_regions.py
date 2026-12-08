"""OCR 行聚合与候选块构建的测试（不依赖 OCR 引擎）。"""
from __future__ import annotations

from vbudget.ocr import OcrLine
from vbudget.regions import build_blocks, group_rows


def line(text: str, x0: float, y0: float, x1: float, y1: float,
         score: float = 0.9) -> OcrLine:
    return OcrLine(text=text, x0=x0, y0=y0, x1=x1, y1=y1, score=score)


def make_table(n_rows: int = 5, row_h: float = 68.0, top: float = 100.0,
               height: float = 30.0) -> list[OcrLine]:
    """模拟订单表：每行 4 个文本框（编号/名称/单号/金额）。"""
    out: list[OcrLine] = []
    for i in range(n_rows):
        y = top + i * row_h
        out += [
            line(f"A{i + 1:02d}", 50, y, 120, y + height),
            line("键盘保护膜", 210, y, 500, y + height),
            line(f"NO-2026-{i:04d}", 1900, y, 2400, y + height),
            line(f"{100 + i}.50", 3450, y, 3600, y + height),
        ]
    return out


def test_group_rows_does_not_collapse_table() -> None:
    """回归：早期版本用不断扩张的并集做重叠判断，整页表格会塌成一行。"""
    rows = group_rows(make_table(20))
    assert len(rows) == 20
    assert all(len(r) == 4 for r in rows)


def test_group_rows_merges_cells_on_same_line() -> None:
    rows = group_rows([
        line("左侧", 0, 100, 100, 130),
        line("右侧", 300, 102, 400, 132),
        line("下一行", 0, 200, 100, 230),
    ])
    assert len(rows) == 2
    assert len(rows[0]) == 2


def test_build_blocks_keeps_rows_separate() -> None:
    blocks = build_blocks(make_table(10), 4000, 3000)
    rows = [b for b in blocks if b.kind == "row"]
    assert len(rows) == 10
    assert all("NO-2026" in b.text for b in rows)


def test_build_blocks_emits_bands() -> None:
    blocks = build_blocks(make_table(10), 4000, 3000, bands=True)
    assert any(b.kind == "band" for b in blocks)


def test_paragraph_merge_still_works() -> None:
    """行距很密的连续文本应该合并成段落，而不是切成很多行。"""
    lines = [line(f"第{i}行正文", 100, 100 + i * 32, 600, 124 + i * 32)
             for i in range(6)]
    blocks = build_blocks(lines, 800, 600, bands=False)
    para = [b for b in blocks if b.kind == "para"]
    assert para, "密集正文应当合并为段落"
    assert para[0].n_lines >= 3


def test_iou() -> None:
    from vbudget.regions import Block
    a = Block("a", 0, 0, 100, 100)
    b = Block("b", 50, 50, 150, 150)
    assert 0 < a.iou(b) < 1
    assert a.iou(a) == 1.0
