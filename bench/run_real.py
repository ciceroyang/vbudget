"""真实截图语料跑批（人工核对过的 20 题）。

把 eval/curated.jsonl 与 eval/curated2.jsonl 合并成一份清单，
用当前（修复后）的管线重跑 B0/B1/B3，产出可复现的结果文件。

    python bench/run_real.py

真实语料的价值不是刷分，是**暴露合成数据测不出的问法**
（例如「右下角任务栏显示的时间」，靠文本匹配根本找不到）。
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.client import ChatClient, EndpointConfig  # noqa: E402
from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams, plan_downscale  # noqa: E402
from vbudget.render import render_plan  # noqa: E402
from vbudget.tokens import QWENOX, image_tokens  # noqa: E402

SOURCES = ["eval/curated.jsonl", "eval/curated2.jsonl"]
OUT = Path("bench/out")
TERSE = " 直接给出答案，不要解释。"
CONFIGS = ("B0 整图", "B1 均匀降采样", "B3 自适应")


def canon(s: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", s.lower())


def hit(gold: str, answer: str) -> bool:
    g, a = canon(gold), canon(answer)
    if g and g in a:
        return True
    # 纯数值类再退一步只比数字：12.12 与「12月12日」是同一个答案，
    # 但直接按字符比对会判错（曾把这道题记成失败）。
    gd = re.sub(r"\D", "", gold)
    if len(gd) >= 3:
        return gd in re.sub(r"\D", "", answer)
    return False


def load_items() -> list[dict]:
    items: list[dict] = []
    for src in SOURCES:
        for line in Path(src).read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append(json.loads(line))
    return items


def main() -> None:
    ap_items = load_items()
    vb = VBudget()
    params = PolicyParams()
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []

    with ChatClient(EndpointConfig(base="http://127.0.0.1:8731/v1")) as client:
        for n, it in enumerate(ap_items, 1):
            img = Image.open(it["image"]).convert("RGB")
            plan = vb.plan(it["query"], img, params)

            d = OUT / "real" / it["id"]
            d.mkdir(parents=True, exist_ok=True)
            paths = []
            for k, im in enumerate(render_plan(img, plan)):
                p = d / f"b3_{k}.png"
                im.save(p)
                paths.append(str(p))

            p_down = d / "b1.png"
            full = image_tokens(*img.size, QWENOX)
            down = plan_downscale(*img.size, params)
            if not p_down.exists():
                img.resize(down.downscale_size, Image.LANCZOS).save(p_down)

            variants = {
                "B0 整图": ([it["image"]], full),
                "B1 均匀降采样": ([str(p_down)], down.est_tokens),
                "B3 自适应": (paths, plan.est_tokens),
            }
            for name in CONFIGS:
                paths_v, tok = variants[name]
                try:
                    r = client.ask_images(paths_v, it["query"] + TERSE,
                                          max_tokens=64, temperature=0.0)
                except Exception as exc:  # noqa: BLE001
                    print(f"  {it['id']} {name} FAILED: {exc}")
                    continue
                rows.append({"item": it["id"], "image": Path(it["image"]).name,
                             "config": name, "gold": it["answer"],
                             "answer": r.content.strip(),
                             "ok": hit(it["answer"], r.content),
                             "tok": tok, "ttft": round(r.ttft, 3),
                             "total": round(r.total, 3),
                             "mode": plan.mode})
            print(f"[{n}/{len(ap_items)}] {it['id']}", flush=True)

    with (OUT / "real_results.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'配置':<16}{'正确':>8}{'tok中位':>9}{'total中位':>11}")
    for name in CONFIGS:
        g = [r for r in rows if r["config"] == name]
        acc = sum(1 for r in g if r["ok"])
        print(f"{name:<16}{f'{acc}/{len(g)}':>8}"
              f"{int(statistics.median(r['tok'] for r in g)):>9}"
              f"{statistics.median(r['total'] for r in g):>10.2f}s")

    bad = [r for r in rows if not r["ok"] and r["config"] == "B3 自适应"]
    if bad:
        print("\nB3 失败：")
        for r in bad:
            print(f"  {r['item']:<18} gold={r['gold']:<12} ans={r['answer'][:30]!r}")


if __name__ == "__main__":
    main()
