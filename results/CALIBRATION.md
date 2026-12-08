# 引擎视觉标定（Qwenox / Qwen3.8-Flash-Next, gfx1151）

这些数字全部来自本机真实请求（`prompt_tokens` 差值反推），不是查文档得来的。
换模型或改配置后必须重跑 `scripts/verify_estimator.py`。

## 一句话

**32 像素一个视觉 token，边长对齐到 32 的倍数；小于 256² 会被放大，大于 1920² 会被等比缩小。**

## 实测结果

| 输入尺寸 | 视觉 token | 说明 |
|---|---|---|
| 32×32 ~ 256×256 | 66 | 触底：统一放大到 256² |
| 320×320 | 102 | 正常 |
| 448×448 | 198 | 正常 |
| 1024×1024 | 1026 | 正常 |
| 1280×720 | 882 | 边对齐到 1280×704 |
| 1920×1080 | 2042 | 边对齐到 1920×1088 |
| 2560×1440 | 3602 | 刚好在 max_pixels 内 |
| 3000×3000 | 3602 | **被压到 1920×1920** |
| 4000×3000 | 3521 | **被压到 2208×1632** |

`35 个点全部精确命中，误差 0`（见 `scripts/verify_estimator.py`）。

## 公式

```
h_bar = max(32, round(h/32)*32)
w_bar = max(32, round(w/32)*32)

if h_bar*w_bar > max_pixels:          # 3686400 = 1920²
    beta  = sqrt(h*w / max_pixels)
    h_bar = floor(h/beta/32)*32
    w_bar = floor(w/beta/32)*32
elif h_bar*w_bar < min_pixels:        # 65536 = 256²
    beta  = sqrt(min_pixels/(h*w))
    h_bar = ceil(h*beta/32)*32
    w_bar = ceil(w*beta/32)*32

tokens = (h_bar/32) * (w_bar/32) + 2   # +2 是起止标记
```

## 三个直接影响方案的推论

1. **「整图」不是无损的。** 4000×3000 的截图送进去，实际只看到 2208×1632
   （线性保留 55%）。18px 的单号被压成 9.9px —— 这不是"慢"，是**看不清**。
   所以 B0 基线不是精度上界，只是「引擎默认行为」的基线。

2. **token 预算是可以精确规划的。** 有了公式，才能在"发哪些区域"上做优化，
   否则 B1/B3 的对比没有共同基准。

3. **小图有底噪。** 128×128 和 256×256 都吃 66 token。所以裁剪块不能切太小，
   低于 256² 反而浪费预算且不增细节。

## 其他端点能力（同一台机器实测）

| 能力 | 结论 |
|---|---|
| 多图输入 | 支持，每图独立计费 token（1/2/3 图分别 274/532/790） |
| 流式 | 支持；**默认不回 usage**，需 `stream_options:{"include_usage":true}` |
| 思考开关 | `"enable_thinking": false` 顶层参数有效；`chat_template_kwargs` 形式无效 |
| 模型名 | `qwen3.8-flash-next`，`/v1/models` 可查 |

## 复现

```powershell
cd vbudget
..\vbudget\.venv\Scripts\python.exe scripts\verify_estimator.py
```

若换到 llama.cpp + Qwen3-VL，`px_per_token` 与 min/max_pixels 大概率不同，
用 `scripts/verify_tokens.py` 重新扫一遍，把结果写进 `vbudget/tokens.py` 的预设。
