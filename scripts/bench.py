"""基准跑批：同一批问题上对比 B0 / B1 / B3，输出可复制的 markdown 表。

用法：
    python scripts/bench.py --cases 8 --repeat 1
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_demo_gen import build_invoice  # noqa: E402
from vbudget.client import ChatClient, EndpointConfig  # noqa: E402
from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams  # noqa: E402
from vbudget.tokens import QWENOX, downscale_to_tokens, image_tokens  # noqa: E402


@dataclass
class Case:
    row_idx: int
    label: str
    query: str
    gold: str


@dataclass
class Tally:
    name: str
    tokens: list[int] = field(default_factory=list)
    ttft: list[float] = field(default_factory=list)
    total: list[float] = field(default_factory=list)
    ok: int = 0
    n: int = 0
    answers: list[str] = field(default_factory=list)

    def add(self, tokens: int, ttft: float, total: float, good: bool, ans: str) -> None:
        self.tokens.append(tokens)
        self.ttft.append(ttft)
        self.total.append(total)
        self.ok += int(good)
        self.n += 1
        self.answers.append(ans)

    def row(self) -> dict[str, object]:
        return {
            "config": self.name,
            "n": self.n,
            "acc": f"{self.ok}/{self.n}",
            "tok_med": int(statistics.median(self.tokens)) if self.tokens else 0,
            "ttft_p50": round(statistics.median(self.ttft), 2) if self.ttft else 0,
            "total_p50": round(statistics.median(self.total), 2) if self.total else 0,
        }


def make_cases(rows, n: int) -> list[Case]:
    picks = [0, 6, 12, 19, 23, 28, 34, 38][:n]
    cases = []
    for i in picks:
        r = rows[i]
        label = f"A{r.idx + 1:02d}"
        cases.append(Case(r.idx, label,
                          f"图中 {label} 这一行的订单号是多少？只回答单号本身。",
                          r.order_no))
    return cases


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=8)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--budget", type=int, default=1600)
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--out", default="results")
    args = ap.parse_args()

    img, rows = build_invoice()
    cases = make_cases(rows, args.cases)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="vbudget-bench-"))

    p_full = tmp / "full.png"; img.save(p_full)
    t_full = image_tokens(*img.size, QWENOX)

    vb = VBudget()
    tallies = {k: Tally(k) for k in ("B0 整图", "B1 均匀降采样", "B3 查询相关裁剪")}
    records: list[dict[str, object]] = []

    t_start = time.perf_counter()
    with ChatClient(EndpointConfig(base=args.base)) as client:
        for ci, case in enumerate(cases, 1):
            print(f"[{ci}/{len(cases)}] {case.label} {case.gold}", flush=True)
            plan = vb.plan(case.query, img, PolicyParams(budget=args.budget))
            w1, h1 = downscale_to_tokens(*img.size, plan.est_tokens)
            p_down = tmp / f"down_{case.label}.png"
            img.resize((w1, h1), Image.LANCZOS).save(p_down)

            l1_paths = []
            for i, im in enumerate(vb.render(img, plan)):
                p = tmp / f"l1_{case.label}_{i}.png"; im.save(p); l1_paths.append(p)

            variants = [
                ("B0 整图", [p_full], t_full),
                ("B1 均匀降采样", [p_down], image_tokens(w1, h1, QWENOX)),
                ("B3 查询相关裁剪", l1_paths, plan.est_tokens),
            ]
            for name, paths, tok in variants:
                for _ in range(args.repeat):
                    try:
                        r = client.ask_images(paths, case.query, max_tokens=32,
                                              temperature=0.0)
                    except Exception as exc:  # noqa: BLE001
                        print(f"    {name} failed: {exc}")
                        continue
                    good = case.gold in r.content
                    tallies[name].add(tok, r.ttft, r.total, good, r.content.strip()[:40])
                    records.append({
                        "case": case.label, "config": name, "gold": case.gold,
                        "answer": r.content.strip(), "ok": good,
                        "tok": tok, "ttft": round(r.ttft, 3),
                        "total": round(r.total, 3),
                        "prompt_tokens": r.prompt_tokens,
                        "completion_tokens": r.completion_tokens,
                    })

    elapsed = time.perf_counter() - t_start

    # CSV
    csv_path = out / "bench.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)

    # markdown
    lines = ["| 配置 | n | 正确 | 视觉token(中位) | TTFT p50 | total p50 |",
             "|---|---|---|---|---|---|"]
    for name, t in tallies.items():
        r = t.row()
        lines.append(f"| {r['config']} | {r['n']} | {r['acc']} | {r['tok_med']} | "
                     f"{r['ttft_p50']}s | {r['total_p50']}s |")
    table = "\n".join(lines)
    print("\n" + table)
    print(f"\n耗时 {elapsed:.0f}s，CSV: {csv_path}")

    (out / "bench.md").write_text(
        f"# vbudget 冒烟基准（合成长截图）\n\n"
        f"- 图：{img.width}x{img.height} 订单长截图\n"
        f"- 题目：每行问「X 的订单号」，考长数字串\n"
        f"- 预算：{args.budget} 视觉 token\n\n{table}\n", encoding="utf-8")

    print("\n失败样本：")
    for name, t in tallies.items():
        bad = [a for a in t.answers if t and a]
    for rec in records:
        if not rec["ok"]:
            print(f"  {rec['config']:<16} {rec['case']} 期望 {rec['gold']} 得到 {rec['answer'][:30]!r}")


if __name__ == "__main__":
    main()
