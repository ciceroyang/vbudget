"""从 README.md 生成 PYPI.md —— PyPI 页面上用的长描述。

PyPI 不解析仓库内的相对路径：README 里 `docs/media/hero.gif` 这种链接在那边是死链。
这个脚本把图片换成 raw 链接、把文档/脚本路径换成仓库 blob 链接，并加一行「这是生成物」。

README 改动之后要重跑一次，否则 PyPI 页面会是旧的：

    .venv\\Scripts\\python.exe scripts/build_pypi_readme.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/ciceroyang/vbudget"
RAW = "https://raw.githubusercontent.com/ciceroyang/vbudget/main"

HEADER = (
    "<!-- 生成物：由 scripts/build_pypi_readme.py 从 README.md 生成，不要手改。 -->\n"
    f"<!-- 仓库：{REPO} -->\n\n"
)

REWRITES = [
    ("docs/media/", f"{RAW}/docs/media/"),
    ("](docs/", f"]({REPO}/blob/main/docs/"),
    ("](bench/", f"]({REPO}/blob/main/bench/"),
    ("](results/", f"]({REPO}/blob/main/results/"),
    ("](scripts/", f"]({REPO}/blob/main/scripts/"),
    ("](CHANGELOG.md)", f"]({REPO}/blob/main/CHANGELOG.md)"),
    ("](LICENSE)", f"]({REPO}/blob/main/LICENSE)"),
]


def build() -> Path:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for old, new in REWRITES:
        text = text.replace(old, new)
    out = ROOT / "PYPI.md"
    out.write_text(HEADER + text, encoding="utf-8", newline="\n")
    return out


if __name__ == "__main__":
    path = build()
    print(f"{path.name}  {path.stat().st_size / 1024:.0f} KB")
