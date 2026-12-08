"""门面：把 OCR -> 分块 -> 打分 -> 预算 -> 渲染 串成一条链。

对外只暴露三件事：
    plan(query, image)    -> Plan          （纯本地，不调模型）
    render(image, plan)   -> list[Image]   （缩略图在前）
    ask(client, image, query) -> Reply     （端到端，一次调用）

OCR 是按图缓存的，同一张图重复提问不会重复识别 —— 这是让它可用的关键：
识别一次 5 秒可以接受，每问一次都 5 秒不行。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from PIL import Image

from .client import ChatClient, Reply
from .ocr import OcrEngine
from .policy import Plan, PolicyParams, plan_crops, plan_for
from .regions import Block, build_blocks
from .render import render_plan
from .score import Scored, score_blocks
from .tokens import QWENOX, VisionSpec


@dataclass
class Diagnostics:
    n_lines: int = 0
    n_blocks: int = 0
    notes: list = None
    top: list[tuple[float, str]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.top is None:
            self.top = []


class VBudget:
    def __init__(self, params: PolicyParams | None = None,
                 spec: VisionSpec = QWENOX,
                 ocr: OcrEngine | None = None) -> None:
        self.params = params or PolicyParams()
        self.spec = spec
        self._ocr = ocr

    @property
    def ocr(self) -> OcrEngine:
        if self._ocr is None:
            self._ocr = OcrEngine()
        return self._ocr

    # ---------- 本地部分 ----------

    def blocks(self, img: Image.Image) -> list[Block]:
        return build_blocks(self.ocr.read(img), *img.size)

    def score(self, query: str, img: Image.Image) -> list[Scored]:
        return score_blocks(query, self.blocks(img), *img.size)

    def plan(self, query: str, img: Image.Image,
             params: PolicyParams | None = None,
             diag: Diagnostics | None = None) -> Plan:
        p = params or self.params
        # 小图不需要 OCR：决策只看尺寸，能省掉 3-5 秒
        early = plan_for(*img.size, p, self.spec)
        if early is not None:
            if diag is not None:
                diag.notes = list(early.notes)
            return early

        scored = self.score(query, img)
        if diag is not None:
            diag.n_lines = len(self.ocr.read(img))
            diag.n_blocks = len(scored)
            diag.top = [(round(s.score, 3), s.block.text[:60]) for s in scored[:3]]
        return plan_crops(scored, *img.size, p, self.spec)

    # ---------- 渲染与调用 ----------

    def render(self, img: Image.Image, plan: Plan) -> list[Image.Image]:
        return render_plan(img, plan)

    def ask(self, client: ChatClient, img: Image.Image, query: str,
            tmp_dir: str | Path | None = None, **ask_kw) -> Reply:
        plan = self.plan(query, img)
        images = self.render(img, plan)
        d = Path(tmp_dir) if tmp_dir else None
        if d is None:
            import tempfile
            d = Path(tempfile.mkdtemp(prefix="vbudget-ask-"))
        d.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for i, im in enumerate(images):
            p = d / f"{i:02d}.png"
            im.save(p)
            paths.append(p)
        return client.ask_images(paths, query, **ask_kw)


__all__ = ["VBudget", "Diagnostics", "PolicyParams", "Plan"]
