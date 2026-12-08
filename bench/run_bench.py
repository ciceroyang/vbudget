"""受控语料跑批：B0 整图 / B1 均匀降采样 / B3 自适应。

两阶段执行，因为这台机器上 177B 引擎与 OCR 不能同时驻留：
    python bench/run_bench.py plan     # 离线：OCR + 打分 + 出图（不加载模型）
    python bench/run_bench.py run      # 在线：只调模型

真值来自 bench/corpus/manifest.json（由生成器构造，不经 OCR 推断）。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams, plan_downscale  # noqa: E402
from vbudget.render import render_plan  # noqa: E402
from vbudget.tokens import QWENOX, image_tokens  # noqa: E402

CORPUS = Path("bench/corpus")
WORK = Path("bench/out")
TERSE = " 直接给出答案，不要解释。"
CONFIGS = ("B0 整图", "B1 均匀降采样", "B3 自适应")


@dataclass
class Item:
    id: str
    page: str
    image: str
    query: str
    answer: str
    kind: str                    # amount | status
    cliff: bool
    variants: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)


def canon(s: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", s.lower())


def hit(gold: str, answer: str) -> bool:
    g = canon(gold)
    return bool(g) and g in canon(answer)


def build_items(manifest: dict) -> list[Item]:
    items: list[Item] = []
    for page in manifest["pages"]:
        pid = page["id"]
        for i, t in enumerate(page["targets"]):
            kind = "amount" if i % 2 == 0 else "status"
            if kind == "amount":
                q, gold = f"工单 {t['order_no']} 的金额是多少？", t["amount"]
            else:
                q, gold = f"工单 {t['order_no']} 的状态是什么？", t["status"]
            items.append(Item(
                id=f"{pid}-t{i}-{kind}", page=pid, image=page["image"],
                query=q, answer=gold, kind=kind, cliff=bool(page["cliff"])))
    return items


def do_plan(items: list[Item], params: PolicyParams) -> None:
    vb = VBudget()
    WORK.mkdir(parents=True, exist_ok=True)
    by_page: dict[str, list[Item]] = {}
    for it in items:
        by_page.setdefault(it.page, []).append(it)

    for n, (pid, group) in enumerate(by_page.items(), 1):
        img = Image.open(group[0].image).convert("RGB")
        full_tokens = image_tokens(*img.size, QWENOX)

        # B1 固定预算均匀降采样（与策略无关的对照）
        down = plan_downscale(*img.size, params)
        p_down = WORK / f"{pid}_b1.png"
        down_img = img.resize(down.downscale_size, Image.LANCZOS)
        down_img.save(p_down)

        for it in group:
            plan = vb.plan(it.query, img, params)
            d = WORK / it.id
            d.mkdir(parents=True, exist_ok=True)
            crops = []
            for k, im in enumerate(render_plan(img, plan)):
                p = d / f"b3_{k}.png"
                im.save(p)
                crops.append(str(p))

            it.variants = {
                "B0 整图": {"paths": [it.image], "tok": full_tokens},
                "B1 均匀降采样": {"paths": [str(p_down)], "tok": down.est_tokens},
                "B3 自适应": {"paths": crops, "tok": plan.est_tokens},
            }
            it.meta = {"mode": plan.mode, "notes": plan.notes,
                       "crops": [b.as_tuple() for b in plan.crops]}

        print(f"[{n}/{len(by_page)}] {pid} {img.width}x{img.height} "
              f"({'cliff' if group[0].cliff else 'safe'}) "
              f"B0={full_tokens} B1={down.est_tokens} "
              f"B3={group[0].variants['B3 自适应']['tok']}", flush=True)

    (WORK / "items.json").write_text(
        json.dumps([it.__dict__ for it in items], ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"\n计划写入 {WORK / 'items.json'}")


def do_run(items: list[Item], base: str, max_tokens: int,
           only: str | None = None, append: bool = False) -> None:
    from vbudget.client import ChatClient, EndpointConfig

    configs = tuple(c for c in CONFIGS if not only or only in c)
    rows: list[dict] = []
    with ChatClient(EndpointConfig(base=base)) as client:
        for n, it in enumerate(items, 1):
            for name in configs:
                v = it.variants[name]
                try:
                    r = client.ask_images(v["paths"], it.query + TERSE,
                                          max_tokens=max_tokens, temperature=0.0)
                except Exception as exc:  # noqa: BLE001
                    print(f"  {it.id} {name} FAILED: {exc}")
                    continue
                rows.append({
                    "item": it.id, "page": it.page, "cliff": it.cliff,
                    "config": name, "kind": it.kind, "query": it.query,
                    "gold": it.answer, "answer": r.content.strip(),
                    "ok": hit(it.answer, r.content),
                    "tok": v["tok"], "ttft": round(r.ttft, 3),
                    "total": round(r.total, 3),
                    "prompt_tokens": r.prompt_tokens,
                })
            if n % 8 == 0:
                print(f"  ... {n}/{len(items)}", flush=True)

    WORK.mkdir(parents=True, exist_ok=True)
    csv_path = WORK / "results.csv"
    if append and csv_path.exists():
        old = list(csv.DictReader(csv_path.open(encoding="utf-8")))
        kept = [r for r in old if r["config"] not in configs]
        rows = kept + rows
        print(f"合并：保留 {len(kept)} 行旧结果，写入 {len(rows)} 行")
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        fields = list(rows[0].keys())
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print_summary(rows)
    print(f"\n明细 {csv_path}")


def print_summary(rows: list[dict]) -> None:
    def num(v, cast=float):
        return cast(float(v))

    def block(subset: list[dict], label: str) -> None:
        print(f"\n{label}")
        print(f"{'配置':<16}{'正确':>8}{'tok中位':>9}{'TTFT中位':>10}{'total中位':>11}")
        for name in CONFIGS:
            g = [r for r in subset if r["config"] == name]
            if not g:
                continue
            acc = sum(1 for r in g if r["ok"] in (True, "True"))
            print(f"{name:<16}{f'{acc}/{len(g)}':>8}"
                  f"{int(statistics.median(num(r['tok']) for r in g)):>9}"
                  f"{statistics.median(num(r['ttft']) for r in g):>9.2f}s"
                  f"{statistics.median(num(r['total']) for r in g):>10.2f}s")

    def is_cliff(v) -> bool:
        return v in (True, "True")

    block(rows, "全部")
    block([r for r in rows if is_cliff(r["cliff"])], "悬崖区（>3.69 MP）")
    block([r for r in rows if not is_cliff(r["cliff"])], "安全区（<=3.69 MP）")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["plan", "run"])
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--budget", type=int, default=1200)
    ap.add_argument("--max-tokens", type=int, default=64)
    ap.add_argument("--only", default=None,
                    help="只跑某一组：B0 / B1 / B3（用于局部重跑）")
    ap.add_argument("--append", action="store_true",
                    help="把结果合并进已有 CSV，而不是覆盖")
    args = ap.parse_args()

    params = PolicyParams(budget=args.budget)
    if args.mode == "plan":
        manifest = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
        do_plan(build_items(manifest), params)
    else:
        items = [Item(**{k: v for k, v in d.items()}) for d in
                 json.loads((WORK / "items.json").read_text(encoding="utf-8"))]
        do_run(items, args.base, args.max_tokens, only=args.only, append=args.append)


if __name__ == "__main__":
    main()
