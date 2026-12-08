"""OpenAI 兼容端点客户端：流式计时、usage 采集、思考模式开关。

计时口径（三处，缺一不可）：
    ttft        —— 首个 chunk 到达，≈ prefill 完成时刻（带宽机型上这是主战场）
    first_content —— 首个正文字符到达（关掉思考时应与 ttft 差几个 ms）
    total       —— 流结束

这两个分开记，是为了在「模型开始思考」时能区分是 prefill 慢还是 decode 慢。
"""
from __future__ import annotations

import base64
import json
import math
import mimetypes
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from .tokens import QWENOX, VisionSpec, image_tokens


@dataclass
class Reply:
    content: str = ""
    reasoning: str = ""
    ttft: float = float("nan")          # 首个 chunk
    first_content: float = float("nan")  # 首个正文字符
    total: float = 0.0
    chunks: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    image_tokens_est: int = 0
    n_images: int = 0
    raw_usage: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return bool(self.content.strip())


@dataclass
class EndpointConfig:
    base: str = "http://127.0.0.1:8731/v1"
    model: str = "qwen3.8-flash-next"
    api_key: str = "local"
    timeout: float = 900.0
    vision_spec: VisionSpec = QWENOX
    supports_enable_thinking: bool = True


def encode_image(path: str | Path) -> str:
    """把本地图片编成 data URL。"""
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode()
    return f"data:{mime};base64,{b64}"


def image_part(path: str | Path) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": encode_image(path)}}


class ChatClient:
    """一个端点的薄封装。刻意不用 openai SDK，避免版本漂移影响计时。"""

    def __init__(self, cfg: EndpointConfig | None = None) -> None:
        self.cfg = cfg or EndpointConfig()
        self._session = requests.Session()
        self._session.headers.update({
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.cfg.api_key}",
        })

    # ---------- 基础 ----------

    def _payload(self, content: Any, *, stream: bool, max_tokens: int,
                 temperature: float, enable_thinking: bool | None,
                 extra: dict | None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": stream,
        }
        if enable_thinking is not None and self.cfg.supports_enable_thinking:
            payload["enable_thinking"] = enable_thinking
        if stream:
            # 流式默认不回 usage，必须显式要求；否则省了多少 token 无从验证
            payload["stream_options"] = {"include_usage": True}
        if extra:
            payload.update(extra)
        return payload

    # ---------- 单次调用 ----------

    def ask(self, content: Any, *, max_tokens: int = 128, temperature: float = 0.0,
            enable_thinking: bool | None = False, stream: bool = True,
            image_sizes: Sequence[tuple[int, int]] = (), extra: dict | None = None) -> Reply:
        """content 可以是字符串，也可以是 OpenAI 的 content parts 列表。"""
        payload = self._payload(content, stream=stream, max_tokens=max_tokens,
                                temperature=temperature,
                                enable_thinking=enable_thinking, extra=extra)
        reply = Reply(n_images=len(image_sizes))
        reply.image_tokens_est = sum(
            image_tokens(w, h, self.cfg.vision_spec) for w, h in image_sizes
        )

        t0 = time.perf_counter()
        if stream:
            with self._session.post(f"{self.cfg.base}/chat/completions",
                                    json=payload, stream=True,
                                    timeout=self.cfg.timeout) as r:
                r.raise_for_status()
                for line in r.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    reply.chunks += 1
                    now = time.perf_counter() - t0
                    if math.isnan(reply.ttft):
                        reply.ttft = now
                    try:
                        j = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if j.get("usage"):
                        reply.raw_usage = j["usage"]
                    choice = (j.get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    if delta.get("reasoning_content"):
                        reply.reasoning += delta["reasoning_content"]
                    if delta.get("content"):
                        if math.isnan(reply.first_content):
                            reply.first_content = now
                        reply.content += delta["content"]
        else:
            r = self._session.post(f"{self.cfg.base}/chat/completions",
                                   json=payload, timeout=self.cfg.timeout)
            r.raise_for_status()
            j = r.json()
            reply.raw_usage = j.get("usage") or {}
            msg = (j.get("choices") or [{}])[0].get("message") or {}
            reply.content = msg.get("content") or ""
            reply.reasoning = msg.get("reasoning_content") or ""
            reply.ttft = time.perf_counter() - t0

        reply.total = time.perf_counter() - t0
        usage = reply.raw_usage or {}
        reply.prompt_tokens = int(usage.get("prompt_tokens") or 0)
        reply.completion_tokens = int(usage.get("completion_tokens") or 0)
        return reply

    def ask_images(self, images: Iterable[str | Path], prompt: str, **kw) -> Reply:
        parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        sizes: list[tuple[int, int]] = []
        for p in images:
            parts.append(image_part(p))
            from PIL import Image
            with Image.open(p) as im:
                sizes.append(im.size)
        return self.ask(parts, image_sizes=sizes, **kw)

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> ChatClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


# ---------- 统计 ----------

def percentile(values: Sequence[float], q: float) -> float:
    """线性插值分位数（不引入 numpy 依赖）。"""
    xs = sorted(v for v in values if v == v)
    if not xs:
        return float("nan")
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


@dataclass
class Timing:
    n: int
    ttft_p50: float
    ttft_p95: float
    total_p50: float
    total_p95: float

    @classmethod
    def from_replies(cls, replies: Sequence[Reply]) -> Timing:
        ttft = [r.ttft for r in replies]
        total = [r.total for r in replies]
        return cls(len(replies), percentile(ttft, 0.5), percentile(ttft, 0.95),
                   percentile(total, 0.5), percentile(total, 0.95))

    def __str__(self) -> str:
        return (f"n={self.n} ttft p50={self.ttft_p50:.3f}s p95={self.ttft_p95:.3f}s "
                f"total p50={self.total_p50:.3f}s p95={self.total_p95:.3f}s")


__all__ = [
    "ChatClient",
    "EndpointConfig",
    "Reply",
    "Timing",
    "encode_image",
    "image_part",
    "percentile",
]
