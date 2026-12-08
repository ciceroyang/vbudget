# vbudget

![vbudget 主流程：一张 4000×3000 的长截图，只有缩略图和目标行的原始像素进入模型](docs/media/hero.zh-CN.gif)

*一张 4000×3000 的长截图：整图要 3521 个视觉 token，vbudget 只发 648 个 —— 要问的那一行仍是原始像素。*

[English](README.md) | **中文**

## 它解决什么

**把整张长截图送进本地多模态模型时，引擎会先把它压到 1920² 以内（4000×3000 实际只看到 2208×1632），
截图里的小字——单号、金额、时间——正好在这一步被压糊，模型开始读错；而整图的信息量对一次具体提问来说，
绝大部分是这次用不到的。**

vbudget 不改推理引擎，只在发图之前决定「发什么图」：

- **按查询选区** —— OCR 只负责定位（不要求读准），行/段/横条三类候选由 BM25 + 标识符精确匹配打分，`A23` 这类精确串几乎是决定性的
- **只发两张图** —— 一张缩略图当全局锚点，加一块目标区域的原分辨率裁剪；本仓库 fixture 上合计 **648 tok**（整图 3521）
- **按图大小自适应** —— ≤ 5.5 MP 直接均匀降采样，省掉 OCR 的 3–6 秒；超过才走定位裁剪，小图上没有副作用
- **对照实验说话** —— 同预算的均匀降采样 **8 题对 2 题**，vbudget **8 题对 8 题**（同一张图、同一批问题）
- **三种接法** —— Python 库 / `python -m vbudget.cli` / 本地 HTTP 服务（`/plan`、`/ask`），服务端零额外依赖
- **纯本地** —— 不联网、不传图；OCR 结果按图内容哈希缓存，同一张图重复提问不再付识别成本

## 实测结果

所有数字都能用本仓库的命令复现；方法与局限见 [bench/RESULTS.md](bench/RESULTS.md)、
[results/ADAPTIVE.md](results/ADAPTIVE.md)、[results/CLIFF.md](results/CLIFF.md)。

![同一 token 预算，模型实际看到的画面](docs/media/compare.zh-CN.png)

**受控基准（32 页 / 96 题，真值由构造保证）—— 悬崖区（>3.69 MP）：**

| 配置 | 正确 | 视觉 token(中位) | total p50 |
|---|---|---|---|
| 整图 | 47/72 | 3552 | 7.20s |
| 均匀降采样 | 16/72 | 1200 | 2.07s |
| **按查询裁剪** | **72/72** | **373** | **0.90s** |

安全区（≤3.69 MP）三者打平（23/24），说明自适应在不需要裁剪时确实退化成降采样。

**真实截图（QQ 导出，12 题）：**

| 配置 | 正确 | 视觉 token(中位) | TTFT p50 | total p50 |
|---|---|---|---|---|
| B0 整图 | **12/12** | 3480 | 1.13s | 6.11s |
| B1 均匀降采样 | 8/12 | 883 | 1.05s | 1.53s |
| B3 查询相关裁剪 | 10/12 | 886 | 1.05s | 1.44s |

同预算下 8/12 → 10/12，相对整图省 3.9× token、快 4.2×。

**合成订单截图（8 题，专考长数字串）：**

| 配置 | 正确 | 视觉 token | TTFT p50 | total p50 |
|---|---|---|---|---|
| B0 整图 | 8/8 | 3521 | 1.28s | 6.53s |
| B1 均匀降采样（同预算） | **2/8** | 1104 | 1.06s | 1.96s |
| **B3 查询相关裁剪** | **8/8** | **1094** | 1.07s | **1.68s** |

B1 的典型错误是把 `NO-20261208-4412` 读成 `NO.20261108.4431` —— 分辨率损失直接变成事实性错误。

> 这张表的意义不在数字大小，而在**对照**：只跟「整图」比，谁都知道省 token 会快；
> 只有跟「同预算的均匀降采样」比，才能说明「查询相关地看」真的有用。

