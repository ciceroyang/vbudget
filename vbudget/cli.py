"""命令行入口。

    python -m vbudget.cli plan screenshot.png -q "A23 的订单号是多少"
    python -m vbudget.cli ask  screenshot.png -q "A23 的订单号是多少"
"""
from __future__ import annotations

from pathlib import Path

import click
from PIL import Image

from . import __version__
from .client import ChatClient, EndpointConfig
from .pipeline import Diagnostics, VBudget
from .policy import PolicyParams
from .render import contact_sheet, save_plan, visualize


@click.group()
@click.version_option(version=__version__, prog_name="vbudget")
def cli() -> None:
    """查询相关的视觉 token 预算。"""


@cli.command()
@click.argument("image", type=click.Path(exists=True, dir_okay=False))
@click.option("-q", "--query", required=True, help="用户问题")
@click.option("-b", "--budget", default=1200, show_default=True, help="视觉 token 预算")
@click.option("-o", "--out", default="vbudget-out", show_default=True, help="输出目录")
def plan(image: str, query: str, budget: int, out: str) -> None:
    """只做本地规划，不调用模型。"""
    img = Image.open(image)
    vb = VBudget()
    diag = Diagnostics()
    p = vb.plan(query, img, PolicyParams(budget=budget), diag)

    click.echo(f"图像 {img.width}x{img.height}   OCR {diag.n_lines} 行   "
               f"候选 {diag.n_blocks} 块")
    for score, text in diag.top:
        click.echo(f"  {score:.3f}  {text!r}")
    click.echo(f"\n计划：{p.describe()}")
    if p.notes:
        click.echo(f"备注：{p.notes}")

    d = Path(out)
    paths = save_plan(img, p, d)
    viz = visualize(img, p, d / "plan_viz.png")
    sheet = contact_sheet(vb.render(img, p), d / "sent.png")
    click.echo(f"\n裁剪 {len(paths)} 张 -> {d}")
    click.echo(f"可视化 {viz}")
    click.echo(f"实发内容 {sheet}")


@cli.command()
@click.argument("image", type=click.Path(exists=True, dir_okay=False))
@click.option("-q", "--query", required=True, help="用户问题")
@click.option("-b", "--budget", default=1200, show_default=True, help="视觉 token 预算")
@click.option("--base", default="http://127.0.0.1:8731/v1", show_default=True)
@click.option("--model", default="qwen3.8-flash-next", show_default=True)
@click.option("--max-tokens", default=128, show_default=True)
def ask(image: str, query: str, budget: int, base: str, model: str, max_tokens: int) -> None:
    """端到端：规划 + 调用模型。"""
    img = Image.open(image)
    vb = VBudget()
    p = vb.plan(query, img, PolicyParams(budget=budget))
    click.echo(f"计划：{p.describe()}", err=True)

    with ChatClient(EndpointConfig(base=base, model=model)) as client:
        reply = vb.ask(client, img, query, max_tokens=max_tokens)
    click.echo(reply.content.strip())
    click.echo(f"\n[ttft={reply.ttft:.2f}s total={reply.total:.2f}s "
               f"prompt={reply.prompt_tokens} completion={reply.completion_tokens}]",
               err=True)


if __name__ == "__main__":
    cli()
