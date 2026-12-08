"""在真实截图上跑 B0/B1/B3 对照。

用法：
    python eval/run_eval.py --items eval/curated.jsonl --budget 1600
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.client import ChatClient, EndpointConfig  # noqa: E402
from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.policy import PolicyParams  # noqa: E402
from vbudget.tokens import QWENOX, downscale_to_tokens, image_tokens  # noqa: E402

CONFIGS = ("B0 整图", "B1 均匀降采样", "B3 查询相关裁剪")


def norm(s: str) -> str:
    return re.sub(r"[\s,]", "", s).lower()


def hit(gold: str, answer: str) -> bool:
    g, a = norm(gold), norm(answer)
    if not g:
        return False
    # 数字类按子串判定；带分隔符的（日期/时间）要求完整出现
    return g in a


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", default="eval/curated.jsonl")
    ap.add_argument("--budget", type=int, default=1600)
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--max-tokens", type=int, default=96)
    ap.add_argument("--out", default="results/eval-real.md")
    args = ap.parse_args()

    items = [json.loads(l) for l in Path(args.items).read_text(encoding="utf-8").splitlines() if l.strip()]
    tmp = Path(tempfile.mkdtemp(prefix="vbudget-eval-"))
    vb = VBudget()

    # 这个模型倾向于先铺垫「根据您提供的图片…」再给答案，
    # 不给硬约束的话，命中率测的是"谁先说数字"，不是"谁看得清"。
    TERSE = " 直接给出数值，不要解释，不要加单位。"

    rows: list[dict] = []
    with ChatClient(EndpointConfig(base=args.base)) as client:
        for i, it in enumerate(items, 1):
            img = Image.open(it["image"]).convert("RGB")
            query = it["query"] + TERSE
            plan = vb.plan(query, img, PolicyParams(budget=args.budget))
            w1, h1 = downscale_to_tokens(*img.size, plan.est_tokens)

            p_full = tmp / f"full_{Path(it['image']).stem[:12]}.png"
            if not p_full.exists():
                img.save(p_full)
            p_down = tmp / f"down_{i}.png"
            img.resize((w1, h1), Image.LANCZOS).save(p_down)
            l1_paths = []
            for k, im in enumerate(vb.render(img, plan)):
                p = tmp / f"l1_{i}_{k}.png"
                im.save(p)
                l1_paths.append(p)

            variants = [
                ("B0 整图", [p_full], image_tokens(*img.size, QWENOX)),
                ("B1 均匀降采样", [p_down], image_tokens(w1, h1, QWENOX)),
                ("B3 查询相关裁剪", l1_paths, plan.est_tokens),
            ]
            for name, paths, tok in variants:
                try:
                    r = client.ask_images(paths, query, max_tokens=args.max_tokens,
                                          temperature=0.0)
                except Exception as exc:  # noqa: BLE001
                    print(f"  [{i}] {name} FAILED: {exc}")
                    continue
                ok = hit(it["answer"], r.content)
                rows.append({"id": it["id"], "config": name, "gold": it["answer"],
                             "answer": r.content.strip(), "ok": ok, "tok": tok,
                             "ttft": r.ttft, "total": r.total,
                             "type": it.get("type", "")})
            print(f"[{i}/{len(items)}] {it['id']:<16} gold={it['answer']:<10} "
                  f"plan={plan.est_tokens}tok", flush=True)

    # 汇总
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

    print("\n明细（配置：对错 / 答案）")
    by_id: dict[str, list[dict]] = {}
    for r in rows:
        by_id.setdefault(r["id"], []).append(r)
    order = {"B0 整图": 0, "B1 均匀降采样": 1, "B3 查询相关裁剪": 2}
    for rid, group in by_id.items():
        group.sort(key=lambda r: order.get(r["config"], 9))
        first = group[0]
        flags = "".join("✓" if r["ok"] else "✗" for r in group)
        print(f"  {rid:<16} {flags}  gold={first['gold']:<10}")
        for r in group:
            mark = "✓" if r["ok"] else "✗"
            print(f"      {mark} {r['config']:<14} {r['answer'][:44]!r}")

    # 原始结果落盘，便于事后复核
    dump = Path(args.out).with_suffix(".json")
    dump.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    # markdown
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# 真实截图评测（QQ 导出）", "",
             f"- 题数：{len(items)}，预算 {args.budget} tok",
             "- 判定：去空格/逗号后子串匹配", "",
             "| 配置 | 正确 | 视觉token(中位) | TTFT p50 | total p50 |", "|---|---|---|---|---|"]
    for name in CONFIGS:
        sub = [r for r in rows if r["config"] == name]
        if not sub:
            continue
        acc = sum(1 for r in sub if r["ok"])
        lines.append(f"| {name} | {acc}/{len(sub)} | "
                     f"{int(statistics.median(r['tok'] for r in sub))} | "
                     f"{statistics.median(r['ttft'] for r in sub):.2f}s | "
                     f"{statistics.median(r['total'] for r in sub):.2f}s |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n写出 {out}")
    print(f"临时产物 {tmp}")


if __name__ == "__main__":
    main()
