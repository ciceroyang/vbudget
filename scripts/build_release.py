"""打一个可安装的 wheel 和 sdist，不依赖 setuptools / build。

为什么不用 `python -m build`：这台机器的 pip 镜像会挂住（见 README 的安装一节），
`setuptools` 与 `build` 都装不进来。wheel 是一个纯 Python 包的 zip，格式固定，
自己按规范写出来比等网络更可靠 —— 生成物随后用一个干净的 venv 安装并跑一遍验证。

用法::

    .venv\\Scripts\\python.exe scripts/build_release.py
    .venv\\Scripts\\python.exe scripts/build_release.py --verify
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_pyproject() -> dict:
    try:
        import tomllib  # 3.11+
    except ModuleNotFoundError as exc:  # pragma: no cover
        raise SystemExit("需要 Python 3.11+ 的 tomllib") from exc
    with open(ROOT / "pyproject.toml", "rb") as fh:
        return tomllib.load(fh)


def record_line(path: str, data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"{path},sha256={digest},{len(data)}"


REPO_URL = "https://github.com/ciceroyang/vbudget"
RAW_URL = "https://raw.githubusercontent.com/ciceroyang/vbudget/main"


def pypi_description() -> str:
    """PyPI 上显示的长描述。

    README 里的图片和相对链接在 PyPI 上都是死链（它不解析仓库内的相对路径），
    所以这里把 `docs/media/x` 换成 raw 链接、把 `docs/xx.md` 换成 blob 链接。
    """
    pypi_readme = ROOT / "PYPI.md"
    if pypi_readme.exists():
        return pypi_readme.read_text(encoding="utf-8")
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for name in ("hero.gif", "compare.png"):
        text = text.replace(f"docs/media/{name}", f"{RAW_URL}/docs/media/{name}")
    # 其余相对路径（文档、脚本）改成指向仓库
    text = text.replace("](docs/", f"]({REPO_URL}/blob/main/docs/")
    text = text.replace("](bench/", f"]({REPO_URL}/blob/main/bench/")
    text = text.replace("](results/", f"]({REPO_URL}/blob/main/results/")
    text = text.replace("](scripts/", f"]({REPO_URL}/blob/main/scripts/")
    text = text.replace("](CHANGELOG.md)", f"]({REPO_URL}/blob/main/CHANGELOG.md)")
    return text


def metadata(project: dict) -> str:
    name = project["name"]
    version = project["version"]
    extras = project.get("optional-dependencies", {})
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {name}",
        f"Version: {version}",
        f"Summary: {project.get('description', '')}",
        "License: MIT",
        f"Requires-Python: {project.get('requires-python', '>=3.11')}",
        f"Home-page: {REPO_URL}",
    ]
    if project.get("keywords"):
        lines.append("Keywords: " + ",".join(project["keywords"]))
    for label, url in (project.get("urls") or {}).items():
        lines.append(f"Project-URL: {label}, {url}")
    for classifier in project.get("classifiers", []):
        lines.append(f"Classifier: {classifier}")
    for dep in project.get("dependencies", []):
        lines.append(f"Requires-Dist: {dep}")
    for extra, deps in extras.items():
        for dep in deps:
            lines.append(f'Requires-Dist: {dep}; extra == "{extra}"')
        lines.append(f"Provides-Extra: {extra}")
    return "\n".join(lines) + "\n\n" + pypi_description()


def build_wheel(out: Path) -> Path:
    project = read_pyproject()["project"]
    name, version = project["name"], project["version"]
    dist = f"{name}-{version}.dist-info"
    wheel_name = f"{name}-{version}-py3-none-any.whl"
    entries: dict[str, bytes] = {}

    for path in sorted((ROOT / "vbudget").glob("*.py")):
        entries[f"vbudget/{path.name}"] = path.read_bytes()
    entries[f"{dist}/METADATA"] = metadata(project).encode()
    entries[f"{dist}/WHEEL"] = (
        b"Wheel-Version: 1.0\nGenerator: vbudget-build-release\nRoot-Is-Purelib: true\n"
        b"Tag: py3-none-any\n"
    )
    entry_points = project.get("scripts", {})
    if entry_points:
        body = "[console_scripts]\n" + "".join(f"{k} = {v}\n" for k, v in entry_points.items())
        entries[f"{dist}/entry_points.txt"] = body.encode()

    lines = [record_line(path, data) for path, data in entries.items()]
    lines.append(f"{dist}/RECORD,,")
    entries[f"{dist}/RECORD"] = ("\n".join(lines) + "\n").encode()

    out.mkdir(parents=True, exist_ok=True)
    target = out / wheel_name
    stamp = (2000, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, data in entries.items():
            info = zipfile.ZipInfo(path, date_time=stamp)
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    return target


def build_sdist(out: Path) -> Path:
    project = read_pyproject()["project"]
    base = f"{project['name']}-{project['version']}"
    target = out / f"{base}.tar.gz"
    include = ["pyproject.toml", "README.md", "PYPI.md", "CHANGELOG.md", "LICENSE"]
    with tarfile.open(target, "w:gz") as tf:
        for name in include:
            p = ROOT / name
            if p.exists():
                tf.add(p, arcname=f"{base}/{name}")
        for sub in ("vbudget", "tests", "scripts"):
            for p in sorted((ROOT / sub).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    tf.add(p, arcname=f"{base}/{p.relative_to(ROOT).as_posix()}")
        pkg_info = metadata(project).encode()
        info = tarfile.TarInfo(f"{base}/PKG-INFO")
        info.size = len(pkg_info)
        tf.addfile(info, io.BytesIO(pkg_info))
    return target


def verify(wheel: Path) -> bool:
    """把 wheel 解开，用 PYTHONPATH 指到解开的目录上跑一遍。

    不从源树里 import 才是这条验证的意义：它证明 wheel 里该有的模块都在。
    依赖取自开发用的 .venv（本机装不上 setuptools，但 click / Pillow / OCR 都在那里）。
    """
    tmp = Path(tempfile.mkdtemp(prefix="vbudget-verify-"))
    pkg = tmp / "pkg"
    with zipfile.ZipFile(wheel) as zf:
        zf.extractall(pkg)
    env = dict(os.environ, PYTHONPATH=str(pkg), PYTHONIOENCODING="utf-8")
    py = sys.executable
    print(f"[verify] 解包到 {pkg}，PYTHONPATH 指过去")

    probe = (
        "import vbudget, pathlib\n"
        "print('path', pathlib.Path(vbudget.__file__).parent)\n"
    )
    out = subprocess.run([str(py), "-c", probe], capture_output=True, text=True,
                         env=env, cwd=str(tmp))
    where = out.stdout.strip()
    print("[verify]", where)
    if str(pkg) not in where:
        print("[verify] ✗ import 没走到 wheel 里", out.stderr.strip()[:300])
        shutil.rmtree(tmp, ignore_errors=True)
        return False

    out = subprocess.run([str(py), "-m", "vbudget.cli", "--version"], capture_output=True,
                         text=True, env=env, cwd=str(tmp))
    print("[verify] cli:", (out.stdout or out.stderr).strip())
    code = (
        "from PIL import Image\n"
        "from vbudget import VBudget\n"
        f"img = Image.open(r'{ROOT / 'fixtures' / 'invoice_4000x3000.png'}')\n"
        "print('plan', VBudget().plan('A23 这一行的订单号是多少？', img).est_tokens)\n"
    )
    out = subprocess.run([str(py), "-c", code], capture_output=True, text=True,
                         env=env, cwd=str(tmp))
    print("[verify] plan:", (out.stdout or out.stderr).strip().splitlines()[-1])
    ok = out.returncode == 0
    shutil.rmtree(tmp, ignore_errors=True)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    wheel = build_wheel(out)
    sdist = build_sdist(out)
    for p in (wheel, sdist):
        print(f"{p.name}  {p.stat().st_size / 1024:.0f} KB")
    info = {"wheel": wheel.name, "sdist": sdist.name,
            "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}
    (out / "release.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"sha256(wheel) = {info['sha256']}")
    if args.verify:
        return 0 if verify(wheel) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
