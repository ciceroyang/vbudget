"""D1 探针：验证端点能力（文本 / 图像 / usage 是否可信）。

用法：
    python scripts/probe_endpoint.py [--base URL] [--model NAME]
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import time

import requests
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def make_test_image(w: int = 900, h: int = 1400) -> Image.Image:
    """造一张类截图：标题 + 若干条目，每条含金额与单号。"""
    img = Image.new("RGB", (w, h), (250, 250, 250))
    d = ImageDraw.Draw(img)
    title = load_font(34)
    body = load_font(24)
    small = load_font(20)

    d.rectangle([0, 0, w, 96], fill=(235, 236, 240))
    d.text((28, 28), "订单明细 2026-12", font=title, fill=(20, 20, 20))

    rows = [
        ("A1  键盘保护膜", "¥ 39.00", "NO-20261208-4471"),
        ("A2  24W 充电头", "¥ 59.00", "NO-20261208-4472"),
        ("A3  编织数据线 1.5m", "¥ 25.50", "NO-20261208-4473"),
        ("A4  收纳袋", "¥ 12.00", "NO-20261208-4474"),
        ("A5  屏幕清洁套装", "¥ 18.80", "NO-20261208-4475"),
    ]
    y = 130
    for name, price, no in rows:
        d.line([(24, y), (w - 24, y)], fill=(228, 228, 228), width=1)
        d.text((32, y + 18), name, font=body, fill=(30, 30, 30))
        d.text((w - 260, y + 18), price, font=body, fill=(180, 40, 40))
        d.text((32, y + 62), no, font=small, fill=(110, 110, 110))
        y += 120
    d.text((32, y + 20), "合计：¥ 154.30", font=body, fill=(20, 20, 20))
    return img


def to_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


def post(base: str, payload: dict, timeout: int = 600) -> tuple[dict, float]:
    t0 = time.perf_counter()
    r = requests.post(f"{base}/chat/completions", json=payload, timeout=timeout)
    dt = time.perf_counter() - t0
    r.raise_for_status()
    return r.json(), dt


def show(tag: str, resp: dict, dt: float) -> None:
    usage = resp.get("usage")
    content = ""
    try:
        content = resp["choices"][0]["message"]["content"] or ""
    except Exception:
        pass
    print(f"\n--- {tag} ---")
    print(f"wall={dt:.2f}s  usage={json.dumps(usage, ensure_ascii=False)}")
    print(f"content[:200]={content[:200]!r}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--model", default="qwen3.8-flash-next")
    args = ap.parse_args()

    print("=== 1) 文本 ===")
    resp, dt = post(args.base, {
        "model": args.model,
        "messages": [{"role": "user", "content": "用一句话说明你收到了这条消息。"}],
        "max_tokens": 64,
    })
    show("text", resp, dt)

    img = make_test_image()
    print(f"\n图像尺寸: {img.size}  像素: {img.size[0] * img.size[1]}")

    for tag, size in [("image 900x1400", None), ("image 450x700", (450, 700))]:
        cur = img if size is None else img.resize(size)
        payload = {
            "model": args.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": "图里 A4 那一行的金额是多少？只输出数字。"},
                    {"type": "image_url", "image_url": {"url": to_data_url(cur)}},
                ],
            }],
            "max_tokens": 64,
        }
        try:
            resp, dt = post(args.base, payload)
            show(tag, resp, dt)
        except Exception as exc:  # noqa: BLE001
            print(f"\n--- {tag} --- FAILED: {type(exc).__name__}: {exc}")

    print("\n=== 4) 模型列表 ===")
    try:
        r = requests.get(f"{args.base}/models", timeout=30)
        print(r.status_code, r.text[:300])
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: {exc}")


if __name__ == "__main__":
    main()
