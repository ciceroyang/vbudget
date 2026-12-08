<!-- 生成物：由 scripts/build_pypi_readme.py 从 README.md 生成，不要手改。 -->
<!-- 仓库：https://github.com/ciceroyang/vbudget -->

# vbudget

![vbudget in one clip: a 4000×3000 screenshot, but only the thumbnail and the target row's native pixels reach the model](https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/hero.gif)

*A 4000×3000 screenshot costs 3521 vision tokens as a whole. vbudget sends 648 — and the line you asked about still arrives at native resolution.*

**English** | [中文](README.zh-CN.md)

## The problem

**Hand a long screenshot to a local multimodal model and the engine first shrinks it to fit 1920² (a 4000×3000 page becomes 2208×1632). The small type — order numbers, amounts, timestamps — is exactly what gets destroyed in that step, so the model starts misreading it; and most of the page was never needed to answer one question anyway.**

vbudget does not touch the inference engine. It decides *what to send* before the call:

- **Select by query** — OCR only locates (it does not have to read correctly); row/paragraph/band candidates are scored with BM25 plus exact identifier matching, where a token like `A23` is nearly decisive
- **Send two images** — one thumbnail as a global anchor plus the target region at native resolution; 648 tokens in total on this repo's fixture (3521 for the whole page)
- **Adapt to image size** — at or below 5.5 MP it just downscales uniformly and skips OCR entirely (saving its 3–6 s); above that it locates and crops, so small images pay nothing
- **Prove it against a control** — uniform downscale at the *same* budget answers **2 of 8**; vbudget answers **8 of 8** on the same image and the same questions
- **Three ways in** — Python library, `python -m vbudget.cli`, or a local HTTP service (`/plan`, `/ask`) with no extra server dependencies
- **Local only** — no network, no image leaves the machine; OCR results are cached by image content, so asking again costs nothing

## Measured results

Every number below is reproducible from this repository; methods and limits are in
[bench/RESULTS.md](https://github.com/ciceroyang/vbudget/blob/main/bench/RESULTS.md), [results/ADAPTIVE.md](https://github.com/ciceroyang/vbudget/blob/main/results/ADAPTIVE.md) and
[results/CLIFF.md](https://github.com/ciceroyang/vbudget/blob/main/results/CLIFF.md).

![Same token budget, what the model actually sees](https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/compare.png)

**Controlled corpus (32 pages / 96 questions, ground truth by construction) — cliff region (>3.69 MP):**

| configuration | correct | vision tokens (median) | total p50 |
|---|---|---|---|
| whole image | 47/72 | 3552 | 7.20 s |
| uniform downscale | 16/72 | 1200 | 2.07 s |
| **query-relevant crop** | **72/72** | **373** | **0.90 s** |

Safe region (≤3.69 MP) is a three-way tie (23/24): the adaptive path really does degrade to downscaling when cropping is unnecessary.

**Real screenshots (QQ export, 12 questions):**

| configuration | correct | vision tokens (median) | TTFT p50 | total p50 |
|---|---|---|---|---|
| B0 whole image | **12/12** | 3480 | 1.13 s | 6.11 s |
| B1 uniform downscale | 8/12 | 883 | 1.05 s | 1.53 s |
| B3 query-relevant crop | 10/12 | 886 | 1.05 s | 1.44 s |

At the same budget, 8/12 → 10/12, and 3.9× fewer tokens / 4.2× faster than the whole image.

**Synthetic order screenshots (8 questions, long digit strings):**

| configuration | correct | vision tokens | TTFT p50 | total p50 |
|---|---|---|---|---|
| B0 whole image | 8/8 | 3521 | 1.28 s | 6.53 s |
| B1 uniform downscale (same budget) | **2/8** | 1104 | 1.06 s | 1.96 s |
| **B3 query-relevant crop** | **8/8** | **1094** | 1.07 s | **1.68 s** |

B1's typical error is reading `NO-20261208-4412` as `NO.20261108.4431` — a resolution loss that becomes a factual error.

> The point of that table is the **control**, not the size of the number: beating "whole image" on tokens is trivial;
> only beating "uniform downscale at the same budget" shows that looking *where the query points* is what helps.

The real-screenshot round also exposed a blind spot synthetic data cannot produce: **positional reference**
("what time does the taskbar show in the bottom right") has no query terms at all, and BM25 is helpless against it.
A positional prior (`score.REGION_RULES`) took it from 7/12 to 10/12 — see [results/REAL-EVAL.md](https://github.com/ciceroyang/vbudget/blob/main/results/REAL-EVAL.md).

## How it works

```
query ──┐
        ├─ OCR locate ─ block ─ BM25 + exact match ─ budget ─ thumbnail + k crops ─ VLM
image ──┘
```

```
pixels <= 5.5 MP -> uniform downscale (skip OCR, keep context)
pixels  > 5.5 MP -> OCR locate + band anchor + target crop (avoid the resolution cliff)
```

1. **OCR only locates, it never has to be right** (the VLM reads the native-resolution crop). Recognition runs
   on an image scaled to 2000 px, coordinates are mapped back, and results are cached by image hash.
2. **Blocking** yields three candidate kinds: table rows (`row`), paragraphs (`para`), full-width bands (`band`).
3. **Scoring** is character n-gram BM25 plus exact identifier matching — zero dependencies, explainable.
4. **Budgeting**: the thumbnail is always sent (global anchor), the top block is always sent, a second block is
   dropped when the score gap is large, and an over-budget plan first drops the second block, then shrinks the
   thumbnail, and only then touches the crop.

## Install

```powershell
pip install vbudget            # core: plan / render / demo, no OCR
pip install "vbudget[ocr]"     # add OCR locating (numpy + rapidocr)
```

> Without the OCR extra, `plan` / `demo` tell you exactly which command to run instead of
> failing with a bare numpy import error.

From source (the local pip mirror hangs, so reuse the base interpreter's Pillow):

```powershell
python -m venv --system-site-packages .venv
.venv\Scripts\python.exe -m pip install -e ".[ocr]"
```

Install the built release offline (`dist/` comes from `scripts/build_release.py`, which verifies itself):

```powershell
.venv\Scripts\python.exe scripts/build_release.py --verify
python -m pip install --no-index --no-deps dist/vbudget-0.3.0-py3-none-any.whl
vbudget --version        # vbudget, version 0.3.0
```

> The local pip mirror hangs on Pillow's index page, hence `--system-site-packages` to reuse the base
> interpreter's Pillow and `--no-deps` for the OCR stack. See `results/CALIBRATION.md`.

### See the difference in one command

```powershell
vbudget demo screenshot.png -q "What is the order number on row A23?"
```

No model, no network: it plans once, then draws "the whole image squeezed into the same token budget"
next to "what vbudget actually sends" as `vbudget-demo.png`, and prints:

```
whole image : 3521 vision tokens
this plan   : 648tok = thumb512 + 3628x112@1610
saving      : 5.4x fewer tokens
```

### Which engines it fits

The token formula is calibrated for **Qwen3.8-Flash-Next (Qwenox)**: 32 px per token, 1920² per image.
For another engine, start from `vbudget.tokens.GENERIC` or re-calibrate with `scripts/verify_tokens.py`;
`scripts/verify_estimator.py` checks the result against 15 measured points (0 error expected).

## Usage

### Python

```python
from PIL import Image
from vbudget import VBudget                      # vbudget/pipeline.py
from vbudget.client import ChatClient, EndpointConfig

img = Image.open("screenshot.png")
vb = VBudget()
plan = vb.plan("What is the order number on row A23?", img)
print(plan.describe())          # 648tok = thumb512 + 3628x112@1610

with ChatClient(EndpointConfig(base="http://127.0.0.1:8731/v1")) as c:
    reply = vb.ask(c, img, "What is the order number on row A23?")
    print(reply.content, reply.ttft, reply.prompt_tokens)
```

### Command line

```powershell
# plan only (local, no model call)
python -m vbudget.cli plan screenshot.png -q "What is the order number on row A23?"

# end to end
python -m vbudget.cli ask screenshot.png -q "What is the order number on row A23?"
```

### HTTP service (no extra dependencies)

```powershell
python -m vbudget.service --port 8752
```

```bash
curl -s http://127.0.0.1:8752/health
curl -s -X POST http://127.0.0.1:8752/ask \
  -H 'Content-Type: application/json' \
  -d '{"image":"C:/path/shot.png","query":"What is the order number on row A23?"}'
```

`image` accepts a local path, a data URL, or bare base64. `/plan` returns the planning result without calling a
model. Responses carry `plan.crops`, `diag.top` (routing top-3), `usage` and `timing`, so the service can be wired
straight into a tool chain for diagnostics.

## Scripts

| script | what it does |
|---|---|
| `scripts/make_hero_gif.py` | builds the hero clip and poster (both languages, every number from the real pipeline) |
| `scripts/make_figure.py` | builds the B1/B3 comparison figure (both languages) |
| `scripts/build_release.py` | builds and verifies the wheel and sdist without setuptools |
| `scripts/verify_estimator.py` | checks the token formula against 15 measured points (expects 0 error) |
| `scripts/verify_tokens.py` | sweeps sizes to re-derive the formula (use when swapping engines) |
| `scripts/probe_router.py` | routing only: OCR → blocks → scoring, draws the top-3 boxes |
| `scripts/probe_endpoint.py` | endpoint check before swapping engines: text, image, usage |
| `scripts/probe_ocr.py` | OCR smoke test |
| `scripts/measure_demo.py` | single-question B0/B1/B3 comparison with visualisation |
| `scripts/bench.py` | batch runs, writes `results/bench.md` / `bench.csv` |

## Layout

```
vbudget/
  tokens.py     token estimation (smart_resize reproduction)
  ocr.py        RapidOCR wrapper (blocking + cache)
  regions.py    row / paragraph / band candidates
  score.py      BM25 + exact match + positional prior
  policy.py     size decision / band anchor / budget allocation
  render.py     rendering and visualisation
  client.py     OpenAI-compatible client (stream timing + usage)
  pipeline.py   facade (VBudget)
  cli.py        command line
  service.py    local HTTP service
tests/          67 pytest cases (estimator/blocking/scoring/policy/render/client/service)
fixtures/       synthetic test image
https://raw.githubusercontent.com/ciceroyang/vbudget/main/docs/media/     hero clip + comparison figure used by the READMEs (generated by scripts/)
bench/          controlled corpus and batch scripts
eval/           real-screenshot evaluation (raw/ not committed: it holds personal data)
results/        calibration and evaluation conclusions
CHANGELOG.md    version history
```

## Development

```powershell
python -m venv --system-site-packages .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,ocr]"
.venv\Scripts\python.exe -m pytest          # 67 passed
.venv\Scripts\python.exe -m ruff check vbudget tests eval scripts
```

Coverage: token estimation (15 measured points, each matched exactly), row aggregation, scoring and the positional
prior, policy decisions and budget degradation, render anchors, the client (mock endpoint: streaming timings, usage,
multi-image counts) and the HTTP service (`/health`, `/plan`, `/ask`, error codes).

## Known limits

- **Photos have no OCR text**, so routing degrades. Only screenshots, documents and tables are covered today;
  photos fall back to `band` or to uniform downscale.
- **The second candidate is gated loosely**: when scores saturate, a header row sneaks in (about 130 extra tokens).
  `second_ratio` needs tuning once a dev split exists.
- **OCR costs 3–6 s on a 4000×3000 image** (about 3 s once scaled to 2000 px). Caching amortises it; an online
  service would need pre-indexing or a faster detector.
- **The positional prior is a rule table** (`score.REGION_RULES`) covering phrasings like "bottom right" / "top left",
  not general spatial reasoning.

## Next

1. Grow the real-screenshot evaluation to 50 images × 4 questions and retire the synthetic set.
2. Sweep `second_ratio` on a dev split.
3. Service-ise properly: a resident process with a pre-built index, taking OCR out of the request path.
4. L2: token-level non-uniform pruning on an engine we control (this project's region scores are the prior).

## License

MIT
