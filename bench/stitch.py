"""把分段截图拼回整页，并用实测高度校正清单。

生成器里的 height 是按规格估的，实际行高由 CSS 决定，两者不一致。
这里以浏览器实测的 scrollHeight 为准，同时把目标行的 y 坐标按实际行高重算。
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

ROOT = Path("bench/corpus")
SEG = ROOT / "seg"
IMG = ROOT / "img"
VIEWPORT_H = 1440
HEADER_H = 150
FOOTER_H = 120

# 浏览器实测的 scrollHeight（每个规格 4 张，规格内一致）
HEIGHTS = {
    **{f"page{i:02d}": 3182 for i in range(1, 5)},
    **{f"page{i:02d}": 3593 for i in range(5, 9)},
    **{f"page{i:02d}": 6562 for i in range(9, 13)},
    **{f"page{i:02d}": 7449 for i in range(13, 17)},
    **{f"page{i:02d}": 10722 for i in range(17, 21)},
    **{f"page{i:02d}": 12196 for i in range(21, 25)},
    **{f"page{i:02d}": 2020 for i in range(25, 29)},
    **{f"page{i:02d}": 2183 for i in range(29, 33)},
}


def stitch(page_id: str, width: int, height: int) -> Path:
    segs = sorted(SEG.glob(f"{page_id}_*.png"))
    if not segs:
        raise FileNotFoundError(f"{page_id} 没有分段截图")

    # 关键：最后一段会被滚动位置钳制到 (height - 视口)，不能按 k*视口 粘贴，
    # 否则会把上一段的内容重复贴进来（首版就踩了这个坑）。
    max_scroll = max(0, height - VIEWPORT_H)
    sheet = Image.new("RGB", (width, height), (255, 255, 255))
    for k, p in enumerate(segs):
        y = min(k * VIEWPORT_H, max_scroll)
        with Image.open(p) as im:
            sheet.paste(im.convert("RGB"), (0, y))
    sheet = sheet.crop((0, 0, width, height))

    IMG.mkdir(parents=True, exist_ok=True)
    out = IMG / f"{page_id}.png"
    sheet.save(out)
    return out


def main() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    pages = manifest["pages"]
    total_rows = 0

    for page in pages:
        pid = page["id"]
        w = page["width"]
        h = HEIGHTS[pid]
        img = stitch(pid, w, h)

        n_rows = page["n_rows"]
        actual_row_h = (h - HEADER_H - FOOTER_H) / n_rows
        for t in page["targets"]:
            t["y0"] = round(HEADER_H + t["row_index"] * actual_row_h)
            t["y1"] = round(t["y0"] + actual_row_h)
            t.pop("bbox", None)

        page["height"] = h
        page["image"] = f"bench/corpus/img/{pid}.png"
        page["row_h_actual"] = round(actual_row_h, 2)
        page["max_pixels"] = 1920 * 1920
        page["cliff"] = w * h > 1920 * 1920
        total_rows += n_rows
        if pid in ("page01", "page09", "page17", "page25"):
            print(f"  {pid}: {img.name} {w}x{h} ({w * h / 1e6:.1f} MP) "
                  f"行高 {actual_row_h:.1f}px  cliff={page['cliff']}")

    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    cliff = [p for p in pages if p["cliff"]]
    print(f"\n拼接 {len(pages)} 页 / {total_rows} 行")
    print(f"悬崖区 {len(cliff)} 页，安全区 {len(pages) - len(cliff)} 页")

    # 清掉分段，避免占空间
    for p in SEG.glob("*.png"):
        p.unlink()
    print("分段截图已清理")


if __name__ == "__main__":
    main()