真实截图那一轮还暴露了一个合成数据测不出的盲区：**位置指代**查询（「右下角任务栏显示的时间是几点」）
里没有任何查询词，BM25 完全无能为力；加上位置先验（`score.REGION_RULES`）后 7/12 → 10/12。
详见 [results/REAL-EVAL.md](results/REAL-EVAL.md)。

## 原理

```
query ──┐
        ├─ OCR 定位 ─ 分块 ─ BM25+精确串打分 ─ 预算分配 ─ 缩略图 + k 个裁剪 ─ VLM
image ──┘
```

```
像素 <= 5.5 MP -> 整图降采样（省 OCR，保上下文）
像素  > 5.5 MP -> OCR 定位 + 横带锚点 + 目标裁剪（避分辨率悬崖）
```

1. **OCR 只负责定位，不要求读准**（最终由 VLM 读原分辨率裁剪）。识别在缩到 2000px 的图上做，
   坐标映射回原图；结果按图内容哈希缓存，同图重复提问零成本。
2. **分块**产出三类候选：表格行（`row`）、段落（`para`）、整幅横条（`band`）。
3. **打分**用字符 n-gram BM25 + 标识符精确匹配（`A23`、单号这类命中几乎是决定性的），零依赖、可解释。
4. **预算分配**：缩略图必发（给全局锚点）；主候选必发；分数落差大就不要第二个；
   超预算先砍第二块，再压缩略图，最后才动裁剪。

## 安装

```powershell
pip install vbudget            # 核心：规划 / 渲染 / demo，不含 OCR
pip install "vbudget[ocr]"     # 需要 OCR 定位时才装（numpy + rapidocr）
```

> 没装 OCR 就调 `plan` / `demo` 时，会直接告诉你该装哪一条，而不是抛一个 numpy 的裸报错。

源码开发（本机 pip 镜像会挂，所以复用基础解释器的 Pillow）：

```powershell
python -m venv --system-site-packages .venv
.venv\Scripts\python.exe -m pip install -e ".[ocr]"
```

离线装打好的发布包（`dist/` 由 `scripts/build_release.py` 生成并自验）：

```powershell
.venv\Scripts\python.exe scripts/build_release.py --verify
python -m pip install --no-index --no-deps dist/vbudget-0.3.0-py3-none-any.whl
vbudget --version        # vbudget, version 0.3.0
```

> 本机 pip 镜像在拉 pillow 索引页时会挂住，所以用 `--system-site-packages` 复用基础解释器的 Pillow，
> OCR 依赖用 `--no-deps` 单独装。见 `results/CALIBRATION.md`。

### 一条命令看到差别

```powershell
vbudget demo 截图.png -q "A23 这一行的订单号是多少？"
```

不调用模型、不联网：它跑一遍规划，把「同样 token 预算下把整图缩小」和「vbudget 实际发出去的两张图」
并排画成一张 `vbudget-demo.png`，同时打印：

```
whole image : 3521 vision tokens
this plan   : 648tok = thumb512 + 3628x112@1610
saving      : 5.4x fewer tokens
```

### 适配哪些引擎

token 公式默认按 **Qwen3.8-Flash-Next（Qwenox）** 标定（32px/token、单图上限 1920²）。
换引擎时用 `vbudget.tokens.GENERIC` 顶上，或跑 `scripts/verify_tokens.py` 按实测点重新标定——
`scripts/verify_estimator.py` 会校验标定结果（15 个实测点应 0 误差）。

## 用法

### Python

```python
from PIL import Image
from vbudget import VBudget                      # vbudget/pipeline.py
from vbudget.client import ChatClient, EndpointConfig

img = Image.open("screenshot.png")
vb = VBudget()
plan = vb.plan("图中 A23 这一行的订单号是多少？", img)
print(plan.describe())          # 648tok = thumb512 + 3628x112@1610

with ChatClient(EndpointConfig(base="http://127.0.0.1:8731/v1")) as c:
    reply = vb.ask(c, img, "图中 A23 这一行的订单号是多少？")
    print(reply.content, reply.ttft, reply.prompt_tokens)
```

### 命令行

```powershell
# 只看计划（不调用模型，纯本地）
python -m vbudget.cli plan screenshot.png -q "A23 的订单号是多少"

# 端到端
python -m vbudget.cli ask screenshot.png -q "A23 的订单号是多少"
```

