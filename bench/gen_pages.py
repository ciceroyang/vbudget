"""生成可控长截图语料的 HTML 与真值清单。

为什么要「可控」：真实截图只能事后推断标准答案，而 OCR 自己会读错
（曾经把 UUID 读成 ...3c5ddBed，把正确答案变成错误答案）。
这里反过来——先构造内容，再截图，真值由生成过程直接给出，不存在标注误差。

产物：
    bench/corpus/html/<id>.html
    bench/corpus/manifest.json   # 每页的尺寸参数、目标行、真值
"""
from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

OUT = Path("bench/corpus")
WIDTH = 2560

STATUSES = ["待审核", "已通过", "已驳回", "处理中", "已完成"]
PROJECTS = ["数据标注", "接口联调", "页面重构", "性能压测", "权限改造", "日志治理",
            "缓存优化", "埋点补全", "灰度发布", "回滚演练"]


@dataclass
class Target:
    row_index: int
    order_no: str
    amount: str
    status: str
    y0: int
    y1: int


@dataclass
class Page:
    id: str
    file: str
    width: int
    height: int
    font_px: int
    n_rows: int
    row_h: int
    targets: list[Target]


def build_page(page_id: str, n_rows: int, row_h: int, font_px: int,
               seed: int, width: int = WIDTH) -> tuple[str, Page]:
    rng = random.Random(seed)
    header_h = 150
    footer_h = 120
    height = header_h + n_rows * row_h + footer_h

    rows = []
    for i in range(n_rows):
        no = f"T-2026-{10000 + i * 7 + rng.randint(0, 5)}"
        proj = rng.choice(PROJECTS)
        amount = f"{rng.randint(100, 98000)}.{rng.randint(0, 99):02d}"
        status = rng.choice(STATUSES)
        rows.append((no, proj, amount, status))

    # 选三个目标行：上中下各一，保证不是同一区域
    picks = [n_rows // 6, n_rows // 2, n_rows * 5 // 6]
    targets = []
    for idx in picks:
        no, _proj, amount, status = rows[idx]
        y0 = header_h + idx * row_h
        targets.append(Target(idx, no, amount, status, y0, y0 + row_h))

    trs = "\n".join(
        f"      <tr><td class='no'>{no}</td><td>{proj}</td>"
        f"<td class='amt'>{amount}</td><td>{status}</td>"
        f"<td class='ts'>2026-12-{(i % 28) + 1:02d} {(i * 7) % 24:02d}:{(i * 13) % 60:02d}</td></tr>"
        for i, (no, proj, amount, status) in enumerate(rows)
    )

    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{page_id}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; width: {width}px; font-family: "Microsoft YaHei", sans-serif;
         font-size: {font_px}px; color: #1b1b21; background: #fbfbfd; }}
  .head {{ height: {header_h}px; padding: 28px 40px; background: #e9ebf2;
           display: flex; align-items: center; justify-content: space-between; }}
  .head h1 {{ margin: 0; font-size: {font_px + 16}px; }}
  .head .meta {{ color: #666; font-size: {font_px - 2}px; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ padding: {max(4, row_h // 6)}px 24px; text-align: left;
            border-bottom: 1px solid #e3e4ea; white-space: nowrap; }}
  th {{ background: #f1f2f7; color: #444; }}
  tr:nth-child(even) {{ background: #f6f7fb; }}
  .no {{ font-weight: 600; }}
  .amt {{ color: #b03030; font-weight: 600; }}
  .ts {{ color: #777; }}
  .foot {{ height: {footer_h}px; padding: 28px 40px; color: #777; }}
</style></head>
<body>
  <div class="head">
    <h1>工单明细汇总 · 2026-12</h1>
    <div class="meta">共 {n_rows} 条 · 单位：元 · 导出时间 2026-12-09</div>
  </div>
  <table>
    <thead><tr><th>工单号</th><th>项目</th><th>金额</th><th>状态</th><th>提交时间</th></tr></thead>
    <tbody>
{trs}
    </tbody>
  </table>
  <div class="foot">本报表由内部系统自动生成，仅供对账使用。</div>
</body></html>
"""
    page = Page(page_id, f"html/{page_id}.html", width, height, font_px,
                n_rows, row_h, targets)
    return html, page


# 三个高度档 × 两种字号：短/中/长，小字/常规
# (宽度, 行数, 行高, 字号, 重复次数)
# 2560 宽：任何超过一屏的页面都 > 3.69 MP，必然触发分辨率悬崖
# 1440 宽：2400px 高约 3.5 MP，仍在上限之内 —— 作为「安全区」对照
SPECS = [
    (2560, 55, 68, 22, 4),
    (2560, 55, 68, 28, 4),
    (2560, 120, 70, 22, 4),
    (2560, 120, 70, 28, 4),
    (2560, 200, 70, 22, 4),
    (2560, 200, 70, 28, 4),
    (1440, 34, 62, 22, 4),
    (1440, 34, 62, 26, 4),
]


def main() -> None:
    (OUT / "html").mkdir(parents=True, exist_ok=True)
    pages: list[Page] = []
    idx = 0
    for width, n_rows, row_h, font_px, reps in SPECS:
        for _ in range(reps):
            idx += 1
            page_id = f"page{idx:02d}"
            html, page = build_page(page_id, n_rows, row_h, font_px,
                                    seed=idx * 17, width=width)
            (OUT / "html" / f"{page_id}.html").write_text(html, encoding="utf-8")
            pages.append(page)

    manifest = {
        "width_default": WIDTH,
        "max_pixels": 1920 * 1920,
        "pages": [
            {**asdict(p), "targets": [asdict(t) for t in p.targets]}
            for p in pages
        ],
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    cliff = [p for p in pages if p.width * p.height > 1920 * 1920]
    print(f"生成 {len(pages)} 页：悬崖区 {len(cliff)} 页，安全区 {len(pages) - len(cliff)} 页")
    for p in pages[:4] + pages[-4:]:
        mp = p.width * p.height / 1e6
        tag = "cliff" if mp * 1e6 > 1920 * 1920 else "safe"
        print(f"  {p.id:<26} {p.width}x{p.height}  {mp:5.1f} MP  {tag}")
    print(f"清单 -> {OUT / 'manifest.json'}")


if __name__ == "__main__":
    main()
