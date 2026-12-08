"""反推视觉 token 公式：扫一串尺寸，测 实际 - 文本基线，与预测值对比。

用法：python scripts/verify_tokens.py
"""
from __future__ import annotations

import base64
import io
import json
import math

import requests
from PIL import Image

BASE = "http://127.0.0.1:8731/v1"
MODEL = "qwen3.8-flash-next"
PROMPT = "这张图是什么颜色？只回答一个词。"


def data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def prompt_tokens(content, extra=None) -> int:
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 1,
        "temperature": 0,
    }
    if extra:
        payload.update(extra)
    r = requests.post(f"{BASE}/chat/completions", json=payload, timeout=600)
    r.raise_for_status()
    return r.json()["usage"]["prompt_tokens"]


def predict(w: int, h: int, px_per_token: int = 32, mode: str = "round") -> int:
    f = {"round": lambda v: max(1, round(v / px_per_token)),
         "floor": lambda v: max(1, math.floor(v / px_per_token)),
         "ceil": lambda v: max(1, math.ceil(v / px_per_token))}[mode]
    nw, nh = f(w) * px_per_token, f(h) * px_per_token
    return (nw // px_per_token) * (nh // px_per_token)


def main() -> None:
    base = prompt_tokens(PROMPT)
    print(f"文本基线 prompt_tokens = {base}")

    sizes = [(448, 448), (896, 896), (1024, 1024), (1280, 720),
             (1920, 1080), (2560, 1440), (3000, 3000), (4000, 3000)]
    print(f"\n{'size':>12} {'actual_img':>10} {'round32':>8} {'floor32':>8} {'px/tok':>8}")
    for w, h in sizes:
        img = Image.new("RGB", (w, h), (128, 128, 128))
        content = [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": data_url(img)}},
        ]
        try:
            tot = prompt_tokens(content)
        except Exception as exc:  # noqa: BLE001
            print(f"{w}x{h:>7} FAILED {type(exc).__name__}: {exc}")
            continue
        actual = tot - base
        area = w * h
        print(f"{w}x{h:>7} {actual:>10} {predict(w,h):>8} "
              f"{predict(w,h,mode='floor'):>8} {area / max(actual,1):>8.0f}")

    print("\n=== 思考开关探测 ===")
    for extra in [
        {"enable_thinking": False},
        {"chat_template_kwargs": {"enable_thinking": False}},
        {"thinking": False},
    ]:
        try:
            r = requests.post(f"{BASE}/chat/completions", json={
                "model": MODEL,
                "messages": [{"role": "user", "content": "1+1=?"}],
                "max_tokens": 16, "temperature": 0, **extra,
            }, timeout=120)
            j = r.json()
            msg = j["choices"][0]["message"]
            print(f"{json.dumps(extra)} -> content={msg.get('content')!r} "
                  f"reasoning={(msg.get('reasoning_content') or '')[:40]!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"{json.dumps(extra)} -> FAILED {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
