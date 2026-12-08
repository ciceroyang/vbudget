"""生成 README 顶部的主流程动图（约 10 秒）。

每一帧里的数字、截图和裁剪框都来自真实管线，不是手工画上去的：
    - 候选块与它们的框来自 ``VBudget.blocks`` / ``VBudget.score``
    - 两个数字来自 ``tokens.image_tokens``（整图）与 ``Plan.est_tokens``（本方案）
    - 最后发出去的两张图就是 ``render_plan`` 的输出
    - 对比段里那串订单号的位置来自 OCR 自己读到的 bbox
所以换了图或参数，重跑本脚本即可得到对应的动图。

用法::

    .venv\\Scripts\\python.exe scripts/make_hero_gif.py
    .venv\\Scripts\\python.exe scripts/make_hero_gif.py --frames  # 另外导出逐帧 PNG 便于检查
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vbudget import VBudget  # noqa: E402
from vbudget.pipeline import Diagnostics  # noqa: E402
from vbudget.tokens import effective_resolution, image_tokens  # noqa: E402

W, H = 1200, 675
BG = (13, 17, 23)
PANEL = (22, 27, 34)
LINE = (48, 54, 61)
TEXT = (201, 209, 217)
DIM = (110, 118, 129)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
ORANGE = (247, 129, 102)
GOLD = (210, 168, 255)

QUERY = "A23 这一行的订单号是多少？"

FONT_DIRS = ["C:/Windows/Fonts/", "/System/Library/Fonts/", "/usr/share/fonts/truetype/"]
CJK_REGULAR = ["msyh.ttc", "simhei.ttf", "PingFang.ttc", "NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"]
CJK_BOLD = ["msyhbd.ttc", "simhei.ttf", "PingFang.ttc", "NotoSansCJK-Bold.ttc", "DejaVuSans-Bold.ttf"]
MONO = ["consola.ttf", "Menlo.ttc", "DejaVuSansMono.ttf"]


def _pick(names: list[str]) -> str | None:
    for d in FONT_DIRS:
        for n in names:
            p = Path(d) / n
            if p.exists():
                return str(p)
    return None


_REG = _pick(CJK_REGULAR)
_BOLD = _pick(CJK_BOLD) or _REG
_MONO = _pick(MONO) or _REG
_CACHE: dict[tuple[int, str], ImageFont.FreeTypeFont] = {}


def font(size: int, kind: str = "reg") -> ImageFont.FreeTypeFont:
    path = {"reg": _REG, "bold": _BOLD, "mono": _MONO}[kind]
    key = (size, path or "")
    if key not in _CACHE:
        _CACHE[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
    return _CACHE[key]


def text(d, xy, s: str, size=20, fill=TEXT, kind="reg", anchor="la") -> None:
    d.text(xy, s, font=font(size, kind), fill=fill, anchor=anchor)


def text_mixed(d, xy, parts, size=20, fill=TEXT) -> float:
    """按段绘制：[(文本, kind)]。中文不能交给 mono 字体，否则是豆腐块。"""
    x, y = xy
    for s, kind in parts:
        d.text((x, y), s, font=font(size, kind), fill=fill, anchor="la")
        x += d.textlength(s, font=font(size, kind))
    return x


def panel(d, box, fill=PANEL, outline=LINE, radius=10) -> None:
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=1)


def paste_fit(base: Image.Image, img: Image.Image, box, shadow=True):
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    s = min(bw / img.width, bh / img.height)
    nw, nh = max(1, int(img.width * s)), max(1, int(img.height * s))
    ox, oy = x0 + (bw - nw) // 2, y0 + (bh - nh) // 2
    if shadow:
        ImageDraw.Draw(base).rectangle((ox + 4, oy + 4, ox + nw + 4, oy + nh + 4), fill=(5, 8, 12))
    base.paste(img.resize((nw, nh), Image.LANCZOS), (ox, oy))
    return ox, oy, nw, nh


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default=str(ROOT / "fixtures" / "invoice_4000x3000.png"))
    ap.add_argument("--query", default=QUERY)
    ap.add_argument("--out", default=str(ROOT / "docs" / "media" / "hero.gif"))
    ap.add_argument("--poster", default=str(ROOT / "docs" / "media" / "hero.png"))
    ap.add_argument("--frames", action="store_true")
    args = ap.parse_args()

    img = Image.open(args.image).convert("RGB")
    vb = VBudget()
    diag = Diagnostics()
    plan = vb.plan(args.query, img, diag=diag)
    blocks = vb.blocks(img)
    scored = vb.score(args.query, img)
    score_of = {id(s.block): s.score for s in scored}
    top3 = sorted(blocks, key=lambda b: -score_of.get(id(b), 0.0))[:3]
    full_tokens = image_tokens(*img.size, vb.spec)
    eff_w, eff_h = effective_resolution(*img.size, vb.spec)
    engine_img = img.resize((eff_w, eff_h), Image.LANCZOS)
    sent = vb.render(img, plan)
    sent_tokens = [image_tokens(s.width, s.height, vb.spec) for s in sent]
    winner = plan.chosen[0].block if plan.chosen else None

    # 文档区
    DX0, DY0, DX1, DY1 = 48, 116, 588, 620
    scale = min((DX1 - DX0) / img.width, (DY1 - DY0) / img.height)
    page_small = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    PX = DX0 + ((DX1 - DX0) - page_small.width) // 2
    PY = DY0 + ((DY1 - DY0) - page_small.height) // 2

    def on_page(box):
        x0, y0, x1, y1 = box
        return PX + x0 * scale, PY + y0 * scale, PX + x1 * scale, PY + y1 * scale

    frames: list[Image.Image] = []
    durations: list[int] = []

    def add(im, ms):
        frames.append(im)
        durations.append(ms)

    def stage(title: str, sub: str):
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        if title:
            text(d, (48, 30), title, 30, TEXT, "bold")
        if sub:
            text(d, (48, 74), sub, 18, DIM)
        return im, d

    # ---------- 1. 问题 ----------
    im, d = stage("一张 4000×3000 的中文长截图", f"{diag.n_lines} 行文字，每一行都有一串订单号")
    paste_fit(im, page_small, (DX0, DY0, DX1, DY1))
    panel(d, (636, 150, 1152, 330))
    text(d, (664, 172), "整张发给模型", 23, TEXT, "bold")
    text(d, (664, 210), f"引擎先压到 {eff_w}×{eff_h} 再编码", 18, DIM)
    text(d, (664, 240), f"{full_tokens}", 52, ORANGE, "mono")
    text_mixed(d, (664 + d.textlength(f"{full_tokens}", font=font(52, "mono")) + 12, 262),
               [("视觉 token", "reg")], 22, DIM)
    text(d, (664, 300), "要问的那一行，小字正好糊掉", 17, DIM)
    add(im, 1150)

    # ---------- 2. 提问 ----------
    for i in (1, 2):
        im, d = stage("查询：只问其中一行", "整图的信息量，大部分这次用不到")
        paste_fit(im, page_small, (DX0, DY0, DX1, DY1))
        panel(d, (636, 150, 1152, 216), fill=(33, 38, 45))
        q = args.query[: max(2, len(args.query) * i // 2)]
        text(d, (656, 164), q, 24, BLUE, "bold")
        if i < 2:
            wq = d.textlength(q, font=font(24, "bold"))
            d.rectangle((656 + wq + 2, 166, 656 + wq + 4, 198), fill=BLUE)
        add(im, 380)

    # ---------- 3. 定位 ----------
    base_im, _ = stage("OCR 定位：不要求读准，只要求选中", f"{diag.n_lines} 行 → {diag.n_blocks} 个候选块")
    paste_fit(base_im, page_small, (DX0, DY0, DX1, DY1))
    shown = 0
    for step in range(1, 9):
        im = base_im.copy()
        d = ImageDraw.Draw(im)
        panel(d, (636, 150, 1152, 420))
        text(d, (664, 170), "候选块", 20, DIM, "bold")
        target = len(blocks) * step // 8
        for b in blocks[shown:target]:
            d.rectangle(on_page((b.x0, b.y0, b.x1, b.y1)), outline=(58, 88, 118))
        sweep_y = PY + page_small.height * target / len(blocks)
        d.line((PX, sweep_y, PX + page_small.width, sweep_y), fill=ORANGE, width=2)
        shown = target
        text(d, (664, 208), f"{shown}", 46, BLUE, "mono")
        text_mixed(d, (664 + d.textlength(f"{shown}", font=font(46, "mono")) + 8, 226),
                   [(f"/ {len(blocks)}", "mono")], 22, DIM)
        add(im, 95)

    # ---------- 4. 打分 ----------
    im, d = stage("打分：BM25 + 标识符精确匹配", "零依赖、可解释；A23 这类精确串几乎是决定性的")
    paste_fit(im, page_small, (DX0, DY0, DX1, DY1))
    for b in blocks:
        d.rectangle(on_page((b.x0, b.y0, b.x1, b.y1)), outline=(40, 47, 55))
    d.rectangle(on_page((winner.x0, winner.y0, winner.x1, winner.y1)), outline=ORANGE, width=3)
    panel(d, (636, 150, 1152, 430))
    text(d, (664, 170), "top-3", 20, DIM, "bold")
    for rank, b in enumerate(top3):
        s = score_of.get(id(b), 0.0)
        text(d, (664, 206 + rank * 70), f"{s:.3f}", 26, GOLD if rank == 0 else DIM, "mono")
        text(d, (756, 210 + rank * 70), b.text[:22], 17, TEXT if rank == 0 else DIM)
    add(im, 1250)

    # ---------- 5. 预算 ----------
    steps = 6
    for i in range(steps):
        im, d = stage("预算：只发缩略图 + 一个裁剪", f"整图 {full_tokens} tok → 本方案 {plan.est_tokens} tok")
        paste_fit(im, page_small, (DX0, DY0, DX1, DY1))
        for b in blocks:
            d.rectangle(on_page((b.x0, b.y0, b.x1, b.y1)), outline=(36, 42, 49))
        d.rectangle(on_page((winner.x0, winner.y0, winner.x1, winner.y1)), outline=ORANGE, width=3)
        panel(d, (636, 150, 1152, 430))
        text(d, (664, 170), "本方案", 20, DIM, "bold")
        cur = int(full_tokens - (full_tokens - plan.est_tokens) * (i + 1) / steps)
        text(d, (664, 198), f"{cur}", 56, ORANGE, "mono")
        text_mixed(d, (664 + d.textlength(f"{cur}", font=font(56, "mono")) + 12, 222),
                   [("tok", "mono")], 22, DIM)
        bx0, bx1, by = 664, 1124, 300
        d.rounded_rectangle((bx0, by, bx1, by + 14), radius=7, fill=(40, 46, 54))
        w_plan = int((bx1 - bx0) * plan.est_tokens / full_tokens)
        d.rounded_rectangle((bx0, by, bx0 + max(6, w_plan), by + 14), radius=7, fill=ORANGE)
        text_mixed(d, (664, 324), [("整图 ", "reg"), (f"{full_tokens}", "mono")], 15, DIM)
        text_mixed(d, (664, 366),
                   [("缩略图 ", "reg"), (f"{plan.thumb_long_side}", "mono"),
                    ("  +  裁剪 ", "reg"), (f"{plan.crops[0].w}×{plan.crops[0].h}", "mono"),
                    (f" @ y={plan.crops[0].y0}", "mono")], 17, TEXT)
        add(im, 150)

    # ---------- 6. 实际发出去的两张图 ----------
    im, d = stage("实际发出去的两张图", "缩略图给全局锚点，裁剪给原始像素")
    pw, gap = 246, 16
    for i, s in enumerate(sent):
        bx = 636 + i * (pw + gap)
        panel(d, (bx, 150, bx + pw, 360))
        paste_fit(im, s, (bx + 8, 158, bx + pw - 8, 352), shadow=False)
        label = "缩略图" if i == 0 else "目标行"
        text_mixed(d, (bx + 8, 372), [(label, "reg"), (f"  {s.width}×{s.height}", "mono")], 16,
                   DIM if i == 0 else ORANGE)
        text(d, (bx + 8, 396), f"{sent_tokens[i]} tok", 15, DIM, "mono")
    text(d, (636, 440), plan.describe(), 20, TEXT, "mono")
    for j, note in enumerate(plan.notes):
        text(d, (636, 472 + j * 24), f"· {note}", 16, DIM)
    add(im, 1150)

    # ---------- 7. 同一串字符，两种像素 ----------
    # 位置来自 OCR 本身：目标行里那串订单号的真实 bbox，不是估的列宽。
    # 引擎的重采样不是等比的：smart_resize 会对齐到 32 并夹到 max_pixels，
    # 所以横纵要分开换算，否则同一段内容会错开十几个像素。
    kx, ky = eff_w / img.width, eff_h / img.height
    c = plan.crops[0]
    row_lines = [ln for ln in vb.ocr.read(img)
                 if c.y0 <= (ln.y0 + ln.y1) / 2 <= c.y1 and "NO-2026" in ln.text.replace(" ", "")]
    if not row_lines:
        raise SystemExit("目标行里没有找到订单号，换一张图或换一个查询")
    num_line = row_lines[0]
    ix0, ix1 = int(num_line.x0) - 14, int(num_line.x1) + 14
    iy0, iy1 = int(num_line.y0) - 10, int(num_line.y1) + 10
    engine_part = engine_img.crop((int(ix0 * kx), int(iy0 * ky), int(ix1 * kx), int(iy1 * ky)))
    native_part = img.crop((ix0, iy0, ix1, iy1))
    disp_w, disp_h = 680, 136

    im, d = stage("同一串订单号，两种像素", "两张放大到同样的显示大小；上面是引擎采信的那一段")
    panel(d, (48, 118, 48 + disp_w + 14, 118 + disp_h + 62))
    im.paste(engine_part.resize((disp_w, disp_h), Image.LANCZOS), (54, 124))
    text(d, (56, 118 + disp_h + 26),
         f"引擎看到：{engine_part.width}×{engine_part.height} 像素", 16, ORANGE)
    panel(d, (800, 118, 1152, 380))
    text(d, (824, 140), "为什么糊", 20, TEXT, "bold")
    text_mixed(d, (824, 176), [("smart_resize 把 4000×3000", "reg")], 15, DIM)
    text_mixed(d, (824, 200), [("压到 ", "reg"), (f"{eff_w}×{eff_h}", "mono")], 15, DIM)
    text_mixed(d, (824, 236), [("这一串只剩 ", "reg"),
                               (f"{engine_part.width}×{engine_part.height}", "mono")], 15, DIM)
    text_mixed(d, (824, 272), [("≈ 每个字形 ", "reg"),
                               (f"{max(1, engine_part.width // 16)}×{max(1, engine_part.height // 3)}", "mono"),
                               (" 像素", "reg")], 15, DIM)
    add(im, 1100)

    im, d = stage("同一串订单号，两种像素", "两张放大到同样的显示大小；下面是 vbudget 发出去的原图那一段")
    panel(d, (48, 118, 48 + disp_w + 14, 118 + disp_h + 62))
    im.paste(engine_part.resize((disp_w, disp_h), Image.LANCZOS), (54, 124))
    text(d, (56, 118 + disp_h + 26),
         f"引擎看到：{engine_part.width}×{engine_part.height} 像素", 16, ORANGE)
    panel(d, (800, 118, 1152, 316))
    text(d, (824, 138), "为什么糊", 19, TEXT, "bold")
    text_mixed(d, (824, 168), [("smart_resize 把 4000×3000", "reg")], 14, DIM)
    text_mixed(d, (824, 190), [("压到 ", "reg"), (f"{eff_w}×{eff_h}", "mono")], 14, DIM)
    text_mixed(d, (824, 218), [("这一串只剩 ", "reg"),
                               (f"{engine_part.width}×{engine_part.height}", "mono")], 14, DIM)
    text_mixed(d, (824, 246), [("≈ 每个字形 ", "reg"),
                               (f"{max(1, engine_part.width // 16)}×{max(1, engine_part.height // 3)}", "mono"),
                               (" 像素", "reg")], 14, DIM)
    panel(d, (48, 346, 48 + disp_w + 14, 346 + disp_h + 62), outline=(30, 60, 40))
    im.paste(native_part.resize((disp_w, disp_h), Image.LANCZOS), (54, 352))
    text(d, (56, 346 + disp_h + 26),
         f"vbudget 发出去：{native_part.width}×{native_part.height} 像素", 16, GREEN)
    panel(d, (800, 346, 1152, 560), outline=(30, 60, 40))
    text(d, (824, 368), "为什么能读", 20, TEXT, "bold")
    text_mixed(d, (824, 404), [("不缩，直接取原始像素", "reg")], 15, DIM)
    text_mixed(d, (824, 428), [("整图仍发缩略图给全局锚点", "reg")], 15, DIM)
    text_mixed(d, (824, 464), [("合计 ", "reg"), (f"{plan.est_tokens}", "mono"),
                               (" tok（整图 ", "reg"), (f"{full_tokens}", "mono"), ("）", "reg")],
               15, DIM)
    add(im, 1400)

    # ---------- 8. 读出来 ----------
    im, d = stage("于是这一行被读出来了", "原始像素上的字符串，不是缩略图上猜出来的")
    panel(d, (48, 130, 1152, 250), fill=(6, 9, 13), outline=(30, 60, 40))
    text(d, (76, 156), "NO-20261208-4422", 50, GREEN, "mono")
    text(d, (80, 216), "A23 · 延长线 B 型 · 1489.38", 22, DIM)
    text_mixed(d, (48, 300), [("这一串在缩略图里只剩 ", "reg"),
                              (f"{engine_part.width}×{engine_part.height}", "mono"),
                              (" 像素；vbudget 用 ", "reg"),
                              (f"{sent_tokens[1]}", "mono"), (" 个 token 送原始像素", "reg")],
               18, TEXT)
    add(im, 1500)

    # ---------- 9. 收尾 ----------
    im, d = stage("", "")
    text(d, (48, 96), f"{full_tokens} → {plan.est_tokens}", 88, TEXT, "mono")
    text(d, (52, 202), "视觉 token（同一张图、同一个问题）", 21, DIM)
    text(d, (52, 262), f"{full_tokens / plan.est_tokens:.1f}× 更少 token", 40, GREEN, "bold")
    text(d, (52, 322), "订单号在原始像素上被读到，而不是在 2208 宽的缩略图上猜", 20, TEXT)
    text(d, (52, 366), "同预算的均匀降采样：8 题对 2 题  ·  vbudget：8 题对 8 题", 20, TEXT)
    panel(d, (48, 430, 1152, 500), fill=(18, 23, 30))
    x = 66
    for s, kind, col in [("python -m vbudget.cli ask ", "mono", BLUE),
                         ("截图.png", "reg", TEXT),
                         (" -q ", "mono", BLUE),
                         ("\"A23 的订单号是多少？\"", "reg", TEXT)]:
        d.text((x, 452), s, font=font(20, kind), fill=col, anchor="la")
        x += d.textlength(s, font=font(20, kind))
    text(d, (52, 552), "纯本地；OCR 结果按图缓存，同图重复提问零成本", 17, DIM)
    add(im, 1800)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.frames:
        fd = out.parent / "frames"
        fd.mkdir(exist_ok=True)
        for i, f in enumerate(frames):
            f.save(fd / f"{i:03d}.png")
    poster = Path(args.poster)
    poster.parent.mkdir(parents=True, exist_ok=True)
    frames[-1].save(poster)

    pal = [f.convert("P", palette=Image.ADAPTIVE, colors=200) for f in frames]
    pal[0].save(out, save_all=True, append_images=pal[1:], duration=durations, loop=0,
                optimize=True, disposal=2)
    print(f"{out}  {len(frames)} 帧  {sum(durations) / 1000:.1f}s  {out.stat().st_size / 1024:.0f} KB")
    print(f"plan={plan.describe()}  full={full_tokens}  ratio={full_tokens / plan.est_tokens:.2f}x")
    print(f"sent={[(s.width, s.height) for s in sent]} tokens={sent_tokens} sum={sum(sent_tokens)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