### HTTP 服务（零额外依赖）

```powershell
python -m vbudget.service --port 8752
```

```bash
curl -s http://127.0.0.1:8752/health
curl -s -X POST http://127.0.0.1:8752/ask \
  -H 'Content-Type: application/json' \
  -d '{"image":"C:/path/shot.png","query":"A23 的订单号是多少？"}'
```

`image` 支持本地路径、data URL、裸 base64。`/plan` 只返回规划结果不调模型。
返回体包含 `plan.crops`、`diag.top`（路由 top-3）、`usage`、`timing`，方便直接接进工具链做诊断。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/make_hero_gif.py` | 生成主流程动图与封面（中英两版，数据全部来自真实管线） |
| `scripts/make_figure.py` | 生成 B1/B3 对照图（中英两版） |
| `scripts/build_release.py` | 不依赖 setuptools 打出并自验 wheel / sdist |
| `scripts/verify_estimator.py` | 用 15 个实测点校验 token 公式（应 0 误差） |
| `scripts/verify_tokens.py` | 扫尺寸反推公式（换模型时用） |
| `scripts/probe_router.py` | 只看路由：OCR→分块→打分，画 top-3 框 |
| `scripts/probe_endpoint.py` | 换引擎前的端点体检：文本 / 图像 / usage 是否可信 |
| `scripts/probe_ocr.py` | OCR 冒烟 |
| `scripts/measure_demo.py` | 单题 B0/B1/B3 对照 + 可视化 |
| `scripts/bench.py` | 多题跑批，输出 `results/bench.md` / `bench.csv` |

## 目录

```
vbudget/
  tokens.py     token 估算（smart_resize 复刻）
  ocr.py        RapidOCR 封装（分块 + 缓存）
  regions.py    行/段/带 三类候选
  score.py      BM25 + 精确串 + 位置先验
  policy.py     尺寸决策 / 横带锚点 / 预算分配
  render.py     渲染与可视化
  client.py     OpenAI 兼容客户端（流式计时 + usage）
  pipeline.py   门面（VBudget）
  cli.py        命令行
  service.py    本地 HTTP 服务
tests/          67 项 pytest（估算/分块/打分/策略/渲染/客户端/服务）
fixtures/       合成测试图
docs/media/     README 用的动图与对照图（由 scripts/ 生成，中英各一套）
bench/          受控基准语料与跑批脚本
eval/           真实截图评测（raw/ 不入库，含个人信息）
results/        标定与评测结论
CHANGELOG.md    版本变更
```

## 开发

```powershell
python -m venv --system-site-packages .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,ocr]"
.venv\Scripts\python.exe -m pytest          # 67 passed
.venv\Scripts\python.exe -m ruff check vbudget tests eval scripts
```

测试覆盖：token 估算（15 个实测量逐个精确匹配）、行聚合、打分与位置先验、
策略决策与预算降级、渲染锚点、客户端（mock 端点：流式计时 / usage / 多图计数）、
HTTP 服务（/health、/plan、/ask、错误码）。

## 已知限制

- **自然照片没有 OCR 文本**，路由会退化。当前只覆盖截图/文档/表格类；
  照片走 `band` 兜底或降级为均匀降采样。
- **第二个候选的门控偏松**：分数饱和时会把表头一起选进来（多花 ~130 token）。
  等 dev 集齐了再调 `second_ratio`。
- **OCR 单张 4000×3000 约 3–6 秒**（2000px 缩放后 3 秒）。靠缓存摊薄；
  若要做成在线服务，需要预索引或改用更快的检测模型。
- **位置先验是规则表**（`score.REGION_RULES`），只覆盖「右下角/左上角」这类说法，不是通用空间推理。

## 下一步

1. 真实截图评测集扩到 50 图 × 4 题，替换合成集，出正式结论。
2. `second_ratio` 在 dev 上扫参。
3. 服务化：换成常驻进程 + 预索引，把 OCR 的 3–6 秒移出请求路径。
4. L2：在可改的运行时上做 token 级非均匀剪枝（本项目的区域分数可直接当先验）。

## 许可

MIT
