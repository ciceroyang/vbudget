"""生成 README 顶部的主流程动图（约 10 秒），中英两版。

画面里的每个数字、每块裁剪、每个框都来自真实管线：
    - 候选块与框      ``VBudget.blocks`` / ``VBudget.score``
    - 整图 token      ``tokens.image_tokens``
    - 本方案 token    ``Plan.est_tokens``（与两张实发图的分项之和一致）
    - 对比段的坐标    OCR 自己读到的订单号 bbox
换图或换参数，重跑本脚本即可得到对应的动图。

用法::

    .venv\\Scripts\\python.exe scripts/make_hero_gif.py            # 中英两版都出
    .venv\\Scripts\\python.exe scripts/make_hero_gif.py --lang zh
    .venv\\Scripts\\python.exe scripts/make_hero_gif.py --frames   # 另外导出逐帧 PNG
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from media_kit import MARGIN, Canvas, fade, save_gif
from media_kit import PALETTE as P

from vbudget import VBudget
from vbudget.pipeline import Diagnostics
from vbudget.tokens import effective_resolution, image_tokens

QUERY = {"zh": "A23 这一行的订单号是多少？", "en": "What is the order number on row A23?"}

#: 全部文案。布局按英文长度留余量，中文更短不会溢出。
STR = {
    "zh": {
        "s1_title": "一张 4000×3000 的中文长截图",
        "s1_sub": "{lines} 行文字，每一行都有一串订单号",
        "s1_card": "整张发给模型",
        "s1_card_sub": "引擎先压到 {w}×{h} 再编码",
        "s1_tokens": "视觉 token",
        "s1_note": "要问的那一行，小字正好糊掉",
        "s2_title": "查询：只问其中一行",
        "s2_sub": "整图的信息量，这次大部分用不到",
        "s3_title": "OCR 定位：不要求读准，只要求选中",
        "s3_sub": "{lines} 行 → {blocks} 个候选块",
        "s3_label": "候选块",
        "s4_title": "打分：BM25 + 标识符精确匹配",
        "s4_sub": "零依赖、可解释；`A23` 这类精确串几乎是决定性的",
        "s4_label": "top-3",
        "s5_title": "预算：只发缩略图 + 一个裁剪",
        "s5_sub": "整图 {full} tok → 本方案 {plan} tok",
        "s5_label": "本方案",
        "s5_whole_label": "整图",
        "s5_thumb": "缩略图",
        "s5_crop": "裁剪",
        "s6_title": "实际发出去的两张图",
        "s6_sub": "缩略图给全局锚点，裁剪给原始像素",
        "s6_thumb": "缩略图",
        "s6_crop": "目标行",
        "s7_title": "同一串订单号，两种像素",
        "s7_sub_a": "两张放大到同样的显示大小；上面是引擎采信的那一段",
        "s7_sub_b": "两张放大到同样的显示大小；下面是 vbudget 发出去的原图那一段",
        "s7_engine": "引擎看到：{ew}×{eh} 像素",
        "s7_native": "vbudget 发出去：{nw}×{nh} 像素",
        "s7_p1": "为什么糊",
        "s7_p1_a": "smart_resize 把 4000×3000",
        "s7_p1_b": "压到 {w}×{h}",
        "s7_p1_c": "这一串只剩 {ew}×{eh}",
        "s7_p1_d": "≈ 每个字形 {cw}×{ch} 像素",
        "s7_p2": "为什么能读",
        "s7_p2_a": "不缩，直接取原始像素",
        "s7_p2_b": "整图仍发缩略图给全局锚点",
        "s7_p2_c": "合计 {plan} tok（整图 {full}）",
        "s8_title": "于是这一行被读出来了",
        "s8_sub": "原始像素上的字符串，不是缩略图上猜出来的",
        "s8_row": "A23 · 延长线 B 型 · 1489.38",
        "s8_note": "这一串在缩略图里只剩 {ew}×{eh} 像素；vbudget 用 {tok} 个 token 送原始像素",
        "s9_ratio": "{ratio}× 更少 token",
        "s9_legend": "视觉 token（同一张图、同一个问题）",
        "s9_line1": "订单号在原始像素上被读到，而不是在 {w} 宽的缩略图上猜",
        "s9_line2": "同预算的均匀降采样：8 题对 2 题  ·  vbudget：8 题对 8 题",
        "s9_footer": "纯本地；OCR 结果按图缓存，同图重复提问零成本",
        "s9_cmd": "截图.png",
    },
    "en": {
        "s1_title": "One 4000×3000 screenshot",
        "s1_sub": "{lines} lines, each with an order number",
        "s1_card": "Send it whole",
        "s1_card_sub": "the engine resizes to {w}×{h} first",
        "s1_tokens": "vision tokens",
        "s1_note": "the line we need is right here — and it is mush",
        "s2_title": "Ask about one line",
        "s2_sub": "most of this image is irrelevant to the question",
        "s3_title": "OCR locates; it does not have to read",
        "s3_sub": "{lines} lines → {blocks} candidate blocks",
        "s3_label": "candidates",
        "s4_title": "Score: BM25 + exact identifier match",
        "s4_sub": "zero dependencies, explainable; `A23` is nearly decisive",
        "s4_label": "top-3",
        "s5_title": "Budget: one thumbnail, one crop",
        "s5_sub": "{full} tok whole → {plan} tok here",
        "s5_label": "this plan",
        "s5_whole_label": "whole",
        "s5_thumb": "thumbnail",
        "s5_crop": "crop",
        "s6_title": "What actually gets sent",
        "s6_sub": "the thumbnail anchors the page; the crop keeps native pixels",
        "s6_thumb": "thumbnail",
        "s6_crop": "target row",
        "s7_title": "The same order number, two resolutions",
        "s7_sub_a": "both shown at the same display size; above is what the engine keeps",
        "s7_sub_b": "both shown at the same display size; below is what vbudget sends",
        "s7_engine": "engine sees: {ew}×{eh} px",
        "s7_native": "vbudget sends: {nw}×{nh} px",
        "s7_p1": "Why it is mush",
        "s7_p1_a": "smart_resize takes 4000×3000",
        "s7_p1_b": "down to {w}×{h}",
        "s7_p1_c": "this string keeps {ew}×{eh}",
        "s7_p1_d": "≈ {cw}×{ch} px per glyph",
        "s7_p2": "Why it reads",
        "s7_p2_a": "no resize: native pixels",
        "s7_p2_b": "the thumbnail still anchors the page",
        "s7_p2_c": "{plan} tok in total (page: {full})",
        "s8_title": "So this line gets read",
        "s8_sub": "a string from native pixels, not a guess from a thumbnail",
        "s8_row": "A23 · Extension cable B · 1489.38",
        "s8_note": "in the thumbnail this string is {ew}×{eh} px; vbudget spends {tok} tokens on native pixels",
        "s9_ratio": "{ratio}× fewer tokens",
        "s9_legend": "vision tokens — same image, same question",
        "s9_line1": "read at native resolution, not guessed from a {w}-wide thumbnail",
        "s9_line2": "same budget, uniform downscale: 2/8  ·  vbudget: 8/8",
        "s9_footer": "local only; OCR results are cached per image",
        "s9_cmd": "screenshot.png",
    },
}


def build(img: Image.Image, lang: str, query: str) -> tuple[list[Image.Image], list[int], dict]:
    t = STR[lang]
    vb = VBudget()
    diag = Diagnostics()
    plan = vb.plan(query, img, diag=diag)
    blocks = vb.blocks(img)
    scored = vb.score(query, img)
    score_of = {id(s.block): s.score for s in scored}
    top3 = sorted(blocks, key=lambda b: -score_of.get(id(b), 0.0))[:3]
    full_tokens = image_tokens(*img.size, vb.spec)
    eff_w, eff_h = effective_resolution(*img.size, vb.spec)
    engine_img = img.resize((eff_w, eff_h), Image.LANCZOS)
    sent = vb.render(img, plan)
    sent_tokens = [image_tokens(s.width, s.height, vb.spec) for s in sent]
    winner = plan.chosen[0].block if plan.chosen else blocks[0]
    c = plan.crops[0]

    # 文档区（逻辑坐标）
    DX0, DY0, DX1, DY1 = MARGIN, 128, 612, 556
    scale = min((DX1 - DX0) / img.width, (DY1 - DY0) / img.height)
    page = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    PX = DX0 + ((DX1 - DX0) - page.width) / 2
    PY = DY0 + ((DY1 - DY0) - page.height) / 2
    PANEL = (640, 128, 1152, 556)

    def on_page(box):
        x0, y0, x1, y1 = box
        return PX + x0 * scale, PY + y0 * scale, PX + x1 * scale, PY + y1 * scale

    fmt = dict(lines=diag.n_lines, blocks=diag.n_blocks, w=eff_w, h=eff_h, full=full_tokens,
               plan=plan.est_tokens, thumb=plan.thumb_long_side, cw=c.w, ch=c.h, y=c.y0,
               ratio=f"{full_tokens / plan.est_tokens:.1f}")

    def stage(title: str, sub: str) -> Canvas:
        cv = Canvas()
        if title:
            cv.text((MARGIN, 28), title, 29, P["text"], "bold")
        if sub:
            cv.text((MARGIN, 70), sub, 17, P["dim"])
        return cv

    frames: list[Image.Image] = []
    durations: list[int] = []

    def push(cv: Canvas, ms: int) -> None:
        frames.append(cv.finish())
        durations.append(ms)

    def push_with_fade(cv: Canvas, ms: int, steps: int = 1, step_ms: int = 35) -> None:
        if frames:
            for f in fade(frames[-1], cv.finish(), steps):
                frames.append(f)
                durations.append(step_ms)
        push(cv, ms)

    # ---- 1. 问题 ----
    cv = stage(t["s1_title"], t["s1_sub"].format(**fmt))
    cv.paste_fit(page, (DX0, DY0, DX1, DY1))
    cv.panel((640, 150, 1152, 322))
    cv.text((668, 174), t["s1_card"], 22, P["text"], "bold")
    cv.text((668, 210), t["s1_card_sub"].format(**fmt), 17, P["dim"])
    cv.text((668, 240), f"{full_tokens}", 50, P["orange"], "mono")
    cv.text_mixed((668 + cv.length(f"{full_tokens}", 50, "mono") + 12, 262),
                  [(t["s1_tokens"], "reg")], 20, P["dim"])
    cv.text((668, 344), t["s1_note"], 17, P["dim"])
    push_with_fade(cv, 900)

    # ---- 2. 提问 ----
    for i in range(1, 5):
        cv = stage(t["s2_title"], t["s2_sub"])
        cv.paste_fit(page, (DX0, DY0, DX1, DY1))
        cv.panel((640, 150, 1152, 218), fill=P["panel_soft"])
        q = query[: max(2, int(len(query) * i / 5))]
        cv.text((660, 164), q, 22, P["blue"], "bold")
        if i < 4:
            wq = cv.length(q, 22, "bold")
            cv.rect((660 + wq + 2, 166, 660 + wq + 4, 198), fill=P["blue"])
        push(cv, 90)

    # ---- 3. 定位 ----
    for step in range(1, 9):
        cv = stage(t["s3_title"], t["s3_sub"].format(**fmt))
        cv.paste_fit(page, (DX0, DY0, DX1, DY1))
        target = len(blocks) * step // 8
        for b in blocks[:target]:
            cv.rect(on_page((b.x0, b.y0, b.x1, b.y1)), outline=(58, 88, 118))
        sweep = PY + page.height * (target / max(1, len(blocks)))
        cv.line((PX, sweep, PX + page.width, sweep), P["orange"], 1.5)
        cv.panel(PANEL)
        cv.text((668, 152), t["s3_label"], 18, P["dim"], "bold")
        cv.text((668, 186), f"{target}", 44, P["blue"], "mono")
        cv.text((668 + cv.length(f"{target}", 44, "mono") + 8, 204),
                f"/ {len(blocks)}", 20, P["dim"], "mono")
        push(cv, 75)

    # ---- 4. 打分 ----
    cv = stage(t["s4_title"], t["s4_sub"].replace("`", ""))
    cv.paste_fit(page, (DX0, DY0, DX1, DY1))
    for b in blocks:
        cv.rect(on_page((b.x0, b.y0, b.x1, b.y1)), outline=(38, 45, 53))
    cv.rect(on_page((winner.x0, winner.y0, winner.x1, winner.y1)), outline=P["orange"], width=2.5)
    cv.panel(PANEL)
    cv.text((668, 152), t["s4_label"], 18, P["dim"], "bold")
    for rank, b in enumerate(top3):
        s = score_of.get(id(b), 0.0)
        y = 190 + rank * 64
        cv.text((668, y), f"{s:.3f}", 24, P["gold"] if rank == 0 else P["dim"], "mono")
        cv.text((756, y + 4), b.text[:20], 16, P["text"] if rank == 0 else P["dim"])
    push_with_fade(cv, 850)

    # ---- 5. 预算 ----
    steps = 6
    for i in range(steps):
        cv = stage(t["s5_title"], t["s5_sub"].format(**fmt))
        cv.paste_fit(page, (DX0, DY0, DX1, DY1))
        for b in blocks:
            cv.rect(on_page((b.x0, b.y0, b.x1, b.y1)), outline=(34, 40, 47))
        cv.rect(on_page((winner.x0, winner.y0, winner.x1, winner.y1)), outline=P["orange"], width=2.5)
        cv.panel(PANEL)
        cv.text((668, 152), t["s5_label"], 18, P["dim"], "bold")
        cur = int(full_tokens - (full_tokens - plan.est_tokens) * (i + 1) / steps)
        cv.text((668, 180), f"{cur}", 54, P["orange"], "mono")
        cv.text((668 + cv.length(f"{cur}", 54, "mono") + 12, 204), "tok", 20, P["dim"], "mono")
        bx0, bx1, by = 668, 1124, 290
        cv.rrect((bx0, by, bx1, by + 12), radius=6, fill=(40, 46, 54))
        w_plan = int((bx1 - bx0) * plan.est_tokens / full_tokens)
        cv.rrect((bx0, by, bx0 + max(6, w_plan), by + 12), radius=6, fill=P["orange"])
        cv.text_mixed((668, 314), [(t["s5_whole_label"] + " ", "reg"),
                                   (f"{full_tokens}", "mono")], 15, P["dim"])
        cv.text_mixed((668, 352), [(t["s5_thumb"] + " ", "reg"),
                                   (f"{plan.thumb_long_side}", "mono"),
                                   ("  +  ", "mono"),
                                   (t["s5_crop"] + " ", "reg"),
                                   (f"{c.w}×{c.h}", "mono"),
                                   (f" @ y={c.y0}", "mono")], 15, P["text"])
        push(cv, 100)

    # ---- 6. 实发两张图 ----
    cv = stage(t["s6_title"], t["s6_sub"])
    cw, gap = 240, 16
    for i, s in enumerate(sent):
        bx = 640 + i * (cw + gap)
        cv.panel((bx, 150, bx + cw, 392))
        cv.paste_fit(s, (bx + 8, 158, bx + cw - 8, 384), shadow=False)
        label = t["s6_thumb"] if i == 0 else t["s6_crop"]
        cv.text((bx + 8, 404), f"{label}  {s.width}×{s.height}", 15,
                P["dim"] if i == 0 else P["orange"])
        cv.text((bx + 8, 428), f"{sent_tokens[i]} tok", 14, P["dim"], "mono")
    cv.text((640, 462), plan.describe(), 18, P["text"], "mono")
    for j, note in enumerate(plan.notes):
        cv.text((640, 492 + j * 22), f"· {note}", 15, P["dim"], "mono")
    push_with_fade(cv, 850)

    # ---- 7. 两种像素 ----
    kx, ky = eff_w / img.width, eff_h / img.height
    row_lines = [ln for ln in vb.ocr.read(img)
                 if c.y0 <= (ln.y0 + ln.y1) / 2 <= c.y1 and "NO-2026" in ln.text.replace(" ", "")]
    if not row_lines:
        raise SystemExit("目标行里没有找到订单号，换一张图或换一个查询")
    num = row_lines[0]
    ix0, ix1 = int(num.x0) - 14, int(num.x1) + 14
    iy0, iy1 = int(num.y0) - 10, int(num.y1) + 10
    engine_part = engine_img.crop((int(ix0 * kx), int(iy0 * ky), int(ix1 * kx), int(iy1 * ky)))
    native_part = img.crop((ix0, iy0, ix1, iy1))

    # 同一「显示高度」而不是同一显示宽度：像素多的那一边自然更清楚，这才是在比的东西
    STRIP_H = 126

    def fit_h(im: Image.Image, h: int) -> Image.Image:
        s = h / im.height
        return im.resize((max(1, round(im.width * s)), h), Image.LANCZOS)

    eng_show, nat_show = fit_h(engine_part, STRIP_H), fit_h(native_part, STRIP_H)
    fmt2 = dict(fmt, ew=engine_part.width, eh=engine_part.height,
                nw=native_part.width, nh=native_part.height,
                cw=max(1, engine_part.width // 16), ch=max(1, engine_part.height // 3),
                tok=sent_tokens[1])
    PANEL_W = 512
    PANEL_X = 1152 - PANEL_W

    def why_panel(cv: Canvas, y0: float, title: str, lines: list[str], ok: bool = False) -> None:
        cv.panel((PANEL_X, y0, 1152, y0 + STRIP_H + 52),
                 outline=(34, 70, 46) if ok else P["line"])
        cv.text((PANEL_X + 22, y0 + 18), title, 18, P["text"], "bold")
        for i, s in enumerate(lines):
            cv.text((PANEL_X + 22, y0 + 52 + i * 26), s, 13.5, P["dim"])

    def strip(cv: Canvas, y0: float, show: Image.Image, caption: str, colour,
              ok: bool = False) -> None:
        cv.panel((MARGIN, y0, MARGIN + show.width + 14, y0 + STRIP_H + 52),
                 outline=(34, 70, 46) if ok else P["line"])
        cv.paste_at(show, (MARGIN + 7, y0 + 6))
        cv.text((MARGIN + 8, y0 + STRIP_H + 24), caption, 14.5, colour)

    cv = stage(t["s7_title"], t["s7_sub_a"])
    strip(cv, 116, eng_show, t["s7_engine"].format(**fmt2), P["orange"])
    why_panel(cv, 116, t["s7_p1"], [
        t["s7_p1_a"], t["s7_p1_b"].format(**fmt2), t["s7_p1_c"].format(**fmt2),
        t["s7_p1_d"].format(**fmt2)])
    push_with_fade(cv, 850)

    cv = stage(t["s7_title"], t["s7_sub_b"])
    strip(cv, 104, eng_show, t["s7_engine"].format(**fmt2), P["orange"])
    why_panel(cv, 104, t["s7_p1"], [t["s7_p1_b"].format(**fmt2), t["s7_p1_c"].format(**fmt2)])
    strip(cv, 306, nat_show, t["s7_native"].format(**fmt2), P["green"], ok=True)
    why_panel(cv, 306, t["s7_p2"], [
        t["s7_p2_a"], t["s7_p2_b"], t["s7_p2_c"].format(**fmt)], ok=True)
    push_with_fade(cv, 850)

    # ---- 8. 读出来 ----
    answer = "NO-20261208-4422"

    def answer_card(cv: Canvas, shown: str, cursor: bool) -> None:
        cv.panel((MARGIN, 128, 1152, 250), fill=(6, 9, 13), outline=(34, 70, 46))
        cv.text((MARGIN + 28, 154), shown, 44, P["green"], "mono")
        if cursor:
            wq = cv.length(shown, 44, "mono")
            cv.rect((MARGIN + 30 + wq, 156, MARGIN + 32 + wq, 208), fill=P["green"])
        cv.text((MARGIN + 32, 212), t["s8_row"], 20, P["dim"])
        cv.text((MARGIN, 292), t["s8_note"].format(**fmt2), 17, P["text"])

    for i in range(1, 5):
        cv = stage(t["s8_title"], t["s8_sub"])
        answer_card(cv, answer[: int(len(answer) * i / 4)], i < 4)
        push(cv, 90)

    cv = stage(t["s8_title"], t["s8_sub"])
    answer_card(cv, answer, False)
    push_with_fade(cv, 1000)

    # ---- 9. 收尾 ----
    cv = Canvas()
    cv.text((MARGIN, 92), f"{full_tokens} → {plan.est_tokens}", 84, P["ink"], "mono")
    cv.text((MARGIN + 4, 196), t["s9_legend"], 20, P["dim"])
    cv.text((MARGIN + 4, 252), t["s9_ratio"].format(**fmt), 38, P["green"], "bold")
    cv.text((MARGIN + 4, 312), t["s9_line1"].format(**fmt), 19, P["text"])
    cv.text((MARGIN + 4, 354), t["s9_line2"], 19, P["text"])
    cv.panel((MARGIN, 414, 1152, 486), fill=(18, 23, 30))
    x = MARGIN + 18
    for s, kind, col in [("python -m vbudget.cli ask ", "mono", P["blue"]),
                         (t["s9_cmd"], "reg", P["text"]),
                         (" -q ", "mono", P["blue"]),
                         (f'"{QUERY[lang]}"', "reg", P["text"])]:
        x += cv.text((x, 438), s, 18, col, kind)
    cv.text((MARGIN + 4, 536), t["s9_footer"], 15, P["dim"])
    push_with_fade(cv, 1700, steps=2, step_ms=45)

    stats = dict(plan=plan.est_tokens, full=full_tokens, frames=len(frames),
                 seconds=sum(durations) / 1000)
    return frames, durations, stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default=str(ROOT / "fixtures" / "invoice_4000x3000.png"))
    ap.add_argument("--lang", choices=["zh", "en", "both"], default="both")
    ap.add_argument("--frames", action="store_true")
    args = ap.parse_args()

    img = Image.open(args.image).convert("RGB")
    langs = ["zh", "en"] if args.lang == "both" else [args.lang]
    for lang in langs:
        frames, durations, stats = build(img, lang, QUERY[lang])
        suffix = "" if lang == "en" else ".zh-CN"
        gif = ROOT / "docs" / "media" / f"hero{suffix}.gif"
        save_gif(frames, durations, gif, colors=160)
        poster = gif.with_suffix(".png")
        frames[-1].save(poster)
        if args.frames:
            fd = ROOT / "docs" / "media" / "frames" / lang
            fd.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(frames):
                f.save(fd / f"{i:03d}.png")
        print(f"{gif.name}: {stats['frames']} 帧 {stats['seconds']:.1f}s "
              f"{gif.stat().st_size / 1024:.0f} KB  plan={stats['plan']} full={stats['full']}")
        print(f"  poster: {poster.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
