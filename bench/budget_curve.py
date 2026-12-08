"""预算曲线：同一个问题，不同 token 预算下「按查询裁剪」的准确率怎么变。

目的：找到拐点——预算压到多少，裁剪开始读不清。
只在悬崖区取样（安全区不需要裁剪，预算曲线没有意义）。

    python bench/budget_curve.py
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bench.run_bench import CORPUS, WORK, canon, hit  # noqa: E402
from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams  # noqa: E402
from vbudget.render import render_plan  # noqa: E402

# 12 页，覆盖三种长度与两种字号
PAGES = ["page01", "page09", "page13", "page17", "page21"]
# 单行裁剪约 370 token，预算低于它才会开始压缩裁剪 —— 曲线要在那之下才看得见拐点
BUDGETS = [100, 150, 200, 250, 300, 400, 1200]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--max-tokens", type=int, default=64)
    ap.add_argument("--out", default="bench/out/curve.csv")
    args = ap.parse_args()

    import json

    from vbudget.client import ChatClient, EndpointConfig

    manifest = {p["id"]: p for p in
                json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))["pages"]}
    items = json.loads((WORK / "items.json").read_text(encoding="utf-8"))
    vb = VBudget()
    TERSE = " 直接给出答案，不要解释。"

    rows: list[dict] = []
    with ChatClient(EndpointConfig(base=args.base)) as client:
        for pid in PAGES:
            page = manifest[pid]
            img = Image.open(page["image"]).convert("RGB")
            group = [it for it in items if it["page"] == pid]
            for budget in BUDGETS:
                params = PolicyParams(budget=budget)
                for it in group:
                    plan = vb.plan(it["query"], img, params)
                    imgs = render_plan(img, plan)
                    d = WORK / "curve" / f"{it['id']}_b{budget}"
                    d.mkdir(parents=True, exist_ok=True)
                    paths = []
                    for k, im in enumerate(imgs):
                        p = d / f"{k}.png"
                        im.save(p)
                        paths.append(str(p))
                    try:
                        r = client.ask_images(paths, it["query"] + TERSE,
                                              max_tokens=args.max_tokens, temperature=0.0)
                    except Exception as exc:  # noqa: BLE001
                        print(f"  {it['id']} b{budget} FAILED: {exc}")
                        continue
                    rows.append({
                        "budget": budget, "item": it["id"], "page": pid,
                        "page_mp": round(page["width"] * page["height"] / 1e6, 1),
                        "tok": plan.est_tokens, "ok": hit(it["answer"], r.content),
                        "scale": plan.crop_scale, "n_crops": len(plan.crops),
                        "answer": r.content.strip(), "gold": it["answer"],
                        "ttft": round(r.ttft, 3), "total": round(r.total, 3),
                    })
            print(f"  {pid} done", flush=True)
            img.close()
            del img

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'预算':>6}{'实际tok':>9}{'正确':>9}{'缩放':>7}{'total':>9}")
    for b in BUDGETS:
        g = [r for r in rows if r["budget"] == b]
        if not g:
            continue
        acc = sum(1 for r in g if r["ok"])
        print(f"{b:>6}{int(statistics.median(r['tok'] for r in g)):>9}"
              f"{f'{acc}/{len(g)}':>9}"
              f"{statistics.median(r['scale'] for r in g):>7.2f}"
              f"{statistics.median(r['total'] for r in g):>8.2f}s")
    print(f"\n明细 {out}")


if __name__ == "__main__":
    main()
