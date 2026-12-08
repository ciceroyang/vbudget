"""两阶段跑批：离线规划（不加载模型） -> 在线推理（只调模型）。

为什么要拆开：这台机器 128GB 里 BIOS 划走 ~96GB 给 GPU，操作系统只剩 31.6GB，
177B 引擎一加载就把提交内存吃到 127/127.6 GB，连 `import numpy` 都会失败。
所以 OCR/规划必须和模型互斥运行。

    python eval/two_phase.py plan --items eval/curated2.jsonl
    python eval/two_phase.py run  --items eval/curated2.jsonl
"""
from __future__ import annotations

import argparse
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
from vbudget.tokens import QWENOX, downscale_to_tokens, image_tokens  # noqa: E402

WORK = Path("eval/work")
TERSE = " 直接给出答案，不要解释。"
CONFIGS = ("B0 整图", "B1 均匀降采样", "B3 查询相关裁剪")


def norm(s: str) -> str:
    return re.sub(r"[\s,，]", "", s).lower()


def hit(gold: str, answer: str) -> bool:
    g = norm(gold)
    return bool(g) and g in norm(answer)


def do_plan(items: list[dict]) -> None:
    vb = VBudget()
    for it in items:
        img = Image.open(it["image"]).convert("RGB")
        plan = vb.plan(it["query"], img, PolicyParams())
        d = WORK / it["id"]
        d.mkdir(parents=True, exist_ok=True)

        p_full = d / "b0_full.png"
        img.save(p_full)

        # B1 固定按预算均匀降采样，作为「一视同仁」的对照
        w1, h1 = downscale_to_tokens(*img.size, PolicyParams().budget)
        p_down = d / "b1_down.png"
        img.resize((w1, h1), Image.LANCZOS).save(p_down)

        crops = []
        for i, im in enumerate(render_plan(img, plan)):
            p = d / f"b3_{i}.png"
            im.save(p)
            crops.append(str(p))

        it["variants"] = {
            "B0 整图": {"paths": [str(p_full)], "tok": image_tokens(*img.size, QWENOX)},
            "B1 均匀降采样": {"paths": [str(p_down)], "tok": image_tokens(w1, h1, QWENOX)},
            "B3 查询相关裁剪": {"paths": crops, "tok": plan.est_tokens},
        }
        it["plan"] = {"est_tokens": plan.est_tokens, "crops": [b.as_tuple() for b in plan.crops],
                      "notes": plan.notes}
        print(f"{it['id']:<16} {img.width}x{img.height}  B0={it['variants']['B0 整图']['tok']}  "
              f"B1={it['variants']['B1 均匀降采样']['tok']}  B3={plan.est_tokens}  "
              f"crops={[b.as_tuple() for b in plan.crops]}")

    (WORK / "manifest.json").write_text(json.dumps(items, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    print(f"\n计划写入 {WORK / 'manifest.json'}")


def do_run(items: list[dict], base: str, max_tokens: int) -> None:
    from vbudget.client import ChatClient, EndpointConfig

    rows = []
    with ChatClient(EndpointConfig(base=base)) as client:
        for i, it in enumerate(items, 1):
            for name in CONFIGS:
                v = it["variants"][name]
                try:
                    r = client.ask_images(v["paths"], it["query"] + TERSE,
                                          max_tokens=max_tokens, temperature=0.0)
                except Exception as exc:  # noqa: BLE001
                    print(f"  [{i}] {name} FAILED: {exc}")
                    continue
                rows.append({"id": it["id"], "config": name, "gold": it["answer"],
                             "answer": r.content.strip(), "ok": hit(it["answer"], r.content),
                             "tok": v["tok"], "ttft": r.ttft, "total": r.total})
            print(f"[{i}/{len(items)}] {it['id']}", flush=True)

    print(f"\n{'配置':<18}{'正确':>7}{'token中位':>10}{'TTFT中位':>10}{'total中位':>11}")
    for name in CONFIGS:
        sub = [r for r in rows if r["config"] == name]
        if not sub:
            continue
        acc = sum(1 for r in sub if r["ok"])
        print(f"{name:<18}{f'{acc}/{len(sub)}':>7}"
              f"{int(statistics.median(r['tok'] for r in sub)):>10}"
              f"{statistics.median(r['ttft'] for r in sub):>9.2f}s"
              f"{statistics.median(r['total'] for r in sub):>10.2f}s")

    print("\n明细：")
    by_id: dict[str, list[dict]] = {}
    for r in rows:
        by_id.setdefault(r["id"], []).append(r)
    order = {c: i for i, c in enumerate(CONFIGS)}
    for rid, group in by_id.items():
        group.sort(key=lambda r: order.get(r["config"], 9))
        flags = "".join("✓" if r["ok"] else "✗" for r in group)
        print(f"  {rid:<16} {flags}  gold={group[0]['gold']}")
        for r in group:
            print(f"      {'✓' if r['ok'] else '✗'} {r['config']:<14} {r['answer'][:46]!r}")

    out = Path("results/eval-real2.json")
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["plan", "run"])
    ap.add_argument("--items", default="eval/curated2.jsonl")
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--max-tokens", type=int, default=64)
    args = ap.parse_args()

    path = WORK / "manifest.json" if args.mode == "run" else Path(args.items)
    raw = Path(path).read_text(encoding="utf-8")
    if str(path).endswith(".json"):
        items = json.loads(raw)                      # plan 产出的清单是数组
    else:
        items = [json.loads(l) for l in raw.splitlines() if l.strip()]
    if args.mode == "plan":
        do_plan(items)
    else:
        do_run(items, args.base, args.max_tokens)


if __name__ == "__main__":
    main()
