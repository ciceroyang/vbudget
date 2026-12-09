# 发布文案（v0.3.0）

这一版要讲的事情只有一个，所有平台都围绕它换皮：

> **你的 VLM 没在读你的截图，它在读那张图的 2208×1632 缩略版。**

所有数字都能在仓库里跑出来（`results/` 与 `bench/`），发布前请用「数据一致表」核对一遍。

---

## 0. 发布前必须就绪的三件事

| # | 事项 | 现状 |
|---|---|---|
| 1 | PyPI 上 `pip install vbudget` 可用 | **未完成**——需要在 PyPI 配 pending publisher（见 `docs/RELEASING.md`），否则文案里只能给 git 安装方式 |
| 2 | 仓库 README 顶部动图能正常播放 | 已完成（`docs/media/hero.gif`，中英各一版） |
| 3 | 仓库 topics / description / LICENSE | 已完成（12 个 topics、MIT、英文描述带数字） |

**PyPI 没发出去之前**，安装那行统一写成：

```bash
pip install "vbudget[ocr] @ git+https://github.com/ciceroyang/vbudget"
```

发出去了就换成 `pip install "vbudget[ocr]"`。

---

## 1. 素材清单（发布时要用到的链接）

| 用途 | 链接 |
|---|---|
| 仓库 | https://github.com/ciceroyang/vbudget |
| 主流程动图（英文版） | https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/hero.gif |
| 主流程动图（中文版） | https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/hero.zh-CN.gif |
| 对照图（英文） | https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/compare.png |
| 受控基准结论 | https://github.com/ciceroyang/vbudget/blob/main/results/BENCH-CONTROLLED.md |
| 真实截图评测 | https://github.com/ciceroyang/vbudget/blob/main/results/REAL-EVAL.md |

---

## 2. Show HN

> 规则先说清楚：**不要在群里求投票**。HN 对投票圈有检测，被抓到直接下首屏，比不上首页还糟。
> 能做的只有三件：选对时间、写对标题、发完守在评论区。

### 标题（三选一，都 ≤ 80 字符）

1. `Show HN: vbudget – send one crop, not the whole screenshot, to a vision model`
2. `Show HN: vbudget – fewer vision tokens, better numbers on long screenshots`
3. `Show HN: vbudget – a query-aware image budget for vision models`

推荐 **1**：有具体动作（one crop / whole screenshot）、有对象（vision model），没有形容词。

### 正文

```
A 4000×3000 screenshot costs 3521 vision tokens as a whole — and most engines first
resize it to fit 1920², so the model actually sees 2208×1632. The order number you
asked about is 28px tall in the original and about 15px after that resize. It gets
misread.

vbudget decides what to send instead: OCR the page, locate the rows that match the
question, and send exactly two images — a 512px thumbnail as a global anchor, plus
that row at native resolution. 648 tokens instead of 3521 on the screenshot above
(that question dropped its second crop; the median plan across the 8 questions below is ~1100).

The result that made me keep working on it is the control, not the token count.
On that same kind of screenshot, 8 questions, same budget (~1100 tokens each):

  uniform downscale, 1104 tok : 2 of 8 questions correct
  vbudget, 1094 tok           : 8 of 8

Any scheme beats "send everything" on tokens. Only the same-budget comparison says
whether looking where the question points actually helps.

On 96 questions over 32 generated pages (ground truth by construction): whole image
47/72, uniform downscale 16/72, query-relevant crop 72/72, median 373 tokens.
On real screenshots the win shrinks (12/12 vs 8/12 vs 10/12), and below ~5.5 MP the
three tie — which is why the policy degrades to plain downscale there. That tie is
in the README too.

What it does not do:
- photos without text: no OCR, routing degrades
- questions that need the whole page (summarise, compare, find anomalies)
- one target only; the second candidate is gated by a score ratio

Local and dependency-light: PIL + an optional RapidOCR extra, no model calls in the
planning path. `vbudget demo shot.png -q "..."` prints the plan and writes a
side-by-side picture without touching a model.

Repo: https://github.com/ciceroyang/vbudget
```

### 首条评论（自己发，补技术细节，不放链接）

