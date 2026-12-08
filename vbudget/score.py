"""区域相关性打分：字符 n-gram BM25 + 精确串奖励 + 类型先验。

为什么不用 jieba / 句向量：
    目标是「定位」，不是「理解」。中文短查询用字符 bigram 的 BM25 已经很强，
    而且零依赖、可解释（能直接说出命中了哪个词）。句向量留到有了 dev 集
    再决定要不要加 —— 没有对照就加模型，是给自己造黑箱。

精确串奖励是这里最关键的项：查询里的 "A23"、"NO-2026..." 这类标识符，
一旦命中就几乎是决定性的。
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .regions import Block

_ASCII = re.compile(
    r"\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?"      # 127.0.0.1:9931 整串
    r"|[a-z]+(?:-[0-9a-z]+)+"                # t-2026-10417 整串（关键：不能拆）
    r"|[a-z]+[0-9]*"
    r"|[0-9]+(?:\.[0-9]+)?"
)
_CJK = re.compile(r"[\u4e00-\u9fff]")

KIND_PRIOR = {"row": 0.0, "para": -0.04, "band": -0.12}

# 紧凑度惩罚：目标本身是「用更少 token 看到同样的信息」，
# 所以大块必须证明自己更相关才算赢。没有这一项时，横带只要包含目标行
# 就能凭更多文字拿到更高的 BM25，把整条 4000px 的带子选走（实测踩过）。
COST_WEIGHT = 0.10
COST_REF_AREA = 1e4

# 位置指代规则：查询里出现这些词，说明答案在画面的固定区域，
# 而不是某个文字内容。纯 BM25 对这类查询是瞎的 —— 这是真实截图评测暴露的盲区。
# (关键词, 区域, 参数, 加权)
REGION_RULES: list[tuple[tuple[str, ...], str, float, float]] = [
    (("地址栏", "网址栏", "浏览器地址", "url 栏", "地址输入"), "top", 0.12, 1.2),
    (("任务栏", "系统托盘", "时钟", "右下角", "屏幕底"), "bottom_right", 0.12, 1.2),
    (("标题栏", "页面顶部", "最上面"), "top", 0.15, 0.8),
    (("状态栏", "页面底部", "最下面"), "bottom", 0.12, 0.8),
]


def region_bonus(query: str, block: Block, width: int, height: int) -> float:
    """查询指向画面区域时，落在该区域的候选获得加权。

    用「重叠比例」而不是「中心点」判定：桌面截图底部的任务栏常被 OCR
    并成一整条宽块，中心点可能落在画面正中，但它的的确确在底部。
    """
    if width <= 0 or height <= 0:
        return 0.0
    q = query.lower()
    for keys, kind, frac, weight in REGION_RULES:
        if not any(k in q for k in keys):
            continue
        if kind in ("top", "bottom"):
            ry0, ry1 = (0.0, frac * height) if kind == "top" else ((1 - frac) * height, height)
            overlap = max(0.0, min(block.y1, ry1) - max(block.y0, ry0))
            if overlap >= 0.3 * block.h:
                return weight
        elif kind == "bottom_right":
            ry0 = (1 - frac) * height
            overlap_y = max(0.0, min(block.y1, height) - max(block.y0, ry0))
            extend_x = max(0.0, block.x1 - 0.5 * width)
            if overlap_y >= 0.3 * block.h and extend_x >= 0.15 * block.w:
                return weight
    return 0.0


def tokenize(text: str) -> list[str]:
    s = text.lower()
    toks = _ASCII.findall(s)
    cjk = _CJK.findall(s)
    toks.extend(cjk)
    toks.extend(cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1))
    return toks


def ascii_tokens(text: str) -> list[str]:
    """查询里的标识符型 token（A23、NO-20261208-4422、48.5）。"""
    return [t for t in _ASCII.findall(text.lower()) if len(t) >= 2]


@dataclass
class Scored:
    block: Block
    score: float          # 归一化到 [0,1]，仅用于展示与排序
    bm25: float
    exact: float
    raw: float = 0.0      # 未做 min-max 的合成分，用于「是否还要看第二个区域」的门控


class _BM25:
    def __init__(self, docs: Sequence[str], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.tfs = [Counter(tokenize(d)) for d in docs]
        self.lens = [sum(c.values()) for c in self.tfs]
        self.avgdl = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        self.n = len(docs)
        df: Counter[str] = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        self.idf = {t: math.log(1 + (self.n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self._default_idf = math.log(1 + (self.n + 0.5) / 0.5) if self.n else 1.0

    def score(self, i: int, qtokens: Iterable[str]) -> float:
        tf = self.tfs[i]
        dl = self.lens[i] or 1
        total = 0.0
        for t in qtokens:
            f = tf.get(t)
            if not f:
                continue
            total += self.idf.get(t, self._default_idf) * (
                f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl)))
        return total


def score_blocks(query: str, blocks: Sequence[Block],
                 width: int = 0, height: int = 0) -> list[Scored]:
    """给每个 block 打分并归一化到 [0,1]。给尺寸时可启用位置先验。"""
    if not blocks:
        return []
    bm = _BM25([b.text for b in blocks])
    q = tokenize(query)
    ids = ascii_tokens(query)

    # 精确匹配按「稀有度」加权：T-2026-10417 只出现在一行，权重高；
    # 2026 出现在每一行（含提交时间），权重趋近 0。
    # 早先按固定 +2.5 计，导致公共片段把奖励平摊给所有行，排序退化成
    # 「哪个块含『金额』两个字」——表头因此胜出。这是实测出来的坑。
    n_blocks = len(blocks)
    lowered = [b.text.lower() for b in blocks]
    idf: dict[str, float] = {}
    for t in set(ids):
        df = sum(1 for text in lowered if t in text)
        idf[t] = math.log(1 + n_blocks / max(1, df))

    raw: list[Scored] = []
    for i, b in enumerate(blocks):
        s_bm = bm.score(i, q)
        low = lowered[i]
        s_ex = sum(idf[t] for t in ids if t in low)
        raw.append(Scored(block=b, score=0.0, bm25=s_bm, exact=s_ex))

    bm_max = max((r.bm25 for r in raw), default=0.0) or 1.0
    ex_max = max((r.exact for r in raw), default=0.0) or 1.0
    for r in raw:
        # 权重刻意偏向精确标识符：表格查询里 BM25 会被表头吃掉
        # （"工单号/金额"这些列名与问题用词完全重合，表头能拿 6 倍于目标行的 BM25 分），
        # 而真正决定定位的是「哪一行印着这个编号」。0.55/0.45 时表头会赢，
        # 这是实测出来的，不是拍脑袋。
        r.raw = 0.35 * (r.bm25 / bm_max) + 0.65 * (r.exact / ex_max)
        r.raw -= COST_WEIGHT * math.log10(max(1.0, r.block.area) / COST_REF_AREA)
        r.raw += region_bonus(query, r.block, width, height)   # 位置指代加权
        r.score = r.raw + KIND_PRIOR.get(r.block.kind, -0.1)
    top = max(r.score for r in raw)
    bot = min(r.score for r in raw)
    span = (top - bot) or 1.0
    for r in raw:
        r.score = (r.score - bot) / span
    raw.sort(key=lambda r: r.raw, reverse=True)
    return raw


__all__ = [
    "KIND_PRIOR",
    "REGION_RULES",
    "Scored",
    "ascii_tokens",
    "region_bonus",
    "score_blocks",
    "tokenize",
]
