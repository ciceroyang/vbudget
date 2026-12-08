"""评测集构建：从真实截图里自动抽取「可机械比对」的问答候选。

思路：
    不做自由问答，只做**可验证的事实抽取**。每条候选必须满足：
      1. 答案来自 OCR 文本且置信度够（>= 0.72，小号灰字本来就不高）
      2. 答案在整张图里**唯一出现**（去空格后比对，避免歧义）
      3. 答案形态可机械匹配（UUID/端口/速度/token/日期/时间/年份/URL）

gold 不需要人工打，也不需要模型当裁判。缺点覆盖面窄，但对「读得准不准」
这个命题，窄而准比宽而糊有用。

产物：eval/items.jsonl，按图划分 dev/test（防止同图泄漏）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vbudget.ocr import OcrEngine, OcrLine  # noqa: E402

MIN_SCORE = 0.72
MAX_PER_IMAGE = 5


@dataclass
class Extractor:
    name: str
    pattern: str
    question: str
    group: int = 1


EXTRACTORS = [
    # 顺序即优先级：越能唯一定位、越难猜的排前面
    Extractor("uuid", r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                      r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})",
              "图中聊天会话的 UUID 是多少？"),
    Extractor("port", r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d+)",
              "图中显示的本地服务地址是什么？"),
    Extractor("speed", r"(\d+(?:\.\d+)?)\s*tokens?/s",
              "图中显示的生成速度是多少 tokens/s？"),
    Extractor("tokens", r"(\d[\d,]*)\s*tokens\b(?!\s*/s)",
              "图中这次请求用了多少 token？"),
    Extractor("date", r"(\d{4}[/-]\d{1,2}[/-]\d{1,2})", "图中显示的日期是哪天？"),
    Extractor("time", r"\b([01]?\d|2[0-3]):([0-5]\d)\b",
              "图中显示的时间是几点几分？"),
    Extractor("year", r"(\d{4})\s*年", "画面里提到的年份是哪一年？"),
    Extractor("url", r"(https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+)",
              "图中的网址是什么？"),
]


def norm(s: str) -> str:
    """OCR 经常吃掉空格，比对前一律抹掉空白与全角逗号。"""
    return re.sub(r"\s+", "", s).replace("，", ",")


def candidates_for(img_path: Path, lines: list[OcrLine]) -> list[dict]:
    joined = norm(" ".join(l.text for l in lines))
    found: list[dict] = []
    used: set[str] = set()

    for ex in EXTRACTORS:
        if len(found) >= MAX_PER_IMAGE:
            break
        for m in re.finditer(ex.pattern, joined):
            if ex.name == "time":
                ans = f"{m.group(1)}:{m.group(2)}"
            else:
                ans = m.group(ex.group).strip()
            key = norm(ans)
            if len(key) < 2 or key in used:
                continue
            # 唯一性：整图里只能出现一次
            if joined.count(key) != 1:
                continue
            host = [l for l in lines if key in norm(l.text)]
            if not host:
                continue
            host.sort(key=lambda l: -l.score)
            h = host[0]
            if h.score < MIN_SCORE:
                continue
            used.add(key)
            found.append({
                "answer": ans,
                "answer_type": ex.name,
                "query": ex.question.strip(),
                "line": h.text,
                "score": round(h.score, 3),
                "bbox": [round(h.x0), round(h.y0), round(h.x1), round(h.y1)],
                "image": str(img_path).replace("\\", "/"),
            })
            break   # 同一类型只取一个，避免同类重复
    return found[:MAX_PER_IMAGE]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="eval/raw")
    ap.add_argument("--out", default="eval/items.jsonl")
    ap.add_argument("--min-side", type=int, default=350, help="过小的图跳过")
    ap.add_argument("--test-frac", type=float, default=0.3)
    args = ap.parse_args()

    exts = {".png", ".jpg", ".jpeg", ".webp"}
    images = [p for p in sorted(Path(args.raw).iterdir()) if p.suffix.lower() in exts]
    engine = OcrEngine()

    items: list[dict] = []
    skipped: list[tuple[str, str]] = []
    for p in images:
        try:
            img = Image.open(p)
        except Exception as exc:  # noqa: BLE001
            skipped.append((p.name, f"open failed {exc}"))
            continue
        if min(img.size) < args.min_side:
            skipped.append((p.name, f"too small {img.width}x{img.height}"))
            continue
        lines = engine.read(img)
        cands = candidates_for(p, lines)
        if not cands:
            skipped.append((p.name, f"no candidate ({len(lines)} lines)"))
            continue
        items.extend(cands)
        print(f"{p.name:<50} {img.width}x{img.height}  {len(lines):>3}行 -> "
              f"{[c['answer_type'] for c in cands]}")

    names = sorted({i["image"] for i in items})
    cut = max(1, int(len(names) * (1 - args.test_frac)))
    test_imgs = set(names[cut:])
    for it in items:
        h = hashlib.blake2b(it["image"].encode(), digest_size=4).hexdigest()[:6]
        it["id"] = f"{Path(it['image']).stem[:16]}-{h}-{it['answer_type']}"
        it["split"] = "test" if it["image"] in test_imgs else "dev"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False) + "\n")

    dev = sum(1 for i in items if i["split"] == "dev")
    print(f"\n共 {len(items)} 题（dev {dev} / test {len(items) - dev}），"
          f"{len(names)} 张图 -> {out}")
    if skipped:
        print("\n跳过：")
        for name, why in skipped:
            print(f"  {name:<50} {why}")


if __name__ == "__main__":
    main()
