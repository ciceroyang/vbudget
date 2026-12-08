"""HTTP 服务测试：走真实 handler，上游指向假端点。"""
from __future__ import annotations

import base64
import io
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
import requests
from PIL import Image

from vbudget.client import EndpointConfig
from vbudget.pipeline import VBudget
from vbudget.service import Handler


@pytest.fixture
def service(mock_model):
    Handler.vb = VBudget()
    Handler.cfg = EndpointConfig(base=mock_model.base, model="mock")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    host, port = httpd.server_address
    try:
        yield f"http://{host}:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def png_b64(size=(800, 600)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_health(service: str) -> None:
    r = requests.get(f"{service}/health", timeout=10)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["px_per_token"] == 32
    assert body["max_pixels"] == 1920 * 1920


def test_plan_on_small_image_uses_downscale(service: str) -> None:
    r = requests.post(f"{service}/plan",
                      json={"image": png_b64(), "query": "图里是什么？"}, timeout=60)
    assert r.status_code == 200
    plan = r.json()["plan"]
    assert plan["crops"] == []
    assert "adaptive:small-image" in plan["notes"]
    assert plan["est_tokens"] <= 1200


def test_ask_returns_answer_and_timing(service: str) -> None:
    r = requests.post(f"{service}/ask",
                      json={"image": png_b64(), "query": "图里是什么？"}, timeout=60)
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "答案是 42"
    assert body["usage"]["prompt_tokens"] > 0
    assert body["timing"]["ttft"] >= 0
    assert body["timing"]["total"] >= body["timing"]["ttft"]


def test_bad_request_without_query(service: str) -> None:
    r = requests.post(f"{service}/plan", json={"image": png_b64()}, timeout=10)
    assert r.status_code == 400
    assert "query" in r.json()["error"]


def test_bad_request_with_bad_image(service: str) -> None:
    r = requests.post(f"{service}/plan", json={"image": "not-a-path", "query": "q"},
                      timeout=10)
    assert r.status_code == 400


def test_unknown_route(service: str) -> None:
    assert requests.get(f"{service}/nope", timeout=10).status_code == 404
    assert requests.post(f"{service}/nope", json={}, timeout=10).status_code == 404


def test_local_path_input(service: str, tmp_path: Path) -> None:
    p = tmp_path / "shot.png"
    Image.new("RGB", (640, 480), "gray").save(p)
    r = requests.post(f"{service}/ask", json={"image": str(p), "query": "图里是什么？"},
                      timeout=60)
    assert r.status_code == 200
    assert r.json()["answer"] == "答案是 42"