```
Author here. Two implementation details people usually ask about:

1. OCR only locates — it is never trusted to read. Recognition runs on a 2000px
   version, coordinates map back to the original, and the VLM reads the native crop.
   Results are cached by image content hash, so asking again is free.

2. The token formula is a reimplementation of the engine's smart-resize (32px per
   token, 1920² cap, +2 marker tokens), verified against 15 measured points with zero
   error. Swap engines and you re-calibrate it: there is a GENERIC preset and a
   verify_tokens.py that sweeps sizes.

Happy to answer anything about the benchmark setup — the generated corpus and the
scoring scripts are in the repo.
```

### 发布时间

HN 的首页由美国工作日早上的流量决定。**北京时间 23:00–次日 02:00**（PT 07:00–10:00）发，
周二/周三最好。避开周五下午和周末。

---

## 3. X / Twitter 串推（英文，8 条）

第 1 条挂动图，后面每条一个点。

```
1/ Your vision model is not reading your screenshot.

It is reading a 2208×1632 downscale of it. A 4000×3000 page gets resized to fit
1920² before it is ever encoded — the small text is already gone.

[attach hero.gif]

2/ Measured on one 4000×3000 order screenshot:
whole image → 3521 vision tokens, and the order number is ~15px tall after the resize.

3/ vbudget sends two images instead: a 512px thumbnail as a global anchor, plus the
row you asked about at native resolution.

3521 → 648 tokens. 5.4×.

4/ OCR locates the rows, BM25 + exact identifier matching picks the right one, a
budget decides how many crops fit.

OCR is never trusted to read — it only has to be right about *where*.

5/ The number that matters is not 5.4×. It is the control.

8 questions, same budget (~1100 tok each):
uniform downscale → 2/8 correct
vbudget → 8/8 correct

Beating "send everything" on tokens is easy. Beating "shrink everything" is the claim.

6/ On 96 questions over 32 generated pages: whole 47/72, uniform downscale 16/72,
query-relevant crop 72/72 (median 373 tok).

On real screenshots the gap narrows (12/12 / 8/12 / 10/12) — and below ~5.5 MP all
three tie, so the default there is plain downscale.

7/ Local first: PIL plus an optional RapidOCR extra, no model calls in planning.
`vbudget demo shot.png -q "..."` writes a side-by-side without invoking a model.

8/ MIT, Python 3.11+. Repo and benchmark scripts:
https://github.com/ciceroyang/vbudget
```

---

## 4. Reddit（r/LocalLLaMA）

标题：`Same token budget, 8/8 vs 2/8: cropping by query beats downscaling the whole screenshot`

正文用 Show HN 的前四段（去掉 "Show HN" 字样的表达），结尾加一句「all numbers reproducible, scripts in repo」。
r/MachineLearning 的规则更严（必须带 `[P]` 标签、且偏方法创新），不建议首发放那边。

---

## 5. V2EX（「分享创造」节点）

标题：`做了一个把长截图「按问题裁剪」再喂给视觉模型的工具，同样 token 预算下 8/8 vs 2/8`

```
背景：我在本地跑多模态模型，最常用的是「截一张很长的图，问其中一行」。一直以为整图丢进去最保险，
直到发现引擎会先把 4000×3000 压到 2208×1632——要问的那行订单号只剩十几像素高，模型开始读错，
而且它读错的语气特别自信。

做法：不改推理引擎，只在发图之前决定发什么。
1. OCR 只负责定位，不负责读准（最终由模型看原分辨率裁剪）
2. 行/段/横条三类候选，用 BM25 + 标识符精确匹配打分
3. 发两张图：一张 512 缩略图当全局锚点，加一块目标区域的原图裁剪

同一张 4000×3000 的截图：整图 3521 个视觉 token，这样发 648 个。

我特意加的对照组：不是跟「整图」比，而是跟「同样预算把整图缩小」比——
同预算下均匀降采样 8 题对 2 题，这个方案 8 题对 8 题。只跟整图比没有意义，谁都知道少发图更快。

顺带两个诚实的限制：照片（没有文字）会退化；问题需要看全貌（总结、比较）时裁剪天然吃亏，
所以小图（≤5.5MP）我直接降级成均匀降采样。

代码、基准语料和跑批脚本都在仓库里：

https://github.com/ciceroyang/vbudget

（安装：pip install "vbudget[ocr]"，目前也可以从 git 装。想听吐槽，尤其是真实场景里的失败案例。）
```

