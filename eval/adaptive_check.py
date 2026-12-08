"""验证自适应策略：小图降采样、大图裁剪。

只跑「自适应」这一组，B0/B1 复用 results/eval-real2.json 里已有的答案。
大图的裁剪直接复用 manifest 里已经算好的产物，避免再跑 OCR（内存不允许）。
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams  # noqa: E402
from vbudget.render import render_plan  # noqa: E402

WORK = Path("eval/work")
TERSE = " 直接给出答案，不要解释。"
LABEL = "B3 自适应"


def canon(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def hit(gold: str, answer: str) -> bool:
    return canon(gold) in canon(answer)


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=1600)
    ap.add_argument("--out", default="results/eval-adaptive.json")
    args = ap.parse_args()
    from vbudget.client import ChatClient, EndpointConfig

    items = json.loads((WORK / "manifest.json").read_text(encoding="utf-8"))
    old = json.loads(Path("results/eval-real2.json").read_text(encoding="utf-8"))
    vb = VBudget()
    rows: list[dict] = []

    with ChatClient(EndpointConfig(base="http://127.0.0.1:8731/v1")) as client:
        for it in items:
            img = Image.open(it["image"]).convert("RGB")
            params = PolicyParams(budget=args.budget)
            mode = params.mode_for(img.width, img.height, vb.spec)
            if mode == "downscale":
                plan = vb.plan(it["query"], img, params)
                imgs = vb.render(img, plan)
                tok = plan.est_tokens
            else:
                # 大图：直接复用 manifest 里已生成的裁剪，避免重跑 OCR
                imgs = [Image.open(p) for p in it["variants"]["B3 查询相关裁剪"]["paths"]]
                tok = it["variants"]["B3 查询相关裁剪"]["tok"]
                plan = None

            d = WORK / it["id"]
            d.mkdir(parents=True, exist_ok=True)
            paths = []
            for i, im in enumerate(imgs):
                p = d / f"b3a_{i}.png"
                im.save(p)
                paths.append(str(p))

            r = client.ask_images(paths, it["query"] + TERSE, max_tokens=64, temperature=0.0)
            ok = hit(it["answer"], r.content)
            rows.append({"id": it["id"], "config": LABEL, "gold": it["answer"],
                         "answer": r.content.strip(), "ok": ok, "tok": tok,
                         "ttft": r.ttft, "total": r.total})
            print(f"{it['id']:<16} {mode:<9} {tok:>5}tok  "
                  f"{'✓' if ok else '✗'} {r.content.strip()[:40]!r}")

    merged = [r for r in old if r["config"] != LABEL] + rows
    print(f"\n{'配置':<18}{'正确':>7}{'token中位':>10}{'total中位':>11}")
    for name in ("B0 整图", "B1 均匀降采样", LABEL):
        sub = [r for r in merged if r["config"] == name]
        acc = sum(1 for r in sub if r["ok"])
        print(f"{name:<18}{f'{acc}/{len(sub)}':>7}"
              f"{int(statistics.median(r['tok'] for r in sub)):>10}"
              f"{statistics.median(r['total'] for r in sub):>10.2f}s")

    Path(args.out).write_text(
        json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n写出 results/eval-adaptive.json")


if __name__ == "__main__":
    main()
