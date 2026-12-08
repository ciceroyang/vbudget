"""D2/D5 端到端对照：整图 vs 均匀降采样 vs 查询相关裁剪（真实 L1 管线）。

同一张 4000x3000 长截图、同一 token 预算，比较三组：
    B0  整图（引擎会自己压到 1920²，精度和速度双输）
    B1  均匀降采样到 B3 的预算（公平对照：一视同仁地省）
    B3  vbudget 查询相关裁剪（缩略图 + 目标块）

用法：
    python scripts/measure_demo.py [--repeat 3] [--query "..."]
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_demo_gen import build_invoice  # noqa: E402
from vbudget.client import ChatClient, EndpointConfig, Timing  # noqa: E402
from vbudget.pipeline import VBudget  # noqa: E402
from vbudget.render import contact_sheet, visualize  # noqa: E402
from vbudget.tokens import QWENOX, downscale_to_tokens, effective_resolution, image_tokens  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--base", default="http://127.0.0.1:8731/v1")
    ap.add_argument("--query", default="图中 A23 这一行的订单号是多少？只回答单号本身。")
    ap.add_argument("--gold", default="NO-20261208-4422")
    ap.add_argument("--budget", type=int, default=1600)
    args = ap.parse_args()

    img, _rows = build_invoice()
    out = Path(tempfile.mkdtemp(prefix="vbudget-"))

    vb = VBudget()
    from vbudget.policy import PolicyParams
    plan = vb.plan(args.query, img, PolicyParams(budget=args.budget))

    t_full = image_tokens(*img.size, QWENOX)
    t_l1 = plan.est_tokens

    w1, h1 = downscale_to_tokens(*img.size, t_l1)
    im_down = img.resize((w1, h1), Image.LANCZOS)

    b0_eff = effective_resolution(img.width, img.height, QWENOX)

    print(f"查询：{args.query}")
    print(f"真值：{args.gold}")
    print(f"\nB0 代价：{img.width}x{img.height} 送进去，引擎只看到 "
          f"{b0_eff[0]}x{b0_eff[1]}（线性保留 {b0_eff[0] / img.width:.0%}）")
    print(f"B3 计划：{plan.describe()}   notes={plan.notes}")
    for s, txt in [(s.score, s.block.text[:50]) for s in plan.chosen]:
        print(f"    选中 {s:.3f}  {txt!r}")

    paths_full = [out / "b0_full.png"]; img.save(paths_full[0])
    paths_down = [out / "b1_down.png"]; im_down.save(paths_down[0])
    imgs_l1 = vb.render(img, plan)
    paths_l1 = []
    for i, im in enumerate(imgs_l1):
        p = out / f"b3_{i:02d}.png"; im.save(p); paths_l1.append(p)

    visualize(img, plan, out / "plan_viz.png")
    contact_sheet(imgs_l1, out / "b3_sheet.png")

    configs = [
        ("B0 整图", paths_full, t_full),
        ("B1 均匀降采样", paths_down, image_tokens(w1, h1, QWENOX)),
        ("B3 查询相关裁剪", paths_l1, t_l1),
    ]

    print(f"\n{'config':<18}{'图数':>4}{'预算tok':>9}{'实际tok':>9}  尺寸")
    for name, paths, tok in configs:
        sizes = " + ".join(f"{Image.open(p).size[0]}x{Image.open(p).size[1]}" for p in paths)
        print(f"{name:<18}{len(paths):>4}{tok:>9}{'-':>9}  {sizes}")

    print(f"\n{'config':<18}{'TTFTp50':>9}{'totalp50':>10}{'out':>5}  {'判定':<6} 答案")
    results = {}
    with ChatClient(EndpointConfig(base=args.base)) as client:
        for name, paths, tok in configs:
            replies = []
            print(f"  · {name}", flush=True)
            for _ in range(args.repeat):
                try:
                    replies.append(client.ask_images(paths, args.query,
                                                     max_tokens=32, temperature=0.0))
                except Exception as exc:  # noqa: BLE001
                    print(f"    failed: {type(exc).__name__}: {exc}")
            if not replies:
                print(f"{name:<18}{'-':>9}{'-':>10}{'-':>5}  CALL FAILED")
                continue
            tm = Timing.from_replies(replies)
            hits = sum(1 for r in replies if args.gold in r.content)
            r0 = replies[0]
            ans = r0.content.strip().replace("\n", " ")[:26]
            results[name] = (tm, hits, len(replies), r0.prompt_tokens,
                             r0.completion_tokens)
            print(f"{name:<18}{tm.ttft_p50:>8.2f}s{tm.total_p50:>9.2f}s"
                  f"{r0.completion_tokens:>5}  {hits}/{len(replies)}"
                  f"    {ans}")

    print("\n=== 汇总 ===")
    base = results.get("B0 整图")
    for name, (tm, hits, n, pt, ct) in results.items():
        speed = f"{base[0].total_p50 / tm.total_p50:.1f}x" if base else "-"
        tok = f"{base[3] / pt:.1f}x" if base and pt else "-"
        print(f"{name:<18} 正确 {hits}/{n}   比 B0 快 {speed:>5}   省 token {tok:>5}")

    print(f"\n产物：{out}")
    print(f"  计划可视化 {out / 'plan_viz.png'}")
    print(f"  实际发送   {out / 'b3_sheet.png'}")


if __name__ == "__main__":
    main()
