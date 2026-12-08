"""把 Plan 落成真实图片。"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw

from .policy import Box, Plan, render_size


def render_thumb(img: Image.Image, long_side: int) -> Image.Image:
    s = long_side / max(img.size)
    if s >= 1.0:
        return img.copy()
    return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))),
                      Image.LANCZOS)


def render_crop(img: Image.Image, box: Box, scale: float = 1.0) -> Image.Image:
    im = img.crop(box.as_tuple())
    if scale != 1.0 and scale > 0:
        return im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))),
                         Image.LANCZOS)
    return im


def render_band(img: Image.Image, box: Box, long_side: int) -> Image.Image:
    """超长图的锚点横带：按长边缩，保持可辨认的上下文。"""
    im = img.crop(box.as_tuple())
    w, h = render_size(im.width, im.height, long_side)
    if (w, h) == im.size:
        return im
    return im.resize((w, h), Image.LANCZOS)


def render_plan(img: Image.Image, plan: Plan) -> list[Image.Image]:
    """锚点排第一（建立「我在看哪」的锚），其后是裁剪块。

    - 普通图：整图缩略图作锚
    - 超长图：裁剪邻域的横带作锚（等比缩整页会退化成 42x208 的细条）
    - 降采样模式：只发一张缩小的整图
    """
    if plan.mode == "downscale":
        w, h = plan.downscale_size
        if w <= 0 or h <= 0 or (w, h) == img.size:
            return [img.copy()]
        return [img.resize((w, h), Image.LANCZOS)]

    out: list[Image.Image] = []
    if plan.anchor_bands:
        out.extend(render_band(img, b, plan.band_long_side) for b in plan.anchor_bands)
    else:
        out.append(render_thumb(img, plan.thumb_long_side))
    out.extend(render_crop(img, b, plan.crop_scale) for b in plan.crops)
    return out


def save_plan(img: Image.Image, plan: Plan, out_dir: str | Path) -> list[Path]:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for i, im in enumerate(render_plan(img, plan)):
        p = d / f"{i:02d}_{im.width}x{im.height}.png"
        im.save(p)
        paths.append(p)
    return paths


def visualize(img: Image.Image, plan: Plan, out_path: str | Path,
              long_side: int = 1000) -> Path:
    """在原图上画出锚点（蓝）与裁剪框（红），用于演示与调参。"""
    vis = img.copy()
    d = ImageDraw.Draw(vis)
    w = max(4, int(vis.width / 500))
    for b in plan.anchor_bands:
        d.rectangle(b.as_tuple(), outline=(40, 120, 220), width=w)
    colors = [(220, 40, 40), (240, 160, 20), (40, 170, 90)]
    for i, box in enumerate(plan.crops):
        d.rectangle(box.as_tuple(), outline=colors[i % len(colors)], width=w)

    s = long_side / max(vis.size)
    vis = vis.resize((int(vis.width * s), int(vis.height * s)), Image.LANCZOS)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    vis.save(p)
    return p


def contact_sheet(images: Sequence[Image.Image], out_path: str | Path,
                  gap: int = 12, bg: tuple[int, int, int] = (245, 245, 248)) -> Path:
    """把多张图纵向拼成一张，方便一眼看出「发了什么」。"""
    ims = list(images)
    if not ims:
        raise ValueError("没有任何图片")
    w = max(i.width for i in ims)
    scaled = [i if i.width == w else i.resize(
        (w, max(1, int(i.height * w / i.width))), Image.LANCZOS) for i in ims]
    h = sum(i.height for i in scaled) + gap * (len(scaled) + 1)
    sheet = Image.new("RGB", (w + gap * 2, h), bg)
    y = gap
    for i in scaled:
        sheet.paste(i, (gap, y))
        y += i.height + gap
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(p)
    return p


__all__ = [
    "contact_sheet",
    "render_band",
    "render_crop",
    "render_plan",
    "render_thumb",
    "save_plan",
    "visualize",
]