---

## 6. 即刻（短帖，配中文动图）

```
同一个 token 预算，两种发图方式：

均匀缩小整张截图 → 8 题对 2 题
先定位再只发目标行 → 8 题对 8 题

差别不在模型，在发给它的那张图还有多少像素。

（改自一个本地多模态的真实痛点：长截图里的单号、金额，整图进去必被压糊，而且它错得很自信。）

开源了，中英双语文档： github.com/ciceroyang/vbudget
```

---

## 7. 一条时间线

| 北京时间 | 动作 |
|---|---|
| D-1 白天 | PyPI 配好并发布；README 动图在手机和桌面都过一眼 |
| D-1 22:00 | 发 X 串推（先让英文圈有一点讨论） |
| **D 23:00** | **发 Show HN**，然后守在评论区 |
| D 23:00–01:00 | 回完每一个评论（前两小时决定能不能上首页） |
| D 次日 09:30 | 发 V2EX（工作日早上） |
| D 次日 12:30 | 发即刻 |
| D+2 | Reddit r/LocalLLaMA |
| D+3 | 把 HN/Reddit 上的问题整理成 FAQ 补进 README，并回帖更新 |
| D+7 | 写一篇「发布一周：被问到的 10 个问题」的短文，回链仓库 |

---

## 8. 常见质疑与回复模板

**「为什么不直接用原生动态分辨率（Qwen2.5-VL 的 dynamic resolution / InternVL 的 tiling）？」**
> 那些是引擎侧的分块，图片还是整张发进去，token 数随面积线性涨。vbudget 是在发之前就决定不发整张，
> 它和我们并不冲突：引擎分块决定了「一块多大」，我们决定「发哪几块」。

**「OCR 都要跑 3–6 秒，这不比省下的 token 更贵？」**
> 识别跑在 2000px 的图上，结果按图内容哈希缓存。同一张图问第二个问题是零成本，
> 而省下的是每次请求的 token 和首 token 延迟。真正的成本是「一张图只问一次」的场景，那种情况收益确实小。

**「和 OmniParser / MinerU 什么关系？」**
> 他们做的是「一张图 → 结构化内容」，输出给下游用。我们做的是「一个问题 → 发哪几块图」，
> 输出是图像本身。可以串起来：MinerU 抽文本，vbudget 决定 VLM 该看哪里。

**「离线 OCR 在你的机器上准，别人的机器上呢？」**
> 不需要它准。它只需要框对位置，内容由模型看原分辨率读。框架错了才会错——所以评分里
> 标识符精确匹配权重很高，且第二个候选有门控。

**「真实截图上收益没那么大吧？」**
> 对，README 里写的就是 12/12 → 10/12，且 ≤5.5MP 时三者打平。我们把它做成自适应正是因为这个。

---

## 9. 数据一致表（发布前核对）

| 数字 | 出处 | 用在 |
|---|---|---|
| 3521 / 648 / 5.4× | `vbudget demo fixtures/invoice_4000x3000.png -q ...` | 全部平台的主数字 |
| 2208×1632 | `tokens.effective_resolution(4000, 3000)` | Show HN、X |
| 8 题 8/8 vs 2/8（同预算 ≈1100 tok） | `results/` 合成订单截图实验（B1 1104 tok / B3 1094 tok） | HN、X、V2EX、即刻 |
| 96 题 47/72 · 16/72 · 72/72 | `results/BENCH-CONTROLLED.md` | HN、X |
| 12 题 12/12 · 8/12 · 10/12 | `results/REAL-EVAL.md` | HN、X（诚实限制） |
| ≤5.5 MP 三者打平 23/24 | `results/ADAPTIVE.md` | 所有「限制」段 |

发布前重跑一次 `vbudget demo` 确认 648 没变；改了参数就回来同步所有平台。
