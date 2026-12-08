"""离线重算：读取已落盘的答案，用更稳的规范化重新判定，不重复调模型。

规范化只保留数字与字母，所以：
    12.12 / 12月12日 / 12-12  ->  1212   （视为同一答案）
    7.0 -> 70
    978-0-07-042807-2 包含 042807
"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

CONFIGS = ("B0 整图", "B1 均匀降采样", "B3 查询相关裁剪")


def canon(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def main() -> None:
    rows = json.loads(Path("results/eval-real2.json").read_text(encoding="utf-8"))
    for r in rows:
        r["ok"] = canon(r["gold"]) in canon(r["answer"])

    print(f"{'配置':<18}{'正确':>7}{'token中位':>10}{'TTFT中位':>10}{'total中位':>11}")
    for name in CONFIGS:
        sub = [r for r in rows if r["config"] == name]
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
            print(f"      {'✓' if r['ok'] else '✗'} {r['config']:<14} {r['answer'][:44]!r}")

    Path("results/eval-real2.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = ["| 配置 | 正确 | 视觉 token(中位) | TTFT p50 | total p50 |", "|---|---|---|---|---|"]
    for name in CONFIGS:
        sub = [r for r in rows if r["config"] == name]
        acc = sum(1 for r in sub if r["ok"])
        lines.append(f"| {name} | {acc}/{len(sub)} | "
                     f"{int(statistics.median(r['tok'] for r in sub))} | "
                     f"{statistics.median(r['ttft'] for r in sub):.2f}s | "
                     f"{statistics.median(r['total'] for r in sub):.2f}s |")
    Path("results/eval-real2.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n写出 results/eval-real2.md")


if __name__ == "__main__":
    main()
