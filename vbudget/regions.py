"""把 OCR 行合并成候选区域（block）。

三种候选并存，因为它们对应不同的提问方式：
    row  —— 同一横带上的若干 OCR 行（表格行、气泡、标题行）
    para —— 纵向相邻且横向对齐的多行（正文段落、说明文字）
    band —— 整幅图等分的横条（答案分散在长列表里、单块糊在一起时兜底）

裁剪粒度按 row 走最省 token，按 para 走最保上下文，band 是保险。
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .ocr import OcrLine, sort_reading_order


@dataclass(frozen=True)
class Block:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    kind: str = "row"
    n_lines: int = 1

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return max(1.0, self.w) * max(1.0, self.h)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    def iou(self, other: Block) -> float:
        ix0, iy0 = max(self.x0, other.x0), max(self.y0, other.y0)
        ix1, iy1 = min(self.x1, other.x1), min(self.y1, other.y1)
        if ix1 <= ix0 or iy1 <= iy0:
            return 0.0
        inter = (ix1 - ix0) * (iy1 - iy0)
        return inter / (self.area + other.area - inter)


def _union(lines: Sequence[OcrLine]) -> tuple[float, float, float, float]:
    return (min(l.x0 for l in lines), min(l.y0 for l in lines),
            max(l.x1 for l in lines), max(l.y1 for l in lines))


def _v_overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = min(a1, b1) - max(a0, b0)
    return max(0.0, inter) / max(1e-6, min(a1 - a0, b1 - b0))


def group_rows(lines: Sequence[OcrLine]) -> list[list[OcrLine]]:
    """把 OCR 行聚成横向行（同一 y 带上的多个文本框）。

    注意：判断基准必须是「当前行的参考中心线」，不能用不断扩张的并集 ——
    否则并集会一路吃掉后续所有行，整页表格塌成一行。
    """
    if not lines:
        return []
    ordered = sorted(lines, key=lambda l: l.cy)
    rows: list[list[OcrLine]] = []
    cur: list[OcrLine] = [ordered[0]]
    ref_cy = ordered[0].cy
    ref_h = ordered[0].h

    for line in ordered[1:]:
        tol = 0.55 * max(ref_h, line.h)
        if abs(line.cy - ref_cy) <= tol:
            cur.append(line)
            ref_cy = sum(l.cy for l in cur) / len(cur)
            ref_h = min(ref_h, line.h)
        else:
            rows.append(cur)
            cur = [line]
            ref_cy = line.cy
            ref_h = line.h
    rows.append(cur)
    for r in rows:
        r.sort(key=lambda l: l.x0)
    return rows


def build_blocks(lines: Sequence[OcrLine], width: int, height: int,
                 *, bands: bool = True, band_frac: float = 1 / 5) -> list[Block]:
    """生成 row / para / band 三类候选，按阅读顺序返回。"""
    blocks: list[Block] = []
    rows = group_rows(lines)

    row_blocks: list[Block] = []
    for r in rows:
        x0, y0, x1, y1 = _union(r)
        row_blocks.append(Block(
            text=" ".join(l.text for l in r),
            x0=x0, y0=y0, x1=x1, y1=y1, kind="row", n_lines=len(r)))

    # 纵向合并成段落：间隙 < 0.7 行高 且横向有 30% 以上重叠
    if row_blocks:
        merged: list[Block] = []
        cur = row_blocks[0]
        last_h = cur.h            # 用「上一行」的高度做基准，不用并集高度
        cur_single = cur.n_lines == 1
        for b in row_blocks[1:]:
            gap = b.y0 - cur.y1
            x_overlap = min(cur.x1, b.x1) - max(cur.x0, b.x0)
            overlap_ratio = max(0.0, x_overlap) / max(1e-6, min(cur.w, b.w))
            # 只合并「单列」的相邻行：多列行（表格行、键值对）本来就是独立记录，
            # 合并会把 55 行并成几个大块，检索时整块命中，定位精度直接归零。
            if (cur_single and b.n_lines == 1
                    and gap <= 0.45 * min(last_h, b.h)
                    and overlap_ratio >= 0.5):
                cur = Block(
                    text=cur.text + " " + b.text,
                    x0=min(cur.x0, b.x0), y0=min(cur.y0, b.y0),
                    x1=max(cur.x1, b.x1), y1=max(cur.y1, b.y1),
                    kind="para", n_lines=cur.n_lines + b.n_lines)
            else:
                merged.append(cur)
                cur = b
            cur_single = b.n_lines == 1
            last_h = b.h
        merged.append(cur)
        blocks.extend(merged)

    if bands and height > 0:
        band_h = max(1, int(height * band_frac))
        step = max(1, band_h // 2)
        y = 0
        while y < height:
            y1 = min(height, y + band_h)
            inside = [l for l in lines if l.cy >= y and l.cy < y1]
            if inside:
                x0, _, x1, _ = _union(inside)
                blocks.append(Block(
                    text=" ".join(l.text for l in sort_reading_order(inside)),
                    x0=x0, y0=y, x1=x1, y1=y1, kind="band", n_lines=len(inside)))
            if y1 >= height:
                break
            y += step

    return blocks


__all__ = ["Block", "build_blocks", "group_rows"]
