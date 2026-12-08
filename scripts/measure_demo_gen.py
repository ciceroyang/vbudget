"""合成测试数据：一张 4000x3000 的订单长截图。

用它是因为它「可归因」：每一行的文字、金额、单号都由代码生成，
真值天然已知，不需要人工标注就能验证「有没有读对」。
真实截图评测集另建（eval/），这里只负责冒烟与回归。
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

W, H = 4000, 3000
FONT = r"C:\Windows\Fonts\msyh.ttc"
FONT_BD = r"C:\Windows\Fonts\msyhbd.ttc"
ROW_H = 68
TOP = 130

ITEMS = ["键盘保护膜", "充电头", "数据线", "收纳袋", "清洁套装", "支架",
         "转接头", "鼠标垫", "耳机套", "读卡器", "延长线", "防尘塞"]


@dataclass
class Row:
    idx: int
    name: str
    amount: str
    order_no: str
    y0: int


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BD if bold else FONT, size)


def build_invoice(n: int = 40, size: tuple[int, int] = (W, H)) -> tuple[Image.Image, list[Row]]:
    w, h = size
    img = Image.new("RGB", (w, h), (252, 252, 253))
    d = ImageDraw.Draw(img)

    d.rectangle([0, 0, w, 104], fill=(232, 234, 240))
    d.text((60, 28), "订单明细汇总  2026-12-08", font=font(42, True), fill=(16, 16, 20))
    d.text((w - 760, 40), f"共 {n} 条 · 单位：元", font=font(26), fill=(90, 90, 100))

    rows: list[Row] = []
    rng = random.Random(7)
    for i in range(n):
        y = TOP + i * ROW_H
        if y + ROW_H > h:
            break
        no = f"NO-20261208-{4400 + i}"
        name = f"{ITEMS[i % len(ITEMS)]} {rng.choice('ABC')}型"
        amount = f"{rng.randint(8, 2400)}.{rng.randint(0, 99):02d}"
        rows.append(Row(i, name, amount, no, y))

        if i % 2 == 0:
            d.rectangle([0, y, w, y + ROW_H], fill=(247, 248, 250))
        d.text((56, y + 20), f"A{i + 1:02d}", font=font(21, True), fill=(40, 40, 48))
        d.text((210, y + 20), name, font=font(21), fill=(35, 35, 42))
        d.text((1900, y + 22), no, font=font(18), fill=(120, 120, 132))
        d.text((w - 550, y + 18), amount, font=font(23, True), fill=(170, 40, 40))

    return img, rows


__all__ = ["Row", "build_invoice", "font", "W", "H", "ROW_H", "TOP"]
