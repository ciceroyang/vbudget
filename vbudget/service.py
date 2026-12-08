"""本地 HTTP 服务（只用标准库，无额外依赖）。

    python -m vbudget.service --port 8752

    GET  /health              -> 端点与模型信息
    POST /plan   {"image": path|dataurl, "query": "..."}
    POST /ask    {"image": ..., "query": "...", "budget": 1600, "max_tokens": 128}

image 支持三种形式：本地绝对路径、data URL、裸 base64（自动按 PNG 处理）。
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

from . import __version__
from .client import ChatClient, EndpointConfig
from .pipeline import Diagnostics, VBudget
from .policy import PolicyParams

_LOCK = threading.Lock()
_CACHE: dict[str, Diagnostics] = {}


def _load_image(value: str) -> Image.Image:
    if value.startswith("data:"):
        _, b64 = value.split(",", 1)
        return Image.open(io.BytesIO(base64.b64decode(b64)))
    p = Path(value)
    if p.exists():
        return Image.open(p)
    try:
        return Image.open(io.BytesIO(base64.b64decode(value)))
    except Exception as exc:
        raise ValueError("image 既不是可读路径也不是可解码的 base64") from exc


class Handler(BaseHTTPRequestHandler):
    server_version = "vbudget/" + __version__
    vb: VBudget
    cfg: EndpointConfig

    # ---------- 基础 ----------

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{time.strftime('%H:%M:%S')}] {fmt % args}", flush=True)

    def _send(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    # ---------- 路由 ----------

    def do_GET(self) -> None:
        if self.path.split("?")[0] != "/health":
            self._send(404, {"error": "not found"})
            return
        self._send(200, {
            "ok": True,
            "version": __version__,
            "base": self.cfg.base,
            "model": self.cfg.model,
            "px_per_token": self.vb.spec.px_per_token,
            "max_pixels": self.vb.spec.max_pixels,
            "min_pixels": self.vb.spec.min_pixels,
        })

    def do_POST(self) -> None:
        route = self.path.split("?")[0]
        # 先判路由再读请求体：否则未知路径会先被参数校验拦成 400
        if route not in ("/plan", "/ask"):
            self._send(404, {"error": "not found"})
            return

        try:
            req = self._read_json()
        except json.JSONDecodeError as exc:
            self._send(400, {"error": f"bad json: {exc}"})
            return

        image = req.get("image")
        query = req.get("query")
        if not image or not query:
            self._send(400, {"error": "需要 image 与 query"})
            return

        budget = int(req.get("budget", 1200))
        try:
            img = _load_image(str(image))
        except Exception as exc:
            self._send(400, {"error": str(exc)})
            return

        try:
            with _LOCK:                      # OCR 引擎非线程安全，串行化
                diag = Diagnostics()
                plan = self.vb.plan(query, img, PolicyParams(budget=budget), diag)
        except Exception as exc:
            self._send(500, {"error": f"plan failed: {type(exc).__name__}: {exc}"})
            return

        out: dict[str, Any] = {
            "plan": {
                "crops": [b.as_tuple() for b in plan.crops],
                "thumb_long_side": plan.thumb_long_side,
                "est_tokens": plan.est_tokens,
                "notes": plan.notes,
            },
            "diag": {"n_lines": diag.n_lines, "n_blocks": diag.n_blocks,
                     "top": diag.top},
        }

        if route == "/plan":
            self._send(200, out)
            return
        if route != "/ask":
            self._send(404, {"error": "not found"})
            return

        try:
            with ChatClient(self.cfg) as client:
                reply = self.vb.ask(client, img, query,
                                    max_tokens=int(req.get("max_tokens", 128)))
        except Exception as exc:
            self._send(502, {"error": f"model call failed: {type(exc).__name__}: {exc}",
                             **out})
            return

        out["answer"] = reply.content
        out["usage"] = {
            "prompt_tokens": reply.prompt_tokens,
            "completion_tokens": reply.completion_tokens,
            "image_tokens_est": reply.image_tokens_est,
        }
        out["timing"] = {"ttft": round(reply.ttft, 3), "total": round(reply.total, 3)}
        self._send(200, out)


def serve(host: str, port: int, cfg: EndpointConfig) -> None:
    Handler.vb = VBudget()
    Handler.cfg = cfg
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"vbudget service on http://{host}:{port}  (model={cfg.model})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye", flush=True)
    finally:
        httpd.server_close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8752)
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--model", default="qwen3.8-flash-next")
    args = ap.parse_args()
    serve(args.host, args.port, EndpointConfig(base=args.base, model=args.model))


if __name__ == "__main__":
    main()
