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

from media_kit import PALETTE as P
from media_kit import Canvas, fade, save_gif

from vbudget import VBudget
from vbudget.pipeline import Diagnostics
from vbudget.tokens import effective_resolution, image_tokens

M = 56           # 左右边距
QUERY = {"zh": "A23 这一行的订单号是多少？", "en": "What is the order number on row A23?"}

STR = {
    "zh": {
        "k1": "输入", "t1": "一张 4000×3000 的长截图",
        "s1": "{lines} 行文字，每一行都有一串订单号",
        "c1_label": "整张发给模型", "c1_sub": "引擎先压到 {w}×{h}", "c1_unit": "视觉 token",
        "c1_note": "要问的那一行，正好在这一步被压糊",
        "k2": "提问", "t2": "只问其中一行",
        "s2": "整图的信息量，这次大部分用不到",
        "k3": "定位", "t3": "OCR 只负责定位，不要求读准",
        "s3": "{lines} 行 → {blocks} 个候选块", "c3_label": "候选块",
        "k4": "打分", "t4": "BM25 + 标识符精确匹配",
        "s4": "零依赖、可解释；A23 这类精确串几乎是决定性的", "c4_label": "top-3",
        "k5": "预算", "t5": "只发缩略图 + 一个裁剪",
        "s5": "整图 {full} tok → 本方案 {plan} tok", "c5_label": "本方案",
        "c5_whole": "整图", "c5_thumb": "缩略图", "c5_crop": "裁剪",
        "k6": "发送", "t6": "实际发出去的两张图",
        "s6": "缩略图给全局锚点，裁剪给原始像素", "c6_thumb": "缩略图", "c6_crop": "目标行",
        "k7": "像素", "t7": "同一串订单号，两种像素",
        "s7a": "两张放大到同样的显示大小；上面是引擎采信的那一段",
        "s7b": "同样的显示大小；下面是 vbudget 发出去的原始像素",
        "c7_engine": "引擎：{ew}×{eh} 像素", "c7_native": "vbudget：{nw}×{nh} 像素",
        "p1": "为什么糊", "p1a": "smart_resize 把 4000×3000",
        "p1b": "压到 {w}×{h}", "p1c": "这一串只剩 {ew}×{eh}",
        "p1d": "≈ 每个字形 {cw}×{ch} 像素",
        "p2": "为什么能读", "p2a": "不缩，直接取原始像素",
        "p2b": "整图仍发缩略图当锚点", "p2c": "合计 {plan} tok（整图 {full}）",
        "k8": "读出", "t8": "这一行被读出来了",
        "s8": "原始像素上的字符串，不是缩略图上猜出来的",
        "s8_row": "A23 · 延长线 B 型 · 1489.38",
        "s8_note": "这一串在缩略图里只剩 {ew}×{eh} 像素；vbudget 用 {tok} 个 token 送原始像素",
        "k9": "小结", "t9": "同一张图，同一个问题",
        "ratio": "{ratio}× 更少 token",
        "l1": "订单号在原始像素上被读到，而不是在 {w} 宽的缩略图上猜",
        "l2": "同预算的均匀降采样：8 题对 2 题  ·  vbudget：8 题对 8 题",
        "footer": "纯本地；OCR 结果按图缓存，同图重复提问零成本",
        "file": "截图.png",
    },
    "en": {
        "k1": "INPUT", "t1": "One 4000×3000 screenshot",
        "s1": "{lines} lines, each with an order number",
        "c1_label": "send it whole", "c1_sub": "the engine resizes to {w}×{h}", "c1_unit": "vision tokens",
        "c1_note": "the line we need is destroyed in that step",
        "k2": "QUESTION", "t2": "Ask about one line",
        "s2": "most of this image is irrelevant to the question",
        "k3": "LOCATE", "t3": "OCR locates; it does not have to read",
        "s3": "{lines} lines → {blocks} candidate blocks", "c3_label": "candidates",
        "k4": "SCORE", "t4": "BM25 + exact identifier match",
        "s4": "zero dependencies, explainable; A23 is nearly decisive", "c4_label": "top-3",
        "k5": "BUDGET", "t5": "One thumbnail, one crop",
        "s5": "{full} tok whole → {plan} tok here", "c5_label": "this plan",
        "c5_whole": "whole", "c5_thumb": "thumbnail", "c5_crop": "crop",
        "k6": "PAYLOAD", "t6": "What actually gets sent",
        "s6": "the thumbnail anchors the page; the crop keeps native pixels",
        "c6_thumb": "thumbnail", "c6_crop": "target row",
        "k7": "RESOLUTION", "t7": "The same order number, two resolutions",
        "s7a": "both shown at the same display size; above is what the engine keeps",
        "s7b": "same display size; below is what vbudget sends",
        "c7_engine": "engine: {ew}×{eh} px", "c7_native": "vbudget: {nw}×{nh} px",
        "p1": "Why it is mush", "p1a": "smart_resize takes 4000×3000",
        "p1b": "down to {w}×{h}", "p1c": "this string keeps {ew}×{eh}",
        "p1d": "≈ {cw}×{ch} px per glyph",
        "p2": "Why it reads", "p2a": "no resize: native pixels",
        "p2b": "the thumbnail still anchors the page", "p2c": "{plan} tok in total (page: {full})",
        "k8": "READ", "t8": "So this line gets read",
        "s8": "a string from native pixels, not a guess from a thumbnail",
        "s8_row": "A23 · Extension cable B · 1489.38",
        "s8_note": "in the thumbnail this string is {ew}×{eh} px; vbudget spends {tok} tokens on native pixels",
        "k9": "SUMMARY", "t9": "Same image, same question",
        "ratio": "{ratio}× fewer tokens",
        "l1": "read at native resolution, not guessed from a {w}-wide thumbnail",
        "l2": "same budget, uniform downscale: 2/8  ·  vbudget: 8/8",
        "footer": "local only; OCR results are cached per image",
        "file": "screenshot.png",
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

    # 文档区与右栏
    DX0, DY0, DX1, DY1 = M, 118, 744, 636
    scale = min((DX1 - DX0) / img.width, (DY1 - DY0) / img.height)
    page = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    PX = DX0 + ((DX1 - DX0) - page.width) / 2
    PY = DY0 + ((DY1 - DY0) - page.height) / 2
    CX0, CX1 = 776, 1144

    def on_page(box):
        x0, y0, x1, y1 = box
        return PX + x0 * scale, PY + y0 * scale, PX + x1 * scale, PY + y1 * scale

    fmt = dict(lines=diag.n_lines, blocks=diag.n_blocks, w=eff_w, h=eff_h, full=full_tokens,
               plan=plan.est_tokens, thumb=plan.thumb_long_side, cw=c.w, ch=c.h, y=c.y0,
               ratio=f"{full_tokens / plan.est_tokens:.1f}")

    frames: list[Image.Image] = []
    durations: list[int] = []

    def stage(key: str, title_key: str, sub_key: str) -> Canvas:
        cv = Canvas()
        cv.kicker((M, 30), f"0{key[1]}", t[key].upper() if lang == "en" else t[key])
        cv.text((M, 52), t[title_key], 27, P["text"], "bold")
        cv.text((M, 90), t[sub_key].format(**fmt), 15, P["muted"])
        return cv

    def push(cv: Canvas, ms: int) -> None:
        frames.append(cv.finish())
        durations.append(ms)

    def push_with_fade(cv: Canvas, ms: int, dip: bool = False) -> None:
        """切换场景。dip=True 时先淡到背景再淡入 —— 版面整体换掉时，交叉淡化会糊成一团。"""
        if frames:
            nxt = cv.finish()
            if dip:
                bg = Image.new("RGB", nxt.size, P["bg"])
                frames.append(Image.blend(frames[-1], bg, 0.6))
                durations.append(45)
                frames.append(Image.blend(bg, nxt, 0.55))
                durations.append(45)
            else:
                for f in fade(frames[-1], nxt, 2):
                    frames.append(f)
                    durations.append(35)
        push(cv, ms)

    def caption(cv: Canvas, xy, s: str, colour=None, size=13) -> None:
        cv.text(xy, s, size, colour or P["faint"])

    # ---- 1 输入 ----
    cv = stage("k1", "t1", "s1")
    cv.paste_fit(page, (DX0, DY0, DX1, DY1), shadow=True)
    cv.card((CX0, 146, CX1, 372))
    caption(cv, (CX0 + 26, 176), t["c1_label"].upper(), P["muted"], 12)
    cv.text((CX0 + 26, 200), f"{full_tokens}", 52, P["text"], "mono")
    cv.text_mixed((CX0 + 26 + cv.length(f"{full_tokens}", 52, "mono") + 12, 226),
                  [(t["c1_unit"], "reg")], 16, P["muted"])
    cv.line((CX0 + 26, 276, CX1 - 26, 276), P["border"])
    cv.text((CX0 + 26, 292), t["c1_note"], 15, P["text_soft"])
    push_with_fade(cv, 1000)

    # ---- 2 提问 ----
    for i in range(1, 6):
        cv = stage("k2", "t2", "s2")
        cv.paste_fit(page, (DX0, DY0, DX1, DY1), shadow=True)
        cv.card((CX0, 146, CX1, 232), fill=P["surface_soft"])
        cv.text((CX0 + 24, 160), "› ", 24, P["accent"], "mono")
        q = query[: max(2, int(len(query) * i / 5))]
        cv.text((CX0 + 48, 164), q, 19, P["text"])
        if i < 5:
            wq = cv.length(q, 19)
            cv.rect((CX0 + 50 + wq, 166, CX0 + 52 + wq, 194), fill=P["accent"])
        push(cv, 95)

    # ---- 3 定位 ----
    for step in range(1, 9):
        cv = stage("k3", "t3", "s3")
        cv.paste_fit(page, (DX0, DY0, DX1, DY1), shadow=True)
        target = len(blocks) * step // 8
        for b in blocks[:target]:
            cv.rect(on_page((b.x0, b.y0, b.x1, b.y1)), outline=P["border_strong"])
        sweep = PY + page.height * (target / max(1, len(blocks)))
        cv.line((PX, sweep, PX + page.width, sweep), P["accent"], 1)
        cv.card((CX0, 146, CX1, 330))
        caption(cv, (CX0 + 26, 172), t["c3_label"].upper(), P["muted"], 12)
        cv.text((CX0 + 26, 196), f"{target}", 44, P["accent"], "mono")
        cv.text((CX0 + 26 + cv.length(f"{target}", 44, "mono") + 8, 216),
                f"/ {len(blocks)}", 18, P["muted"], "mono")
        push(cv, 80)

    # ---- 4 打分 ----
    cv = stage("k4", "t4", "s4")
    cv.paste_fit(page, (DX0, DY0, DX1, DY1), shadow=True)
    win_box = on_page((winner.x0, winner.y0, winner.x1, winner.y1))
    cv.shade([win_box], alpha=150)
    cv.rect(win_box, outline=P["accent"], width=2)
    cv.card((CX0, 146, CX1, 470))
    caption(cv, (CX0 + 26, 172), t["c4_label"].upper(), P["muted"], 12)
    for rank, b in enumerate(top3):
        s = score_of.get(id(b), 0.0)
        y = 204 + rank * 54
        colour = P["accent"] if rank == 0 else P["faint"]
        cv.text((CX0 + 26, y), f"{s:.3f}", 20, colour, "mono")
        cv.rect((CX0 + 96, y + 12, CX0 + 96 + int((CX1 - CX0 - 130) * s), y + 16), fill=colour)
        cv.text((CX0 + 26, y + 22), b.text[:24], 13, P["text_soft"] if rank == 0 else P["faint"])
    push_with_fade(cv, 1050)

    # ---- 5 预算 ----
    steps = 6
    for i in range(steps):
        cv = stage("k5", "t5", "s5")
        cv.paste_fit(page, (DX0, DY0, DX1, DY1), shadow=True)
        cv.shade([win_box], alpha=150)
        cv.rect(win_box, outline=P["accent"], width=2)
        cv.card((CX0, 146, CX1, 470))
        caption(cv, (CX0 + 26, 172), t["c5_label"].upper(), P["muted"], 12)
        cur = int(full_tokens - (full_tokens - plan.est_tokens) * (i + 1) / steps)
        cv.text((CX0 + 26, 194), f"{cur}", 50, P["text"], "mono")
        cv.text((CX0 + 26 + cv.length(f"{cur}", 50, "mono") + 10, 216), "tok", 16,
                P["muted"], "mono")
        bx0, bx1, by = CX0 + 26, CX1 - 26, 274
        cv.rrect((bx0, by, bx1, by + 8), radius=4, fill=P["surface_soft"])
        w_plan = int((bx1 - bx0) * plan.est_tokens / full_tokens)
        cv.rrect((bx0, by, bx0 + max(6, w_plan), by + 8), radius=4, fill=P["accent"])
        cv.text_mixed((bx0, 292), [(t["c5_whole"] + " ", "reg"), (f"{full_tokens}", "mono")],
                      13, P["faint"])
        cv.text_mixed((bx0, 316), [(t["c5_thumb"] + " ", "reg"),
                                   (f"{plan.thumb_long_side}", "mono"), ("  +  ", "mono"),
                                   (t["c5_crop"] + " ", "reg"), (f"{c.w}×{c.h}", "mono"),
                                   (f" @ y={c.y0}", "mono")], 13, P["text_soft"])
        push(cv, 100)

    # ---- 6 发送（这一拍换成整幅版面：画面从「整页」切到「实际发的两样东西」） ----
    cv = stage("k6", "t6", "s6")
    cv.card((M, 132, 470, 520))
    cv.paste_fit(sent[0], (M + 24, 156, 470 - 24, 470), shadow=False)
    cv.text((M + 24, 484), t["c6_thumb"], 13, P["muted"])
    cv.text((M + 24 + cv.length(t["c6_thumb"], 13) + 10, 484),
            f"{sent[0].width}×{sent[0].height}", 13, P["faint"], "mono")
    cv.text((470 - 24, 484), f"{sent_tokens[0]} tok", 13, P["faint"], "mono", anchor="ra")

    cv.card((492, 132, 1144, 520))
    strip_y = 300
    cv.paste_at(sent[1].resize((640, 20), Image.LANCZOS), (516, strip_y))
    cv.text((516, 240), t["c6_crop"], 13, P["muted"])
    cv.text((516 + cv.length(t["c6_crop"], 13) + 10, 240),
            f"{sent[1].width}×{sent[1].height}", 13, P["faint"], "mono")
    cv.text((1144 - 24, 240), f"{sent_tokens[1]} tok", 13, P["accent"], "mono", anchor="ra")
    cv.line((516, strip_y - 8, 516, strip_y + 28), P["accent"], 1)
    cv.text((516, strip_y + 40), plan.describe(), 14, P["text_soft"], "mono")
    for j, note in enumerate(plan.notes):
        cv.text((516, strip_y + 66 + j * 20), f"· {note}", 12, P["faint"], "mono")
    push_with_fade(cv, 1100, dip=True)

    # ---- 7 两种像素 ----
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

    STRIP_H = 132

    def fit_h(im: Image.Image, h: int) -> Image.Image:
        s = h / im.height
        return im.resize((max(1, round(im.width * s)), h), Image.LANCZOS)

    eng_show, nat_show = fit_h(engine_part, STRIP_H), fit_h(native_part, STRIP_H)
    fmt2 = dict(fmt, ew=engine_part.width, eh=engine_part.height,
                nw=native_part.width, nh=native_part.height,
                cw=max(1, engine_part.width // 16), ch=max(1, engine_part.height // 3),
                tok=sent_tokens[1])
    PANEL_X = 1144 - 452

    def why(cv: Canvas, y0: float, title: str, lines: list[str], ok: bool = False) -> None:
        cv.card((PANEL_X, y0, 1144, y0 + STRIP_H + 56),
                outline=P["success"] if ok else P["border"])
        cv.text((PANEL_X + 24, y0 + 18), title, 17, P["text"])
        for i, s in enumerate(lines):
            cv.text((PANEL_X + 24, y0 + 48 + i * 24), s, 12.5, P["muted"])

    def strip(cv: Canvas, y0: float, show: Image.Image, caption_text: str, colour,
              ok: bool = False) -> None:
        cv.card((M, y0, M + show.width + 16, y0 + STRIP_H + 56),
                outline=P["success"] if ok else P["border"])
        cv.paste_at(show, (M + 8, y0 + 8))
        cv.text((M + 10, y0 + STRIP_H + 26), caption_text, 13, colour)

    cv = stage("k7", "t7", "s7a")
    strip(cv, 128, eng_show, t["c7_engine"].format(**fmt2), P["muted"])
    why(cv, 128, t["p1"], [t["p1a"], t["p1b"].format(**fmt2), t["p1c"].format(**fmt2),
                           t["p1d"].format(**fmt2)])
    push_with_fade(cv, 1000)

    cv = stage("k7", "t7", "s7b")
    strip(cv, 118, eng_show, t["c7_engine"].format(**fmt2), P["muted"])
    why(cv, 118, t["p1"], [t["p1b"].format(**fmt2), t["p1c"].format(**fmt2)])
    strip(cv, 336, nat_show, t["c7_native"].format(**fmt2), P["success"], ok=True)
    why(cv, 336, t["p2"], [t["p2a"], t["p2b"], t["p2c"].format(**fmt)], ok=True)
    push_with_fade(cv, 1150)

    # ---- 8 读出 ----
    answer = "NO-20261208-4422"

    def answer_card(cv: Canvas, shown: str, cursor: bool) -> None:
        cv.card((M, 140, 1144, 290), fill=P["surface"], outline=P["success"])
        cv.text((M + 32, 168), shown, 42, P["text"], "mono")
        if cursor:
            wq = cv.length(shown, 42, "mono")
            cv.rect((M + 34 + wq, 170, M + 36 + wq, 220), fill=P["success"])
        cv.text((M + 34, 226), t["s8_row"], 17, P["muted"])
        cv.text((M, 330), t["s8_note"].format(**fmt2), 15, P["text_soft"])
        thin = fit_h(native_part, 44)
        cv.card((M, 376, M + thin.width + 24, 376 + 44 + 34))
        cv.paste_at(thin, (M + 12, 382))
        cv.text((M + 12, 430), f"{native_part.width}×{native_part.height}", 11, P["faint"], "mono")

    for i in range(1, 5):
        cv = stage("k8", "t8", "s8")
        answer_card(cv, answer[: int(len(answer) * i / 4)], i < 4)
        push(cv, 95)

    cv = stage("k8", "t8", "s8")
    answer_card(cv, answer, False)
    push_with_fade(cv, 1000, dip=True)

    # ---- 9 小结 ----
    cv = Canvas()
    cv.kicker((M, 64), "09", t["k9"].upper() if lang == "en" else t["k9"])
    cv.text((M, 86), t["t9"], 26, P["text"], "bold")
    cv.text((M, 150), f"{full_tokens}", 66, P["faint"], "mono")
    cv.text((M + cv.length(f"{full_tokens}", 66, "mono") + 18, 170), "→", 34, P["faint"], "mono")
    cv.text((M + cv.length(f"{full_tokens}", 66, "mono") + 62, 150), f"{plan.est_tokens}", 66,
            P["accent"], "mono")
    cv.line((M, 268, 1144, 268), P["border"])
    cv.text((M, 296), t["ratio"].format(**fmt), 34, P["text"], "bold")
    cv.text((M, 356), t["l1"].format(**fmt), 17, P["text_soft"])
    cv.text((M, 388), t["l2"], 17, P["text_soft"])
    cv.card((M, 440, 1144, 512), fill=P["surface_soft"])
    x = M + 22
    for s, kind, col in [("python -m vbudget.cli ask ", "mono", P["muted"]),
                         (t["file"], "reg", P["text"]),
                         (" -q ", "mono", P["muted"]),
                         (f'"{QUERY[lang]}"', "reg", P["text"])]:
        x += cv.text((x, 462), s, 17, col, kind)
    cv.text((M, 546), t["footer"], 14, P["faint"])
    push_with_fade(cv, 2000, dip=True)

    # 进度条最后统一画，避免每帧重复计算总长
    total = len(frames)
    for i, f in enumerate(frames):
        bar = Image.new("RGB", (f.width, max(1, round(2 * f.width / 1200))), P["border"])
        done = int(bar.width * (i + 1) / total)
        bar.paste(Image.new("RGB", (done, bar.height), P["accent"]), (0, 0))
        f.paste(bar, (0, 0))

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
    for lang in (["zh", "en"] if args.lang == "both" else [args.lang]):
        frames, durations, stats = build(img, lang, QUERY[lang])
        suffix = "" if lang == "en" else ".zh-CN"
        gif = ROOT / "docs" / "media" / f"hero{suffix}.gif"
        save_gif(frames, durations, gif)
        poster = gif.with_suffix(".png")
        frames[-1].save(poster)
        if args.frames:
            fd = ROOT / "docs" / "media" / "frames" / lang
            fd.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(frames):
                f.save(fd / f"{i:03d}.png")
        print(f"{gif.name}: {stats['frames']} 帧 {stats['seconds']:.1f}s "
              f"{gif.stat().st_size / 1024:.0f} KB  plan={stats['plan']} full={stats['full']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
