按查询裁剪的视觉 token 预算：**一张 4000×3000 的长截图，整图要 3521 个视觉 token，vbudget 只发 648 个 —— 要问的那一行仍是原始像素。**

![vbudget 主流程](https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/hero.zh-CN.gif)

## 安装

```powershell
pip install vbudget-0.3.0-py3-none-any.whl
vbudget --version        # vbudget, version 0.3.0
```

OCR 依赖（RapidOCR 那套）是可选 extras，装完库再按 README 的「安装」一节单独装。

## 这一版包含

**对外文档**

- README 中英两份（`README.md` / `README.zh-CN.md`），顶部各挂一段 10 秒主流程动图，
  结构一致：标题 → 动图 → 一句话问题 → 六条能力 → 实测数据 → 用法
- 动图与对照图中英各一套，由 `scripts/make_hero_gif.py` / `scripts/make_figure.py` 生成；
  画面里的 token 数、裁剪框、像素尺寸全部来自真实管线
- 渲染走 `scripts/media_kit.py`：2× 超采样、跨平台字体查找、单一强调色的中性调色板

**对外行为**

- CLI 增加 `--version`；HTTP 服务 `/health` 增加 `version` 字段
- `Server` 头从写死的 `vbudget/0.1.0` 改为读包版本
- 新增 `scripts/build_release.py`：不依赖 setuptools 打出 wheel 与 sdist，并解开 wheel 自验

**仓库卫生**

- 删除 29 个误提交的 `vbudget-ask-*` 运行目录
- `bench/out/`（766 个文件、78 MB 的跑批渲染结果）不再入库，仓库从 126 MB 降到 48.6 MB

## 实测

同预算的均匀降采样 **8 题对 2 题**，vbudget **8 题对 8 题**（同一张图、同一批问题）。
受控基准（32 页 / 96 题，悬崖区）：整图 47/72、均匀降采样 16/72、**按查询裁剪 72/72**，
中位 373 tok / 0.90s。方法与局限见仓库里的 `bench/RESULTS.md`。

## 校验

- `pytest` 67 passed、`ruff` All checks passed
- wheel 由 `build_release.py --verify` 解包后 import 校验：`cli: vbudget, version 0.3.0`、`plan 648`

**注意**：这个包只覆盖截图 / 文档 / 表格类图；自然照片没有 OCR 文本，路由会退化。已知限制写在 README 里。
