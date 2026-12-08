"""视觉 token 估算。

为什么需要它：所有「省了多少」的结论都建立在能准确说出一次请求吃多少视觉 token
之上。不同引擎对图像做 smart-resize（按 factor 对齐 + min/max 像素夹紧），
不做这一步估算，B0/B1/B3 的对比就没有共同基准。

本模块的两个预设参数由 Qwenox(gfx1151) 实测反推得出：
    - 32 px / 视觉 token，坐标对齐到 32 的倍数
    - min_pixels = 256²，max_pixels = 1920²
    - 图像前后各 1 个标记 token（+2）
验证方法见 scripts/verify_tokens.py。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

#: 每张图固定附带的起始/结束标记 token 数
MARKER_TOKENS = 2


@dataclass(frozen=True)
class VisionSpec:
    """一个引擎的视觉编码规格。

    Attributes:
        px_per_token: 一个视觉 token 覆盖的边长（像素）。
        factor: 边长对齐粒度，通常是 px_per_token。
        min_pixels: 小于此面积会被放大（避免过度压缩）。
        max_pixels: 大于此面积会被等比缩小 —— 这是「整图基线」丢分辨率的根源。
        marker_tokens: 每张图额外的标记 token。
    """

    px_per_token: int = 32
    factor: int = 32
    min_pixels: int = 256 * 256
    max_pixels: int = 1920 * 1920
    marker_tokens: int = MARKER_TOKENS

    @property
    def tokens_per_patch(self) -> int:
        return 1


#: Qwenox / Qwen3.8-Flash-Next 实测标定值
QWENOX = VisionSpec()

#: 保守占位：未标定的 OpenAI 兼容端点可先用它，再按 verify_tokens 修正
GENERIC = VisionSpec(px_per_token=28, factor=28,
                     min_pixels=4 * 28 * 28, max_pixels=1280 * 28 * 28)


def smart_resize(height: int, width: int, spec: VisionSpec = QWENOX) -> tuple[int, int]:
    """复现引擎的 smart-resize，返回 (height_bar, width_bar)。"""
    if height <= 0 or width <= 0:
        raise ValueError(f"图像尺寸非法: {width}x{height}")

    f = spec.factor
    h_bar = max(f, round(height / f) * f)
    w_bar = max(f, round(width / f) * f)

    if h_bar * w_bar > spec.max_pixels:
        beta = math.sqrt((height * width) / spec.max_pixels)
        h_bar = max(f, math.floor(height / beta / f) * f)
        w_bar = max(f, math.floor(width / beta / f) * f)
    elif h_bar * w_bar < spec.min_pixels:
        beta = math.sqrt(spec.min_pixels / (height * width))
        h_bar = math.ceil(height * beta / f) * f
        w_bar = math.ceil(width * beta / f) * f
    return h_bar, w_bar


def image_tokens(width: int, height: int, spec: VisionSpec = QWENOX) -> int:
    """一张 width×height 的图会产生多少视觉 token（含标记）。"""
    h_bar, w_bar = smart_resize(height, width, spec)
    patches = (h_bar // spec.factor) * (w_bar // spec.factor)
    return patches + spec.marker_tokens


def effective_resolution(width: int, height: int,
                         spec: VisionSpec = QWENOX) -> tuple[int, int]:
    """图像被引擎实际采信的分辨率。用于解释「为什么整图看不清小字」。"""
    return smart_resize(height, width, spec)[::-1]


def downscale_to_tokens(width: int, height: int, budget: int,
                        spec: VisionSpec = QWENOX) -> tuple[int, int]:
    """把图等比缩到不超过 budget 个视觉 token，返回目标像素尺寸。

    用于构造 B1（均匀降采样）对照 —— 把预算公平地给所有区域。
    """
    if budget <= spec.marker_tokens:
        raise ValueError("token 预算过小")
    patches = budget - spec.marker_tokens
    side = math.sqrt(patches) * spec.factor          # 正方形等效边长
    scale = min(1.0, side / max(width, height)) if max(width, height) else 1.0
    # 按面积更精确：目标像素数
    target_px = patches * spec.factor * spec.factor
    scale = min(1.0, math.sqrt(target_px / (width * height)))
    return max(1, int(width * scale)), max(1, int(height * scale))


def tokens_to_area(tokens: int, spec: VisionSpec = QWENOX) -> int:
    """token 数换算成可覆盖的像素面积（用于预算分配）。"""
    patches = max(1, tokens - spec.marker_tokens)
    return patches * spec.factor * spec.factor


__all__ = [
    "GENERIC",
    "MARKER_TOKENS",
    "QWENOX",
    "VisionSpec",
    "downscale_to_tokens",
    "effective_resolution",
    "image_tokens",
    "smart_resize",
    "tokens_to_area",
]
