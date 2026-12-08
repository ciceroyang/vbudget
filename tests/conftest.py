"""共享测试夹具：一个假的 OpenAI 兼容端点。

用处：client/service 的所有行为（流式计时、usage 解析、多图计数、请求体字段）
都可以在毫秒级验证，不需要加载 177B 模型。
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest


class _Handler(BaseHTTPRequestHandler):
    server_version = "MockModel/1.0"

    def log_message(self, *args: Any) -> None:  # 静音
        pass

    def do_POST(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        self.server.last_request = body      # type: ignore[attr-defined]
        self.server.ncalls = getattr(self.server, "ncalls", 0) + 1  # type: ignore[attr-defined]

        messages = body.get("messages") or [{}]
        content = messages[0].get("content")
        n_images = sum(1 for p in content if p.get("type") == "image_url") \
            if isinstance(content, list) else 0
        prompt_tokens = 12 + n_images * 258

        time.sleep(0.03)                     # 让 TTFT 可测量

        if body.get("stream"):
            usage = {"prompt_tokens": prompt_tokens, "completion_tokens": 2,
                     "total_tokens": prompt_tokens + 2}
            chunks = [
                {"choices": [{"delta": {"content": "答案是"}}]},
                {"choices": [{"delta": {"content": " 42"}}]},
            ]
            if (body.get("stream_options") or {}).get("include_usage"):
                chunks.append({"choices": [], "usage": usage})
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for c in chunks:
                self.wfile.write(f"data: {json.dumps(c)}\n\n".encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return

        payload = {
            "choices": [{"message": {"content": "答案是 42"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 2,
                      "total_tokens": prompt_tokens + 2},
        }
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class MockModel:
    def __init__(self) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base(self) -> str:
        host, port = self.httpd.server_address
        return f"http://{host}:{port}/v1"

    @property
    def last_request(self) -> dict:
        return getattr(self.httpd, "last_request", {})

    @property
    def ncalls(self) -> int:
        return getattr(self.httpd, "ncalls", 0)

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def mock_model():
    m = MockModel()
    try:
        yield m
    finally:
        m.stop()
