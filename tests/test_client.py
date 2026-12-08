"""客户端测试：流式计时、usage 解析、多图计数、请求体字段。"""
from __future__ import annotations

import math
from pathlib import Path

import pytest
from PIL import Image

from vbudget.client import ChatClient, EndpointConfig, Timing, percentile
from vbudget.tokens import image_tokens


@pytest.fixture
def client(mock_model):
    with ChatClient(EndpointConfig(base=mock_model.base, model="mock")) as c:
        yield c


def test_stream_reply_assembles_content(client) -> None:
    r = client.ask("图里是什么？", max_tokens=16)
    assert r.content == "答案是 42"
    assert r.chunks >= 3
    assert r.total > 0


def test_ttft_measured_separately_from_total(client) -> None:
    r = client.ask("图里是什么？", max_tokens=16)
    assert 0 < r.ttft < r.total
    assert math.isnan(r.first_content) or r.first_content < r.total


def test_stream_usage_requires_include_usage(client, mock_model) -> None:
    """回归：引擎流式默认不回 usage，必须显式要求。"""
    r = client.ask("问题", max_tokens=8)
    assert r.prompt_tokens > 0, "流式请求应当拿到 usage"
    assert mock_model.last_request["stream_options"]["include_usage"] is True


def test_enable_thinking_is_sent(client, mock_model) -> None:
    client.ask("问题", max_tokens=8, enable_thinking=False)
    assert mock_model.last_request["enable_thinking"] is False


def test_non_stream_path(client) -> None:
    r = client.ask("问题", max_tokens=8, stream=False)
    assert r.content == "答案是 42"
    assert r.prompt_tokens == 12
    assert r.chunks == 0


def test_multi_image_counting(client, tmp_path: Path) -> None:
    paths = []
    for i, size in enumerate([(640, 480), (800, 600)]):
        p = tmp_path / f"{i}.png"
        Image.new("RGB", size, "white").save(p)
        paths.append(p)

    r = client.ask_images(paths, "两张图里分别是什么？")
    assert r.n_images == 2
    expected = sum(image_tokens(w, h) for w, h in [(640, 480), (800, 600)])
    assert r.image_tokens_est == expected
    # 假端点按每图 258 计，验证请求里确实带了两张图
    assert r.prompt_tokens == 12 + 2 * 258


def test_usage_reported_by_endpoint_takes_precedence(client) -> None:
    r = client.ask("问题", max_tokens=8)
    assert r.raw_usage["prompt_tokens"] == r.prompt_tokens


def test_percentile_and_timing() -> None:
    assert percentile([1.0], 0.5) == 1.0
    assert percentile([1, 2, 3, 4], 0.5) == pytest.approx(2.5)
    assert math.isnan(percentile([], 0.5))

    from vbudget.client import Reply
    replies = [Reply(ttft=t, total=t * 2) for t in (0.1, 0.2, 0.3)]
    tm = Timing.from_replies(replies)
    assert tm.n == 3
    assert tm.ttft_p50 == pytest.approx(0.2)
    assert tm.total_p50 == pytest.approx(0.4)
