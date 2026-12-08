# 变更记录

本项目的版本号只有一处来源：`pyproject.toml`。`vbudget.__version__` 从包元数据读取，
CLI 的 `--version`、HTTP 服务的 `/health.version` 与 `Server` 头都走同一个值，
不允许各处各写一份（0.2.0 里服务头还写着 `vbudget/0.1.0`，这一版统一了）。

## 0.3.0 — 2026-12-09

第一个可以拿给别人装的版本。相对 0.2 的变化：

**对外文档**

- README 拆成中英两份（`README.md` 英文为主，`README.zh-CN.md` 中文），顶部互相链接。
  两份结构一致：标题 → 主流程动图 → 一句话问题 → 六条能力 → 实测数据 → 用法。
- 顶部那段 10 秒主流程动图 **中英各一版**（`docs/media/hero.gif` / `hero.zh-CN.gif`），
  对照图也各一版（`compare.png` / `compare.zh-CN.png`）。
- 动图与对照图由 `scripts/make_hero_gif.py` / `scripts/make_figure.py` 生成，
  画面里的 token 数、裁剪框、像素尺寸全部来自真实管线，换图重跑即可复现。
- 渲染统一走 `scripts/media_kit.py`：2× 超采样后再缩放（中文笔画不再发虚）、跨平台字体查找、
  单一强调色的中性调色板（编号 kicker + 顶部进度条）、版面整体更换时用淡出淡入而不是交叉淡化。

**对外行为**

- CLI 增加 `--version`；HTTP 服务 `/health` 增加 `version` 字段；
- `Server` 头从写死的 `vbudget/0.1.0` 改为读包版本 —— 之前它和实际版本是两回事。
- 新增 `dist/` 发布产物：`scripts/build_release.py` 在不装 setuptools 的前提下
  打出 wheel 与 sdist，并把 wheel 解开、从里面 import 一遍做自验。

**仓库卫生**

- 删掉 29 个误提交的 `vbudget-ask-*` 运行目录（每次 `ask` 的临时渲染），并加进 `.gitignore`。
- `bench/out/`（766 个文件、78 MB 的跑批渲染结果）不再入库：它由 `bench/run_bench.py` 重跑得到。
  仓库从 126 MB 降到 48.6 MB，`bench/corpus/` 的语料与真值清单仍在。
- 文档引用的对照图从被忽略的 `sample/` 移到入库的 `docs/media/`。

**不变**

- 依赖、公开 API、CLI 参数与服务端点与 0.2 一致；67 项测试与 `ruff` 全绿。
- `plan()` 仍是纯本地调用，不发请求；服务端仍无第三方依赖。

## 0.2.0

- 按图大小自适应：≤ 5.5 MP 走均匀降采样，超过才走 OCR 定位 + 裁剪。
- 超长图加横带锚点，避免长图在预算里只剩一小段。
- 客户端 / 服务端测试补齐，`ruff` 接入。

## 0.1.0

- 第一条链路：OCR 定位 → 行/段/带候选 → BM25 + 精确串打分 → 预算分配 → 缩略图 + k 个裁剪。
- token 估算复刻 `smart_resize`，用 15 个实测点标定。
