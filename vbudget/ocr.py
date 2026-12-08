"""OCR 封装：只负责「定位」，不要求「读准」。

设计要点：
1. OCR 与查询无关 —— 同一张图只需跑一次，结果按内容哈希缓存。
2. 识别时先缩到 max_side，坐标再映射回原图。因为我们最终是把原分辨率
   的裁剪块交给 VLM 去读，OCR 只需要框对位置，不需要逐字精确。
3. 暗色主题先反色再识别；识别结果过少时自动重试一次。
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageOps

_OCR_HINT = (
    'OCR needs the optional dependencies: pip install "vbudget[ocr]"'
)


def _require_ocr() -> None:
    """OCR 是可选依赖。缺了要给出能照做的提示，而不是一个 numpy 的裸报错。"""
    for module in ("numpy", "rapidocr_onnxruntime"):
        try:
            __import__(module)
        except ModuleNotFoundError as exc:
            raise ModuleNotFoundError(_OCR_HINT) from exc

DEFAULT_MAX_SIDE = 2000
DEFAULT_MIN_SCORE = 0.45


@dataclass(frozen=True)
class OcrLine:
    """一行 OCR 结果，坐标一律是原图像素。"""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


def image_key(img: Image.Image) -> str:
    """内容级缓存键。

    只哈希缩略图 + 尺寸，不对全图做 tobytes()：长截图动辄 50 MB 以上，
    整体哈希在内存吃紧时（引擎占着显存/内存）会直接 MemoryError，
    而缓存键并不需要密码学强度。
    """
    h = hashlib.blake2b(digest_size=16)
    h.update(str(img.size).encode())
    h.update(img.mode.encode())
    proxy = img.convert("L").resize((64, 64), Image.BILINEAR)
    h.update(proxy.tobytes())
    return h.hexdigest()


class OcrEngine:
    def __init__(self, max_side: int = DEFAULT_MAX_SIDE,
                 min_score: float = DEFAULT_MIN_SCORE,
                 cache_dir: str | Path | None = ".cache/ocr") -> None:
        _require_ocr()
        from rapidocr_onnxruntime import RapidOCR

        self._impl = RapidOCR()
        self.max_side = max_side
        self.min_score = min_score
        self._cache: dict[str, list[OcrLine]] = {}
        self.cache_hits = 0
        # 磁盘缓存：同一张图第二次跑规划时省掉几秒到十几秒的识别
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---------- 对外 ----------

    def read(self, img: Image.Image) -> list[OcrLine]:
        key = f"{image_key(img)}|{self.max_side}"
        if key in self._cache:
            self.cache_hits += 1
            return self._cache[key]

        cached = self._load_disk(key)
        if cached is not None:
            self.cache_hits += 1
            self._cache[key] = cached
            return cached

        lines = self._read_scaled(img)
        if len(lines) < 3 and _is_dark(img):
            # 暗色主题：反色后重试，取识别更多的一次
            inverted = ImageOps.invert(img.convert("RGB"))
            alt = self._read_scaled(inverted)
            if len(alt) > len(lines):
                lines = alt
        self._cache[key] = lines
        self._save_disk(key, lines)
        return lines

    # ---------- 磁盘缓存 ----------

    def _disk_path(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        return self.cache_dir / f"{key.split('|')[0]}.json"

    def _load_disk(self, key: str) -> list[OcrLine] | None:
        p = self._disk_path(key)
        if not p or not p.exists():
            return None
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        if raw.get("max_side") != self.max_side:
            return None
        return [OcrLine(**d) for d in raw["lines"]]

    def _save_disk(self, key: str, lines: list[OcrLine]) -> None:
        p = self._disk_path(key)
        if not p:
            return
        payload = {"max_side": self.max_side,
                   "lines": [asdict(line) for line in lines]}
        try:
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass          # 缓存失败不影响主流程

    # ---------- 内部 ----------

    def _read_scaled(self, img: Image.Image) -> list[OcrLine]:
        """超过 max_side 时按块识别。

        长截图（1920x9385 这种）整体缩到 2000px 会把正文压成 3px 字，
        OCR 什么都读不出，路由器连候选都没有。所以按 max_side 见方切块，
        块间留 10% 重叠，最后去重。
        """
        src_w, src_h = img.size
        if max(src_w, src_h) <= self.max_side:
            return self._read_one(img, scale=1.0, offset=(0, 0))

        step = int(self.max_side * 0.9)
        lines: list[OcrLine] = []
        seen: set[tuple[str, int, int]] = set()
        y = 0
        while y < src_h:
            h = min(self.max_side, src_h - y)
            tile = img.crop((0, y, src_w, y + h))
            for line in self._read_one(tile, scale=1.0, offset=(0, y)):
                key = (line.text, int(line.cy / 8), int(line.cx / 8))
                if key in seen:
                    continue
                seen.add(key)
                lines.append(line)
            if y + h >= src_h:
                break
            y += step
        return lines

    def _read_one(self, img: Image.Image, scale: float,
                  offset: tuple[int, int]) -> list[OcrLine]:
        src_w, src_h = img.size
        scale = min(1.0, self.max_side / max(src_w, src_h)) if scale == 1.0 else scale
        work = img if scale >= 1.0 else img.resize(
            (max(1, int(src_w * scale)), max(1, int(src_h * scale))), Image.LANCZOS)
        import numpy as np

        arr = np.array(work.convert("RGB"))[:, :, ::-1]  # RGB -> BGR，RapidOCR 期望 BGR

        result, _ = self._impl(arr)
        out: list[OcrLine] = []
        inv = 1.0 / scale
        ox, oy = offset
        for box, text, score in (result or []):
            if not text or float(score) < self.min_score:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            out.append(OcrLine(
                text=str(text).strip(),
                x0=min(xs) * inv + ox, y0=min(ys) * inv + oy,
                x1=max(xs) * inv + ox, y1=max(ys) * inv + oy,
                score=float(score),
            ))
        return out


def _is_dark(img: Image.Image) -> bool:
    import numpy as np

    small = img.convert("L").resize((64, 64))
    return float(np.asarray(small).mean()) < 110.0


def lines_text(lines: Iterable[OcrLine]) -> str:
    return " ".join(l.text for l in lines)


def sort_reading_order(lines: Sequence[OcrLine]) -> list[OcrLine]:
    """按行优先、列次之的顺序排。"""
    return sorted(lines, key=lambda l: (round(l.cy / max(l.h, 1)), l.x0))


__all__ = ["OcrEngine", "OcrLine", "image_key", "lines_text", "sort_reading_order"]
