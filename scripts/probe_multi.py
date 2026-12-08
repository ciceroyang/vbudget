"""确认两件事：流式能否带回 usage；一次请求能否吃多张图。"""
from __future__ import annotations

import base64
import io
import json

import requests
from PIL import Image

BASE = "http://127.0.0.1:8731/v1"
MODEL = "qwen3.8-flash-next"


def data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def parts(n_imgs: int, size=(512, 512), text="图里有什么？") -> list:
    p = [{"type": "text", "text": text}]
    for i in range(n_imgs):
        color = (60 + 40 * i, 90, 120)
        p.append({"type": "image_url",
                  "image_url": {"url": data_url(Image.new("RGB", size, color))}})
    return p


def nonstream(n_imgs: int) -> dict:
    r = requests.post(f"{BASE}/chat/completions", json={
        "model": MODEL, "max_tokens": 8, "temperature": 0, "enable_thinking": False,
        "messages": [{"role": "user", "content": parts(n_imgs)}],
    }, timeout=300)
    r.raise_for_status()
    return r.json()


def stream_usage(n_imgs: int, include: bool) -> dict | None:
    payload = {
        "model": MODEL, "max_tokens": 8, "temperature": 0, "enable_thinking": False,
        "stream": True,
        "messages": [{"role": "user", "content": parts(n_imgs)}],
    }
    if include:
        payload["stream_options"] = {"include_usage": True}
    usage = None
    with requests.post(f"{BASE}/chat/completions", json=payload, stream=True,
                       timeout=300) as r:
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                j = json.loads(data)
            except json.JSONDecodeError:
                continue
            if j.get("usage"):
                usage = j["usage"]
    return usage


def main() -> None:
    for n in (1, 2, 3):
        try:
            j = nonstream(n)
            print(f"非流式 {n} 图 -> usage={j.get('usage')}")
        except Exception as exc:  # noqa: BLE001
            print(f"非流式 {n} 图 -> FAILED {type(exc).__name__}: {exc}")

    print()
    for include in (False, True):
        u = stream_usage(1, include)
        print(f"流式 include_usage={include} -> usage={u}")


if __name__ == "__main__":
    main()
