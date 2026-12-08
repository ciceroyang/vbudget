"""预算分配：在给定 token 预算内决定「发哪几块」。

策略（可调，但每一步都有明确理由）：
1. 锚点必发 —— 没有它，模型不知道自己在看长图的哪一段。
   - 普通图：整图缩略图（长边 512）
   - 超长图（高/宽 > 3）：裁剪位置附近的**横带**（全宽 × 上下各 2 倍裁剪高）
     不能把 1920x9385 等比缩成长边 512，那会得到 42x208 的细条，谁也看不清。
2. 主候选必发。
3. 是否要第二个候选，看分数落差。
4. 超预算时先砍第二块，再按 0.9/0.8/... 缩裁剪，**最后才动锚点**（且不低于底线）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .regions import Block
from .score import Scored
from .tokens import QWENOX, VisionSpec, downscale_to_tokens, image_tokens

TALL_RATIO = 3.0          # 高/宽 超过此值按超长图处理
BAND_PAD_RATIO = 0.4      # 横带上下各留 0.4 倍图宽的余量
BAND_MAX_ASPECT = 1.6     # 横带高度不得超过宽度的 1.6 倍，否则又变成细条
BAND_LONG_SIDE = 448
THUMB_LONG_SIDE = 512
MIN_ANCHOR_TOKENS = 96    # 锚点预算底线，不允许被压到没有


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


@dataclass
class Box:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def w(self) -> int:
        return max(1, self.x1 - self.x0)

    @property
    def h(self) -> int:
        return max(1, self.y1 - self.y0)

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass
class Plan:
    crops: list[Box] = field(default_factory=list)
    anchor_bands: list[Box] = field(default_factory=list)   # 超长图的横带锚点
    band_long_side: int = BAND_LONG_SIDE
    thumb_long_side: int = THUMB_LONG_SIDE
    crop_scale: float = 1.0
    est_tokens: int = 0
    chosen: list[Scored] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    mode: str = "crop"                                       # crop | downscale
    downscale_size: tuple[int, int] = (0, 0)

    @property
    def has_thumb(self) -> bool:
        return not self.anchor_bands

    def describe(self) -> str:
        if self.mode == "downscale":
            return (f"{self.est_tokens}tok = 整图降采样到 "
                    f"{self.downscale_size[0]}x{self.downscale_size[1]}")
        parts: list[str] = []
        if self.anchor_bands:
            parts += [f"band{b.w}x{b.h}@{b.y0}" for b in self.anchor_bands]
        else:
            parts.append(f"thumb{self.thumb_long_side}")
        parts += [f"{b.w}x{b.h}@{b.y0}" for b in self.crops]
        scale = "" if self.crop_scale == 1.0 else f" (crop x{self.crop_scale:.2f})"
        return f"{self.est_tokens}tok = " + " + ".join(parts) + scale


@dataclass
class PolicyParams:
    thumb_long_side: int = THUMB_LONG_SIDE
    pad_v: float = 0.9          # 裁剪上下各留 0.9 个块高
    pad_h: float = 0.02         # 左右各留 2% 图宽
    k_max: int = 2
    second_ratio: float = 0.6   # raw2/raw1 低于此值就不再选第二块
    iou_skip: float = 0.3
    budget: int = 1200          # 视觉 token 预算上限（1200 在 8 题实测上不掉精度）
    adaptive: bool = True       # 按图大小自动选策略
    cliff_ratio: float = 1.5    # 超过 max_pixels 的多少倍算「悬崖区」

    def mode_for(self, width: int, height: int, spec: VisionSpec = QWENOX) -> str:
        """图小就整体降采样，图大到会被引擎压就裁。

        依据：实测在 <=1.5x max_pixels 的图上，均匀降采样既保上下文又不丢细节，
        比有风险的裁剪更稳；一旦超过这个量级，引擎会把整图压到 1920² 以内，
        小字直接糊掉，此时只有按原始像素送出的裁剪能读对。
        """
        if not self.adaptive:
            return "crop"
        return "downscale" if width * height <= self.cliff_ratio * spec.max_pixels else "crop"


# ---------- 尺寸与估算 ----------

def render_size(width: int, height: int, long_side: int) -> tuple[int, int]:
    s = long_side / max(width, height)
    return max(1, int(width * s)), max(1, int(height * s))


def _thumb_size(width: int, height: int, long_side: int) -> tuple[int, int]:
    return render_size(width, height, long_side)


def band_for(width: int, height: int, crop: Box,
             pad_ratio: float = BAND_PAD_RATIO) -> Box:
    """裁剪位置附近的横带（全宽），作为超长图的锚点。

    两个约束缺一不可：
      1. 余量按**图宽**算，不按裁剪高度算 —— 长页上的裁剪块本身可能就有
         2000+ px 高，再用它的倍数做余量，横带会占满整页。
      2. 高度上限为宽度的 1.6 倍 —— 否则全宽横带被缩到长边 448 后又变成细条。
    """
    pad = int(pad_ratio * width)
    y0 = int(_clamp(crop.y0 - pad, 0, height))
    y1 = int(_clamp(crop.y1 + pad, 0, height))

    max_h = int(width * BAND_MAX_ASPECT)
    if y1 - y0 > max_h:
        mid = (y0 + y1) // 2
        y0 = max(0, mid - max_h // 2)
        y1 = min(height, y0 + max_h)
    if y1 - y0 < 32:
        y1 = min(height, y0 + 32)
    return Box(0, y0, width, y1)


def estimate(plan: Plan, width: int, height: int,
             spec: VisionSpec = QWENOX) -> int:
    total = 0
    if plan.anchor_bands:
        for b in plan.anchor_bands:
            w, h = render_size(b.w, b.h, plan.band_long_side)
            total += image_tokens(w, h, spec)
    else:
        w, h = _thumb_size(width, height, plan.thumb_long_side)
        total += image_tokens(w, h, spec)
    for b in plan.crops:
        w = max(1, int(b.w * plan.crop_scale))
        h = max(1, int(b.h * plan.crop_scale))
        total += image_tokens(w, h, spec)
    return total


# ---------- 裁剪 ----------

def block_to_box(block: Block, width: int, height: int,
                 params: PolicyParams) -> Box:
    pad_y = block.h * params.pad_v
    pad_x = width * params.pad_h
    return Box(
        x0=int(_clamp(block.x0 - pad_x, 0, width)),
        y0=int(_clamp(block.y0 - pad_y, 0, height)),
        x1=int(_clamp(block.x1 + pad_x, 0, width)),
        y1=int(_clamp(block.y1 + pad_y, 0, height)),
    )


def _box_iou(a: Box, b: Box) -> float:
    ix0, iy0 = max(a.x0, b.x0), max(a.y0, b.y0)
    ix1, iy1 = min(a.x1, b.x1), min(a.y1, b.y1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    union = a.w * a.h + b.w * b.h - inter
    return inter / union if union > 0 else 0.0


def plan_crops(scored: list[Scored], width: int, height: int,
               params: PolicyParams | None = None,
               spec: VisionSpec = QWENOX) -> Plan:
    p = params or PolicyParams()
    plan = Plan(thumb_long_side=p.thumb_long_side)

    if not scored:
        plan.notes.append("no-candidates")
        if height / max(1, width) > TALL_RATIO:
            plan.anchor_bands = [Box(0, 0, width, min(height, int(width * 1.2)))]
        plan.est_tokens = estimate(plan, width, height, spec)
        return plan

    # 1) 选主候选
    top = scored[0]
    boxes: list[Box] = [block_to_box(top.block, width, height, p)]

    # 2) 决定要不要第二个
    second = None
    if p.k_max > 1 and len(scored) > 1:
        for cand in scored[1:]:
            cand_box = block_to_box(cand.block, width, height, p)
            if _box_iou(boxes[0], cand_box) > p.iou_skip:
                continue
            if cand.raw >= p.second_ratio * top.raw:
                second = (cand, cand_box)
            break
    if second is not None:
        boxes.append(second[1])
    else:
        plan.notes.append("single-region")

    # 3) 锚点：超长图用横带，普通图用缩略图
    if height / max(1, width) > TALL_RATIO:
        plan.anchor_bands = [band_for(width, height, boxes[0])]
    plan.crops = boxes

    # 4) 预算：先砍第二块，再缩裁剪，最后才动锚点
    plan.est_tokens = estimate(plan, width, height, spec)
    if plan.est_tokens > p.budget and len(plan.crops) > 1:
        plan.crops = plan.crops[:1]
        plan.notes.append("budget-drop-second")
        plan.est_tokens = estimate(plan, width, height, spec)

    scale = 1.0
    while plan.est_tokens > p.budget and scale > 0.5:
        scale = round(scale - 0.1, 2)
        plan.crop_scale = scale
        plan.est_tokens = estimate(plan, width, height, spec)
        plan.notes.append(f"budget-shrink-crop x{scale:.1f}")

    # 锚点低于底线时，宁可超预算也要保证它
    if plan.est_tokens < MIN_ANCHOR_TOKENS:
        plan.notes.append("anchor-below-floor")

    plan.chosen = [s for s in scored if s.block == top.block][:1]
    if len(plan.crops) > 1:
        plan.chosen = scored[:2]
    return plan


# ---------- 小图策略 ----------

def plan_downscale(width: int, height: int, params: PolicyParams,
                   spec: VisionSpec = QWENOX) -> Plan:
    """小图策略：整图降采样到预算内，不做 OCR（省掉 3-5 秒），保留全局上下文。"""
    full = image_tokens(width, height, spec)
    target = max(spec.marker_tokens + 64, min(params.budget, full))
    w, h = downscale_to_tokens(width, height, target, spec)
    return Plan(mode="downscale", est_tokens=target, downscale_size=(w, h),
                notes=["adaptive:small-image"])


def plan_for(width: int, height: int, params: PolicyParams | None = None,
             spec: VisionSpec = QWENOX) -> Plan | None:
    """按图大小选策略。返回 None 表示需要裁（调用方再做 OCR 与打分）。

    决策放在 OCR 之前是刻意的：小图根本不需要 OCR，能省掉 3-5 秒。
    """
    p = params or PolicyParams()
    if p.mode_for(width, height, spec) == "downscale":
        return plan_downscale(width, height, p, spec)
    return None


__all__ = [
    "BAND_LONG_SIDE",
    "TALL_RATIO",
    "Box",
    "Plan",
    "PolicyParams",
    "band_for",
    "block_to_box",
    "estimate",
    "plan_crops",
    "plan_downscale",
    "plan_for",
    "render_size",
]
