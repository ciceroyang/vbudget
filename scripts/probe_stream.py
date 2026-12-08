"""补充探测：小图 min_pixels 行为 + 流式 SSE 是否可用（TTFT 测量前提）。"""
from __future__ import annotations

import base64
import io
import json
import time

import requests
from PIL import Image

BASE = "http://127.0.0.1:8731/v1"
MODEL = "qwen3.8-flash-next"
PROMPT = "什么颜色？一个词。"


def data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def ptok(content) -> int:
    r = requests.post(f"{BASE}/chat/completions", json={
        "model": MODEL, "messages": [{"role": "user", "content": content}],
        "max_tokens": 1, "temperature": 0, "enable_thinking": False,
    }, timeout=300)
    r.raise_for_status()
    return r.json()["usage"]["prompt_tokens"]


def main() -> None:
    base = ptok(PROMPT)
    print(f"文本基线 = {base}")
    print(f"\n{'size':>10} {'img_tok':>8} {'/32²':>8}")
    for w, h in [(32, 32), (64, 64), (100, 100), (128, 128),
                 (200, 200), (256, 256), (320, 320)]:
        n = ptok([
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": data_url(Image.new("RGB", (w, h), (90, 90, 90)))}},
        ]) - base
        print(f"{w}x{h:>6} {n:>8} {n / 1024:>8.2f}")

    print("\n=== 流式 SSE ===")
    img = Image.new("RGB", (640, 640), (200, 60, 60))
    payload = {
        "model": MODEL, "stream": True, "max_tokens": 32, "temperature": 0,
        "enable_thinking": False,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "这张图是什么颜色？"},
            {"type": "image_url", "image_url": {"url": data_url(img)}},
        ]}],
    }
    t0 = time.perf_counter()
    first = None
    chunks = 0
    text = []
    with requests.post(f"{BASE}/chat/completions", json=payload, stream=True, timeout=300) as r:
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            chunks += 1
            if first is None:
                first = time.perf_counter() - t0
            try:
                j = json.loads(data)
                delta = j["choices"][0].get("delta", {})
                if delta.get("content"):
                    text.append(delta["content"])
            except Exception:
                pass
    total = time.perf_counter() - t0
    print(f"TTFT={first:.3f}s  total={total:.3f}s  chunks={chunks}")
    print(f"text={''.join(text)!r}")


if __name__ == "__main__":
    main()
